"""Encontra o início, o vencimento e o dia do pagamento."""

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

from regras.texto import EXTENSO, Achado, com_duvida, conferir_extenso, ler_extenso, simplificar

MESES = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro"]  # fmt: skip
DATA = (
    r"(?:\b\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})\b"
    rf"|\b\d{{1,2}}\s*[ºo°]?\s+de\s+(?:{'|'.join(MESES)})\s+de\s+\d{{4}}\b)"
)
PARTES_DA_DATA = re.compile(
    rf"(\d{{1,2}})(?:[/.-](\d{{1,2}})[/.-]|\s*[ºo°]?\s+de\s+({'|'.join(MESES)})\s+de\s+)(\d{{4}}|\d{{2}})"
)

# "12 (doze) meses", "12 meses" ou "doze meses"
DURACAO = re.compile(
    rf"(?:(?P<numero>\b\d{{1,4}})\s*(?:\((?P<extenso>[^)]*)\))?|(?P<palavras>{EXTENSO}))"
    r"\s*(?P<unidade>dias?|mes(?:es)?|anos?)\b"
)
# Antes destas palavras, a duração não é o prazo do contrato.
OUTRA_DURACAO = re.compile(
    r"prorrog|renov|reajust|anteced|aviso|notific|a cada|carencia|multa|entreg|pagamento|toleran"
)
FALA_DO_PRAZO = re.compile(
    r"vigorar|vigora\b|vigencia|vigera|prazo (?:da|de|do|desta|deste) (?:locacao|contrato|vigencia|servico)"
    r"|tera (?:o prazo|a? ?duracao|vigencia)|(?:vale|valido) por|contrato (?:comeca|termina|vale)"
)
# "começa no dia ... e termina no dia ...": a frase toda fala da duração.
COMECA_E_TERMINA = re.compile(rf"\b(?:comeca|inicio|inicia)\b.*{DATA}.*\b(?:termin|encerra|ate\b|fim\b).*{DATA}")
# "Findo o prazo, continua por prazo indeterminado": o primeiro prazo ainda vale.
INDETERMINADO_DEPOIS = re.compile(
    r"\b(?:prorrog|renov|continu|passa|findo|apos|depois|convert|permanec|vencido)[^.;]*indeterminado"
)
LIGACAO = r"[^,;.]{0,25}?\b"
INICIO = re.compile(
    rf"(?:inici(?:o|ando|a|ara)(?:-se)?|comeca(?:ndo)?|a partir d[eoa]|a contar d[eoa]|contad[oa]s? d[eoa]|de)"
    rf"{LIGACAO}({DATA})"
)
TERMINO = re.compile(
    rf"(?:termino|termina(?:ndo|ra)?|encerra(?:ndo|ra)?(?:-se)?|fim|final|finda(?:ndo|ra)?|ate|expira(?:ndo|ra)?)"
    rf"{LIGACAO}({DATA})"
)
PERIODO = re.compile(rf"de\s+({DATA})\s+(?:a|ate)\s+({DATA})")
DA_ASSINATURA = re.compile(
    r"(?:a partir|a contar|contad[oa]s?|inicio|inicia(?:ndo)?)[^.;]{0,40}assinatura"
)
DIA_UTIL = re.compile(rf"(?:(\d{{1,2}})\s*[ºo°]?|(primeiro|segundo|terceiro|quarto|quinto|decimo))\s*(?:\([^)]*\))?\s*dia util")
ORDINAIS = {"primeiro": 1, "segundo": 2, "terceiro": 3, "quarto": 4, "quinto": 5, "decimo": 10}
DIA_DO_MES = re.compile(
    r"(?:ate o|todo|no|cada|vencimento (?:no|todo)|vencendo(?:-se)? (?:no|todo))\s+dia\s+(\d{1,2})\b"
    r"(?!\s*(?:\([^)]*\))?\s*(?:[/.-]\d|de\s+(?:" + "|".join(MESES) + r")))"
)


@dataclass
class DataAchada:
    valor: date
    inicio: int
    fim: int


def achar_datas(texto):
    """Lista todas as datas de um texto, na ordem."""
    achadas = []
    for parte in re.finditer(DATA, simplificar(texto)):
        valor = _ler_data(parte[0])
        if valor:
            achadas.append(DataAchada(valor, parte.start(), parte.end()))
    return achadas


def _ler_data(texto):
    dia, mes, nome_do_mes, ano = PARTES_DA_DATA.match(texto).groups()
    ano = int(ano) + (2000 if len(ano) == 2 else 0)  # "01/02/27" é 2027
    try:
        return date(ano, int(mes) if mes else MESES.index(nome_do_mes) + 1, int(dia))
    except ValueError:  # 31 de fevereiro
        return None


def somar(inicio, quantidade, unidade):
    """Soma um prazo a uma data, como manda o art. 132 do Código Civil."""
    if unidade.startswith("dia"):
        return inicio + timedelta(days=quantidade)
    meses = quantidade * 12 if unidade.startswith("ano") else quantidade
    anos, mes = divmod(inicio.month - 1 + meses, 12)
    ano, mes = inicio.year + anos, mes + 1
    ultimo_dia = calendar.monthrange(ano, mes)[1]
    if inicio.day <= ultimo_dia:
        return date(ano, mes, inicio.day)
    # Não existe dia igual (31 de fevereiro): vale o dia seguinte.
    return date(ano, mes, ultimo_dia) + timedelta(days=1)


def achar_assinatura(clausulas):
    """A data da assinatura costuma ser a última linha no formato "Cidade, data"."""
    paragrafos = [p for clausula in clausulas for p in clausula.paragrafos]
    for paragrafo in reversed(paragrafos[-15:]):
        cidade_e_data = re.search(
            rf"(?:^|[.;]\s+)[a-z][a-z\s/()'-]{{2,40}},\s*(?:em\s+|aos\s+)?({DATA})\s*\.?$", simplificar(paragrafo)
        )
        if cidade_e_data:
            valor = _ler_data(cidade_e_data[1])
            if valor:
                return Achado(valor, paragrafo)
    return Achado()


def achar_prazo(clausulas):
    """Devolve dois achados: o início e o vencimento (fim) do contrato."""
    frases = _frases_do_prazo(clausulas)
    texto = " ".join(frases)
    simples = simplificar(texto)
    if not frases:
        return Achado(), Achado(aviso="Não encontrei a data de término nem o prazo do contrato")

    inicio, termino = _achar_inicio(clausulas, simples, texto), _achar_termino(simples)
    duracoes, aviso = _achar_duracoes(simples)

    so_depois = (termino or duracoes) and INDETERMINADO_DEPOIS.search(simples)
    if "indeterminado" in simples and not so_depois:
        return inicio, Achado(trecho=texto, aviso="Contrato por prazo indeterminado, sem data de término")
    if aviso:
        return inicio, com_duvida(aviso, texto)
    if len(duracoes) > 1:
        lista = " e ".join(f"{numero} {unidade}" for numero, unidade in duracoes)
        return inicio, com_duvida(f"Achei mais de um prazo: {lista}", texto)

    numero, unidade = duracoes[0] if duracoes else (0, "")
    if numero / {"dias": 365, "meses": 12}.get(unidade, 1) > 100:  # mais de 100 anos
        return inicio, com_duvida(f"O prazo de {numero} {unidade} parece errado", texto)
    calculado = somar(inicio.valor, numero, unidade) if duracoes and inicio.valor else None
    if termino:
        # Terminar na véspera é comum: 01/01 a 31/12. Mais que isso é dúvida.
        if calculado and abs((calculado - termino).days) > 1:
            return inicio, com_duvida(
                f"O contrato diz que termina em {termino:%d/%m/%Y}, mas o prazo escrito "
                f"levaria a {calculado:%d/%m/%Y}",
                texto,
            )
        return inicio, Achado(termino, texto)
    if calculado:
        return inicio, Achado(calculado, texto, calculado=True)
    if duracoes:
        return inicio, com_duvida(f"Achei o prazo ({numero} {unidade}), mas não a data de início", texto)
    return inicio, Achado(trecho=texto, aviso="Não encontrei a data de término nem o prazo em meses")


def _frases_do_prazo(clausulas):
    """As frases da cláusula de prazo ou, sem ela, as que falam da vigência."""
    da_clausula = [
        frase
        for clausula in clausulas
        if clausula.fala_de("prazo", "vigencia", "duracao") and not clausula.fala_de("entrega", "pagamento")
        for frase in clausula.frases()
    ]
    if da_clausula:
        return da_clausula
    return [
        frase
        for clausula in clausulas
        for frase in clausula.frases()
        if FALA_DO_PRAZO.search(simplificar(frase)) or COMECA_E_TERMINA.search(simplificar(frase))
    ]


def _achar_inicio(clausulas, simples, texto):
    periodo = PERIODO.search(simples)
    achado = periodo or INICIO.search(simples)
    valor = _ler_data(achado[1]) if achado else None
    if valor:
        return Achado(valor, texto)
    if DA_ASSINATURA.search(simples):
        assinatura = achar_assinatura(clausulas)
        if assinatura.valor:
            return Achado(assinatura.valor, f"{texto} […] {assinatura.trecho}")
        return com_duvida("O prazo conta da assinatura, mas não encontrei a data dela", texto)
    return Achado()


def _achar_termino(simples):
    periodo = PERIODO.search(simples)
    if periodo:
        return _ler_data(periodo[2])
    termino = TERMINO.search(simples)
    return _ler_data(termino[1]) if termino else None


def _achar_duracoes(simples):
    """Lista os prazos, como (12, "meses"), e avisa se algum estiver confuso."""
    duracoes, anterior = [], 0
    for parte in DURACAO.finditer(simples):
        # Olha só as palavras desde a última vírgula ou o último prazo.
        antes = re.split(r"[,;.]", simples[anterior : parte.start()])[-1]
        depois = re.split(r"[,;.]", simples[parte.end() :])[0]
        anterior = parte.end()
        if OUTRA_DURACAO.search(antes) or re.search(r"anteced|uteis", depois):
            continue
        numero = int(parte["numero"]) if parte["numero"] else ler_extenso(parte["palavras"])
        aviso = conferir_extenso(numero, parte["extenso"])
        if aviso:
            return [], f"Prazo: {aviso}"
        unidade = {"d": "dias", "m": "meses", "a": "anos"}[parte["unidade"][0]]
        if (numero, unidade) not in duracoes:
            duracoes.append((numero, unidade))
    return duracoes, ""


def achar_dia_do_pagamento(clausulas):
    """Devolve um número (5) ou um texto ("5º dia útil")."""
    achados = {}
    for clausula in clausulas:
        for frase in clausula.frases():
            simples = simplificar(frase)
            for parte in DIA_UTIL.finditer(simples):
                numero = int(parte[1]) if parte[1] else ORDINAIS[parte[2]]
                achados.setdefault(f"{numero}º dia útil", frase)
            for parte in DIA_DO_MES.finditer(simples):
                if 1 <= int(parte[1]) <= 31:
                    achados.setdefault(int(parte[1]), frase)
    if len(achados) > 1:
        lista = " e ".join(str(dia) for dia in achados)
        return com_duvida(f"Achei mais de um dia de pagamento: {lista}", " […] ".join(achados.values()))
    for dia, frase in achados.items():
        return Achado(dia, frase)
    return Achado()
