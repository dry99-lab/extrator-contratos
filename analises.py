"""Faz as contas do painel, com o pandas.

Recebe as fichas dos contratos e devolve um dicionário com os resultados.
As datas são comparadas com o dia de hoje, então o painel muda com o tempo.
"""

from datetime import date

import pandas as pd

from assuntos import montar_assuntos
from regras.multas import texto_da_multa

SEM_TIPO = "Não identificado"
MINIMO_PARA_COMPARAR = 5
VENCEU_HA_POUCO = 90  # dias; quem venceu antes disso vai para o fim de "Olhar primeiro"
MUITAS_FALTANDO = 3  # com tantas cláusulas faltando, o contrato entra em "Olhar primeiro"
MULTAS = {"multa_atraso": "Multa por atraso", "multa_rescisao": "Multa por rescisão"}
# Cada faixa: o nome e até quantos dias ela vai.
FAIXAS = [("até 30 dias", 30), ("31 a 60 dias", 60), ("61 a 90 dias", 90)]


def fazer_analises(fichas, hoje=None):
    hoje = hoje or date.today()
    tabela = _montar_tabela(fichas, hoje)
    lidos = tabela[~tabela["erro"]]
    multas = _comparar_multas(lidos)
    olhar_primeiro = _olhar_primeiro(tabela, multas)
    return {
        "hoje": hoje.isoformat(),
        "numeros": {
            "contratos": len(tabela),
            "lidos": len(lidos),
            "vencidos": int((lidos["situacao"] == "vencido").sum()),
            "vencem_em_90": int(lidos["dias"].between(0, 90).sum()),
            "com_duvida": int(tabela["com_duvida"].sum()),
            "sem_clausula": int((lidos["faltam"].map(len) > 0).sum()),
        },
        "contratos": [
            {"arquivo": linha.arquivo, "situacao": linha.situacao, "dias": None if pd.isna(linha.dias) else int(linha.dias)}
            for linha in tabela.itertuples()
        ],
        "vencimentos": _contar_vencimentos(lidos, hoje),
        "valores": _somar_valores(lidos),
        "multas": multas,
        "clausulas": _contar_clausulas(lidos),
        "olhar_primeiro": olhar_primeiro,
        "assuntos": montar_assuntos(fichas, tabela, multas, olhar_primeiro, hoje),
        "minimo_para_comparar": MINIMO_PARA_COMPARAR,
    }


def _montar_tabela(fichas, hoje):
    """Uma linha por contrato, só com o que as análises usam."""
    linhas = []
    for numero, ficha in enumerate(fichas):
        vencimento = ficha["vencimento"]["valor"]
        dias = (date.fromisoformat(vencimento) - hoje).days if vencimento else None
        linhas.append(
            {
                "numero": numero,
                "arquivo": ficha["arquivo"],
                "erro": bool(ficha["erro"]),
                "tipo": ficha["tipo"]["valor"] or SEM_TIPO,
                "valor_total": ficha["valor_total"]["valor"],
                "valor_mensal": ficha["valor_mensal"]["valor"],
                "vencimento": vencimento,
                "dias": dias,
                "situacao": _situacao(dias),
                "multa_atraso": _multa(ficha["multa_atraso"]),
                "multa_rescisao": _multa(ficha["multa_rescisao"]),
                "faltam": [c["nome"] for c in ficha["clausulas"] if c["situacao"] == "não encontrada"],
                "duvidas": [item["motivo"] for item in ficha["conferir"] if item["duvida"]],
                "com_duvida": any(item["duvida"] for item in ficha["conferir"]),
            }
        )
    colunas = ["numero", "arquivo", "erro", "tipo", "valor_total", "valor_mensal", "vencimento", "dias", "situacao",
               "multa_atraso", "multa_rescisao", "faltam", "duvidas", "com_duvida"]  # fmt: skip
    tabela = pd.DataFrame(linhas, columns=colunas)
    return tabela.astype({"erro": bool, "com_duvida": bool, "valor_total": float, "valor_mensal": float, "dias": float})


def _situacao(dias):
    if dias is None:
        return "sem data"
    if dias < 0:
        return "vencido"
    return next((nome for nome, limite in FAIXAS if dias <= limite), "mais de 90 dias")


def _multa(achado):
    return None if achado["valor"] is None else (achado["valor"], achado["unidade"])


def _contar_vencimentos(lidos, hoje):
    """Quantos contratos vencem em cada um dos próximos 12 meses."""
    a_vencer = pd.PeriodIndex(lidos.loc[lidos["dias"] >= 0, "vencimento"], freq="M")
    meses = pd.period_range(pd.Period(hoje, freq="M"), periods=12, freq="M")
    contagem = a_vencer.value_counts().reindex(meses, fill_value=0)
    return {
        "meses": [{"mes": str(mes), "contratos": int(quantos)} for mes, quantos in contagem.items()],
        "depois": int((a_vencer > meses[-1]).sum()),
        "vencidos": int((lidos["dias"] < 0).sum()),
        "sem_data": int(lidos["dias"].isna().sum()),
    }


def _somar_valores(lidos):
    """Soma por tipo. Valor mensal e valor total nunca são somados um com o outro."""
    somas = lidos.groupby("tipo").agg(
        contratos=("arquivo", "size"),
        soma_total=("valor_total", "sum"),
        com_total=("valor_total", "count"),  # count não conta os vazios
        soma_mensal=("valor_mensal", "sum"),
        com_mensal=("valor_mensal", "count"),
    )
    return [
        {
            "tipo": tipo,
            "contratos": int(linha.contratos),
            "soma_total": round(float(linha.soma_total), 2),
            "com_total": int(linha.com_total),
            "soma_mensal": round(float(linha.soma_mensal), 2),
            "com_mensal": int(linha.com_mensal),
        }
        for tipo, linha in somas.iterrows()
    ]


def _comparar_multas(lidos):
    """Para cada tipo: a multa mais comum e as que são muito diferentes dela.

    "Muito diferente" quer dizer o dobro ou mais, ou a metade ou menos.
    """
    linhas = []
    for campo, nome in MULTAS.items():
        for tipo, grupo in lidos.groupby("tipo"):
            com_multa = grupo[grupo[campo].notna()]
            resultado = {
                "campo": campo, "nome": nome, "tipo": tipo, "com_multa": len(com_multa),
                "sem_multa": len(grupo) - len(com_multa), "valor": None, "unidade": "", "iguais": 0,
                "outra_unidade": 0, "diferentes": [], "motivo": "",
            }  # fmt: skip
            linhas.append(resultado)
            if len(com_multa) < MINIMO_PARA_COMPARAR:
                resultado["motivo"] = f"É preciso ter pelo menos {MINIMO_PARA_COMPARAR} contratos com multa para comparar"
                continue
            contagem = com_multa[campo].value_counts()
            if len(contagem) > 1 and contagem.iloc[0] == contagem.iloc[1]:
                resultado["motivo"] = "Há empate entre as multas mais comuns"
                continue
            comum, unidade = contagem.index[0]
            resultado.update(valor=comum, unidade=unidade, iguais=int(contagem.iloc[0]))
            for contrato in com_multa.itertuples():
                valor, outra = getattr(contrato, campo)
                if outra != unidade:
                    resultado["outra_unidade"] += 1
                elif valor >= 2 * comum or valor <= comum / 2:
                    resultado["diferentes"].append({"numero": contrato.numero, "arquivo": contrato.arquivo, "valor": valor})
    return linhas


def _contar_clausulas(lidos):
    """As cláusulas que mais faltam, da mais frequente para a menos frequente."""
    contagem = lidos["faltam"].explode().dropna().value_counts()
    return [
        {"nome": nome, "faltam": int(quantos), "contratos": len(lidos)}
        for nome, quantos in sorted(contagem.items(), key=lambda item: (-item[1], item[0]))
    ]


def _olhar_primeiro(tabela, multas):
    """Contratos que precisam de atenção, do mais urgente para o menos urgente."""
    fora_do_comum = {}
    for linha in multas:
        comum = texto_da_multa(linha["valor"], linha["unidade"]) if linha["valor"] is not None else ""
        for contrato in linha["diferentes"]:
            fora_do_comum.setdefault(contrato["numero"], []).append(
                f"{linha['nome']} de {texto_da_multa(contrato['valor'], linha['unidade'])}. "
                f"Em {linha['tipo']}, a mais comum é {comum}"
            )

    lista = []
    for contrato in tabela.itertuples():
        motivos = []  # pares (urgência, texto): 0 é o mais urgente
        for duvida in contrato.duvidas:
            motivos.append((0 if contrato.erro else 2, duvida))
        if contrato.situacao != "sem data":
            vencimento = f"{date.fromisoformat(contrato.vencimento):%d/%m/%Y}"
            if contrato.situacao == "vencido":
                urgencia = 1 if contrato.dias >= -VENCEU_HA_POUCO else 6
                motivos.append((urgencia, f"Venceu em {vencimento}. Veja se foi renovado ou encerrado"))
            elif contrato.dias <= 60:
                quando = "hoje" if contrato.dias == 0 else f"em {contrato.dias:.0f} dia{'s' if contrato.dias > 1 else ''}"
                motivos.append((1 if contrato.dias <= 30 else 3, f"Vence {quando}, em {vencimento}"))
        motivos += [(4, motivo) for motivo in fora_do_comum.get(contrato.numero, [])]
        if len(contrato.faltam) >= MUITAS_FALTANDO:
            motivos.append((5, f"Faltam {len(contrato.faltam)} cláusulas: {', '.join(contrato.faltam)}"))
        if motivos:
            motivos.sort(key=lambda motivo: motivo[0])
            lista.append(
                {
                    "numero": contrato.numero,
                    "arquivo": contrato.arquivo,
                    "urgencia": motivos[0][0],
                    "dias": abs(contrato.dias) if contrato.situacao != "sem data" else 0,
                    "motivos": [texto.rstrip(".") for _, texto in motivos],
                }
            )
    # Com a mesma urgência, vem antes a data mais perto de hoje e, depois, quem tem mais motivos.
    def ordem(item):
        perto = item["dias"] if item["urgencia"] in (1, 3, 6) else 0
        return (item["urgencia"], perto, -len(item["motivos"]), item["numero"])

    lista.sort(key=ordem)
    return [{nome: item[nome] for nome in ("numero", "arquivo", "urgencia", "motivos")} for item in lista]
