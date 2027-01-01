"""Lê um contrato (.docx, .pdf ou .txt) e devolve os parágrafos de cada parte."""

import posixpath
import re
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree


class ErroDeLeitura(Exception):
    """O arquivo não pôde ser lido. A mensagem explica o motivo."""


TEXTO = "Texto do contrato"
RODAPE = "Cabeçalho e rodapé"
ANOTACOES = "Campos e anotações do PDF"
# Avisos usados nos PDFs. Quando um deles aparece, o resultado mostra um alerta.
SEM_TEXTO = "sem texto para ler: pode ser uma imagem"
CONFIRA = "confira no documento original"

# Um .docx é um arquivo .zip com vários XML dentro. Além do texto principal,
# lemos estas partes. Ao lado, o nome que o Word dá para cada uma.
PARTES_DO_WORD = {
    "Notas de rodapé": ["footnotes"],
    "Notas de fim": ["endnotes"],
    RODAPE: ["header", "footer"],
}

# Um arquivo pequeno pode ficar gigante ao ser descompactado e travar o
# computador. Um contrato de 500 páginas costuma ocupar menos da metade disto.
LIMITE_DO_WORD = 30 * 1024 * 1024

# Ordem em que as partes aparecem no resultado.
PARTES = [TEXTO, *PARTES_DO_WORD, ANOTACOES]

# No XML do Word, cada etiqueta começa com este endereço: <w:p> é um
# parágrafo e <w:t> é um pedaço de texto.
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# Trechos que não fazem parte do texto final:
# w:moveFrom  -> lugar antigo de um trecho movido (controle de alterações)
# mc:Fallback -> cópia de uma caixa de texto, para versões antigas do Word
IGNORAR = {
    W + "moveFrom",
    "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback",
}

# O Word chama de "campo" um valor que ele mesmo calcula, como o número da
# página. Marcamos onde o campo começa, onde vem o valor e onde ele termina.
MARCAS_DE_CAMPO = {"begin": "\x02", "separate": "\x03", "end": "\x04"}
CAMPO = re.compile("\x02([^\x02-\x04]*)\x03([^\x02-\x04]*)\x04")
SOBRA_DE_CAMPO = re.compile("\x02[^\x02-\x04]*|[\x03\x04]")
CAMPO_DE_PAGINA = re.compile(r"\s*(PAGE|NUMPAGES|SECTIONPAGES)\b")
NUMERO_DE_PAGINA = re.compile(r"[\s–-]*(\d{1,4}|[ivxlc]{1,8})[\s–-]*", re.IGNORECASE)


def ler_contrato(caminho):
    """Devolve um dicionário: nome da parte -> lista de parágrafos."""
    caminho = Path(caminho)
    leitores = {".docx": _ler_docx, ".pdf": _ler_pdf, ".txt": _ler_txt}
    leitor = leitores.get(caminho.suffix.lower())
    if leitor is None:
        raise ErroDeLeitura(
            f"Não sei ler o arquivo {caminho.name}. Use .docx, .pdf ou .txt. "
            "Se for .doc, abra no Word e salve como .docx."
        )

    try:
        contrato = leitor(caminho)
    except OSError as erro:
        raise ErroDeLeitura(
            f"Não consegui abrir {caminho.name}. Confira se o arquivo existe "
            "e se não está aberto em outro programa."
        ) from erro
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, RecursionError) as erro:
        raise ErroDeLeitura(
            f"O arquivo {caminho.name} não parece ser um Word válido. "
            "Ele pode estar danificado ou protegido por senha."
        ) from erro

    if not contrato.get(TEXTO):
        raise ErroDeLeitura(
            f"Não encontrei nenhum texto em {caminho.name}. "
            "Ele pode estar vazio ou ser só uma imagem escaneada."
        )
    return contrato


def _limpar(textos):
    """Tira espaços repetidos e linhas vazias, e padroniza os acentos."""
    limpos = []
    for texto in textos:
        texto = re.sub(r"\s+", " ", unicodedata.normalize("NFC", texto)).strip()
        if texto:
            limpos.append(texto)
    return limpos


def _ler_txt(caminho):
    dados = caminho.read_bytes()
    if dados.startswith((b"\xff\xfe", b"\xfe\xff")):
        texto = dados.decode("utf-16", errors="replace")
    else:
        try:
            texto = dados.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = dados.decode("cp1252", errors="replace")
    return {TEXTO: _limpar(texto.splitlines())}


def _ler_pdf(caminho):
    try:
        from leitura_pdf import ler_pdf
    except ModuleNotFoundError as erro:
        raise ErroDeLeitura(
            f"Para ler {caminho.name}, falta instalar a biblioteca pypdf. "
            "No terminal, rode: python -m pip install pypdf"
        ) from erro

    try:
        texto, repetido, anotacoes = ler_pdf(caminho)
    except OSError:
        raise  # arquivo que não existe ou está preso: ler_contrato() explica
    except Exception as erro:
        # Um PDF danificado pode dar vários tipos de erro dentro do pypdf.
        raise ErroDeLeitura(
            f"Não consegui ler o PDF {caminho.name}. "
            "Ele pode estar danificado ou protegido por senha."
        ) from erro
    partes = {
        TEXTO: _limpar(texto),
        RODAPE: _limpar(repetido),
        ANOTACOES: _limpar(anotacoes),
    }
    return {parte: paragrafos for parte, paragrafos in partes.items() if paragrafos}


def _ler_docx(caminho):
    with zipfile.ZipFile(caminho) as pacote:
        # O Word não diferencia maiúsculas de minúsculas nos nomes de dentro.
        nomes = {nome.lower(): nome for nome in pacote.namelist()}
        # Dois arquivos com o mesmo nome: o Word poderia ler um, e nós, o outro.
        if len(nomes) != len(pacote.namelist()):
            raise zipfile.BadZipFile("há arquivos repetidos dentro do .docx")

        espaco = LIMITE_DO_WORD

        def abrir(arquivo):
            nonlocal espaco
            # O Word só usa estes dois formatos. Em outros, ler um pedacinho já
            # pode ocupar centenas de MB.
            formato = pacote.getinfo(nomes[arquivo]).compress_type
            if formato not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise zipfile.BadZipFile("compactação que o Word não usa")
            with pacote.open(nomes[arquivo]) as parte:
                dados = parte.read(espaco + 1)
            espaco -= len(dados)
            if espaco < 0:
                raise ErroDeLeitura(f"O arquivo {caminho.name} é grande demais para comparar.")
            return ElementTree.fromstring(dados)

        principais = _achar_ligados(abrir, nomes, "", "officedocument")
        if len(principais) != 1:
            raise KeyError("o .docx precisa ter um documento principal")
        principal = principais[0]

        contrato = {TEXTO: _ler_xml(abrir(principal))}
        for parte, tipos in PARTES_DO_WORD.items():
            lidos = []
            for tipo in tipos:
                for arquivo in _achar_ligados(abrir, nomes, principal, tipo):
                    paragrafos = _ler_xml(abrir(arquivo), trocar_pagina=parte == RODAPE)
                    # O Word costuma guardar o mesmo cabeçalho várias vezes.
                    if paragrafos not in lidos:
                        lidos.append(paragrafos)
            todos = [p for paragrafos in lidos for p in paragrafos]
            if todos:
                contrato[parte] = todos
    return contrato


def _achar_ligados(abrir, nomes, arquivo, tipo):
    """Acha os arquivos que o Word usa junto com este.

    O Word anota isso em arquivos .rels. Seguir a anotação, em vez de procurar
    pelo nome, garante que lemos o mesmo texto que aparece ao abrir o contrato.
    """
    pasta, nome = posixpath.split(arquivo)
    anotacao = posixpath.join(pasta, "_rels", nome + ".rels")
    if anotacao not in nomes:
        # Há notas ou rodapés, mas falta a anotação que diz como usá-los:
        # melhor recusar o arquivo do que comparar só uma parte.
        if any(re.search(r"/(footnotes|endnotes|header\d*|footer\d*)\.xml$", n) for n in nomes):
            raise KeyError("há partes soltas dentro do .docx")
        return []

    ligados = set()  # sem repetir, mesmo que a anotação repita
    for ligacao in abrir(anotacao):
        eh_do_tipo = ligacao.get("Type", "").lower().rsplit("/", 1)[-1] == tipo
        if eh_do_tipo and ligacao.get("TargetMode") != "External":
            destino = posixpath.join("/", pasta, ligacao.get("Target", "").lower())
            ligados.add(posixpath.normpath(destino).lstrip("/"))
    return sorted(ligados)


def _ler_xml(raiz, trocar_pagina=False):
    return _limpar(_ler_paragrafo(p, trocar_pagina) for p in _achar_paragrafos(raiz))


def _achar_paragrafos(elemento):
    """Percorre o documento na ordem, entrando em tabelas e caixas de texto."""
    for filho in elemento:
        if filho.tag in IGNORAR:
            continue
        if filho.tag == W + "p":
            yield filho
        yield from _achar_paragrafos(filho)


def _ler_paragrafo(paragrafo, trocar_pagina):
    """Devolve o texto de um parágrafo, já com o valor de cada campo."""

    def valor_do_campo(campo):
        codigo, valor = campo.groups()
        # O número da página muda sozinho, então não conta como mudança. Só
        # vale no cabeçalho e no rodapé, e só se o valor for mesmo um número:
        # qualquer outra coisa precisa aparecer na comparação.
        eh_pagina = CAMPO_DE_PAGINA.match(codigo) and NUMERO_DE_PAGINA.fullmatch(valor)
        return "[nº]" if trocar_pagina and eh_pagina else valor

    texto = "".join(_pedacos(paragrafo))
    # Pode haver campo dentro de campo: resolve de dentro para fora.
    while CAMPO.search(texto):
        texto = CAMPO.sub(valor_do_campo, texto)
    # Um campo pode começar em um parágrafo e terminar em outro (sumário).
    return SOBRA_DE_CAMPO.sub("", texto)


def _pedacos(elemento):
    """Encontra, na ordem, os pedaços de texto de um parágrafo."""
    for filho in elemento:
        # Um parágrafo dentro de outro (caixa de texto) é lido separadamente.
        if filho.tag in IGNORAR or filho.tag == W + "p":
            continue
        if filho.tag in (W + "t", W + "instrText"):
            yield filho.text or ""
        elif filho.tag == W + "fldChar":
            yield MARCAS_DE_CAMPO.get(filho.get(W + "fldCharType"), "")
        elif filho.tag == W + "fldSimple":
            yield MARCAS_DE_CAMPO["begin"] + filho.get(W + "instr", "")
            yield MARCAS_DE_CAMPO["separate"]
            yield from _pedacos(filho)
            yield MARCAS_DE_CAMPO["end"]
        elif filho.tag == W + "sym":
            # Símbolo de uma fonte especial, como a caixa marcada ou vazia.
            # O mesmo código é outro desenho em outra fonte, então vão os dois.
            fonte, codigo = filho.get(W + "font", "?"), filho.get(W + "char", "?")
            yield f"[símbolo {fonte.title()} {codigo.upper()}]"
        elif filho.tag in (W + "tab", W + "br", W + "cr"):
            yield " "
        elif filho.tag == W + "noBreakHyphen":
            yield "-"
        else:
            yield from _pedacos(filho)
