"""Cria 60 contratos inventados, para o painel ter o que mostrar.

Os dados são sorteados, mas sempre do mesmo jeito: a cada vez saem os mesmos 60.
Nomes, CPFs e CNPJs são falsos.

Para gravar os arquivos em uma pasta:  python gerar_carteira.py minha-pasta
"""

import random
import sys
import zipfile
from datetime import date, timedelta
from html import escape
from pathlib import Path

from regras.obrigacoes import NAO_ESTA_CLARO
from regras.texto import simplificar
from regras.valores import reais

SEMENTE = 2026
ULTIMA_ASSINATURA = date(2026, 12, 15)
NOMES = ["Ana", "Bruno", "Carla", "Diego", "Elisa", "Fábio", "Gabriela", "Heitor", "Irene", "Jonas", "Kátia", "Leandro",
         "Márcia", "Nelson", "Olívia", "Paulo", "Raquel", "Sérgio", "Tânia", "Vítor"]  # fmt: skip
SOBRENOMES = ["Alencar", "Bastos", "Cordeiro", "Dantas", "Esteves", "Fontes", "Garcez", "Hilário", "Lacerda",
              "Macedo", "Nogueira", "Peixoto", "Queirós", "Ramalho", "Sampaio", "Toledo", "Uchoa", "Vilela"]  # fmt: skip
EMPRESAS = ["Aurora", "Boa Vista", "Campo Belo", "Delta Sul", "Estrela", "Flor do Vale", "Horizonte", "Ipê", "Litoral",
            "Mirante", "Norte Claro", "Oliveiras", "Planalto", "Recanto", "Serra Verde", "Três Rios"]  # fmt: skip
RAMOS = ["Comércio", "Alimentos", "Engenharia", "Transportes", "Consultoria", "Modas"]
CIDADES = ["Recife/PE", "Curitiba/PR", "Goiânia/GO", "Santos/SP", "Natal/RN", "Joinville/SC", "Salvador/BA"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]  # fmt: skip

# Para cada tipo: quantos contratos, o nome das partes e as multas mais e menos comuns.
TIPOS = {
    "Aluguel": {
        "quantos": 20, "papeis": ("LOCADOR", "LOCATÁRIO"), "titulo": "CONTRATO DE LOCAÇÃO",
        "atraso": [(10.0, "%")] * 8 + [(2.0, "%"), (20.0, "%")], "rescisao": [(3, "aluguéis")] * 8 + [(1, "aluguéis"), (6, "aluguéis")],
    },
    "Prestação de serviços": {
        "quantos": 18, "papeis": ("CONTRATANTE", "CONTRATADA"), "titulo": "CONTRATO DE PRESTAÇÃO DE SERVIÇOS",
        "atraso": [(2.0, "%")] * 8 + [(10.0, "%"), (3.0, "%")], "rescisao": [(10.0, "%")] * 7 + [(20.0, "%"), (15.0, "%"), (50.0, "%")],
    },
    "Honorários": {
        "quantos": 10, "papeis": ("CONTRATANTE", "CONTRATADO"), "titulo": "CONTRATO DE HONORÁRIOS ADVOCATÍCIOS",
        "atraso": [(2.0, "%")] * 9 + [(10.0, "%")], "rescisao": [(20.0, "%")] * 9 + [(30.0, "%")],
    },
    "Compra e venda": {
        "quantos": 12, "papeis": ("VENDEDOR", "COMPRADOR"), "titulo": "CONTRATO DE COMPRA E VENDA",
        "atraso": [(2.0, "%")] * 8 + [(1.0, "%"), (5.0, "%")], "rescisao": [(10.0, "%")] * 8 + [(5.0, "%"), (30.0, "%")],
    },
}  # fmt: skip
# As obrigações de cada tipo. A última não diz quem deve cumprir, e aparece em poucos contratos.
OBRIGACOES = {
    "Aluguel": [
        ("LOCATÁRIO", "O LOCATÁRIO deverá conservar o imóvel e devolver tudo pintado."),
        ("LOCATÁRIO", "O LOCATÁRIO não poderá sublocar o imóvel sem autorização."),
        ("LOCADOR", "O LOCADOR deverá entregar as chaves em até 5 (cinco) dias."),
        (NAO_ESTA_CLARO, "Os reparos urgentes deverão ser feitos em até 10 (dez) dias."),
    ],
    "Prestação de serviços": [
        ("CONTRATADA", "A CONTRATADA deverá entregar um relatório em até 5 (cinco) dias depois de cada mês."),
        ("CONTRATADA", "A CONTRATADA se responsabiliza pelos materiais que usar."),
        ("CONTRATANTE", "O CONTRATANTE deverá fornecer as informações necessárias."),
        (NAO_ESTA_CLARO, "Os equipamentos deverão ser devolvidos em até 10 (dez) dias."),
    ],
    "Honorários": [
        ("CONTRATADO", "O CONTRATADO deverá informar o andamento do processo."),
        ("CONTRATADO", "O CONTRATADO deverá guardar os documentos recebidos."),
        ("CONTRATANTE", "O CONTRATANTE deverá entregar os documentos em até 10 (dez) dias."),
        (NAO_ESTA_CLARO, "As custas do processo deverão ser adiantadas."),
    ],
    "Compra e venda": [
        ("COMPRADOR", "O COMPRADOR deverá conferir os bens ao receber."),
        ("VENDEDOR", "O VENDEDOR deverá entregar as notas fiscais em até 5 (cinco) dias."),
        (NAO_ESTA_CLARO, "O transporte dos bens deverá ser combinado por escrito."),
    ],
}
CHANCE_DE_NAO_DIZER_QUEM = 0.2
# A chance de cada cláusula faltar no contrato.
CHANCE_DE_FALTAR = {"Multa": 0.15, "Rescisão": 0.15, "Proteção de dados": 0.45, "Foro": 0.1}


# --- o sorteio


def sortear():
    """Sorteia os dados dos 60 contratos, sem escrever nenhum arquivo."""
    sorte = random.Random(SEMENTE)
    contratos = []
    for tipo, regras in TIPOS.items():
        contratos += [_sortear_um(sorte, tipo, regras) for _ in range(regras["quantos"])]
    sorte.shuffle(contratos)
    for numero, contrato in enumerate(contratos, start=1):
        extensao = "txt" if numero % 4 == 0 else "docx"
        apelido = contrato["partes"][1][1].split()[-1 if contrato["pessoa"] else 0]
        nome = simplificar(f"{contrato['tipo'].split()[0]}-{apelido}")
        contrato["arquivo"] = f"{numero:02d}-{nome}.{extensao}"
    # As obrigações têm um sorteio só delas, para não mudar os outros dados.
    sorte = random.Random(SEMENTE + 1)
    for contrato in contratos:
        contrato["obrigacoes"] = _sortear_obrigacoes(sorte, contrato)
    return contratos


def _sortear_um(sorte, tipo, regras):
    pessoa = sorte.random() < 0.6
    partes = [
        (regras["papeis"][0], *_inventar_empresa(sorte)),
        (regras["papeis"][1], *(_inventar_pessoa(sorte) if pessoa else _inventar_empresa(sorte))),
    ]
    faltam = [nome for nome, chance in CHANCE_DE_FALTAR.items() if sorte.random() < chance]
    if tipo == "Compra e venda":
        meses, vencimento = None, None
        assinatura = date(2025, 1, 1) + timedelta(days=sorte.randrange(700))
    else:
        # Sorteia primeiro o fim, para haver contratos vencendo em vários meses.
        vencimento = date(2026, 11, 1) + timedelta(days=int(sorte.triangular(0, 540, 150)))
        vencimento = vencimento.replace(day=min(vencimento.day, 28))
        prazos = [12, 24, 30, 36] if tipo == "Aluguel" else [6, 12, 18, 24]
        prazos = [meses for meses in prazos if _voltar(vencimento, meses) <= ULTIMA_ASSINATURA]
        meses = sorte.choice(prazos)
        assinatura = _voltar(vencimento, meses)
    mensal = sorte.randrange(8, 60) * 100.0 if tipo != "Compra e venda" else None
    total = None
    if tipo == "Compra e venda":
        total = sorte.randrange(50, 900) * 500.0
    elif tipo == "Honorários" or (tipo == "Prestação de serviços" and sorte.random() < 0.5):
        total = mensal * meses
    return {
        "tipo": tipo,
        "titulo": regras["titulo"],
        "pessoa": pessoa,
        "partes": partes,
        "assinatura": assinatura,
        "meses": meses,
        # Metade dos contratos diz a data final; a outra metade só diz o prazo.
        "data_final": sorte.random() < 0.5,
        "vencimento": vencimento,
        "valor_total": total,
        "valor_mensal": mensal,
        "dia": sorte.choice([5, 10, 15, 20]),
        "multa_atraso": None if "Multa" in faltam else sorte.choice(regras["atraso"]),
        "multa_rescisao": None if "Rescisão" in faltam or "Multa" in faltam else sorte.choice(regras["rescisao"]),
        "aviso": None if "Rescisão" in faltam else sorte.choice([15, 30, 30, 60]),
        "cidade": sorte.choice(CIDADES),
        # Compra e venda não tem cláusula de prazo.
        "faltam": faltam + (["Prazo"] if tipo == "Compra e venda" else []),
    }


def _sortear_obrigacoes(sorte, c):
    quem_paga = c["partes"][0 if c["tipo"] in ("Prestação de serviços", "Honorários") else 1][0]
    *claras, sem_dono = OBRIGACOES[c["tipo"]]
    obrigacoes = [(quem_paga, f"O {quem_paga} deverá manter seu endereço atualizado.")]
    obrigacoes += [obrigacao for obrigacao in claras if sorte.random() < 0.5]
    return obrigacoes + ([sem_dono] if sorte.random() < CHANCE_DE_NAO_DIZER_QUEM else [])


def _voltar(dia, meses):
    anos, mes = divmod(dia.month - 1 - meses, 12)
    return dia.replace(year=dia.year + anos, month=mes + 1)


def _inventar_pessoa(sorte):
    return f"{sorte.choice(NOMES)} {sorte.choice(SOBRENOMES)} {sorte.choice(SOBRENOMES)}", _inventar_numero(sorte, "000.000.{:03d}-00")


def _inventar_empresa(sorte):
    return f"{sorte.choice(EMPRESAS)} {sorte.choice(RAMOS)} Ltda.", _inventar_numero(sorte, "00.000.{:03d}/0000-00")


def _inventar_numero(sorte, formato):
    """Sorteia até sair um número que não pode ser de ninguém."""
    while True:
        documento = formato.format(sorte.randrange(1, 1000))
        if not documento_valido(documento):
            return documento


def documento_valido(documento):
    """Confere os dois últimos números, que são calculados a partir dos outros."""
    numeros = [int(letra) for letra in documento if letra.isdigit()]
    if len(set(numeros)) == 1:
        return False
    for tamanho in (len(numeros) - 2, len(numeros) - 1):
        # CPF usa pesos 10, 9, 8... e CNPJ volta para 9 depois do 2.
        pesos = [n if len(numeros) == 11 else (n - 2) % 8 + 2 for n in range(tamanho + 1, 1, -1)]
        resto = sum(a * b for a, b in zip(numeros, pesos)) % 11
        if numeros[tamanho] != (0 if resto < 2 else 11 - resto):
            return False
    return True


# --- o texto do contrato


def escrever(c):
    """Transforma os dados sorteados nos parágrafos do contrato."""
    quem_cobra, quem_paga = c["partes"][0][0], c["partes"][1][0]
    if c["tipo"] in ("Prestação de serviços", "Honorários"):
        quem_cobra, quem_paga = quem_paga, quem_cobra
    paragrafos = [c["titulo"]]
    for papel, nome, documento in c["partes"]:
        sigla = "CNPJ" if "/" in documento else "CPF"
        paragrafos.append(f"{papel}: {nome}, {sigla} nº {documento}, com endereço em {c['cidade']}.")

    clausulas = [("DO OBJETO", [_escrever_objeto(c, quem_cobra)]), ("DO PAGAMENTO", _escrever_valor(c, quem_paga))]
    if c["meses"]:
        clausulas.insert(1, ("DO PRAZO", [_escrever_prazo(c)]))
    else:
        clausulas.append(("DA ENTREGA", ["O VENDEDOR deverá entregar os bens em até 15 (quinze) dias."]))
    clausulas.append(("DAS OBRIGAÇÕES", [texto for _, texto in c["obrigacoes"]]))
    if "Rescisão" not in c["faltam"]:
        texto = f"Qualquer das partes poderá rescindir este contrato, com aviso prévio de {c['aviso']} ({por_extenso(c['aviso'])}) dias."
        if c["multa_rescisao"]:
            texto += f" A rescisão sem motivo gera multa de {_escrever_multa(c['multa_rescisao'])}."
        clausulas.append(("DA RESCISÃO", [texto]))
    if "Proteção de dados" not in c["faltam"]:
        clausulas.append(("DA PROTEÇÃO DE DADOS", ["As partes cumprirão a Lei Geral de Proteção de Dados (LGPD)."]))
    if "Foro" not in c["faltam"]:
        clausulas.append(("DO FORO", [f"Fica eleito o foro de {c['cidade']}."]))

    for numero, (titulo, textos) in enumerate(clausulas, start=1):
        paragrafos += [f"{numero}. {titulo}", *textos]
    dia = c["assinatura"]
    return [*paragrafos, f"{c['cidade']}, {dia.day} de {MESES[dia.month - 1]} de {dia.year}."]


def _escrever_objeto(c, quem_cobra):
    return {
        "Aluguel": "Este contrato tem por objeto a locação de um imóvel para uso do LOCATÁRIO.",
        "Prestação de serviços": "Este contrato tem por objeto a prestação de serviços de apoio administrativo.",
        "Honorários": "Este contrato tem por objeto a defesa do CONTRATANTE em processo judicial.",
        "Compra e venda": "Este contrato tem por objeto a venda de móveis e equipamentos de escritório.",
    }[c["tipo"]]


def _escrever_prazo(c):
    prazo = f"O prazo é de {c['meses']} ({por_extenso(c['meses'])}) meses"
    if c["data_final"]:
        return f"{prazo}, com início em {c['assinatura']:%d/%m/%Y} e término em {c['vencimento']:%d/%m/%Y}."
    return f"{prazo}, a contar da data da assinatura."


def _escrever_valor(c, quem_paga):
    def dinheiro(valor):
        return f"{reais(valor)} ({por_extenso(int(valor))} reais)"

    if c["tipo"] == "Aluguel":
        texto = f"O aluguel mensal é de {dinheiro(c['valor_mensal'])}, pago até o dia {c['dia']} de cada mês."
    elif c["tipo"] == "Compra e venda":
        texto = f"O preço total é de {dinheiro(c['valor_total'])}, pago à vista."
    elif c["valor_total"]:
        texto = (f"O valor total é de {dinheiro(c['valor_total'])}, dividido em {c['meses']} parcelas mensais de "
                 f"{dinheiro(c['valor_mensal'])}, pagas até o dia {c['dia']} de cada mês.")  # fmt: skip
    else:
        texto = f"O {quem_paga} pagará {dinheiro(c['valor_mensal'])} por mês, até o dia {c['dia']} de cada mês."
    if not c["multa_atraso"]:
        return [texto]
    return [texto, f"O atraso no pagamento gera multa de {_escrever_multa(c['multa_atraso'])} e juros de 1% ao mês."]


def _escrever_multa(multa):
    numero, unidade = multa
    extenso = por_extenso(int(numero))
    if unidade == "%":
        return f"{numero:.0f}% ({extenso} por cento)"
    return f"{numero} ({extenso}) {unidade if numero > 1 else 'aluguel'}"


def por_extenso(numero):
    """2350 -> "dois mil, trezentos e cinquenta". Vai até 999.999."""
    unidades = ["", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze",
                "treze", "quatorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]  # fmt: skip
    dezenas = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
    centenas = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos", "setecentos",
                "oitocentos", "novecentos"]  # fmt: skip

    def ate_999(n):
        if n == 100:
            return "cem"
        partes = [centenas[n // 100]]
        n %= 100
        partes += [unidades[n]] if n < 20 else [dezenas[n // 10], unidades[n % 10]]
        return " e ".join(parte for parte in partes if parte)

    milhares, resto = divmod(numero, 1000)
    partes = []
    if milhares:
        partes.append("mil" if milhares == 1 else f"{ate_999(milhares)} mil")
    if resto:
        partes.append(ate_999(resto))
    ligacao = " e " if resto <= 100 or resto % 100 == 0 else ", "
    return ligacao.join(partes)


# --- os arquivos


def gravar_carteira(pasta):
    """Grava os 60 contratos e devolve a lista dos arquivos."""
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    caminhos = []
    for contrato in sortear():
        caminho = pasta / contrato["arquivo"]
        paragrafos = escrever(contrato)
        if caminho.suffix == ".docx":
            gravar_word(caminho, paragrafos)
        else:
            caminho.write_text("\n\n".join(paragrafos), encoding="utf-8")
        caminhos.append(caminho)
    return caminhos


def gravar_word(caminho, paragrafos):
    """Um .docx é um arquivo .zip com alguns XML dentro. Estes são os mínimos."""
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    pacote = "http://schemas.openxmlformats.org/package/2006"
    tipo = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    corpo = "".join(f'<w:p><w:r><w:t xml:space="preserve">{escape(p)}</w:t></w:r></w:p>' for p in paragrafos)
    partes = {
        "[Content_Types].xml": f'<Types xmlns="{pacote}/content-types"><Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Override PartName="/word/document.xml" ContentType="{tipo}"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{pacote}/relationships">'
        f'<Relationship Id="rId1" Type="{office}" Target="word/document.xml"/></Relationships>',
        "word/document.xml": '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{corpo}</w:body></w:document>",
    }
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as arquivo:
        for nome, texto in partes.items():
            arquivo.writestr(nome, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + texto)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    destino = Path(sys.argv[1] if len(sys.argv) > 1 else "carteira-inventada")
    print(f"{len(gravar_carteira(destino))} contratos inventados gravados em {destino.resolve()}")
