"""Erros encontrados na revisão do código. Cada teste impede que um deles volte."""

import copy
import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from openpyxl import load_workbook

from apoio import contrato, ficha
from analises import fazer_analises
from planilha import montar_planilha
from regras.datas import achar_prazo
from regras.multas import achar_multas, texto_da_multa
from regras.obrigatorias import ErroNaLista, ler_lista
from regras.valores import achar_dinheiro


def prazo(texto):
    return achar_prazo(contrato("CONTRATO\nDO PRAZO\n" + texto))


def multas(texto):
    return achar_multas(contrato("CONTRATO\nDAS PENALIDADES\n" + texto))


class Valores(unittest.TestCase):
    def test_numero_misturado_com_palavra(self):
        casos = {
            "5 mil reais": 5000.0,
            "1,5 milhão de reais": 1500000.0,
            "5 mil e quinhentos reais": 5500.0,
            "5 (cinco) mil reais": 5000.0,
            "mil reais": 1000.0,
        }
        for texto, valor in casos.items():
            with self.subTest(texto):
                self.assertEqual([(d.valor, d.aviso) for d in achar_dinheiro(texto)], [(valor, "")])

    def test_mistura_estranha_vira_duvida(self):
        self.assertTrue(all(d.aviso for d in achar_dinheiro("1.5 milhão de reais")))


class Multas(unittest.TestCase):
    def test_porcentagem_com_ponto(self):
        self.assertEqual(multas("O atraso gera multa de 2.5% sobre o valor.")[0].valor, 2.5)

    def test_excecao_na_mesma_frase_nao_apaga_a_multa(self):
        rescisao = multas("Na rescisão antecipada, pagará multa de 3 aluguéis, ficando isenta da multa se for transferida.")[1]
        self.assertEqual((rescisao.valor, rescisao.unidade), (3, "aluguéis"))
        self.assertIn("não é cobrada", rescisao.aviso)

    def test_sem_multa_continua_sem_multa(self):
        rescisao = multas("A rescisão ocorrerá sem multa de 10%.")[1]
        self.assertIsNone(rescisao.valor)
        self.assertIn("não há", rescisao.aviso)

    def test_multa_por_dia(self):
        for frase, valor, unidade in (
            ("O atraso gera multa de 0,33% (trinta e três centésimos por cento) ao dia.", 0.33, "% ao dia"),
            ("O atraso gera multa diária de R$ 50,00.", 50.0, "R$ ao dia"),
            ("O atraso gera multa de R$ 50,00 por dia de atraso.", 50.0, "R$ ao dia"),
            ("O atraso gera multa de 2% e juros de 0,1% ao dia.", 2.0, "%"),
        ):
            with self.subTest(frase):
                atraso = multas(frase)[0]
                self.assertEqual((atraso.valor, atraso.unidade), (valor, unidade), atraso.aviso)
        self.assertEqual(texto_da_multa(0.33, "% ao dia"), "0,33% ao dia")
        self.assertEqual(texto_da_multa(50.0, "R$ ao dia"), "R$ 50,00 ao dia")

    def test_multa_por_dia_na_planilha(self):
        fichas = [ficha("a", multa_atraso=(0.33, "% ao dia")), ficha("b", multa_atraso=(50.0, "R$ ao dia"))]
        aba = load_workbook(io.BytesIO(montar_planilha(fichas, fazer_analises(fichas))))["Contratos"]
        self.assertAlmostEqual(aba["K2"].value, 0.0033)
        self.assertEqual(aba["K3"].value, 50.0)
        for celula in ("K2", "K3"):
            self.assertIn("ao dia", aba[celula].number_format)


class Prazo(unittest.TestCase):
    def test_indeterminado_so_depois_do_prazo(self):
        for frase in (
            "O prazo é de 12 meses, com início em 01/02/2026 e término em 01/02/2027. Findo o prazo, a locação continua por prazo indeterminado.",
            "O prazo é de 12 meses, a partir de 01/02/2026, prorrogando-se depois por prazo indeterminado.",
        ):
            with self.subTest(frase):
                self.assertEqual(prazo(frase)[1].valor, date(2027, 2, 1))

    def test_indeterminado_desde_o_inicio(self):
        fim = prazo("O contrato vale por prazo indeterminado, podendo ser encerrado em 30 dias.")[1]
        self.assertIsNone(fim.valor)
        self.assertIn("indeterminado", fim.aviso)

    def test_ano_com_dois_numeros(self):
        inicio, fim = prazo("Início em 01/02/26 e término em 01/02/27.")
        self.assertEqual((inicio.valor, fim.valor), (date(2026, 2, 1), date(2027, 2, 1)))

    def test_prazo_impossivel_e_so_uma_duvida(self):
        for tempo in ("9000 anos", "9999 meses"):
            fim = prazo(f"O prazo é de {tempo}, com início em 01/02/2026.")[1]
            self.assertIsNone(fim.valor)
            self.assertTrue(fim.duvida)


class ListaDeClausulas(unittest.TestCase):
    def test_formato_errado_explica_qual_clausula(self):
        certa = ler_lista()
        for errado in ("foro", {"texto": [""]}, {"texto": "foro"}, {"texto": [3]}, {}):
            lista = copy.deepcopy(certa)
            lista["como_reconhecer"]["Foro"] = errado
            with self.subTest(errado), tempfile.TemporaryDirectory() as pasta:
                caminho = Path(pasta) / "lista.json"
                caminho.write_text(json.dumps(lista), encoding="utf-8")
                with self.assertRaises(ErroNaLista) as erro:
                    ler_lista(caminho)
                self.assertIn("Foro", str(erro.exception))

    def test_lista_do_tipo_precisa_ser_lista(self):
        lista = ler_lista()
        lista["obrigatorias"]["Aluguel"] = "Foro"
        with tempfile.TemporaryDirectory() as pasta:
            caminho = Path(pasta) / "lista.json"
            caminho.write_text(json.dumps(lista), encoding="utf-8")
            with self.assertRaisesRegex(ErroNaLista, "Aluguel"):
                ler_lista(caminho)


if __name__ == "__main__":
    unittest.main()
