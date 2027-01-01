import unittest

from apoio import contrato
from regras.rescisao import achar_rescisao


def rescisao(texto):
    return achar_rescisao(contrato("CONTRATO\n" + texto))


class Rescisao(unittest.TestCase):
    def test_clausula_com_titulo(self):
        clausula, aviso = rescisao(
            "DA RESCISÃO\nQualquer das partes poderá rescindir este contrato.\nO aviso prévio é de 60 (sessenta) dias.\nDO FORO\nRecife."
        )
        self.assertIn("poderá rescindir", clausula.trecho)
        self.assertNotIn("Recife", clausula.trecho)
        self.assertEqual(aviso.valor, 60)

    def test_clausula_sem_titulo(self):
        clausula, aviso = rescisao(
            "Cláusula sétima. As partes podem rescindir o contrato, avisando com 15 dias de antecedência."
        )
        self.assertIn("rescindir", clausula.trecho)
        self.assertEqual(aviso.valor, 15)

    def test_outro_prazo_nao_e_aviso_previo(self):
        _, aviso = rescisao("DA RESCISÃO\nA rescisão obriga a devolver os documentos em 10 dias.")
        self.assertIsNone(aviso.valor)

    def test_aviso_de_vistoria_nao_conta(self):
        _, aviso = rescisao("DA VISTORIA\nA vistoria exige aviso com 2 dias de antecedência.")
        self.assertIsNone(aviso.valor)

    def test_dois_avisos_diferentes(self):
        _, aviso = rescisao(
            "DA RESCISÃO\nA LOCADORA avisará com 90 dias de antecedência.\nO LOCATÁRIO avisará com 30 dias de antecedência."
        )
        self.assertIsNone(aviso.valor)
        self.assertIn("90", aviso.aviso)
        self.assertIn("30", aviso.aviso)

    def test_numero_e_extenso_que_nao_batem(self):
        _, aviso = rescisao("DA RESCISÃO\nA rescisão exige aviso prévio de 30 (sessenta) dias.")
        self.assertIsNone(aviso.valor)
        self.assertIn("extenso", aviso.aviso)

    def test_outras_palavras_para_rescisao(self):
        for texto in (
            "Cláusula 8 - Quem quiser sair antes do prazo avisa com 30 dias de antecedência.",
            "DO CANCELAMENTO\nO cancelamento exige aviso com 30 dias de antecedência.",
            "Quem desistir do negócio deve avisar com 30 dias de antecedência.",
        ):
            with self.subTest(texto):
                clausula, aviso = rescisao(texto)
                self.assertTrue(clausula.valor)
                self.assertEqual(aviso.valor, 30)

    def test_sem_rescisao(self):
        clausula, _ = rescisao("DO FORO\nRecife.")
        self.assertEqual(clausula.trecho, "")
        self.assertIn("Não encontrei", clausula.aviso)


if __name__ == "__main__":
    unittest.main()
