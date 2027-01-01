"""Monta a planilha do Excel com o openpyxl."""

import io
import re
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

from extrator import CAMPOS
from regras.multas import texto_da_multa
from regras.valores import reais

LETRA = "Arial"
AZUL = PatternFill("solid", fgColor="0D2D35")  # cabeçalhos
VERMELHO = PatternFill("solid", fgColor="F7D5DD")  # vencido, falta, não lido
AMARELO = PatternFill("solid", fgColor="F9E6C5")  # vence em até 60 dias, confira
DATA, DINHEIRO = "dd/mm/yyyy", '"R$" #,##0.00'
# O Excel não aceita estes caracteres nem textos maiores que 32.767 letras.
PROIBIDOS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
TAMANHO_MAXIMO = 32_000


def montar_planilha(fichas, analise):
    """Devolve o arquivo .xlsx pronto, em bytes."""
    pasta = Workbook()
    _montar_resumo(pasta.active, analise)
    _montar_contratos(pasta, fichas, analise)
    _montar_lista(
        pasta, "Partes", {"Arquivo": 34, "Papel": 24, "Nome": 42, "CPF ou CNPJ": 22, "Conferir": 46},
        [(f["arquivo"], p["papel"], p["nome"], p["documento"], p["aviso"]) for f in fichas for p in f["partes"]],
    )  # fmt: skip
    _montar_lista(
        pasta, "Obrigações", {"Arquivo": 34, "Quem deve cumprir": 26, "Obrigação": 100},
        [(f["arquivo"], o["parte"], o["texto"]) for f in fichas for o in f["obrigacoes"]],
    )  # fmt: skip
    clausulas = _montar_lista(
        pasta, "Cláusulas", {"Arquivo": 34, "Tipo": 24, "Cláusula": 22, "Situação": 18, "Trecho": 100},
        [(f["arquivo"], f["tipo"]["valor"], c["nome"], c["situacao"], c["trecho"]) for f in fichas for c in f["clausulas"]],
    )  # fmt: skip
    for (situacao,) in clausulas.iter_rows(min_row=2, min_col=4, max_col=4):
        situacao.fill = {"não encontrada": VERMELHO, "confira": AMARELO}.get(situacao.value, PatternFill())
    _montar_lista(
        pasta, "Trechos", {"Arquivo": 34, "Dado": 24, "Resposta": 24, "Trecho do contrato": 100, "Conferir": 60},
        [
            (f["arquivo"], nome.capitalize(), _escrever(campo, f[campo]), f[campo]["trecho"], f[campo]["aviso"])
            for f in fichas if not f["erro"]
            for campo, nome in CAMPOS.items()
        ],
    )  # fmt: skip
    for aba in pasta.worksheets:  # ao imprimir, a largura cabe em uma folha deitada
        aba.page_setup.orientation = "landscape"
        aba.page_setup.paperSize = aba.PAPERSIZE_A4
        aba.page_setup.fitToHeight = 0
        aba.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    arquivo = io.BytesIO()
    pasta.save(arquivo)
    return arquivo.getvalue()


def _gravar(celula, valor, formato=None, negrito=False):
    celula.font = Font(name=LETRA, size=10, bold=negrito)
    celula.alignment = Alignment(vertical="top", wrap_text=isinstance(valor, str))
    if valor is None or valor == "":
        return celula
    if isinstance(valor, str):
        celula.value = PROIBIDOS.sub(" ", valor)[:TAMANHO_MAXIMO]
        # Um texto que começa com "=" viraria uma fórmula. Aqui ele é só texto,
        # mesmo que alguém edite a célula depois.
        celula.data_type = "s"
        celula.quotePrefix = True
    else:
        celula.value = valor
    if formato:
        celula.number_format = formato
    return celula


def _montar_cabecalho(aba, colunas):
    for numero, (nome, largura) in enumerate(colunas.items(), start=1):
        celula = aba.cell(1, numero, nome)
        celula.font = Font(name=LETRA, size=10, bold=True, color="FFFFFF")
        celula.fill = AZUL
        celula.alignment = Alignment(vertical="center", wrap_text=True)
        aba.column_dimensions[get_column_letter(numero)].width = largura
    aba.row_dimensions[1].height = 30
    aba.freeze_panes = "B2"


def _montar_lista(pasta, nome, colunas, linhas):
    """Uma aba em que todas as colunas são de texto."""
    aba = pasta.create_sheet(nome)
    _montar_cabecalho(aba, colunas)
    for numero, linha in enumerate(linhas, start=2):
        for coluna, valor in enumerate(linha, start=1):
            _gravar(aba.cell(numero, coluna), valor)
    aba.auto_filter.ref = f"A1:{get_column_letter(len(colunas))}{max(aba.max_row, 1)}"
    return aba


def _montar_contratos(pasta, fichas, analise):
    colunas = {
        "Arquivo": 34, "Tipo": 22, "Situação": 18, "Início": 12, "Vencimento": 13, "De onde vem a data": 14,
        "Dias para vencer": 10, "Valor total": 17, "Valor mensal": 15, "Dia do pagamento": 13, "Multa por atraso": 12,
        "Multa por rescisão": 15, "Aviso prévio": 12, "Cláusulas que faltam": 34, "Conferir": 80,
    }  # fmt: skip
    aba = pasta.create_sheet("Contratos")
    _montar_cabecalho(aba, colunas)
    for numero, (ficha, contrato) in enumerate(zip(fichas, analise["contratos"]), start=2):
        faltam = ", ".join(c["nome"] for c in ficha["clausulas"] if c["situacao"] == "não encontrada")
        vencimento = ficha["vencimento"]
        aviso = ficha["aviso_previo"]
        origem = None if vencimento["valor"] is None else "calculada" if vencimento["calculado"] else "escrita"
        valores = [
            (ficha["arquivo"], None),
            (ficha["tipo"]["valor"], None),
            ("não foi lido" if ficha["erro"] else contrato["situacao"], None),
            (_data(ficha["inicio"]["valor"]), DATA),
            (_data(vencimento["valor"]), DATA),
            (origem, None),
            (contrato["dias"], "0"),
            (ficha["valor_total"]["valor"], DINHEIRO),
            (ficha["valor_mensal"]["valor"], DINHEIRO),
            (ficha["dia_pagamento"]["valor"], None),
            _multa(ficha["multa_atraso"]),
            _multa(ficha["multa_rescisao"]),
            (aviso["valor"], f'0 "{aviso["unidade"] or "dias"}"'),
            (faltam, None),
            (". ".join(item["motivo"] for item in ficha["conferir"]), None),
        ]
        celulas = [_gravar(aba.cell(numero, n), *valor) for n, valor in enumerate(valores, start=1)]
        cor = _cor_da_situacao(ficha, contrato)
        if cor:
            celulas[2].fill = celulas[4].fill = cor
        if faltam:
            celulas[13].fill = VERMELHO
        if any(item["duvida"] for item in ficha["conferir"]):
            celulas[14].fill = AMARELO
    aba.auto_filter.ref = f"A1:{get_column_letter(len(colunas))}{max(aba.max_row, 1)}"


def _cor_da_situacao(ficha, contrato):
    if ficha["erro"] or contrato["situacao"] == "vencido":
        return VERMELHO
    return AMARELO if contrato["dias"] is not None and contrato["dias"] <= 60 else None


def _data(texto):
    return date.fromisoformat(texto) if texto else None


def _multa(achado):
    """A multa é um número de verdade; o formato da célula mostra a unidade."""
    valor, unidade = achado["valor"], achado["unidade"]
    if valor is None:
        return None, None
    por_dia = '" ao dia"' if unidade.endswith(" ao dia") else ""
    if unidade.startswith("%"):
        return valor / 100, ("0%" if valor == int(valor) else "0.0##%") + por_dia
    if unidade.startswith("R$"):
        return valor, DINHEIRO + por_dia
    return valor, '0 "{}"'.format(texto_da_multa(valor, unidade).split(" ", 1)[1])


def _escrever(campo, achado):
    """A resposta em forma de texto, para a aba Trechos."""
    valor = achado["valor"]
    if valor is None:
        return ""
    if campo in ("valor_total", "valor_mensal"):
        return reais(valor)
    if campo in ("inicio", "vencimento"):
        return f"{_data(valor):%d/%m/%Y}" + (" (calculada)" if achado["calculado"] else "")
    if campo.startswith("multa"):
        return texto_da_multa(valor, achado["unidade"])
    if campo == "aviso_previo":
        return f"{valor} {achado['unidade']}"
    return "encontrada" if campo == "rescisao" else str(valor)


def _montar_resumo(aba, analise):
    aba.title = "Resumo"
    aba.sheet_view.showGridLines = False
    for coluna, largura in zip("ABCDEF", (38, 20, 18, 20, 18, 60)):
        aba.column_dimensions[coluna].width = largura
    linha = 1

    def escrever(*valores, negrito=False, formatos=()):
        nonlocal linha
        for coluna, valor in enumerate(valores, start=1):
            formato = formatos[coluna - 1] if coluna <= len(formatos) else None
            _gravar(aba.cell(linha, coluna), valor, formato, negrito)
        linha += 1

    def titulo(texto, *colunas):
        nonlocal linha
        linha += 1
        aba.cell(linha, 1, texto).font = Font(name=LETRA, size=12, bold=True, color="0D2D35")
        linha += 1
        for numero, nome in enumerate(colunas, start=1):
            celula = aba.cell(linha, numero, nome)
            celula.font = Font(name=LETRA, size=10, bold=True, color="FFFFFF")
            celula.fill = AZUL
            celula.alignment = Alignment(wrap_text=True, vertical="center")
        linha += 1

    aba.cell(1, 1, "Resumo dos contratos").font = Font(name=LETRA, size=16, bold=True, color="0D2D35")
    linha = 2
    hoje = f"{_data(analise['hoje']):%d/%m/%Y}"
    aba.cell(2, 1, f"Situação em {hoje}. O programa ajuda na revisão, mas não substitui a leitura dos contratos.")
    aba.cell(2, 1).font = Font(name=LETRA, size=10, italic=True)
    linha = 3

    numeros, vencimentos = analise["numeros"], analise["vencimentos"]
    titulo("Números principais", "Assunto", "Quantidade")
    escrever("Contratos enviados", numeros["contratos"])
    escrever("Contratos que não foram lidos", numeros["contratos"] - numeros["lidos"])
    escrever("Contratos vencidos", numeros["vencidos"])
    escrever("Vencem nos próximos 90 dias", numeros["vencem_em_90"])
    escrever("Contratos com alguma dúvida", numeros["com_duvida"])
    escrever("Contratos sem alguma cláusula da lista", numeros["sem_clausula"])

    titulo("Vencimentos por mês", "Mês", "Contratos")
    for mes in vencimentos["meses"]:
        escrever(_data(mes["mes"] + "-01"), mes["contratos"], formatos=("mm/yyyy",))
        aba.cell(linha - 1, 1).alignment = Alignment(horizontal="left")
    escrever("Depois desses meses", vencimentos["depois"])
    escrever("Já venceram", vencimentos["vencidos"])
    escrever("Sem data de término", vencimentos["sem_data"])

    titulo("Valores por tipo", "Tipo", "Soma dos valores totais", "Contratos somados", "Soma dos valores mensais", "Contratos somados")
    for v in analise["valores"]:
        escrever(v["tipo"], v["soma_total"], v["com_total"], v["soma_mensal"], v["com_mensal"],
                 formatos=(None, DINHEIRO, None, DINHEIRO))  # fmt: skip
    escrever("O valor total e o mensal podem ser do mesmo contrato: não some um com o outro.")

    titulo("Multas mais comuns", "Tipo", "Multa", "Mais comum", "Contratos com multa", "Muito diferentes", "Quais")
    for m in analise["multas"]:
        comum = _multa(m) if m["valor"] is not None else ("sem comparação", None)
        quais = "; ".join(f"{d['arquivo']} ({texto_da_multa(d['valor'], m['unidade'])})" for d in m["diferentes"])
        escrever(m["tipo"], m["nome"], comum[0], m["com_multa"], len(m["diferentes"]), quais or m["motivo"],
                 formatos=(None, None, comum[1]))  # fmt: skip

    modos = {assunto["id"]: assunto["modos"][0] for assunto in analise["assuntos"][""]}
    titulo("Obrigações", "Quem deve cumprir", "Obrigações", "Contratos")
    for quem in modos["obrigacoes"]["fatos"]["itens"]:
        escrever(quem["nome"], quem["valor"], len(quem["numeros"]))

    titulo("Rescisão", "Aviso prévio", "Contratos")
    for grupo in modos["rescisao"]["grupos"]:
        if grupo["numeros"]:
            escrever(grupo["nome"], len(grupo["numeros"]))

    titulo("Cláusulas que mais faltam", "Cláusula", "Contratos sem ela", "Contratos lidos")
    for c in analise["clausulas"]:
        escrever(c["nome"], c["faltam"], c["contratos"])

    titulo("Olhar primeiro", "Arquivo", "Motivos")
    for item in analise["olhar_primeiro"]:
        aba.merge_cells(start_row=linha, start_column=2, end_row=linha, end_column=6)
        motivos = ". ".join(item["motivos"])
        aba.row_dimensions[linha].height = 14 * (1 + len(motivos) // 130)
        escrever(item["arquivo"], motivos)
