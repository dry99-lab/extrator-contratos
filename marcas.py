"""Marca, no texto do contrato, de onde saiu cada dado.

O leitor da tela usa isto para pintar os trechos com as cores dos assuntos.
"""

import re

from regras.texto import separar_clausulas, separar_frases

TITULO_MAXIMO = 120  # um primeiro parágrafo maior do que isso não é um título


def marcar_texto(paragrafos, ficha):
    """Divide cada parágrafo em pedaços: [texto, dados que saíram dele].

    Os dados têm nomes como "vencimento", "parte-0", "obrigacao-2" e "clausula-5",
    em que o número é a posição na lista da ficha.
    """
    marcas = [[] for _ in paragrafos]  # para cada parágrafo: (começo, fim, dado)
    frases = _localizar_frases(paragrafos)
    for dado, trecho in _trechos(ficha):
        for numero, comeco, fim in _achar_trecho(trecho, paragrafos, frases):
            marcas[numero].append((comeco, fim, dado))
    return [
        {"titulo": _eh_titulo(numero, paragrafo), "pedacos": _cortar(paragrafo, marcas[numero])}
        for numero, paragrafo in enumerate(paragrafos)
    ]


def juntar_texto(texto):
    """O contrário de marcar_texto: devolve os parágrafos originais."""
    return ["".join(pedaco for pedaco, _ in paragrafo["pedacos"]) for paragrafo in texto]


def _trechos(ficha):
    """Todos os pares (dado, trecho) da ficha."""
    for campo, achado in ficha.items():
        if isinstance(achado, dict) and achado.get("trecho"):
            yield campo, achado["trecho"]
    for numero, parte in enumerate(ficha["partes"]):
        # O trecho da parte é "PAPEL: dados", mas no contrato o papel pode vir depois.
        yield f"parte-{numero}", parte["trecho"].removeprefix(f"{parte['papel']}: ")
    for numero, obrigacao in enumerate(ficha["obrigacoes"]):
        yield f"obrigacao-{numero}", obrigacao["texto"]
    for numero, clausula in enumerate(ficha["clausulas"]):
        if clausula["nome"] == "Partes":  # esta não tem um trecho só: são todas as partes
            for parte in ficha["partes"]:
                yield f"clausula-{numero}", parte["trecho"].removeprefix(f"{parte['papel']}: ")
        elif clausula["trecho"]:
            yield f"clausula-{numero}", clausula["trecho"]


def _localizar_frases(paragrafos):
    """Todas as frases do contrato, na ordem, com o lugar de cada uma."""
    frases = []
    for numero, paragrafo in enumerate(paragrafos):
        fim = 0
        for clausula in separar_clausulas(["", paragrafo]):  # separa o título do resto do parágrafo
            for frase in clausula.frases():
                comeco = paragrafo.find(frase, fim)
                if comeco >= 0 and frase:
                    fim = comeco + len(frase)
                    frases.append((numero, comeco, fim, frase))
    return frases


def _achar_trecho(trecho, paragrafos, frases):
    """Os lugares do contrato que formam o trecho: (parágrafo, começo, fim)."""
    lugares = []
    for pedaco in trecho.split(" […] "):
        # O caso mais comum: o pedaço está inteiro em um parágrafo.
        inteiro = [(n, p.find(pedaco)) for n, p in enumerate(paragrafos) if pedaco in p]
        if inteiro:
            numero, comeco = inteiro[0]
            lugares.append((numero, comeco, comeco + len(pedaco)))
        else:
            lugares += _seguir_frases(pedaco, frases) or _seguir_frases(pedaco.partition(": ")[2], frases)
    return lugares


def _seguir_frases(trecho, frases):
    """Um trecho pode juntar várias frases. Acha cada uma, na ordem do contrato."""
    lugares, resto = [], trecho.strip()
    for numero, comeco, fim, frase in frases:
        if resto == frase or resto.startswith(frase + " "):
            lugares.append((numero, comeco, fim))
            resto = resto[len(frase) :].lstrip()
        if not resto:
            break
    return lugares


def _cortar(paragrafo, marcas):
    cortes = sorted({0, len(paragrafo), *(lugar for comeco, fim, _ in marcas for lugar in (comeco, fim))})
    return [
        [paragrafo[de:ate], list(dict.fromkeys(dado for comeco, fim, dado in marcas if comeco <= de and ate <= fim))]
        for de, ate in zip(cortes, cortes[1:])
    ] or [["", []]]


def _eh_titulo(numero, paragrafo):
    if numero == 0:
        return len(paragrafo) <= TITULO_MAXIMO and not re.search(r"[.;,]$", paragrafo)
    clausulas = separar_clausulas(["", paragrafo])
    return len(clausulas) > 1 and not clausulas[-1].paragrafos
