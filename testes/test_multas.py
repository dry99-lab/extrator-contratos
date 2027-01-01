import unittest

from apoio import contrato
from regras.multas import achar_multas, texto_da_multa


def multas(texto):
    return achar_multas(contrato("CONTRATO\n" + texto))


class Multas(unittest.TestCase):
    def conferir(self, achado, valor, unidade):
        self.assertEqual((achado.valor, achado.unidade), (valor, unidade), achado.aviso)

    def test_atraso_em_porcentagem_sem_confundir_com_juros(self):
        atraso, rescisao = multas("O atraso gera multa de 10% (dez por cento) e juros de 1% ao mês.")
        self.conferir(atraso, 10.0, "%")
        self.assertIsNone(rescisao.valor)

    def test_porcentagem_antes_da_palavra_multa(self):
        self.conferir(multas("Em caso de atraso, serão cobrados 2% (dois por cento) de multa e juros de 1%.")[0], 2.0, "%")

    def test_juros_antes_da_multa(self):
        self.conferir(multas("Em caso de mora, haverá juros de 1% ao mês e multa de 2%.")[0], 2.0, "%")

    def test_atraso_sem_a_palavra_atraso(self):
        for frase in (
            "Não pagando no vencimento, os CONTRATANTES ficam sujeitos à multa de 2%.",
            "Se a parcela não for paga no dia certo, haverá multa de 2%.",
        ):
            with self.subTest(frase):
                self.conferir(multas(frase)[0], 2.0, "%")

    def test_cancelamento_e_rescisao(self):
        self.conferir(multas("Se cancelar o serviço, pagará multa de 20% do preço.")[1], 20.0, "%")

    def test_escreve_no_singular(self):
        self.assertEqual(texto_da_multa(1, "aluguéis"), "1 aluguel")
        self.assertEqual(texto_da_multa(3, "aluguéis"), "3 aluguéis")
        self.assertEqual(texto_da_multa(1, "parcelas"), "1 parcela")

    def test_rescisao_em_alugueis(self):
        atraso, rescisao = multas("DA RESCISÃO\nA devolução antecipada gera multa de 3 (três) aluguéis, proporcional ao tempo.")
        self.conferir(rescisao, 3, "aluguéis")
        self.assertIn("proporcional", rescisao.aviso)
        self.assertIsNone(atraso.valor)

    def test_rescisao_em_reais(self):
        self.conferir(multas("A rescisão antecipada obriga ao pagamento de multa de R$ 20.000,00.")[1], 20000.0, "R$")

    def test_as_duas_na_mesma_clausula(self):
        atraso, rescisao = multas(
            "DAS PENALIDADES\nO atraso no pagamento gera multa de 2%.\nA rescisão sem motivo gera multa de 10% do valor."
        )
        self.conferir(atraso, 2.0, "%")
        self.conferir(rescisao, 10.0, "%")

    def test_contrato_diz_que_nao_ha_multa(self):
        _, rescisao = multas("Qualquer das partes pode rescindir, sem multa, com aviso de 30 dias.")
        self.assertIsNone(rescisao.valor)
        self.assertIn("não há multa", rescisao.aviso)

    def test_multa_de_transito_nao_conta(self):
        atraso, rescisao = multas("Multas de trânsito em atraso são da VENDEDORA.")
        self.assertEqual((atraso.valor, rescisao.valor), (None, None))
        self.assertIn("Não encontrei", atraso.aviso)

    def test_duas_multas_diferentes_de_atraso(self):
        atraso, _ = multas("O atraso gera multa de 2%.\nEm caso de mora, a multa será de 10%.")
        self.assertIsNone(atraso.valor)
        self.assertIn("2%", atraso.aviso)
        self.assertIn("10%", atraso.aviso)

    def test_numero_e_extenso_que_nao_batem(self):
        atraso, _ = multas("O atraso gera multa de 2% (dez por cento).")
        self.assertIsNone(atraso.valor)
        self.assertIn("extenso", atraso.aviso)

    def test_multa_sem_dizer_de_que_so_avisa(self):
        atraso, rescisao = multas("O descumprimento de qualquer cláusula gera multa de 5%.")
        self.assertEqual((atraso.valor, rescisao.valor), (None, None))
        self.assertIn("5%", atraso.aviso + rescisao.aviso)


if __name__ == "__main__":
    unittest.main()
