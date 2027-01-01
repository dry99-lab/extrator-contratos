"""Encontra quem assina o contrato e o tipo do contrato."""

import re
from dataclasses import dataclass

from regras.texto import Achado, com_duvida, simplificar

# Escritos sem acento e em minúsculas, como simplificar() devolve.
PAPEL = (
    r"(?:(?:promitente|compromissari[oa])s?\s+)?"
    r"(?:locador(?:as|es|a)?|locatari[oa]s?|contratantes?|contratad[oa]s?|vendedor(?:as|es|a)?"
    r"|comprador(?:as|es|a)?|fiador(?:as|es|a)?|clientes?|advogad[oa]s?|tomador(?:as|es|a)?"
    r"|prestador(?:as|es|a)?(?:\s+de\s+servicos?)?|outorgantes?|outorgad[oa]s?|cedentes?"
    r"|cessionari[oa]s?|comodantes?|comodatari[oa]s?|intervenientes?|anuentes?)"
)
# "LOCADORA: Helena..." ou "LOCADORA – Helena..."
PAPEL_ANTES = re.compile(rf"(?:^|(?<=[.;]\s))(?P<papel>{PAPEL})\s*(?:\([^)]*\)\s*)?(?::|\s[-–—])\s*")
# "..., doravante denominada simplesmente CONTRATANTE" ou "(“LOCADORA”)"
PAPEL_DEPOIS = re.compile(
    rf"(?:,?\s*(?:doravante|(?:neste ato\s+)?denominad[oa]s?|chamad[oa]s?|na qualidade de|como)\s+"
    rf"(?:(?:doravante|denominad[oa]s?|chamad[oa]s?|simplesmente|apenas|de|como|aqui)\s+)*[\"“”'‘’]?"
    rf"|\(\s*(?:(?:o|a|doravante|denominad[oa]s?|simplesmente)\s+)*[\"“”'‘’]?)"
    rf"(?P<papel>{PAPEL})\b[\"“”'‘’]?\s*\)?"
)

# Os CNPJs criados a partir de julho de 2026 podem ter letras.
DOCUMENTO = re.compile(
    r"\b(?P<formatado>\d{3}\.\d{3}\.\d{3}-\d{2}|[0-9A-Z]{2}\.[0-9A-Z]{3}\.[0-9A-Z]{3}/[0-9A-Z]{4}-\d{2})\b"
    r"|(?:CPF|CNPJ)[^\d.;]{0,25}(?P<corrido>\d{14}|\d{11})\b",
)

# Palavras que vêm antes do nome e não fazem parte dele.
ANTES_DO_NOME = re.compile(
    r"^(?:[\s,;:]+|(?:pelo|por|neste|no)\s+(?:presente|este)?[^,]*?(?:instrumento|contrato)?[^,]*,"
    r"|(?:de|do)\s+(?:um|outro)(?:\s+lado)?\b|e\b|entre\b|as partes\b[^:,]*[:,]|a empresa\b|[oa] sra?\b\.?)"
)
DEPOIS_DO_NOME = re.compile(
    r"\s*(?:\(|[-–—]\s|\b(?:inscrit|cpf|cnpj|portador|brasileir|pessoa juridica|com sede|residente|estabelecid|neste ato)).*$"
)
FINAL_DE_EMPRESA = re.compile(r"\b(?:ltda|s\.?/?a|eireli|me|epp|mei)\b\.?")

TIPOS = [
    (r"honorarios|advocatic", "Honorários"),
    (r"locacao|aluguel", "Aluguel"),
    (r"compra e venda|venda e compra", "Compra e venda"),
    (r"prestacao de servico|servicos", "Prestação de serviços"),
]
TIPOS_PELO_PAPEL = [
    (r"\blocador", "Aluguel"),
    (r"\bvendedor", "Compra e venda"),
    (r"\bprestador|\btomador", "Prestação de serviços"),
]


@dataclass
class Parte:
    papel: str
    nome: str
    documento: str = ""
    trecho: str = ""
    aviso: str = ""


def achar_tipo(clausulas):
    """Lê o tipo no título; se não der, na apresentação ou no papel das partes."""
    abertura = clausulas[0].paragrafos
    lugares = [" ".join(abertura[:1]), " ".join(p for p in abertura[1:3] if len(p) < 120)]
    for texto in lugares:
        for busca, tipo in TIPOS:
            if re.search(busca, simplificar(texto)):
                return Achado(tipo, texto)
    tudo = simplificar(" ".join(abertura))
    for busca, tipo in TIPOS_PELO_PAPEL:
        if re.search(busca, tudo):
            return Achado(tipo, " ".join(lugares[:1]))
    return com_duvida("Não reconheci o tipo do contrato", lugares[0])


def achar_partes(clausulas):
    """Lista as pessoas e empresas apresentadas na abertura do contrato."""
    partes = []
    for paragrafo in clausulas[0].paragrafos:
        for papel, dados in _separar_papeis(paragrafo):
            for pessoa in _separar_pessoas(dados):
                parte = _ler_pessoa(papel, pessoa)
                if parte and (parte.papel, parte.nome) not in [(p.papel, p.nome) for p in partes]:
                    partes.append(parte)
    return partes


def _separar_papeis(paragrafo):
    """Devolve pares (papel, dados da pessoa)."""
    simples = simplificar(paragrafo)
    antes = list(PAPEL_ANTES.finditer(simples))
    if antes:
        fins = [achado.start() for achado in antes[1:]] + [len(paragrafo)]
        return [(_papel(paragrafo, a), paragrafo[a.end() : fim]) for a, fim in zip(antes, fins)]

    pares, inicio = [], 0
    for achado in PAPEL_DEPOIS.finditer(simples):
        pares.append((_papel(paragrafo, achado), paragrafo[inicio : achado.start()]))
        inicio = achado.end()
    return pares


def _papel(paragrafo, achado):
    return paragrafo[achado.start("papel") : achado.end("papel")].upper()


def _separar_pessoas(dados):
    """Um papel pode ter mais de uma pessoa: cada uma tem o próprio documento."""
    documentos = list(DOCUMENTO.finditer(dados))
    cortes = [0]
    for anterior, atual in zip(documentos, documentos[1:]):
        meio = dados[anterior.end() : atual.start()]
        # O sócio que representa a empresa não é uma parte do contrato.
        if "representad" in simplificar(dados[cortes[-1] : atual.start()]):
            continue
        comecos = list(re.finditer(r"(?:;\s*(?:e\s+)?|,?\s+e\s+)(?=[A-ZÀ-Ú])", meio))
        if comecos:
            cortes.append(anterior.end() + comecos[-1].end())
    return [dados[a:b] for a, b in zip(cortes, [*cortes[1:], len(dados)])]


def _ler_pessoa(papel, dados):
    nome = _ler_nome(dados)
    if not nome:
        return None
    documento = DOCUMENTO.search(dados)
    numero = (documento["formatado"] or documento["corrido"]) if documento else ""
    aviso = "" if numero else f"Não encontrei o CPF ou CNPJ de {nome}"
    return Parte(papel, nome, numero, f"{papel}: {dados.strip(' ,;')}", aviso)


def _ler_nome(dados):
    # Tira "de um lado", "e, de outro lado"... até sobrar o nome.
    while achado := ANTES_DO_NOME.match(simplificar(dados)):
        if not achado.end():
            break
        dados = dados[achado.end() :]
    pedacos = dados.split(",")
    nome = pedacos[0]
    # "SILVA, SOUZA E CIA LTDA": a vírgula faz parte do nome da empresa.
    for quantos in range(2, 4):
        junto = ",".join(pedacos[:quantos])
        if FINAL_DE_EMPRESA.search(simplificar(nome)) or DOCUMENTO.search(junto):
            break
        if len(pedacos) >= quantos and FINAL_DE_EMPRESA.search(simplificar(pedacos[quantos - 1])) and pedacos[quantos - 1].isupper():
            nome = junto
            break
    corte = DEPOIS_DO_NOME.search(simplificar(nome))
    if corte:
        nome = nome[: corte.start()]
    nome = nome.strip(" ,;:")
    # Mantém o ponto de "Ltda." e "S.A.", mas não o do fim da frase.
    if nome.endswith(".") and not re.search(r"(?:ltda|s\.a|cia)\.$", simplificar(nome)):
        nome = nome[:-1]
    return nome
