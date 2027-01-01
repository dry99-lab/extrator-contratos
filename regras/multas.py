"""Encontra a multa por atraso e a multa por rescisão."""

import re

from regras.texto import EXTENSO, Achado, com_duvida, conferir_extenso, ler_extenso, simplificar
from regras.valores import achar_dinheiro, reais

# Multas de trânsito são dívidas do carro, e não uma punição do contrato.
MULTA = re.compile(r"\b(?:multa\b(?! de transito)|clausula penal)")
SEM_MULTA = re.compile(
    r"\b(?:sem|nao havera|nao incidira|isent[oa]s? d[ea])\s+(?:(?:qualquer|nenhuma|a|o|cobranca|aplicacao|"
    r"incidencia|pagamento|onus|ou|de|da)\s+)*multa\b"
)
PORCENTAGEM = re.compile(r"(?<![\d.,])(?P<numero>\d{1,3}(?:[.,]\d+)?)\s*%\s*(?:\((?P<extenso>[^)]*?)\s*por\s+cento\s*\))?")
EM_PARCELAS = re.compile(
    rf"(?:(?P<numero>\b\d{{1,2}})\s*(?:\((?P<extenso>[^)]*)\))?|(?P<palavras>{EXTENSO}))"
    r"\s*(?:mes(?:es)?\s+d[eo]\s+)?(?P<unidade>alugue(?:l|is)|mensalidades?|parcelas?)\b"
)
POR_DIA = re.compile(r"[^,.;%\d]{0,40}?\b(?:ao|por|a cada) dia\b")
ATRASO = re.compile(
    r"\batras|\bmora\b|\bmoratori|inadimpl|impontual|nao pagamento|falta de pagamento"
    r"|nao pagando|nao (?:for|seja|sendo) (?:pag|quitad)"
)
RESCISAO = re.compile(
    r"rescis|rescind|distrat|denuncia|desist|antecipad|devolver|devolucao|antes do (?:fim|termino|prazo)|encerr|cancel"
)


def texto_da_multa(numero, unidade):
    """(10.0, "%") -> "10%"; (3, "aluguéis") -> "3 aluguéis" """
    if unidade.endswith(" ao dia"):
        return texto_da_multa(numero, unidade.removesuffix(" ao dia")) + " ao dia"
    if unidade == "R$":
        return reais(numero)
    numero = f"{numero:g}".replace(".", ",")
    if unidade == "%":
        return numero + "%"
    if numero == "1":
        unidade = {"aluguéis": "aluguel"}.get(unidade, unidade.removesuffix("s"))
    return f"{numero} {unidade}"


def achar_multas(clausulas):
    """Devolve dois achados: a multa por atraso e a multa por rescisão."""
    atraso, rescisao, outras, sem_multa = [], [], [], {}
    for clausula in clausulas:
        for frase in clausula.frases():
            simples = simplificar(frase)
            if not MULTA.search(simples):
                continue
            # O assunto está na frase; se não estiver, olhamos o título.
            fala_de_atraso, fala_de_rescisao = ATRASO.search(simples), RESCISAO.search(simples)
            if not fala_de_atraso and not fala_de_rescisao:
                titulo = simplificar(clausula.titulo)
                fala_de_atraso, fala_de_rescisao = ATRASO.search(titulo), RESCISAO.search(titulo)

            if SEM_MULTA.search(simples):
                sem_multa["rescisao" if fala_de_rescisao else "atraso"] = frase
                # "Pagará multa de 3 aluguéis, ficando isento da multa se...": apaga só
                # a exceção e continua, porque a multa ainda existe.
                simples = SEM_MULTA.sub(lambda achado: " " * len(achado[0]), simples)
                if not MULTA.search(simples):
                    continue
            multa = _ler_multa(frase, simples)
            if multa is None:
                continue
            if fala_de_atraso and fala_de_rescisao:
                outras.append(multa)
            elif fala_de_atraso:
                atraso.append(multa)
            elif fala_de_rescisao:
                rescisao.append(multa)
            else:
                outras.append(multa)

    return (
        _escolher(atraso, "multa por atraso", sem_multa.get("atraso"), outras),
        _escolher(rescisao, "multa por rescisão", sem_multa.get("rescisao"), outras),
    )


def _ler_multa(frase, simples):
    """Acha o valor mais perto da palavra "multa", sem confundir com os juros."""
    candidatos = []
    for parte in PORCENTAGEM.finditer(simples):
        numero = float(parte["numero"].replace(",", "."))
        aviso = conferir_extenso(numero, parte["extenso"])
        candidatos.append((parte.start(), parte.end(), numero, "%", aviso))
    for dinheiro in achar_dinheiro(frase):
        candidatos.append((dinheiro.inicio, dinheiro.fim, dinheiro.valor, "R$", dinheiro.aviso))
    for parte in EM_PARCELAS.finditer(simples):
        numero = int(parte["numero"]) if parte["numero"] else ler_extenso(parte["palavras"])
        aviso = conferir_extenso(numero, parte["extenso"])
        unidade = {"a": "aluguéis", "m": "mensalidades", "p": "parcelas"}[parte["unidade"][0]]
        candidatos.append((parte.start(), parte.end(), numero, unidade, aviso))

    for palavra in MULTA.finditer(simples):
        # Primeiro "multa de 10%"; depois "10% de multa".
        depois = [c for c in candidatos if c[0] >= palavra.end() and not _tem_juros(simples[palavra.end() : c[0]])]
        antes = [c for c in candidatos if c[1] <= palavra.start() and re.fullmatch(r"\s*(?:de|a titulo de|como)\s*", simples[c[1] : palavra.start()])]
        for comeco, fim, numero, unidade, aviso in antes or sorted(depois)[:1]:
            diaria = "diaria" in simples[palavra.end() : comeco] or POR_DIA.match(simples, fim)
            if diaria and unidade in ("%", "R$"):
                unidade += " ao dia"
            return Achado(numero, frase, aviso, unidade)
    return None


def _tem_juros(texto):
    return "juros" in texto or "correcao" in texto or len(texto) > 160


def _escolher(multas, nome, frase_sem_multa, outras):
    if not multas:
        if frase_sem_multa:
            return Achado(trecho=frase_sem_multa, aviso=f"O contrato diz que não há {nome}")
        if outras:
            lista = ", ".join(texto_da_multa(m.valor, m.unidade) for m in outras)
            return com_duvida(
                f"Não encontrei {nome}, mas há uma multa de {lista} sem dizer se é por atraso ou por rescisão",
                outras[0].trecho,
            )
        return Achado(aviso=f"Não encontrei {nome}")
    trecho = " […] ".join(dict.fromkeys(multa.trecho for multa in multas))
    for multa in multas:
        if multa.aviso:
            return com_duvida(f"{nome.capitalize()}: {multa.aviso}", trecho)
    diferentes = list(dict.fromkeys((m.valor, m.unidade) for m in multas))
    if len(diferentes) > 1:
        lista = " e ".join(texto_da_multa(*multa) for multa in diferentes)
        return com_duvida(f"Achei mais de uma {nome}: {lista}", trecho)
    valor, unidade = diferentes[0]
    if frase_sem_multa:
        trecho = " […] ".join(dict.fromkeys([trecho, frase_sem_multa]))
        return Achado(valor, trecho, f"Há um caso em que a {nome} não é cobrada: leia o trecho", unidade)
    proporcional = "A multa por rescisão é proporcional ao tempo que falta" if "proporciona" in simplificar(trecho) else ""
    return Achado(valor, trecho, proporcional, unidade)
