"""Confere se o contrato tem as cláusulas da sua lista de obrigatórias.

A lista fica em clausulas_obrigatorias.json, que você pode editar.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from regras.texto import simplificar

ARQUIVO = Path(__file__).resolve().parent.parent / "clausulas_obrigatorias.json"
ENCONTRADA, CONFIRA, NAO_ENCONTRADA = "encontrada", "confira", "não encontrada"
EM_BRANCO = re.compile(r"\w[^_]*_{3,}|_{3,}[^_]*\w")


class ErroNaLista(Exception):
    """O arquivo de cláusulas tem um erro. A mensagem explica onde."""


@dataclass
class ClausulaObrigatoria:
    nome: str
    situacao: str
    trecho: str = ""


def ler_lista(caminho=ARQUIVO):
    try:
        lista = json.loads(Path(caminho).read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as erro:
        raise ErroNaLista(
            f"Há um erro de digitação em {Path(caminho).name}, perto da linha {erro.lineno}. "
            "Confira se não falta ou sobra uma vírgula ou aspas."
        ) from erro
    except OSError as erro:
        raise ErroNaLista(f"Não encontrei o arquivo {Path(caminho).name}.") from erro
    _conferir_formato(lista, Path(caminho).name)
    return lista


def mudar_lista(escolhas, novas, caminho=ARQUIVO):
    """Grava as escolhas feitas na tela.

    escolhas: {"Aluguel": ["Objeto", "Foro"]}, só com os tipos que mudaram.
    novas: {"Seguro": ["seguro", "apólice"]}, as cláusulas criadas agora e as
    palavras que ajudam a encontrá-las.
    """
    lista = ler_lista(caminho)
    if not isinstance(escolhas, dict) or not isinstance(novas, dict):
        raise ErroNaLista("Não entendi as mudanças da lista. Recarregue a página.")
    for nome, palavras in novas.items():
        if not nome.strip() or nome == "Partes" or nome in lista["como_reconhecer"]:
            raise ErroNaLista(f'Já existe uma cláusula "{nome}".' if nome.strip() else "Escreva o nome da cláusula nova.")
        if not palavras or not _sao_textos(palavras):
            raise ErroNaLista(f'Escreva pelo menos uma palavra que ajude a encontrar a cláusula "{nome}".')
        lista["como_reconhecer"][nome] = {"titulo": palavras, "texto": palavras}
    for tipo, nomes in escolhas.items():
        if tipo not in lista["obrigatorias"]:
            raise ErroNaLista(f'Não conheço o tipo de contrato "{tipo}".')
        lista["obrigatorias"][tipo] = nomes
    _conferir_formato(lista, Path(caminho).name)

    # Grava primeiro em outro arquivo: se algo falhar no meio, a lista continua inteira.
    novo = Path(caminho).with_suffix(".novo")
    novo.write_text(_escrever_lista(lista), encoding="utf-8", newline="\n")
    novo.replace(caminho)
    return lista


def _escrever_lista(lista):
    """O texto do arquivo, com cada lista curta em uma linha só, para ser fácil de ler."""

    def juntar(achado):
        em_uma_linha = re.sub(r"(?<=\[)\n\s*|\n\s*(?=\]$)", "", achado[0])
        em_uma_linha = re.sub(r"\n\s*", " ", em_uma_linha)
        return em_uma_linha if len(em_uma_linha) <= 170 else achado[0]

    return re.sub(r"\[[^\[\]]*\]", juntar, json.dumps(lista, ensure_ascii=False, indent=2)) + "\n"


def _conferir_formato(lista, arquivo):
    if not isinstance(lista, dict) or "Outro" not in lista.get("obrigatorias", {}):
        raise ErroNaLista(f'Em {arquivo}, falta a parte "obrigatorias" com a lista "Outro".')
    for tipo, nomes in lista["obrigatorias"].items():
        if not _sao_textos(nomes):
            raise ErroNaLista(f'A lista "{tipo}" precisa ter os nomes das cláusulas entre colchetes: ["Objeto", "Foro"].')
        for nome in nomes:
            if nome != "Partes" and nome not in lista.get("como_reconhecer", {}):
                raise ErroNaLista(
                    f'A cláusula "{nome}", da lista "{tipo}", não está em "como_reconhecer". '
                    "Escreva lá as palavras que ajudam a encontrá-la."
                )
    for nome, palavras in lista.get("como_reconhecer", {}).items():
        buscas = [palavras[p] for p in ("titulo", "texto", "pista") if p in palavras] if isinstance(palavras, dict) else []
        if not any(buscas) or not all(_sao_textos(busca) for busca in buscas):
            raise ErroNaLista(
                f'Em "como_reconhecer", a cláusula "{nome}" está com o formato errado. '
                'Use listas sem textos vazios, como "titulo": ["foro"].'
            )


def _sao_textos(lista):
    return isinstance(lista, list) and all(isinstance(texto, str) and texto.strip() for texto in lista)


def conferir_clausulas(clausulas, tipo, partes, lista, provas=None):
    """Diz a situação de cada cláusula da lista.

    provas: trechos que as outras regras já encontraram. Se a multa foi
    encontrada, por exemplo, a cláusula "Multa" com certeza existe.
    """
    provas = provas or {}
    nomes = lista["obrigatorias"].get(tipo, lista["obrigatorias"]["Outro"])
    situacoes = []
    for nome in nomes:
        if nome == "Partes":
            situacoes.append(_conferir_partes(partes))
        elif provas.get(nome):
            situacoes.append(ClausulaObrigatoria(nome, ENCONTRADA, provas[nome]))
        else:
            situacoes.append(_conferir(nome, lista["como_reconhecer"][nome], clausulas))
    return situacoes


def _conferir_partes(partes):
    situacao = ENCONTRADA if len(partes) >= 2 else CONFIRA if partes else NAO_ENCONTRADA
    return ClausulaObrigatoria("Partes", situacao, "; ".join(f"{p.papel}: {p.nome}" for p in partes))


def _conferir(nome, palavras, clausulas):
    titulo, texto, pista = (_montar_busca(palavras.get(parte, [])) for parte in ("titulo", "texto", "pista"))
    duvida = ""
    for clausula in clausulas:
        if titulo and titulo.search(simplificar(clausula.titulo)):
            corpo = " ".join(clausula.paragrafos)
            if not corpo:
                duvida = duvida or f"{clausula.titulo}: só tem o título"
            elif any(EM_BRANCO.search(p) for p in clausula.paragrafos):
                duvida = duvida or f"{clausula.titulo}: {corpo}"
            else:
                return ClausulaObrigatoria(nome, ENCONTRADA, f"{clausula.titulo}: {corpo}")
    for busca, situacao in ((texto, ENCONTRADA), (None, None), (pista, CONFIRA)):
        if busca is None and duvida:
            break
        for clausula in clausulas:
            for frase in clausula.frases() if busca else []:
                if busca.search(simplificar(frase)):
                    return ClausulaObrigatoria(nome, situacao, frase)
    return ClausulaObrigatoria(nome, CONFIRA if duvida else NAO_ENCONTRADA, duvida)


def _montar_busca(frases):
    """Transforma a lista de palavras em uma busca que ignora acentos."""
    if not frases:
        return None
    return re.compile("|".join(rf"(?<!\w){re.escape(simplificar(frase))}(?!\w)" for frase in frases))
