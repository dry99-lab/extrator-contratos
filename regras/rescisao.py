"""Encontra a cláusula de rescisão e o aviso prévio."""

import re

from regras.datas import DURACAO
from regras.texto import Achado, com_duvida, conferir_extenso, ler_extenso, simplificar

RESCISAO = re.compile(
    r"rescis|rescind|distrat|denunciar|encerrar (?:este|o) contrato|desistir|desistencia"
    r"|\bcancelar|cancelamento|antes do (?:fim|termino|prazo)\b"
)
TITULOS = ("rescis", "distrat", "desist", "extinc", "encerramento", "denuncia", "cancelamento")
AVISO = re.compile(r"\bavis|anteced|notific|comunic")
UNIDADES = {"d": "dias", "m": "meses", "a": "anos"}


def achar_rescisao(clausulas):
    """Devolve dois achados: o texto da rescisão e o aviso prévio."""
    frases = []
    for clausula in clausulas:
        if clausula.fala_de(*TITULOS):
            frases += clausula.frases()
        else:
            frases += [frase for frase in clausula.frases() if RESCISAO.search(simplificar(frase))]
    if not frases:
        return Achado(aviso="Não encontrei a cláusula de rescisão"), Achado()
    texto = " ".join(frases)
    return Achado(valor=texto, trecho=texto), _achar_aviso(frases)


def _achar_aviso(frases):
    achados = {}
    for frase in frases:
        simples = simplificar(frase)
        for parte in DURACAO.finditer(simples):
            # Só vale se falar de aviso perto do número.
            perto = simples[max(0, parte.start() - 70) : parte.end() + 30]
            if not AVISO.search(perto):
                continue
            numero = int(parte["numero"]) if parte["numero"] else ler_extenso(parte["palavras"])
            diferente = conferir_extenso(numero, parte["extenso"])
            if diferente:
                return com_duvida(f"Aviso prévio: {diferente}", frase)
            achados.setdefault((numero, UNIDADES[parte["unidade"][0]]), frase)
    if len(achados) > 1:
        lista = " e ".join(f"{numero} {unidade}" for numero, unidade in achados)
        return com_duvida(f"Achei mais de um aviso prévio: {lista}", " […] ".join(dict.fromkeys(achados.values())))
    for (numero, unidade), frase in achados.items():
        return Achado(numero, frase, unidade=unidade)
    return Achado()
