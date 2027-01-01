import unittest
from datetime import date

from apoio import contrato
from regras.datas import achar_assinatura, achar_datas, achar_dia_do_pagamento, achar_prazo, somar


def prazo(texto, fim="Recife, 15 de maio de 2026."):
    return achar_prazo(contrato(f"CONTRATO\nDO PRAZO\n{texto}\nDO FORO\nForo de Recife.\n{fim}"))


class Datas(unittest.TestCase):
    def test_le_os_jeitos_de_escrever(self):
        for texto in ("01/08/2025", "1.8.2025", "01-08-2025", "1º de agosto de 2025", "1 de Agosto de 2025"):
            with self.subTest(texto):
                self.assertEqual([d.valor for d in achar_datas(texto)], [date(2025, 8, 1)])

    def test_ignora_data_que_nao_existe(self):
        self.assertEqual(achar_datas("31/02/2026"), [])

    def test_soma_como_o_codigo_civil(self):
        # Art. 132, § 3º: dia de igual número ou, se não existir, o dia seguinte.
        self.assertEqual(somar(date(2026, 5, 15), 12, "meses"), date(2027, 5, 15))
        self.assertEqual(somar(date(2026, 1, 31), 1, "meses"), date(2026, 3, 1))
        self.assertEqual(somar(date(2028, 2, 29), 1, "anos"), date(2029, 3, 1))
        self.assertEqual(somar(date(2026, 1, 10), 30, "dias"), date(2026, 2, 9))

    def test_data_da_assinatura(self):
        clausulas = contrato("CONTRATO\nDO FORO\nForo de Recife.\nRecife/PE, 3 de setembro de 2026.\nMarina Lopes")
        self.assertEqual(achar_assinatura(clausulas).valor, date(2026, 9, 3))


class Vencimento(unittest.TestCase):
    def test_data_escrita_no_contrato(self):
        inicio, vencimento = prazo("Prazo de 30 meses, com início em 01/02/2025 e término em 01/08/2027.")
        self.assertEqual((inicio.valor, vencimento.valor), (date(2025, 2, 1), date(2027, 8, 1)))
        self.assertFalse(vencimento.calculado)

    def test_calcula_a_partir_da_assinatura(self):
        inicio, vencimento = prazo("Vigorará por 12 (doze) meses, a contar da data de sua assinatura.")
        self.assertEqual((inicio.valor, vencimento.valor), (date(2026, 5, 15), date(2027, 5, 15)))
        self.assertTrue(vencimento.calculado)

    def test_calcula_a_partir_de_uma_data(self):
        _, vencimento = prazo("O prazo é de 5 (cinco) anos, contados a partir de 1º de agosto de 2025.")
        self.assertEqual(vencimento.valor, date(2030, 8, 1))

    def test_periodo_de_uma_data_a_outra(self):
        inicio, vencimento = prazo("Este contrato vigora de 01/03/2026 a 28/02/2027.")
        self.assertEqual((inicio.valor, vencimento.valor), (date(2026, 3, 1), date(2027, 2, 28)))

    def test_comeca_e_termina_fora_de_uma_clausula_de_prazo(self):
        clausulas = contrato(
            "CONTRATO\nCláusula 2 - O aluguel começa no dia 1º de novembro de 2026 e termina no dia 31 de outubro de 2028."
        )
        inicio, vencimento = achar_prazo(clausulas)
        self.assertEqual((inicio.valor, vencimento.valor), (date(2026, 11, 1), date(2028, 10, 31)))

    def test_prazo_sem_inicio_nao_e_adivinhado(self):
        _, vencimento = prazo("O prazo é de 12 (doze) meses.")
        self.assertIsNone(vencimento.valor)
        self.assertIn("12 meses", vencimento.aviso)

    def test_prazo_e_termino_que_nao_batem(self):
        _, vencimento = prazo("Prazo de 12 meses, com início em 01/01/2026 e término em 01/06/2026.")
        self.assertIsNone(vencimento.valor)
        self.assertIn("01/06/2026", vencimento.aviso)
        self.assertIn("01/01/2027", vencimento.aviso)

    def test_terminar_na_vespera_tambem_bate(self):
        _, vencimento = prazo("Prazo de 12 meses, com início em 01/01/2026 e término em 31/12/2026.")
        self.assertEqual(vencimento.valor, date(2026, 12, 31))

    def test_numero_e_extenso_do_prazo_que_nao_batem(self):
        _, vencimento = prazo("Prazo de 12 (dez) meses, a contar da assinatura.")
        self.assertIsNone(vencimento.valor)
        self.assertIn("extenso", vencimento.aviso)

    def test_prazo_indeterminado(self):
        _, vencimento = prazo("O contrato começa em 01/10/2026 e vale por prazo indeterminado.")
        self.assertIsNone(vencimento.valor)
        self.assertIn("indeterminado", vencimento.aviso)

    def test_prorrogacao_e_aviso_nao_sao_o_prazo(self):
        _, vencimento = prazo(
            "Vigorará por 12 meses, a contar da assinatura, prorrogável por mais 24 meses, "
            "salvo aviso com 30 dias de antecedência."
        )
        self.assertEqual(vencimento.valor, date(2027, 5, 15))

    def test_prazo_de_entrega_nao_e_prazo_do_contrato(self):
        clausulas = contrato(
            "CONTRATO\nDA ENTREGA\nO veículo será entregue no prazo de 2 dias.\nRecife, 3 de maio de 2026."
        )
        self.assertIsNone(achar_prazo(clausulas)[1].valor)


class DiaDoPagamento(unittest.TestCase):
    def dia(self, texto):
        return achar_dia_do_pagamento(contrato("CONTRATO\nDO PAGAMENTO\n" + texto)).valor

    def test_le_os_jeitos_de_escrever(self):
        casos = {
            "Pagará até o dia 5 (cinco) de cada mês.": 5,
            "Com vencimento todo dia 10 (dez).": 10,
            "Pagará até o dia 15 de cada mês, por boleto.": 15,
            "Pagará até o 5º (quinto) dia útil de cada mês.": "5º dia útil",
            "Pagará no quinto dia útil do mês.": "5º dia útil",
        }
        for texto, dia in casos.items():
            with self.subTest(texto):
                self.assertEqual(self.dia(texto), dia)

    def test_data_completa_nao_e_dia_do_pagamento(self):
        self.assertIsNone(self.dia("Pagará até o dia 10 de março de 2026."))


if __name__ == "__main__":
    unittest.main()
