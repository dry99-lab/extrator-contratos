"""O texto do contrato com os trechos marcados, para o leitor da tela."""

import copy
import tempfile
import unittest
from pathlib import Path

from apoio import PASTA
from extrator import analisar_arquivo, analisar_varios, reconferir
from gerar_carteira import gravar_carteira
from regras.obrigatorias import ler_lista

CONTRATO = """CONTRATO DE LOCAÇÃO
LOCADOR: Bento Leal, CPF 111.111.111-11.
LOCATÁRIA: Lia Amaral, CPF 222.222.222-22.
CLÁUSULA 1 - DO PRAZO: O prazo é de 12 meses, com início em 01/02/2026.
DO ALUGUEL
O aluguel mensal é de R$ 2.000,00. O atraso gera multa de 10%.
DO FORO
Fica eleito o foro de Recife."""


def analisar(texto):
    with tempfile.TemporaryDirectory() as pasta:
        caminho = Path(pasta) / "a.txt"
        caminho.write_text(texto, encoding="utf-8")
        return analisar_arquivo(caminho)


def marcados(ficha, dado):
    return [texto for p in ficha["texto"] for texto, dados in p["pedacos"] if dado in dados]


class TextoMarcado(unittest.TestCase):
    def test_marca_a_frase_de_onde_saiu_cada_dado(self):
        ficha = analisar(CONTRATO)
        self.assertEqual(marcados(ficha, "vencimento"), ["O prazo é de 12 meses, com início em 01/02/2026."])
        self.assertEqual(marcados(ficha, "valor_mensal"), ["O aluguel mensal é de R$ 2.000,00."])
        self.assertEqual(marcados(ficha, "multa_atraso"), ["O atraso gera multa de 10%."])
        self.assertEqual(marcados(ficha, "parte-1"), ["Lia Amaral, CPF 222.222.222-22."])
        foro = next(n for n, c in enumerate(ficha["clausulas"]) if c["nome"] == "Foro")
        self.assertEqual(marcados(ficha, f"clausula-{foro}"), ["Fica eleito o foro de Recife."])

    def test_mostra_quais_linhas_sao_titulo(self):
        titulos = ["".join(t for t, _ in p["pedacos"]) for p in analisar(CONTRATO)["texto"] if p["titulo"]]
        self.assertEqual(titulos, ["CONTRATO DE LOCAÇÃO", "DO ALUGUEL", "DO FORO"])

    def test_nenhuma_letra_do_contrato_se_perde(self):
        from leitura import TEXTO, ErroDeLeitura, ler_contrato

        with tempfile.TemporaryDirectory() as pasta:
            caminhos = [*gravar_carteira(Path(pasta)), *(PASTA / "exemplos" / "contratos").iterdir()]
            for caminho, ficha in zip(caminhos, analisar_varios(caminhos)):
                with self.subTest(caminho.name):
                    try:
                        original = ler_contrato(caminho)[TEXTO]
                    except ErroDeLeitura:
                        self.assertEqual(ficha["texto"], [])
                        continue
                    self.assertEqual(["".join(t for t, _ in p["pedacos"]) for p in ficha["texto"]], original)
                    # Todo dado com trecho tem de estar marcado em algum lugar.
                    for campo in ("valor_total", "valor_mensal", "vencimento", "multa_atraso", "multa_rescisao", "rescisao"):
                        if ficha[campo]["trecho"]:
                            self.assertTrue(marcados(ficha, campo), campo)
                    for tipo, lista in (("parte", ficha["partes"]), ("obrigacao", ficha["obrigacoes"])):
                        for n in range(len(lista)):
                            self.assertTrue(marcados(ficha, f"{tipo}-{n}"), f"{tipo}-{n}")

    def test_arquivo_que_nao_abre_fica_sem_texto(self):
        self.assertEqual(analisar("  \n ")["texto"], [])


class Reconferir(unittest.TestCase):
    def test_lista_nova_muda_so_as_clausulas(self):
        ficha = analisar(CONTRATO)
        antes = copy.deepcopy(ficha)
        lista = ler_lista()
        lista["obrigatorias"]["Aluguel"] = ["Foro", "Seguro"]
        lista["como_reconhecer"]["Seguro"] = {"titulo": ["seguro"]}
        reconferir(ficha, lista)
        self.assertEqual([(c["nome"], c["situacao"]) for c in ficha["clausulas"]],
                         [("Foro", "encontrada"), ("Seguro", "não encontrada")])  # fmt: skip
        self.assertEqual(marcados(ficha, "clausula-0"), ["Fica eleito o foro de Recife."])
        self.assertEqual({k: v for k, v in ficha.items() if k not in ("clausulas", "texto")},
                         {k: v for k, v in antes.items() if k not in ("clausulas", "texto")})  # fmt: skip

    def test_mesma_lista_nao_muda_nada(self):
        for caminho in sorted((PASTA / "exemplos" / "contratos").iterdir()):
            ficha = analisar_arquivo(caminho)
            antes = copy.deepcopy(ficha)
            reconferir(ficha, ler_lista())
            self.assertEqual(ficha, antes, caminho.name)

    def test_analise_antiga_sem_texto_fica_como_esta(self):
        ficha = analisar(CONTRATO)
        del ficha["texto"]
        antes = copy.deepcopy(ficha)
        reconferir(ficha, {"obrigatorias": {"Outro": []}, "como_reconhecer": {}})
        self.assertEqual(ficha, antes)


if __name__ == "__main__":
    unittest.main()
