"""Ferramentas de texto que todas as regras usam.

Aqui ficam o Achado (a resposta de cada regra), a divisão do contrato em
cláusulas e frases, e a leitura de números escritos por extenso.
"""

import re
import unicodedata
from dataclasses import dataclass, field


@dataclass
class Achado:
    """O que uma regra encontrou. Sem certeza, o valor fica vazio e o aviso explica."""

    valor: object = None
    trecho: str = ""  # a frase do contrato de onde saiu o valor
    aviso: str = ""  # o que a pessoa precisa conferir
    unidade: str = ""  # usado nas multas: %, R$, aluguéis...
    calculado: bool = False  # o valor não está escrito, foi calculado
    duvida: bool = False  # há algo estranho: alguém precisa olhar


def com_duvida(aviso, trecho):
    """Uma resposta em branco porque o contrato deixa dúvida."""
    return Achado(trecho=trecho, aviso=aviso, duvida=True)


@dataclass
class Clausula:
    titulo: str = ""
    paragrafos: list = field(default_factory=list)

    def frases(self):
        return [frase for paragrafo in self.paragrafos for frase in separar_frases(paragrafo)]

    def fala_de(self, *palavras):
        """O título tem alguma destas palavras? (escritas sem acento)"""
        titulo = simplificar(self.titulo)
        return any(palavra in titulo for palavra in palavras)


def simplificar(texto):
    """Tira acentos e maiúsculas: "Cláusula" vira "clausula".

    O texto continua com o mesmo número de letras, então a posição de uma
    palavra aqui é a mesma posição no texto original.
    """
    letras = []
    for letra in texto:
        base = unicodedata.normalize("NFD", letra)[0].lower()
        letras.append(base if len(base) == 1 else letra)
    return "".join(letras)


# --- frases

# Depois destas palavras, o ponto não termina a frase.
ABREVIACAO = re.compile(
    r"\b(ltda|s\.?a|art|arts|inc|fls?|sra?|srs|dra?|drs|av|cep|n|no|nos|cia|eng|prof|tel|ap|apto|lj|proc)\.$"
)


def separar_frases(paragrafo):
    """Divide um parágrafo em frases, sem quebrar em "Ltda." ou "R$ 1.500"."""
    frases, inicio = [], 0
    for fim in re.finditer(r"[.;!?](?=\s+\S)", paragrafo):
        ate_aqui = paragrafo[inicio : fim.end()]
        if ABREVIACAO.search(simplificar(ate_aqui)):
            continue
        proxima = paragrafo[fim.end() :].lstrip()
        if fim[0] != ";" and proxima[0].islower():
            continue
        frases.append(ate_aqui.strip())
        inicio = fim.end()
    frases.append(paragrafo[inicio:].strip())
    return [frase for frase in frases if frase]


# --- cláusulas

ORDINAL = (
    r"(?:(?:primeir|segund|terceir|quart|quint|sext|setim|oitav|non|decim|vigesim|trigesim|quadragesim)[ao]\s*)+"
)
COM_CLAUSULA = re.compile(rf"clausula\s+(?:{ORDINAL}|\d+\s*[ªºao°]?(?![\w]))\s*[-–—:.)]*\s*")
COM_NUMERO = re.compile(r"(?:\d{1,2}|[ivxl]{1,6})\s*[-–—.)]+\s+(?!\d)")
COMECO_DE_TITULO = re.compile(r"d[oae]s?\s")
# Um título sem número só é aceito quando começa com um destes assuntos.
ASSUNTOS = (
    "objeto", "prazo", "vigencia", "preco", "valor", "aluguel", "pagamento", "honorarios", "multa",
    "penalidade", "atraso", "obrigac", "deveres", "rescisao", "desistencia", "foro", "entrega",
    "protecao de dados", "sigilo", "confidencialidade", "garantia", "reajuste",
)  # fmt: skip
TAMANHO_DO_TITULO = 70


def separar_clausulas(paragrafos):
    """Divide o contrato em cláusulas. A primeira da lista é sempre a abertura,
    com o título do contrato e a apresentação das partes."""
    clausulas = [Clausula()]
    for numero, paragrafo in enumerate(paragrafos):
        comeco = _ler_comeco(paragrafo) if numero > 0 else None
        if comeco is None:
            clausulas[-1].paragrafos.append(paragrafo)
            continue
        titulo, resto = comeco
        clausulas.append(Clausula(titulo, [resto] if resto else []))
    return clausulas


def _ler_comeco(paragrafo):
    """Se o parágrafo começa uma cláusula, devolve (título, resto do texto)."""
    simples = simplificar(paragrafo)
    com_clausula = COM_CLAUSULA.match(simples)
    if com_clausula:
        resto = paragrafo[com_clausula.end() :].strip()
        # "DO PRAZO. O contrato vale..." -> separa o título do texto
        titulo, separador, texto = _dividir(resto)
        if separador and _parece_titulo(titulo):
            return titulo, texto
        if _parece_titulo(resto):
            return resto.rstrip(".: "), ""
        return "", resto

    com_numero = COM_NUMERO.match(simples)
    if com_numero:
        resto = paragrafo[com_numero.end() :].strip()
        titulo, separador, texto = _dividir(resto)
        if separador and texto and titulo.isupper() and _parece_titulo(titulo):
            return titulo, texto
        if _parece_titulo(resto) and not resto.endswith((".", ";", ",")):
            return resto.rstrip(": "), ""
        return None

    # Sem número nenhum: "DO PRAZO" ou "Prazo", sozinho na linha.
    sem_artigo = COMECO_DE_TITULO.sub("", simples, count=1)
    if (
        len(paragrafo) <= TAMANHO_DO_TITULO
        and sem_artigo.startswith(ASSUNTOS)
        and not paragrafo.endswith((".", ";", ","))
        and not re.search(r"\d", paragrafo)
    ):
        return paragrafo.rstrip(": "), ""
    return None


def _dividir(texto):
    achado = re.search(r"[.:]\s+", texto)
    if not achado:
        return texto, "", ""
    return texto[: achado.start()].strip(), achado[0], texto[achado.end() :].strip()


def _parece_titulo(texto):
    if not texto or len(texto) > TAMANHO_DO_TITULO:
        return False
    simples = simplificar(texto)
    return bool(
        texto.isupper()
        or COMECO_DE_TITULO.match(simples)
        or (simples.startswith(ASSUNTOS) and not texto.endswith("."))
    )


# --- números por extenso

PALAVRAS = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6,
    "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12, "treze": 13,
    "quatorze": 14, "catorze": 14, "quinze": 15, "dezesseis": 16, "dezessete": 17,
    "dezoito": 18, "dezenove": 19, "vinte": 20, "trinta": 30, "quarenta": 40,
    "cinquenta": 50, "sessenta": 60, "setenta": 70, "oitenta": 80, "noventa": 90,
    "cem": 100, "cento": 100, "duzentos": 200, "duzentas": 200, "trezentos": 300,
    "trezentas": 300, "quatrocentos": 400, "quatrocentas": 400, "quinhentos": 500,
    "quinhentas": 500, "seiscentos": 600, "seiscentas": 600, "setecentos": 700,
    "setecentas": 700, "oitocentos": 800, "oitocentas": 800, "novecentos": 900, "novecentas": 900,
}  # fmt: skip
MULTIPLICADORES = {"mil": 1000, "milhao": 1_000_000, "milhoes": 1_000_000}
# Uma sequência de palavras de número: "dois mil e quinhentos"
EXTENSO = r"(?:\b(?:{})\b(?:\s*,\s*|\s+e\s+|\s+)?)+".format(
    "|".join(sorted([*PALAVRAS, *MULTIPLICADORES], key=len, reverse=True))
)


def ler_extenso(texto):
    """"dois mil e quinhentos" -> 2500. Devolve None se não entender tudo."""
    total = grupo = 0
    leu_algo = False
    for palavra in re.findall(r"\w+", simplificar(texto)):
        if palavra in ("e", "de"):
            continue
        if palavra in PALAVRAS:
            grupo += PALAVRAS[palavra]
        elif palavra in MULTIPLICADORES:
            total += (grupo or 1) * MULTIPLICADORES[palavra]
            grupo = 0
        else:
            return None
        leu_algo = True
    return total + grupo if leu_algo else None


def conferir_extenso(numero, extenso):
    """Compara "12" com "doze". Devolve um aviso se forem diferentes."""
    lido = ler_extenso(extenso or "")
    if lido is not None and lido != numero:
        return f"o número ({numero:g}) e o extenso ({extenso.strip()}) são diferentes"
    return ""

