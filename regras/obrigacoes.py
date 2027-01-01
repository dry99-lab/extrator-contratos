"""Encontra as frases que dizem o que cada parte deve (ou não pode) fazer."""

import re
from dataclasses import dataclass

from regras.datas import DATA, DURACAO
from regras.partes import PAPEL
from regras.texto import separar_frases, simplificar

NAO_ESTA_CLARO = "(não está claro)"
AMBAS = "Ambas as partes"

QUEM = rf"(?P<quem>(?:ambas\s+)?as\s+partes|{PAPEL})\b"
# "A CONTRATADA, sempre que possível, deverá..."
NO_MEIO = r"(?:,[^.;:]{1,80},)?\s+(?:tambem\s+|ainda\s+)?"
DEVER = (
    r"(?:dever(?:a|ao)|devem?|(?:se\s+)?obrigam?(?:-se)?|(?:se\s+)?compromete(?:m)?(?:-se)?"
    r"|(?:nao|so)\s+pode(?:m|ra|rao)?|ficam?\s+(?:obrigad|proibid|responsav)\w*|(?:e|sao)\s+responsav\w+"
    r"|(?:se\s+)?responsabilizam?(?:-se)?)\b"
)
QUEM_DEVE = re.compile(rf"\b{QUEM}{NO_MEIO}{DEVER}")
# O verbo no futuro também cria obrigação: "a CONTRATADA prestará...".
# Aqui o acento importa, para não confundir com "para" ou "compra".
QUEM_FARA = re.compile(r"\s+(?:também\s+)?(\w+(?:rá|rão))\b")
NAO_E_DEVER = {"poderá", "poderão", "terá", "terão", "será", "serão", "estará", "estarão", "receberá",
               "receberão", "haverá", "ficará", "ficarão"}  # fmt: skip
# "Compete à CONTRATADA...", "É vedado ao LOCATÁRIO...", "...são de responsabilidade da VENDEDORA"
DEVER_DE_QUEM = re.compile(
    r"\b(?:compet(?:e|em|ira)|cab(?:e|em|era)|incumb(?:e|em|ira)|vedad[oa]|proibid[oa]|obrigac(?:ao|oes)"
    rf"|dever(?:es)?|responsabilidade|a\s+cargo|por\s+conta)\s+(?:exclusiva\s+)?(?:as?|aos?|d[aeo]s?)\s+{QUEM}"
)
# Obrigações em que o contrato não diz logo quem deve cumprir.
ALGUEM_DEVE = re.compile(
    r"\bdever(?:a|ao)\b|\bnao\s+(?:e|sera)\s+permitid|\b(?:e|fica|sera)\s+(?:proibid|vedad)"
    r"|\bser(?:a|ao)\s+(?:entregue|pag[oa]|feit[oa]|realizad[oa]|devolvid[oa]|concluid[oa]|assinad[oa])s?\b"
    r".{0,40}\b(?:em ate|no prazo|ate)\b"
)
PELO_RESPONSAVEL = re.compile(rf"\bpel[oa]s?\s+{QUEM}")
PAGAR_MULTA = re.compile(r"\bpag\w+\s+(?:\w+\s+){0,4}multa\b")

# "em até 15 dias", "no prazo de cinco dias", "até 10/02/2027", "até o dia 5"
TEM_PRAZO = re.compile(
    rf"\b(?:em\s+ate|ate|prazo(?:\s+maximo)?\s+de|dentro\s+de|em)\s+(?:o\s+dia\s+)?(?:{DURACAO.pattern}|{DATA}|(?<=dia\s)\d)"
)

ITEM = re.compile(r"^(?:[a-z]\)|[ivx]+\s*[-–)]|\d+(?:\.\d+)*\s*[.)-]|[-•–])\s*(?P<primeira>\w+)")
COMECO_DA_LISTA = re.compile(r"(?<=:)\s+(?=(?:a|i|1)\s*[)–-])")


@dataclass
class Obrigacao:
    parte: str
    texto: str


def achar_obrigacoes(clausulas):
    obrigacoes = []
    for clausula in clausulas:
        do_titulo = DEVER_DE_QUEM.search(simplificar(clausula.titulo))
        dono_do_titulo = _nome(clausula.titulo, do_titulo) if do_titulo else None
        dono_da_lista = None
        for paragrafo in _separar_listas(clausula.paragrafos):
            simples = simplificar(paragrafo)
            item = ITEM.match(simples)
            if paragrafo.endswith(":"):
                # "São obrigações do LOCATÁRIO:" -> os próximos itens são dele
                dono_da_lista = _achar_responsavel(paragrafo, simples)
                continue
            if not item:
                dono_da_lista = None
            elif dono_da_lista:
                obrigacoes.append(Obrigacao(dono_da_lista, paragrafo))
                continue
            obrigacoes += _ler_frases(clausula, paragrafo, dono_do_titulo)
    return obrigacoes


def tem_prazo(texto):
    """A obrigação diz até quando deve ser cumprida?"""
    return bool(TEM_PRAZO.search(simplificar(texto)))


def _separar_listas(paragrafos):
    """Separa "São deveres: a) pagar; b) conservar" em um parágrafo por item."""
    for paragrafo in paragrafos:
        partes = COMECO_DA_LISTA.split(paragrafo, maxsplit=1)
        yield partes[0]
        if len(partes) > 1:
            yield from re.split(r"(?<=;)\s+", partes[1])


def _ler_frases(clausula, paragrafo, dono_do_titulo):
    for frase in separar_frases(paragrafo):
        simples = simplificar(frase)
        if PAGAR_MULTA.search(simples):
            continue  # é uma punição, que já aparece nas multas
        responsavel = _achar_responsavel(frase, simples)
        if responsavel:
            yield Obrigacao(responsavel, frase)
            continue
        # Na cláusula "Obrigações do LOCATÁRIO", o item "a) pagar..." é dele.
        item = ITEM.match(simples)
        if dono_do_titulo and item and re.search(r"[aeio]r$", item["primeira"]):
            yield Obrigacao(dono_do_titulo, frase)


def _achar_responsavel(frase, simples):
    """Diz de quem é a obrigação, ou None quando a frase não traz nenhuma."""
    for busca in (QUEM_DEVE, DEVER_DE_QUEM):
        achado = busca.search(simples)
        if achado:
            return _nome(frase, achado)
    for achado in re.finditer(rf"\b{QUEM}", simples):
        verbo = QUEM_FARA.match(frase.lower(), achado.end())
        if verbo and verbo[1] not in NAO_E_DEVER:
            return _nome(frase, achado)
    if ALGUEM_DEVE.search(simples):
        achado = PELO_RESPONSAVEL.search(simples)
        return _nome(frase, achado) if achado else NAO_ESTA_CLARO
    return None


def _nome(frase, achado):
    quem = frase[achado.start("quem") : achado.end("quem")].upper()
    return AMBAS if quem.endswith("PARTES") else quem
