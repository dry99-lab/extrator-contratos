import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from apoio import PASTA
from extrator import analisar_arquivo, analisar_varios

CONTRATO = """CONTRATO DE LOCAÇÃO
LOCADOR: Bento Leal, CPF 111.111.111-11.
LOCATÁRIA: Lívia Amaral, CPF 222.222.222-22.
1. DO PRAZO
O prazo é de 12 meses, com início em 01/02/2026.
2. DO ALUGUEL
O aluguel mensal é de R$ 1.700,00 (mil e oitocentos reais), pago até o dia 5 de cada mês.
"""


class Extrator(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)

    def gravar(self, nome, texto):
        caminho = self.pasta / nome
        caminho.write_text(texto, encoding="utf-8")
        return caminho

    def test_junta_tudo_em_uma_ficha_que_vira_json(self):
        ficha = json.loads(json.dumps(analisar_arquivo(self.gravar("a.txt", CONTRATO))))
        self.assertEqual(ficha["arquivo"], "a.txt")
        self.assertEqual(ficha["tipo"]["valor"], "Aluguel")
        self.assertEqual(ficha["vencimento"]["valor"], "2027-02-01")
        self.assertTrue(ficha["vencimento"]["calculado"])
        self.assertEqual(ficha["partes"][1]["nome"], "Lívia Amaral")
        self.assertEqual(ficha["dia_pagamento"]["valor"], 5)

    def test_duvidas_vem_antes_das_ausencias(self):
        conferir = analisar_arquivo(self.gravar("a.txt", CONTRATO))["conferir"]
        self.assertTrue(conferir[0]["duvida"])
        self.assertIn("1.800,00", conferir[0]["motivo"])
        self.assertFalse(conferir[-1]["duvida"])

    def test_todo_dado_em_branco_tem_um_motivo(self):
        ficha = analisar_arquivo(self.gravar("a.txt", "CONTRATO\nNada aqui."))
        motivos = " ".join(item["motivo"] for item in ficha["conferir"])
        for assunto in ("tipo", "partes", "valor", "término", "dia do pagamento", "multa por atraso",
                        "multa por rescisão", "rescisão"):
            with self.subTest(assunto):
                self.assertIn(assunto, motivos)

    def test_arquivo_com_erro_nao_para_os_outros(self):
        bom = self.gravar("a.txt", CONTRATO)
        ruim = self.gravar("b.docx", "isto não é um Word")
        fichas = analisar_varios([ruim, bom])
        self.assertIn("Word", fichas[0]["erro"])
        self.assertTrue(fichas[0]["conferir"][0]["duvida"])
        self.assertEqual(fichas[1]["erro"], "")

    def test_erro_inesperado_tambem_nao_para_os_outros(self):
        bom = self.gravar("a.txt", CONTRATO)
        surpresa = mock.patch("extrator.achar_partes", side_effect=[ValueError("surpresa"), []])
        with surpresa, mock.patch("sys.stderr", io.StringIO()):
            fichas = analisar_varios([bom, bom])
        self.assertIn("não consegui analisar", fichas[0]["erro"].lower())
        self.assertEqual(fichas[1]["erro"], "")

    def test_pdf_so_com_imagem_explica(self):
        ficha = analisar_arquivo(PASTA / "exemplos" / "contratos" / "08-digitalizado.pdf")
        self.assertIn("imagem", ficha["erro"])


if __name__ == "__main__":
    unittest.main()
