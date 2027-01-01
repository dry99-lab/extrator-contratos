"""Ajuda os testes a escrever um contrato pequeno em poucas linhas."""

import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))

from regras.texto import separar_clausulas  # noqa: E402


def contrato(texto):
    """Cada linha do texto vira um parágrafo do contrato."""
    return separar_clausulas([linha.strip() for linha in texto.splitlines() if linha.strip()])


def ficha(nome="a.docx", tipo="Aluguel", erro="", duvida="", faltam=(), **campos):
    """Uma ficha pronta, para testar as análises sem precisar de um contrato.

    Exemplo: ficha(vencimento="2027-01-10", multa_atraso=(10.0, "%"))
    """
    from extrator import CAMPOS

    vazio = {"valor": None, "trecho": "", "aviso": "", "unidade": "", "calculado": False, "duvida": False}
    pronta = {campo: dict(vazio) for campo in CAMPOS}
    pronta["tipo"]["valor"] = tipo
    for campo, valor in campos.items():
        valor, unidade = valor if isinstance(valor, tuple) else (valor, "")
        pronta[campo].update(valor=valor, unidade=unidade)
    return {
        "arquivo": nome,
        "erro": erro,
        "conferir": [{"motivo": motivo, "duvida": True} for motivo in (erro, duvida) if motivo],
        "partes": [],
        "obrigacoes": [],
        "clausulas": [] if erro else [{"nome": n, "situacao": "não encontrada", "trecho": ""} for n in faltam]
        + [{"nome": "Objeto", "situacao": "encontrada", "trecho": ""}],
        **pronta,
    }
