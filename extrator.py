"""Junta todas as regras: recebe um contrato e devolve a ficha dele.

A ficha é um dicionário simples, que dá para salvar em um arquivo JSON.
"""

import sys
import traceback
from dataclasses import asdict
from datetime import date
from pathlib import Path

from leitura import ANOTACOES, SEM_TEXTO, TEXTO, ErroDeLeitura, ler_contrato
from marcas import juntar_texto, marcar_texto
from regras.datas import achar_dia_do_pagamento, achar_prazo
from regras.multas import achar_multas
from regras.obrigacoes import achar_obrigacoes
from regras.obrigatorias import conferir_clausulas, ler_lista
from regras.partes import Parte, achar_partes, achar_tipo
from regras.rescisao import achar_rescisao
from regras.texto import separar_clausulas
from regras.valores import achar_valores

# O nome de cada dado, como aparece na tela e na planilha.
CAMPOS = {
    "tipo": "tipo do contrato",
    "valor_total": "valor total",
    "valor_mensal": "valor mensal",
    "inicio": "data de início",
    "vencimento": "data de término",
    "dia_pagamento": "dia do pagamento",
    "multa_atraso": "multa por atraso",
    "multa_rescisao": "multa por rescisão",
    "aviso_previo": "aviso prévio",
    "rescisao": "cláusula de rescisão",
}


def analisar_varios(caminhos, lista=None, avisar=lambda feitos: None):
    """Analisa vários contratos. Um arquivo com erro não atrapalha os outros.

    avisar é chamado depois de cada contrato, para a tela mostrar o andamento.
    """
    lista = lista or ler_lista()
    fichas = []
    for caminho in caminhos:
        fichas.append(analisar_arquivo(caminho, lista))
        avisar(len(fichas))
    return fichas


def analisar_arquivo(caminho, lista=None):
    caminho = Path(caminho)
    lista = lista or ler_lista()
    try:
        return _montar_ficha(caminho.name, ler_contrato(caminho), lista)
    except ErroDeLeitura as erro:
        return _ficha_com_erro(caminho.name, str(erro))
    except Exception:
        traceback.print_exc(file=sys.stderr)  # os detalhes ficam na janela preta
        return _ficha_com_erro(caminho.name, f"Não consegui analisar {caminho.name}. Confira este contrato à mão.")


def _montar_ficha(nome, contrato, lista):
    clausulas = separar_clausulas(contrato[TEXTO])
    tipo = achar_tipo(clausulas)
    partes = achar_partes(clausulas)
    valor_total, valor_mensal = achar_valores(clausulas)
    inicio, vencimento = achar_prazo(clausulas)
    multa_atraso, multa_rescisao = achar_multas(clausulas)
    rescisao, aviso_previo = achar_rescisao(clausulas)
    achados = {
        "tipo": tipo,
        "valor_total": valor_total,
        "valor_mensal": valor_mensal,
        "inicio": inicio,
        "vencimento": vencimento,
        "dia_pagamento": achar_dia_do_pagamento(clausulas),
        "multa_atraso": multa_atraso,
        "multa_rescisao": multa_rescisao,
        "aviso_previo": aviso_previo,
        "rescisao": rescisao,
    }
    for campo, achado in achados.items():
        # Nenhum dado fica em branco sem um motivo.
        if achado.valor is None and not achado.aviso:
            achado.aviso = f"Não encontrei: {CAMPOS[campo]}"

    ficha = {
        "arquivo": nome,
        "erro": "",
        "conferir": _juntar_motivos(contrato, achados.values(), partes),
        "partes": [asdict(parte) for parte in partes],
        "obrigacoes": [asdict(obrigacao) for obrigacao in achar_obrigacoes(clausulas)],
        **{campo: _para_json(achado) for campo, achado in achados.items()},
    }
    _conferir_lista(ficha, contrato[TEXTO], lista)
    return ficha


def reconferir(ficha, lista):
    """Confere de novo as cláusulas, quando a lista muda depois da análise.

    As análises antigas não têm o texto do contrato e ficam como estavam.
    Devolve True se conseguiu conferir.
    """
    if not ficha.get("texto"):
        return False
    _conferir_lista(ficha, juntar_texto(ficha["texto"]), lista)
    return True


def _conferir_lista(ficha, paragrafos, lista):
    """Preenche as cláusulas da ficha e marca o texto do contrato."""

    def prova(*campos):
        return next((ficha[campo]["trecho"] for campo in campos if ficha[campo]["valor"] is not None), "")

    provas = {
        "Valor": prova("valor_total", "valor_mensal"),
        "Prazo": prova("vencimento"),
        "Multa": prova("multa_atraso", "multa_rescisao"),
        "Rescisão": prova("rescisao"),
    }
    partes = [Parte(**parte) for parte in ficha["partes"]]
    clausulas = conferir_clausulas(separar_clausulas(paragrafos), ficha["tipo"]["valor"], partes, lista, provas)
    ficha["clausulas"] = [asdict(clausula) for clausula in clausulas]
    ficha["texto"] = marcar_texto(paragrafos, ficha)


def _juntar_motivos(contrato, achados, partes):
    """Lista o que a pessoa precisa conferir, com as dúvidas em primeiro lugar."""
    duvidas, ausencias = [], []
    for paragrafo in contrato[TEXTO]:
        if SEM_TEXTO in paragrafo and paragrafo.startswith("[Página"):
            duvidas.append(f"{paragrafo.strip('[]')}. Ela não foi analisada")
    if contrato.get(ANOTACOES):
        duvidas.append("O PDF tem campos ou anotações por cima da folha, que não foram analisados")
    if any("Notas" in parte for parte in contrato):
        ausencias.append("O contrato tem notas de rodapé, que não foram analisadas")
    if len(partes) < 2:
        duvidas.append("Não encontrei as partes do contrato" if not partes else "Só encontrei uma das partes do contrato")
    for achado in achados:
        if achado.aviso:
            (duvidas if achado.duvida else ausencias).append(achado.aviso)
    ausencias += [parte.aviso for parte in partes if parte.aviso]
    return [{"motivo": motivo, "duvida": True} for motivo in dict.fromkeys(duvidas)] + [
        {"motivo": motivo, "duvida": False} for motivo in dict.fromkeys(ausencias)
    ]


def _para_json(achado):
    dados = asdict(achado)
    if isinstance(achado.valor, date):
        dados["valor"] = achado.valor.isoformat()
    return dados


def _ficha_com_erro(nome, mensagem):
    vazio = {"valor": None, "trecho": "", "aviso": "", "unidade": "", "calculado": False, "duvida": False}
    return {
        "arquivo": nome,
        "erro": mensagem,
        "conferir": [{"motivo": mensagem, "duvida": True}],
        "partes": [],
        "obrigacoes": [],
        "clausulas": [],
        "texto": [],
        **{campo: dict(vazio) for campo in CAMPOS},
    }
