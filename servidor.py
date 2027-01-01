"""O aplicativo: uma página que só este computador consegue abrir.

O navegador mostra as telas, e este servidor faz o trabalho. Ele atende só
dentro do próprio computador: nada passa pela internet.

Cada vez que o aplicativo abre, ele inventa um endereço e uma chave, e os
entrega só ao navegador. Sem eles, outro programa ou outra pessoa usando o
mesmo computador não consegue ver os contratos.
"""

import base64
import errno
import hmac
import json
import os
import re
import secrets
import socket
import tempfile
import traceback
from datetime import date, datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, quote, unquote, urlsplit

from analises import fazer_analises
from extrator import analisar_varios, reconferir
from gerar_carteira import gravar_carteira
from planilha import montar_planilha
from regras.obrigatorias import ARQUIVO, ErroNaLista, ler_lista, mudar_lista

PASTA = Path(__file__).resolve().parent
PASTA_RESULTADOS = PASTA / "resultados"
TAMANHO_MAXIMO = 100 * 1024 * 1024  # todos os contratos juntos
MAXIMO_DE_ARQUIVOS = 500
EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# A página só pode usar o que vem dentro dela mesma, nada de outros sites.
SEGURANCA = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class PedidoInvalido(Exception):
    """O pedido do navegador não pôde ser atendido."""

    def __init__(self, status, mensagem, **detalhes):
        super().__init__(mensagem)
        self.status = status
        self.resposta = {"erro": mensagem, **detalhes}


class Servidor(ThreadingHTTPServer):
    """Atende em um endereço deste computador e não divide a porta com ninguém.

    O computador tem dois endereços próprios, 127.0.0.1 e ::1, e o navegador pode
    usar qualquer um. Se um deles ficasse livre, outro programa poderia atender ali
    e receber a chave. Por isso, o segundo endereço fica com um "par" deste servidor.
    """

    allow_reuse_address = False
    par = None

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # só existe no Windows
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def serve_forever(self, *opcoes):
        if self.par:
            Thread(target=self.par.serve_forever, args=opcoes, daemon=True).start()
        super().serve_forever(*opcoes)

    def shutdown(self):
        if self.par:
            self.par.shutdown()
        super().shutdown()

    def server_close(self):
        if self.par:
            self.par.server_close()
        super().server_close()


class ServidorPar(Servidor):
    address_family = socket.AF_INET6


def _ocupar_porta(porta):
    """Liga o servidor nos dois endereços do computador, com a mesma porta."""
    servidor = Servidor(("127.0.0.1", porta), Atendente)
    try:
        servidor.par = ServidorPar(("::1", servidor.server_port), Atendente)
    except OSError as erro:
        # Sem o segundo endereço neste computador, ninguém mais pode usá-lo.
        if erro.errno not in (errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT):
            servidor.server_close()
            raise
    return servidor


def criar_servidor(pasta_resultados=PASTA_RESULTADOS, porta=0, lista=ARQUIVO):
    """Prepara o servidor. Porta 0 significa: use qualquer uma que esteja livre."""
    for tentativa in range(10):
        try:
            servidor = _ocupar_porta(porta)
            break
        except OSError:  # outro programa já usa esta porta: tenta mais uma
            if porta or tentativa == 9:
                raise
    servidor.pasta_resultados = Path(pasta_resultados)
    servidor.lista = Path(lista)  # o arquivo das cláusulas obrigatórias
    servidor.andamento = {"feitos": 0, "total": 0}
    # Todo nome que termina em .localhost é este computador. Um nome diferente a
    # cada vez impede que o navegador mostre a chave a outros programas daqui.
    servidor.site = f"extrator-{secrets.token_hex(8)}.localhost:{servidor.server_port}"
    servidor.chave = secrets.token_urlsafe(32)
    servidor.endereco = f"http://{servidor.site}/?chave={servidor.chave}"
    if servidor.par:
        servidor.par.pasta_resultados, servidor.par.lista = servidor.pasta_resultados, servidor.lista
        servidor.par.andamento = servidor.andamento
        servidor.par.site, servidor.par.chave = servidor.site, servidor.chave
    return servidor


class Atendente(BaseHTTPRequestHandler):
    """Recebe cada pedido do navegador e devolve a resposta."""

    timeout = 60  # segundos sem receber nada até desistir do pedido
    leu_o_pedido = False

    def do_GET(self):
        self._atender(self._abrir_pagina)

    def do_POST(self):
        self._atender(self._executar)

    def _atender(self, funcao):
        try:
            self._conferir_origem()
            if self._trouxe_a_chave_no_endereco():
                self._entregar_a_chave()
                return
            self._conferir_chave()
            funcao()
        except PedidoInvalido as erro:
            self._descartar_o_resto()
            if self.command == "GET":
                self._responder(erro.status, str(erro), "text/plain")
            else:
                self._responder(erro.status, json.dumps(erro.resposta), "application/json")
        except ConnectionError:
            pass  # a página foi fechada antes de receber a resposta
        except Exception:
            traceback.print_exc()  # os detalhes ficam na janela preta
            erro = {"erro": "Algo deu errado aqui dentro. Tente de novo."}
            self._responder(500, json.dumps(erro), "application/json")

    def _conferir_origem(self):
        """Impede que um site aberto no navegador use o aplicativo escondido."""
        if self.headers.get("Host") != self.server.site:
            raise PedidoInvalido(403, "Endereço não permitido.")
        # O navegador não deixa outro site mandar este cabeçalho para cá.
        if self.command == "POST" and self.headers.get("X-Extrator") != "1":
            raise PedidoInvalido(403, "Pedido não permitido.")

    # --- a chave

    def _eh_a_chave(self, texto):
        # compare_digest demora sempre o mesmo tempo, para não dar pistas.
        return hmac.compare_digest(texto.encode(), self.server.chave.encode())

    def _trouxe_a_chave_no_endereco(self):
        chaves = parse_qs(urlsplit(self.path).query).get("chave", [])
        return self.command == "GET" and any(self._eh_a_chave(chave) for chave in chaves)

    def _entregar_a_chave(self):
        """Guarda a chave em um cookie e abre a tela inicial sem ela no endereço."""
        cookie = f"chave={self.server.chave}"
        self._responder(
            303,
            "",
            "text/plain",
            {"Location": "/", "Set-Cookie": f"{cookie}; Path=/; HttpOnly; SameSite=Strict"},
        )

    def _conferir_chave(self):
        for cookie in self.headers.get("Cookie", "").split(";"):
            nome, _, valor = cookie.strip().partition("=")
            if nome == "chave" and self._eh_a_chave(valor):
                return
        raise PedidoInvalido(403, "Abra o extrator pelo arquivo Analisar contratos.bat.")

    # --- telas

    def _abrir_pagina(self):
        caminho = urlsplit(self.path).path
        if caminho == "/":
            self._responder(200, montar_tela_inicial(self._historico()), "text/html")
        elif caminho.startswith("/analises/"):
            arquivo = self._achar_analise(unquote(caminho.removeprefix("/analises/")))
            self._responder(200, montar_painel(arquivo), "text/html")
        elif caminho.startswith("/planilha/"):
            arquivo = self._achar_analise(unquote(caminho.removeprefix("/planilha/")))
            fichas = ler_analise(arquivo)
            nome = f"contratos-{date.today():%Y-%m-%d}.xlsx"
            self._responder(
                200,
                montar_planilha(fichas, fazer_analises(fichas)),
                EXCEL,
                {"Content-Disposition": f'attachment; filename="{nome}"'},
            )
        elif caminho.startswith("/texto/"):
            self._responder(200, json.dumps(self._texto_do_contrato(caminho)), "application/json")
        elif caminho == "/clausulas":
            self._responder(200, json.dumps(self._ler_clausulas()), "application/json")
        elif caminho == "/andamento":
            self._responder(200, json.dumps(self.server.andamento), "application/json")
        else:
            raise PedidoInvalido(404, "Página não encontrada.")

    def _texto_do_contrato(self, caminho):
        """O texto marcado de um contrato: /texto/nome-da-analise/número"""
        nome, _, numero = unquote(caminho.removeprefix("/texto/")).rpartition("/")
        fichas = ler_analise(self._achar_analise(nome))
        if not re.fullmatch(r"[0-9]{1,4}", numero) or int(numero) >= len(fichas):
            raise PedidoInvalido(404, "Esse contrato não está nesta análise.")
        return fichas[int(numero)].get("texto", [])

    def _ler_clausulas(self):
        """A lista de cláusulas obrigatórias, para a pessoa mudar na tela."""
        try:
            lista = ler_lista(self.server.lista)
        except ErroNaLista as erro:
            raise PedidoInvalido(400, str(erro)) from erro
        return {"nomes": ["Partes", *lista["como_reconhecer"]], "obrigatorias": lista["obrigatorias"]}

    def _historico(self):
        """As análises salvas, da mais nova para a mais antiga."""
        arquivos = self.server.pasta_resultados.glob("*.json")
        return sorted(arquivos, key=lambda p: p.stat().st_mtime, reverse=True)

    def _achar_analise(self, nome):
        # Procurar na lista, em vez de montar o caminho com o nome recebido,
        # impede que alguém peça um arquivo de outra pasta.
        for arquivo in self._historico():
            if arquivo.name == nome:
                return arquivo
        raise PedidoInvalido(404, "Essa análise não existe mais.")

    # --- ações

    def _executar(self):
        acoes = {
            "/analisar": self._analisar,
            "/exemplos": self._analisar_exemplos,
            "/clausulas": self._mudar_clausulas,
            "/apagar": self._apagar,
        }
        if self.path not in acoes:
            raise PedidoInvalido(404, "Ação não encontrada.")
        resposta = acoes[self.path](self._ler_pedido())
        self._responder(200, json.dumps(resposta), "application/json")

    def _ler_pedido(self):
        tamanho = self._tamanho_do_pedido()
        # Os arquivos chegam escritos em base64, que ocupa um terço a mais.
        if not 0 <= tamanho <= TAMANHO_MAXIMO * 4 / 3 + 10_000:
            raise PedidoInvalido(413, "Os arquivos são grandes demais. O limite é 100 MB.")
        self.leu_o_pedido = True
        try:
            pedido = json.loads(self.rfile.read(tamanho))
        except ValueError:
            pedido = None
        if not isinstance(pedido, dict):
            raise PedidoInvalido(400, "Não entendi o pedido. Recarregue a página.")
        return pedido

    def _tamanho_do_pedido(self):
        try:
            return int(self.headers.get("Content-Length", 0))
        except ValueError:
            return -1

    def _descartar_o_resto(self):
        """Lê o que faltou de um pedido recusado.

        Sem isso, o Windows corta a conexão e a resposta pode não chegar.
        """
        if not self.leu_o_pedido:
            self.rfile.read(min(max(self._tamanho_do_pedido(), 0), 1_000_000))

    def _analisar(self, pedido):
        arquivos = pedido.get("arquivos")
        if not isinstance(arquivos, list) or not arquivos:
            raise PedidoInvalido(400, "Escolha pelo menos um contrato.")
        if len(arquivos) > MAXIMO_DE_ARQUIVOS:
            raise PedidoInvalido(400, f"Envie até {MAXIMO_DE_ARQUIVOS} contratos de cada vez.")
        # Os arquivos ficam em uma pasta temporária, apagada logo depois. Cada um
        # fica em uma pasta própria, porque dois podem ter o mesmo nome.
        with tempfile.TemporaryDirectory() as pasta:
            caminhos = [_guardar_arquivo(a, Path(pasta) / str(n)) for n, a in enumerate(arquivos)]
            return self._salvar(caminhos)

    def _analisar_exemplos(self, pedido):
        if pedido.get("quais") == "teste":
            return self._salvar(sorted((PASTA / "exemplos" / "contratos").iterdir()), "Contratos de teste")
        if pedido.get("quais") == "carteira":
            with tempfile.TemporaryDirectory() as pasta:
                return self._salvar(gravar_carteira(pasta), "Carteira inventada")
        raise PedidoInvalido(400, "Não conheço esse exemplo.")

    def _salvar(self, caminhos, titulo=None):
        """Analisa os contratos e guarda só as fichas, sem os arquivos."""
        andamento = self.server.andamento
        andamento.update(feitos=0, total=len(caminhos))
        try:
            lista = ler_lista(self.server.lista)
            fichas = analisar_varios(caminhos, lista, lambda feitos: andamento.update(feitos=feitos))
        except ErroNaLista as erro:
            raise PedidoInvalido(400, str(erro)) from erro
        if titulo is None:
            titulo = caminhos[0].name + (f" e mais {len(caminhos) - 1}" if len(caminhos) > 1 else "")
        pasta = self.server.pasta_resultados
        pasta.mkdir(parents=True, exist_ok=True)
        nome, numero = f"{datetime.now():%Y-%m-%d %Hh%Mm%S} - {titulo}", 1
        while (arquivo := pasta / (nome + (f" ({numero})" if numero > 1 else "") + ".json")).exists():
            numero += 1
        gravar_analise(arquivo, fichas)
        return {"pagina": "/analises/" + quote(arquivo.name)}

    def _mudar_clausulas(self, pedido):
        """Grava a lista e confere de novo a análise que está aberta."""
        arquivo = self._achar_analise(pedido["analise"]) if pedido.get("analise") else None
        try:
            lista = mudar_lista(pedido.get("obrigatorias"), pedido.get("novas", {}), self.server.lista)
        except ErroNaLista as erro:
            raise PedidoInvalido(400, str(erro)) from erro
        if not arquivo:
            return {"reconferidos": 0, "antigos": 0}
        fichas, datas = ler_analise(arquivo), arquivo.stat()
        reconferidos = sum(reconferir(ficha, lista) for ficha in fichas)
        gravar_analise(arquivo, fichas)
        os.utime(arquivo, ns=(datas.st_atime_ns, datas.st_mtime_ns))  # continua no mesmo lugar do histórico
        return {"reconferidos": reconferidos, "antigos": sum("texto" not in ficha for ficha in fichas)}

    def _apagar(self, pedido):
        self._achar_analise(pedido.get("nome")).unlink()
        return {}

    # --- resposta

    def _responder(self, status, conteudo, tipo, outros_cabecalhos=None):
        dados = conteudo
        if isinstance(conteudo, str):
            dados, tipo = conteudo.encode("utf-8"), f"{tipo}; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("Content-Security-Policy", SEGURANCA)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        for nome, valor in (outros_cabecalhos or {}).items():
            self.send_header(nome, valor)
        self.end_headers()
        self.wfile.write(dados)

    def log_message(self, *_):
        """Não escreve cada pedido na janela preta."""


def _guardar_arquivo(arquivo, pasta):
    """Grava na pasta temporária o arquivo que veio do navegador."""
    try:
        nome, dados = arquivo["nome"], base64.b64decode(arquivo["dados"], validate=True)
        nome = re.split(r"[/\\]", nome)[-1]  # só o nome, sem nenhuma pasta
    except (TypeError, KeyError, ValueError) as erro:
        raise PedidoInvalido(400, "Não consegui receber um dos arquivos. Escolha os contratos de novo.") from erro
    nome = re.sub(r'[<>:"|?*\x00-\x1f]', "_", nome).strip(" .") or "contrato"
    pasta.mkdir()
    # Um nome muito longo poderia não caber no Windows.
    caminho = pasta / (Path(nome).stem[:80] + Path(nome).suffix[:10])
    caminho.write_bytes(dados)
    return caminho


def ler_analise(arquivo):
    return json.loads(arquivo.read_text(encoding="utf-8"))


def gravar_analise(arquivo, fichas):
    # Grava primeiro em outro arquivo: se algo falhar no meio, a análise continua inteira.
    novo = arquivo.with_suffix(".novo")
    novo.write_text(json.dumps(fichas, ensure_ascii=False, indent=1), encoding="utf-8")
    novo.replace(arquivo)


# --- as telas


def montar_tela_inicial(historico):
    itens = []
    for arquivo in historico:
        quando = datetime.fromtimestamp(arquivo.stat().st_mtime)
        titulo = escape(arquivo.stem.partition(" - ")[2] or arquivo.stem)
        itens.append(
            f'<li><a href="/analises/{escape(quote(arquivo.name))}">{titulo}</a>'
            f'<time datetime="{quando:%Y-%m-%dT%H:%M}">{quando:%d/%m/%Y, %H:%M}</time>'
            f'<button type="button" class="apagar" data-nome="{escape(arquivo.name)}" data-titulo="{titulo}"'
            f' aria-label="Apagar {titulo}">Apagar</button></li>'
        )
    anteriores = f"<ul>{''.join(itens)}</ul>" if itens else "<p>Suas análises vão aparecer aqui.</p>"
    return _montar_pagina("inicio.html", anteriores=anteriores)


def montar_painel(arquivo):
    fichas = ler_analise(arquivo)
    analise = fazer_analises(fichas)
    for ficha in fichas:
        ficha.pop("texto", None)  # a tela pede o texto só do contrato que for aberto
    dados = json.dumps({"fichas": fichas, "analise": analise}, ensure_ascii=False, allow_nan=False)
    # Sem o sinal "<", nenhum texto de contrato consegue virar código na página.
    return _montar_pagina(
        "painel.html", planilha="/planilha/" + escape(quote(arquivo.name)), dados=dados.replace("<", "\\u003c")
    )


def _montar_pagina(modelo, **conteudos):
    """Troca cada {{marca}} do modelo pelo conteúdo dela, em uma passada só."""
    conteudos["cores"] = ler_cores()
    conteudos["comum"] = (PASTA / "comum.js").read_text(encoding="utf-8")
    pagina = (PASTA / modelo).read_text(encoding="utf-8")
    return re.sub(r"\{\{(\w+)\}\}", lambda marca: conteudos[marca[1]], pagina)


def ler_cores():
    """Lê o cores.css e põe as fontes dentro dele."""

    def embutir(endereco):
        fonte = base64.b64encode((PASTA / endereco[1]).read_bytes()).decode()
        return f'url("data:font/woff2;base64,{fonte}")'

    return re.sub(r'url\("(fontes/[^"]+)"\)', embutir, (PASTA / "cores.css").read_text(encoding="utf-8"))
