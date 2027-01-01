"""Lê o texto de um PDF e remonta os parágrafos.

Um PDF não guarda parágrafos: guarda pedaços de texto e a posição de cada um
na folha. Por isso, este arquivo precisa:
1. juntar os pedaços em linhas            -> _ler_linhas()
2. separar o cabeçalho e o rodapé         -> _separar_repetidas()
3. juntar as linhas em parágrafos         -> _juntar_paragrafos()
4. ler o que foi posto por cima da folha  -> _ler_anotacoes()
"""

import re
from collections import Counter
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.generic import DictionaryObject, StreamObject

from desenho_pdf import desenha_algo, parece_marca, pegar, tem_letra_escondida
from leitura import CONFIRA, SEM_TEXTO

# Alguns PDFs usam uma letra só para "fi", "fl"... Aqui voltam ao normal.
LETRAS_GRUDADAS = str.maketrans(
    {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "\xad": ""}
)
# "página 3", "pág. 3", "Página 3 de 7", "página 3/7"
NUMERO_DA_PAGINA = re.compile(
    r"\bp[áa]g(?:ina|\.)?\s*\d+(?:\s*(?:de|/)\s*\d+)?", re.IGNORECASE
)
# A linha inteira é só o número: "3", "- 3 -", "3 de 7", "3/7"
SO_NUMERO = re.compile(r"\W*\d+\W*(?:de\W*\d+\W*|(?<=/)\d+\W*)?")
FINAL_COM_PAGINA = re.compile(r"\[nº\]\W*$")
FIM_DE_FRASE = re.compile(r"[.;:!?][\"”’)]*$")
ABREVIACAO = re.compile(r"\b(Ltda|S\.?A|art|arts|inc|fls?|Sra?|Dra?|Av|CEP|n)\.$", re.IGNORECASE)

# As marcas que uma caixa de marcar costuma mostrar.
MARCAS = set("Xx✓✔✕✖✗✘●■◆★")

ASSINADA = "assinada"

# O que alguém pode pôr por cima da folha. O PDF guarda isso separado do texto.
ANOTACOES = {
    "/FreeText": "caixa de texto",
    "/Highlight": "texto destacado",
    "/Ink": "desenho à mão",
    "/Stamp": "carimbo",
    "/StrikeOut": "texto riscado",
    "/Text": "comentário",
    "/Underline": "texto sublinhado",
}


@dataclass
class Linha:
    pagina: int
    altura: float  # distância até o pé da folha
    letra: float  # tamanho da letra
    texto: str

    @property
    def largura(self):
        """Estimativa: letras maiúsculas ocupam mais espaço."""
        maiusculas = sum(letra.isupper() for letra in self.texto)
        return (len(self.texto) + 0.3 * maiusculas) * self.letra


def ler_pdf(caminho):
    """Devolve três listas: o texto, o que se repete no alto e no pé da folha,
    e o que foi posto por cima dela (campos preenchidos, carimbos...)."""
    paginas, anotacoes = [], []
    for numero, pagina in enumerate(PdfReader(caminho).pages, start=1):
        linhas = _ler_linhas(pagina, numero)
        anotacoes += _ler_anotacoes(pagina, numero, linhas)
        paginas.append(linhas)

    cabecalho = _separar_repetidas(paginas, max)  # a linha mais alta
    rodape = _separar_repetidas(paginas, min)  # a linha mais baixa

    # Se não sobrou nada além do cabeçalho e do rodapé, o PDF é só imagem.
    if not any(paginas):
        return [], [], []

    # Uma página escaneada não tem texto (ou só tem o carimbo da assinatura).
    # O aviso fica no lugar dela, para ninguém achar que ela foi comparada.
    paragrafos, trecho = [], []
    for numero, linhas in enumerate(paginas, start=1):
        if not linhas:
            paragrafos += _juntar_paragrafos(trecho)
            paragrafos.append(f"[Página {numero} {SEM_TEXTO}]")
            trecho = []
        trecho += linhas
    return paragrafos + _juntar_paragrafos(trecho), cabecalho + rodape, anotacoes


def _ler_linhas(pagina, numero):
    """Junta em uma linha os pedaços que estão na mesma altura."""
    linhas = []

    # O pypdf chama esta função para cada pedaço de texto que encontra.
    def receber(texto, matriz, matriz_do_texto, _fonte, tamanho):
        altura = matriz_do_texto[5] * matriz[3] + matriz[5]
        letra = abs(tamanho * matriz_do_texto[3] * matriz[3]) or 1
        for pedaco in texto.replace("\n", "").splitlines():
            pedaco = pedaco.translate(LETRAS_GRUDADAS)
            # Até 5 pontos de diferença ainda é a mesma linha: é o caso do
            # número pequeno que chama uma nota de rodapé.
            if linhas and abs(linhas[-1].altura - altura) < 5:
                linhas[-1].texto += pedaco
            elif pedaco.strip():
                linhas.append(Linha(numero, altura, letra, pedaco))

    pagina.extract_text(visitor_text=receber)
    for linha in linhas:
        linha.texto = re.sub(r"\s+", " ", linha.texto).strip()
    return linhas


def _ler_anotacoes(pagina, numero, linhas):
    """Lê campos preenchidos, caixas de texto, carimbos, riscos..."""
    textos = []
    for anotacao in pagina.annotations or []:
        anotacao = anotacao.get_object()
        tipo = pegar(anotacao, "/Subtype")
        if tipo in ("/Link", "/Popup"):
            continue

        if tipo == "/Widget":  # campo de formulário ou assinatura digital
            nome, guardado = _ler_campo(anotacao)
        else:
            nome = ANOTACOES.get(tipo, "anotação")
            guardado = str(pegar(anotacao, "/Contents", ""))

        desenho, lugar = _achar_desenho(anotacao), pegar(anotacao, "/Rect")
        na_folha = _ler_desenho(pagina, desenho)
        if tipo == "/Stamp" and not na_folha:
            texto = f"{guardado} (na folha, {SEM_TEXTO})" if guardado else SEM_TEXTO
        elif tipo in ("/Widget", "/FreeText", "/Stamp"):
            campo = _procurar(anotacao, "/FT") if tipo == "/Widget" else None
            texto = _conferir_com_a_folha(guardado, na_folha, desenho, lugar, campo)
        elif tipo == "/Text":
            texto = _juntar(guardado, na_folha)
            # O ícone do comentário é um desenho pequeno, que não quer dizer nada.
            if desenho is not None and not parece_marca(desenho, lugar):
                texto = _conferir_com_a_folha(guardado, na_folha, desenho, lugar, None)
        else:
            # Riscos, destaques e desenhos: o que importa é onde estão.
            texto = ", ".join(filter(None, (_juntar(guardado, na_folha), CONFIRA)))
            texto += f" ({_onde_esta(anotacao, linhas)})"
        textos.append(f"Página {numero}, {nome}: {texto or 'vazio'}")
    return textos


def _juntar(guardado, na_folha):
    """O valor guardado no PDF pode ser diferente do que se vê na folha."""
    if guardado and na_folha and "".join(guardado.split()) != "".join(na_folha.split()):
        return f"{guardado} (na folha aparece: {na_folha})"
    return guardado or na_folha


def _conferir_com_a_folha(guardado, na_folha, desenho, lugar, campo):
    """Junta o valor de um campo com o que a folha mostra e avisa das dúvidas."""
    if desenho is None:
        return guardado

    caixa_de_marcar = campo == "/Btn" and (not na_folha or na_folha in MARCAS)
    if caixa_de_marcar:
        marcada = bool(na_folha) or desenha_algo(desenho, lugar, caixa_de_marcar=True)
        if marcada != (guardado == "marcado"):
            return f"{guardado} (mas a folha parece mostrar o contrário: {CONFIRA})"
        if not marcada or (not na_folha and parece_marca(desenho, lugar)):
            return guardado

    if not na_folha:
        # Há um desenho na folha, mas ele não tem letras que dê para ler.
        if guardado:
            return f"{guardado} (na folha, {SEM_TEXTO})"
        return SEM_TEXTO if desenha_algo(desenho, lugar) else ""

    texto = guardado if caixa_de_marcar else _juntar(guardado, na_folha)
    # Um traço ao lado das letras pode virar mais um número.
    lido = na_folha if na_folha in texto or caixa_de_marcar else guardado
    if tem_letra_escondida(desenho, lido):
        return f"{texto} (pode haver mais letras na folha: {CONFIRA})"
    if desenha_algo(desenho, lugar, contar_letras=False, caixa_de_marcar=caixa_de_marcar):
        if guardado == ASSINADA and campo == "/Sig":  # quase sempre traz um logotipo
            return f"{texto} (pode ter também um desenho)"
        return f"{texto} (e também um desenho: {CONFIRA})"
    return texto


def _onde_esta(anotacao, linhas):
    """Diz em que linha está a marca e em que ponto da largura da folha."""
    # Uma marca pode ter vários pedaços, cada um com quatro cantos (x, y).
    cantos = [float(n) for n in pegar(anotacao, "/QuadPoints", [])]
    pedacos = [cantos[i : i + 8] for i in range(0, len(cantos), 8)]
    if not pedacos:
        pedacos = [[float(n) for n in pegar(anotacao, "/Rect", [0, 0, 0, 0])]]

    lugares = []
    for pedaco in pedacos:
        xs, ys = pedaco[0::2], pedaco[1::2]
        lugar = f"posição {min(xs):.0f} a {max(xs):.0f}"
        perto = [linha.texto for linha in linhas if min(ys) <= linha.altura <= max(ys)]
        if perto:
            lugar = f"na linha “{' / '.join(perto)}”, {lugar}"
        lugares.append(lugar)
    return "; ".join(lugares)


def _procurar(campo, chave):
    """Procura no próprio campo e, se não achar, no "pai" dele."""
    for _ in range(20):  # o limite evita rodar para sempre em um PDF malfeito
        if chave in campo:
            return campo[chave]
        if "/Parent" not in campo:
            break
        campo = campo["/Parent"]
    return None


def _ler_campo(campo):
    """Devolve o nome e o valor de um campo de formulário."""
    nome = f"campo {_procurar(campo, '/T') or 'sem nome'}"
    tipo, valor = _procurar(campo, "/FT"), _procurar(campo, "/V")
    if tipo == "/Sig":
        if valor is None:
            return "assinatura digital", ""
        # Toda assinatura guarda o código dela e o trecho do arquivo que protege.
        # Isto não diz se ela é válida: só que os dados estão ali.
        completa = isinstance(valor, DictionaryObject) and {"/ByteRange", "/Contents"} <= set(valor)
        return "assinatura digital", ASSINADA if completa else f"incompleta: {CONFIRA}"
    if tipo == "/Btn":  # caixa de marcar
        estado = pegar(campo, "/AS", valor)
        return nome, "desmarcado" if estado in (None, "/Off") else "marcado"
    if isinstance(valor, list):  # lista com mais de uma opção escolhida
        return nome, ", ".join(str(opcao.get_object()) for opcao in valor)
    return nome, "" if valor is None else str(valor)


def _achar_desenho(anotacao):
    """Acha o desenho que o PDF mostra na folha para este campo ou anotação."""
    desenho = pegar(pegar(anotacao, "/AP", {}), "/N", {})
    if not isinstance(desenho, StreamObject):  # um desenho para cada estado
        desenho = pegar(desenho, pegar(anotacao, "/AS"))
    return desenho


def _ler_desenho(pagina, desenho):
    if desenho is None:
        return ""
    return re.sub(r"\s+", " ", pagina.extract_xform_text(desenho)).strip()


def _separar_repetidas(paginas, escolher):
    """Tira das páginas as linhas que se repetem na ponta e devolve os textos."""
    textos = []
    while True:
        pontas = [escolher(p, key=lambda linha: linha.altura) for p in paginas if p]
        contagem = Counter(_trocar_numero_da_pagina(linha.texto) for linha in pontas)
        if not contagem:
            return textos
        texto, vezes = contagem.most_common(1)[0]

        # Repetida é a que aparece em mais da metade das páginas. Em um PDF de
        # uma página só, vale a linha que termina com "página 1".
        repetida = vezes > 1 and vezes > len(paginas) / 2
        if not repetida and not (len(paginas) == 1 and FINAL_COM_PAGINA.search(texto)):
            return textos

        textos.append(texto)
        # Olha as duas pontas: em uma página só com o carimbo da assinatura,
        # ele é a linha mais alta; nas outras, é a mais baixa.
        for pagina in paginas:
            for ponta in (max, min):
                if pagina:
                    linha = ponta(pagina, key=lambda linha: linha.altura)
                    if _trocar_numero_da_pagina(linha.texto) == texto:
                        pagina.remove(linha)


def _trocar_numero_da_pagina(texto):
    """Troca por [nº] só o que com certeza é número de página.

    "Anexo 1" e "Anexo 2" continuam diferentes: não são número de página.
    """
    if SO_NUMERO.fullmatch(texto):
        return re.sub(r"\d+", "[nº]", texto)
    return NUMERO_DA_PAGINA.sub(lambda achado: re.sub(r"\d+", "[nº]", achado[0]), texto)


def _juntar_paragrafos(linhas):
    """Decide, linha por linha, se ela continua o parágrafo ou começa outro."""
    if not linhas:
        return []

    pares = list(zip(linhas, linhas[1:]))
    largura = max(linha.largura for linha in linhas)

    def quebrou_antes(anterior, atual):
        """A próxima palavra caberia na linha? Então a quebra foi de propósito."""
        palavra = Linha(0, 0, atual.letra, " " + atual.texto.split(" ")[0])
        return anterior.largura + palavra.largura < 0.85 * largura

    def distancia(anterior, atual):
        return anterior.altura - atual.altura

    # A distância mais comum depois de uma linha cheia é a de linhas do mesmo
    # parágrafo. Uma distância bem maior separa parágrafos.
    distancias = Counter(
        round(distancia(a, b))
        for a, b in pares
        if a.pagina == b.pagina and not quebrou_antes(a, b)
    )
    normal = distancias.most_common(1)[0][0] if distancias else 0
    maiores = sum(distancia(a, b) > 1.25 * normal for a, b in pares if a.pagina == b.pagina)
    usa_espaco = normal > 0 and maiores >= len(pares) / 10

    paragrafos = [linhas[0].texto]
    for anterior, atual in pares:
        if quebrou_antes(anterior, atual):
            novo = True
        elif usa_espaco and anterior.pagina == atual.pagina:
            novo = distancia(anterior, atual) > 1.25 * normal
        else:
            # Sem o espaço para ajudar, vale a pontuação.
            novo = (
                FIM_DE_FRASE.search(anterior.texto)
                and not ABREVIACAO.search(anterior.texto)
                and not atual.texto[0].islower()
            )
        if novo:
            paragrafos.append(atual.texto)
        else:
            # Palavra com hífen no fim da linha: junta sem espaço.
            separador = "" if re.search(r"\w-$", paragrafos[-1]) else " "
            paragrafos[-1] += separador + atual.texto
    return paragrafos
