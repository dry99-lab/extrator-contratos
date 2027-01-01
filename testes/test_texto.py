import unittest

from apoio import contrato
from regras.texto import ler_extenso, separar_frases


class NumeroPorExtenso(unittest.TestCase):
    def test_le_numeros_comuns_de_contrato(self):
        casos = {
            "doze": 12,
            "trinta": 30,
            "dois mil, trezentos e cinquenta": 2350,
            "cinquenta e sete mil e seiscentos": 57600,
            "cento e vinte mil": 120000,
            "mil novecentos e oitenta": 1980,
            "um milhão e duzentos mil": 1200000,
            "duas": 2,
        }
        for texto, numero in casos.items():
            with self.subTest(texto):
                self.assertEqual(ler_extenso(texto), numero)

    def test_devolve_nada_quando_nao_entende(self):
        for texto in ("", "e", "doze meses", "valor a combinar"):
            with self.subTest(texto):
                self.assertIsNone(ler_extenso(texto))


class Frases(unittest.TestCase):
    def test_nao_quebra_em_abreviacao(self):
        texto = "A Padaria Ltda. ME e o Sr. Caio assinam, conforme o art. 5. O prazo é de 12 meses."
        self.assertEqual(
            separar_frases(texto),
            ["A Padaria Ltda. ME e o Sr. Caio assinam, conforme o art. 5.", "O prazo é de 12 meses."],
        )

    def test_nao_quebra_dentro_de_valor(self):
        self.assertEqual(len(separar_frases("Pagará R$ 1.500,00 no dia 5.")), 1)

    def test_ponto_e_virgula_separa(self):
        self.assertEqual(separar_frases("pagar o aluguel; conservar o imóvel."), ["pagar o aluguel;", "conservar o imóvel."])


class Clausulas(unittest.TestCase):
    def titulos(self, texto):
        return [clausula.titulo for clausula in contrato(texto)]

    def test_reconhece_os_jeitos_comuns_de_escrever_o_titulo(self):
        for linha in (
            "CLÁUSULA PRIMEIRA – DO PRAZO",
            "Cláusula 1ª - Do prazo",
            "CLÁUSULA DÉCIMA SEGUNDA: DO PRAZO",
            "1. DO PRAZO",
            "1) Do prazo",
            "IV - PRAZO",
            "DO PRAZO",
            "Prazo",
        ):
            with self.subTest(linha):
                titulos = self.titulos(f"CONTRATO\n{linha}\nO prazo é de 12 meses.")
                self.assertEqual(len(titulos), 2)
                self.assertEqual(titulos[1].upper().removeprefix("DO "), "PRAZO")

    def test_titulo_e_texto_no_mesmo_paragrafo(self):
        abertura, clausula = contrato("CONTRATO\nCLÁUSULA PRIMEIRA – DO PRAZO. O prazo é de 12 meses.")
        self.assertEqual(clausula.titulo, "DO PRAZO")
        self.assertEqual(clausula.paragrafos, ["O prazo é de 12 meses."])

    def test_clausula_sem_titulo(self):
        abertura, clausula = contrato("CONTRATO\nCláusula segunda. O contrato vale por 12 meses.")
        self.assertEqual(clausula.titulo, "")
        self.assertEqual(clausula.paragrafos, ["O contrato vale por 12 meses."])

    def test_item_numerado_nao_e_titulo(self):
        clausulas = contrato("CONTRATO\n2. HONORÁRIOS\n2.1. O cliente pagará no dia 5.\n2.2. O atraso gera multa.")
        self.assertEqual([c.titulo for c in clausulas], ["", "HONORÁRIOS"])
        self.assertEqual(len(clausulas[1].paragrafos), 2)

    def test_nome_de_empresa_na_assinatura_nao_e_titulo(self):
        clausulas = contrato("CONTRATO\nDO FORO\nForo de Recife.\nCLÍNICA VIDA PLENA LTDA.\nMarina Lopes")
        self.assertEqual(len(clausulas), 2)


if __name__ == "__main__":
    unittest.main()
