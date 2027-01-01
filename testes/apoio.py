"""Ajuda os testes a escrever um contrato pequeno em poucas linhas."""

import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))

from regras.texto import separar_clausulas  # noqa: E402


def contrato(texto):
    """Cada linha do texto vira um parágrafo do contrato."""
    return separar_clausulas([linha.strip() for linha in texto.splitlines() if linha.strip()])
