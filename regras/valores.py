"""Encontra o valor total e o valor mensal do contrato."""

import re
from dataclasses import dataclass

from regras.texto import EXTENSO, Achado, com_duvida, ler_extenso, simplificar

NUMERO = r"(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?(?![\d])"
DINHEIRO = re.compile(
    rf"r\$\s*(?P<cifrao>{NUMERO})(?P<estranho>[.,]\d+)?(?:\s*(?P<vezes>mil|milhao|milhoes)\b)?"
    rf"(?:\s*\((?P<extenso>[^)]*)\))?"
    rf"|(?<![\d.,])(?P<reais>{NUMERO})\s+reais\b"
    # "5 mil reais" mistura número e palavra: o número fica em "mistura"
    rf"|(?:(?P<mistura>\d[\d.,]*)\s*(?:\([^)]*\)\s*)?)?(?P<palavras>{EXTENSO})(?:de\s+)?reais\b"
)
VEZES = {"mil": 1000, "milhao": 1_000_000, "milhoes": 1_000_000}

# Dinheiro que aparece no contrato, mas não é o preço dele.
OUTRO_ASSUNTO = re.compile(
    r"\b(multa|caucao|garantia|sinal|entrada|arras|desconto|indeniza|ressarci|taxa|deposito|limite"
    r"|capital social|seguro|condominio|iptu)"
)
MENSAL = re.compile(r"\b(mensal|mensais|mensalidades?|mensalmente|(?:por|ao|cada) mes|alugue(?:l|is))\b")
MENSAL_DEPOIS = re.compile(r"[\s,]*(?:mensais|mensal|mensalmente|por mes|ao mes|a cada mes|cada mes)\b")
TOTAL = re.compile(
    r"\b(?:(?:valor|preco|montante|quantia|importancia|honorarios)\b[^.;]{0,40}?"
    r"\b(?:total|global|certo|ajustado|fixos?)|preco\b|total (?:de|do)|valor do contrato|pelo valor)"
)


@dataclass
class Dinheiro:
    valor: float
    inicio: int
    fim: int
    aviso: str = ""


def reais(valor):
    """1234.5 -> "R$ 1.234,50" """
    return "R$ " + f"{valor:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def ler_numero(texto):
    """ "1.234,50" -> 1234.5 """
    return float(texto.replace(".", "").replace(",", "."))


def achar_dinheiro(texto):
    """Lista todos os valores em reais de um texto, na ordem."""
    achados = []
    for parte in DINHEIRO.finditer(simplificar(texto)):
        aviso = ""
        if parte["cifrao"]:
            valor = ler_numero(parte["cifrao"]) * VEZES.get(parte["vezes"], 1)
            extenso = _ler_reais(parte["extenso"] or "")
            if parte["estranho"]:
                aviso = f"não entendi o formato do valor {texto[parte.start() : parte.end()].strip()}"
            elif extenso is not None and round(extenso, 2) != round(valor, 2):
                aviso = f"o número diz {reais(valor)} e o extenso diz {reais(extenso)}"
        elif parte["reais"]:
            valor = ler_numero(parte["reais"])
        else:
            valor = float(ler_extenso(parte["palavras"]))
            if parte["mistura"]:
                primeira = re.match(r"\w+", parte["palavras"])[0]
                if re.fullmatch(NUMERO, parte["mistura"]) and primeira in VEZES:
                    # "5 mil e quinhentos": troca o "mil" sozinho por 5 vezes mil
                    valor += (ler_numero(parte["mistura"]) - 1) * VEZES[primeira]
                else:
                    aviso = f"não entendi o formato do valor {texto[parte.start() : parte.end()].strip()}"
        achados.append(Dinheiro(valor, parte.start(), parte.end(), aviso))
    return achados


def _ler_reais(texto):
    """ "dez reais e cinquenta centavos" -> 10.5 """
    inteiro, tem_reais, resto = re.sub(r"\breal\b", "reais", texto).partition("reais")
    if not tem_reais:
        return None
    numero = ler_extenso(inteiro)
    centavos = ler_extenso(resto.replace("centavos", "").replace("centavo", "")) or 0
    return None if numero is None else numero + centavos / 100


def achar_valores(clausulas):
    """Devolve dois achados: o valor total e o valor mensal."""
    totais, mensais, sem_classe = [], [], []
    for clausula in clausulas:
        for frase in clausula.frases():
            simples, anterior = simplificar(frase), 0
            for dinheiro in achar_dinheiro(frase):
                # As palavras perto do valor dizem do que ele trata.
                antes, depois = simples[anterior : dinheiro.inicio], simples[dinheiro.fim :]
                anterior = dinheiro.fim
                if OUTRO_ASSUNTO.search(antes):
                    continue
                if MENSAL.search(antes) or MENSAL_DEPOIS.match(depois):
                    mensais.append((dinheiro, frase))
                elif TOTAL.search(antes):
                    totais.append((dinheiro, frase))
                else:
                    sem_classe.append((dinheiro, frase))

    total = _escolher(totais, "valor total")
    mensal = _escolher(mensais, "valor mensal")
    if not totais and not mensais and sem_classe:
        lista = ", ".join(dict.fromkeys(reais(d.valor) for d, _ in sem_classe))
        total = com_duvida(
            f"Achei {lista}, mas o contrato não deixa claro se é o valor total ou o mensal", sem_classe[0][1]
        )
    elif not totais and not mensais:
        total.aviso = mensal.aviso = "Não encontrei o valor do contrato"
    return total, mensal


def _escolher(candidatos, nome):
    """Só devolve um valor quando não há dúvida."""
    if not candidatos:
        return Achado()
    trecho = " […] ".join(dict.fromkeys(frase for _, frase in candidatos))
    avisos = [d.aviso for d, _ in candidatos if d.aviso]
    if avisos:
        return com_duvida(f"{nome.capitalize()}: {avisos[0]}", trecho)
    diferentes = list(dict.fromkeys(d.valor for d, _ in candidatos))
    if len(diferentes) > 1:
        lista = " e ".join(reais(valor) for valor in diferentes)
        return com_duvida(f"Achei mais de um {nome}: {lista}", trecho)
    return Achado(diferentes[0], candidatos[0][1])
