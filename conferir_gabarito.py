"""Compara o que o programa achou com as respostas certas do gabarito.

Para rodar:  python conferir_gabarito.py

- acertou:   a resposta é igual à do gabarito (ou ficou em branco quando devia)
- errou:     deu uma resposta diferente ou inventou uma que não existe
- em branco: a resposta existe no contrato, mas o programa não a encontrou
"""

import csv
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from extrator import analisar_varios
from regras.multas import texto_da_multa
from regras.obrigacoes import NAO_ESTA_CLARO
from regras.valores import reais

PASTA = Path(__file__).resolve().parent / "exemplos"
VAZIO = "(vazio)"
ACERTOU, ERROU, EM_BRANCO = "acertou", "errou", "em branco"
# Estes foram escritos depois que as regras estavam prontas.
PRIMEIRO_NOVO = "09"


def ler_gabarito():
    with open(PASTA / "gabarito.csv", encoding="utf-8-sig", newline="") as arquivo:
        return list(csv.DictReader(arquivo, delimiter=";"))


def escrever(campo, achado):
    """Escreve a resposta do programa do mesmo jeito que o gabarito."""
    valor = achado["valor"]
    if valor is None:
        return VAZIO
    if campo in ("valor_total", "valor_mensal"):
        return reais(valor)
    if campo in ("inicio", "vencimento"):
        return f"{date.fromisoformat(valor):%d/%m/%Y}" + (" (calculado)" if achado["calculado"] else "")
    if campo in ("multa_atraso", "multa_rescisao"):
        return texto_da_multa(valor, achado["unidade"])
    if campo == "aviso_previo":
        return f"{valor} {achado['unidade']}"
    return str(valor)


def conferir():
    """Devolve uma linha para cada resposta: (arquivo, campo, certo, achado, resultado)."""
    gabarito = ler_gabarito()
    nomes = list(dict.fromkeys(linha["arquivo"] for linha in gabarito))
    resultados = []
    for ficha in analisar_varios([PASTA / "contratos" / nome for nome in nomes]):
        certas = [linha for linha in gabarito if linha["arquivo"] == ficha["arquivo"]]
        for campo, certo, achado, resultado in _conferir_ficha(ficha, certas):
            resultados.append((ficha["arquivo"], campo, certo, achado, resultado))
    return resultados


def _conferir_ficha(ficha, certas):
    sobraram = {
        "parte": {p["nome"]: f"{p['papel']} | {p['nome']} | {p['documento']}" for p in ficha["partes"]},
        "obrigacao": {n: o for n, o in enumerate(ficha["obrigacoes"])},
    }
    clausulas = {c["nome"]: c["situacao"] for c in ficha["clausulas"]}
    for linha in certas:
        campo, certo = linha["campo"], linha["resposta"]
        if campo == "leitura":
            yield campo, certo, ficha["erro"] or "leu", ACERTOU if ficha["erro"] else ERROU
        elif campo == "parte":
            achado = sobraram["parte"].pop(certo.split(" | ")[1], None)
            yield campo, certo, achado or VAZIO, EM_BRANCO if achado is None else ACERTOU if achado == certo else ERROU
        elif campo == "obrigacao":
            quem, trecho = certo.split(" | ")
            numero = next((n for n, o in sobraram["obrigacao"].items() if trecho in o["texto"]), None)
            if numero is None:
                yield campo, certo, VAZIO, EM_BRANCO
                continue
            achada = sobraram["obrigacao"].pop(numero)
            # Achar a frase sem saber de quem ela é não é um erro: falta só o nome.
            sem_dono = EM_BRANCO if achada["parte"] == NAO_ESTA_CLARO else ERROU
            yield campo, certo, f"{achada['parte']} | {achada['texto']}", ACERTOU if achada["parte"] == quem else sem_dono
        elif campo == "clausula":
            nome, situacao = certo.split(" | ")
            achada = clausulas.get(nome, VAZIO)
            resultado = ACERTOU if achada == situacao else EM_BRANCO if achada == "confira" else ERROU
            yield campo, certo, f"{nome} | {achada}", resultado
        else:
            achado = escrever(campo, ficha[campo])
            yield campo, certo, achado, ACERTOU if achado == certo else EM_BRANCO if achado == VAZIO else ERROU
    for extra in sobraram["parte"].values():
        yield "parte", VAZIO, extra, ERROU
    for extra in sobraram["obrigacao"].values():
        yield "obrigacao", VAZIO, f"{extra['parte']} | {extra['texto']}", ERROU


def resumir(resultados):
    contagem = Counter(resultado for *_, resultado in resultados)
    total = sum(contagem.values())
    return contagem, total, contagem[ACERTOU] / total if total else 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    resultados = conferir()
    grupos = {
        "Contratos usados para criar as regras": [r for r in resultados if r[0][:2] < PRIMEIRO_NOVO],
        "Contratos novos": [r for r in resultados if r[0][:2] >= PRIMEIRO_NOVO],
    }
    for nome, grupo in grupos.items():
        if not grupo:
            continue
        contagem, total, taxa = resumir(grupo)
        print(f"\n{nome}: {len({r[0] for r in grupo})} contratos, {total} respostas")
        print(f"  acertou {contagem[ACERTOU]} ({taxa:.0%}), errou {contagem[ERROU]}, em branco {contagem[EM_BRANCO]}")
        for arquivo, campo, certo, achado, resultado in grupo:
            if resultado != ACERTOU:
                print(f"  - {resultado}: {arquivo}, {campo}\n      certo:  {certo}\n      achado: {achado[:160]}")


if __name__ == "__main__":
    main()
