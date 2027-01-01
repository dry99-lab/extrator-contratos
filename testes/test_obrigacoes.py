import unittest

from apoio import contrato
from regras.obrigacoes import NAO_ESTA_CLARO, achar_obrigacoes


def obrigacoes(texto):
    return [(o.parte, o.texto) for o in achar_obrigacoes(contrato("CONTRATO\n" + texto))]


class Obrigacoes(unittest.TestCase):
    def test_le_os_jeitos_de_escrever(self):
        for frase in (
            "A CONTRATADA deverá atender os chamados.",
            "A CONTRATADA obriga-se a manter sigilo.",
            "A CONTRATADA se compromete a manter sigilo.",
            "Compete à CONTRATADA recolher os impostos.",
            "É obrigação da CONTRATADA recolher os impostos.",
            "Os impostos são de responsabilidade da CONTRATADA.",
            "A CONTRATADA prestará os serviços na sede da CONTRATANTE.",
            "A CONTRATADA não poderá ceder este contrato.",
            "É vedado à CONTRATADA ceder este contrato.",
            "A CONTRATADA só poderá publicar as fotos com autorização.",
            "O relatório deverá ser entregue pela CONTRATADA.",
        ):
            with self.subTest(frase):
                self.assertEqual(obrigacoes(frase), [("CONTRATADA", frase)])

    def test_lista_depois_de_dois_pontos(self):
        self.assertEqual(
            obrigacoes("São obrigações do LOCATÁRIO:\na) pagar o aluguel;\nb) conservar o imóvel.\nO imóvel tem dois quartos."),
            [("LOCATÁRIO", "a) pagar o aluguel;"), ("LOCATÁRIO", "b) conservar o imóvel.")],
        )

    def test_ambas_as_partes(self):
        frase = "As partes comprometem-se a guardar sigilo."
        self.assertEqual(obrigacoes(frase), [("Ambas as partes", frase)])

    def test_sem_responsavel_claro(self):
        for frase in (
            "A devolução deverá ser comunicada por escrito.",
            "Não é permitido fazer obras sem autorização do locador.",
            "As fotos serão entregues em até 60 (sessenta) dias após o evento.",
        ):
            with self.subTest(frase):
                self.assertEqual(obrigacoes(frase), [(NAO_ESTA_CLARO, frase)])

    def test_direito_multa_e_possibilidade_nao_sao_obrigacao(self):
        for frase in (
            "A CONTRATADA terá direito a reajuste.",
            "A CONTRATANTE poderá visitar a obra.",
            "Em caso de mora, a CONTRATANTE pagará multa de 2%.",
            "O contrato será assinado em duas vias.",
        ):
            with self.subTest(frase):
                self.assertEqual(obrigacoes(frase), [])


if __name__ == "__main__":
    unittest.main()
