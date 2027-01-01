import unittest

from apoio import contrato
from regras.valores import achar_dinheiro, achar_valores


def valores(texto):
    return achar_valores(contrato("CONTRATO\nDO PREÇO\n" + texto))


class Dinheiro(unittest.TestCase):
    def numeros(self, texto):
        return [d.valor for d in achar_dinheiro(texto)]

    def test_le_os_jeitos_de_escrever(self):
        casos = {
            "R$ 2.350,00": 2350.0,
            "R$2350": 2350.0,
            "R$ 1.200.000,50": 1200000.5,
            "R$ 2,5 milhões": 2500000.0,
            "R$ 300 mil": 300000.0,
            "2.500,00 reais": 2500.0,
            "a quantia de dois mil e quinhentos reais": 2500.0,
        }
        for texto, numero in casos.items():
            with self.subTest(texto):
                self.assertEqual(self.numeros(texto), [numero])

    def test_nao_conta_duas_vezes_o_valor_por_extenso(self):
        self.assertEqual(self.numeros("R$ 2.500,00 (dois mil e quinhentos reais)"), [2500.0])

    def test_percebe_quando_o_extenso_nao_bate(self):
        bate, nao_bate = achar_dinheiro(
            "R$ 10,50 (dez reais e cinquenta centavos) e R$ 5.200,00 (cinco mil e quinhentos reais)"
        )
        self.assertEqual(bate.aviso, "")
        self.assertIn("5.200,00", nao_bate.aviso)
        self.assertIn("5.500,00", nao_bate.aviso)

    def test_avisa_do_formato_estranho(self):
        # "1500.00" pode ser mil e quinhentos ou cento e cinquenta mil.
        self.assertIn("formato", achar_dinheiro("R$ 1500.00")[0].aviso)


class ValorDoContrato(unittest.TestCase):
    def test_separa_total_de_mensal(self):
        total, mensal = valores("O valor global é de R$ 57.600,00, em 12 parcelas mensais de R$ 4.800,00.")
        self.assertEqual((total.valor, mensal.valor), (57600.0, 4800.0))
        self.assertIn("valor global", total.trecho)

    def test_mensal_escrito_depois_do_valor(self):
        total, mensal = valores("A CONTRATANTE pagará R$ 1.980,00 (mil novecentos e oitenta reais) por mês.")
        self.assertEqual((total.valor, mensal.valor), (None, 1980.0))

    def test_aluguel_e_mensal_mesmo_sem_a_palavra(self):
        self.assertEqual(valores("O aluguel é de R$ 900,00.")[1].valor, 900.0)

    def test_ignora_caucao_sinal_e_multa(self):
        total, mensal = valores(
            "Caução de R$ 3.000,00. Sinal de R$ 500,00. Multa mensal de R$ 50,00."
        )
        self.assertEqual((total.valor, mensal.valor), (None, None))

    def test_extenso_diferente_deixa_em_branco_e_avisa(self):
        _, mensal = valores("Aluguel mensal de R$ 5.200,00 (cinco mil e quinhentos reais).")
        self.assertIsNone(mensal.valor)
        self.assertIn("5.500,00", mensal.aviso)
        self.assertIn("5.200,00", mensal.trecho)

    def test_dois_valores_totais_deixa_em_branco_e_avisa(self):
        total, _ = valores("O preço total é de R$ 100,00.\nO valor total do contrato é de R$ 200,00.")
        self.assertIsNone(total.valor)
        self.assertIn("100,00", total.aviso)
        self.assertIn("200,00", total.aviso)

    def test_repetir_o_mesmo_valor_nao_gera_duvida(self):
        total, _ = valores("O preço total é de R$ 100,00.\nO valor total de R$ 100,00 é fixo.")
        self.assertEqual((total.valor, total.aviso), (100.0, ""))

    def test_nao_adivinha_se_e_total_ou_mensal(self):
        total, mensal = valores("A CONTRATANTE pagará R$ 800,00 à CONTRATADA.")
        self.assertEqual((total.valor, mensal.valor), (None, None))
        self.assertIn("800,00", total.aviso)

    def test_sem_nenhum_valor_explica(self):
        total, mensal = valores("O preço será combinado depois.")
        self.assertIn("Não encontrei", total.aviso)


if __name__ == "__main__":
    unittest.main()
