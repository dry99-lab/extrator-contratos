import unittest

from apoio import contrato
from regras.partes import achar_partes, achar_tipo


def partes(texto):
    return [(p.papel, p.nome, p.documento) for p in achar_partes(contrato("CONTRATO\n" + texto))]


class Partes(unittest.TestCase):
    def test_papel_antes_do_nome(self):
        self.assertEqual(
            partes(
                "LOCADORA: Helena Prado, brasileira, RG nº 11.111.111-1, CPF nº 111.111.111-11, residente em Recife.\n"
                "LOCATÁRIO: Tiago Rocha, solteiro, inscrito no CPF sob o nº 222.222.222-22."
            ),
            [("LOCADORA", "Helena Prado", "111.111.111-11"), ("LOCATÁRIO", "Tiago Rocha", "222.222.222-22")],
        )

    def test_papel_depois_dos_dados(self):
        self.assertEqual(
            partes(
                "Pelo presente instrumento, de um lado, CLÍNICA VIDA LTDA., inscrita no CNPJ nº 11.111.111/1111-11, "
                "com sede em Goiânia/GO, doravante denominada simplesmente CONTRATANTE, e, de outro lado, "
                "BRILHO CERTO S.A., CNPJ 22.222.222/2222-22, doravante denominada CONTRATADA, têm justo o que segue:"
            ),
            [
                ("CONTRATANTE", "CLÍNICA VIDA LTDA.", "11.111.111/1111-11"),
                ("CONTRATADA", "BRILHO CERTO S.A.", "22.222.222/2222-22"),
            ],
        )

    def test_papel_entre_aspas(self):
        self.assertEqual(
            partes(
                "Por este instrumento, PORTO ALTO S.A., CNPJ nº 33.333.333/3333-33 (“LOCADORA”), e "
                "Ana Lima, CPF nº 444.444.444-44 (\"Locatária\"), contratam a locação."
            ),
            [("LOCADORA", "PORTO ALTO S.A.", "33.333.333/3333-33"), ("LOCATÁRIA", "Ana Lima", "444.444.444-44")],
        )

    def test_duas_pessoas_no_mesmo_papel(self):
        self.assertEqual(
            partes("LOCATÁRIOS: Ana Lima, solteira, CPF 111.111.111-11, e Bruno Reis, solteiro, CPF 222.222.222-22."),
            [("LOCATÁRIOS", "Ana Lima", "111.111.111-11"), ("LOCATÁRIOS", "Bruno Reis", "222.222.222-22")],
        )

    def test_quem_representa_a_empresa_nao_e_parte(self):
        self.assertEqual(
            partes(
                "CONTRATADA: Nuvem Sul Ltda., CNPJ 66.666.666/6666-66, neste ato representada por "
                "seu sócio, Rui Paz, CPF 777.777.777-77."
            ),
            [("CONTRATADA", "Nuvem Sul Ltda.", "66.666.666/6666-66")],
        )

    def test_cnpj_novo_com_letras(self):
        self.assertEqual(
            partes("CONTRATADA: Nuvem Sul Ltda., CNPJ nº 12.ABC.345/01DE-35."),
            [("CONTRATADA", "Nuvem Sul Ltda.", "12.ABC.345/01DE-35")],
        )

    def test_sem_cpf_deixa_em_branco_e_avisa(self):
        parte = achar_partes(contrato("CONTRATO\nVENDEDOR: Caio Nunes, brasileiro, residente em Olinda."))[0]
        self.assertEqual((parte.nome, parte.documento), ("Caio Nunes", ""))
        self.assertIn("CPF", parte.aviso)

    def test_papel_citado_nas_clausulas_nao_vira_parte(self):
        texto = "VENDEDOR: Caio Nunes, CPF 111.111.111-11.\nDO PREÇO\nCOMPRADOR: paga no ato."
        self.assertEqual(len(partes(texto)), 1)


class Tipo(unittest.TestCase):
    def test_le_o_titulo(self):
        casos = {
            "CONTRATO DE LOCAÇÃO RESIDENCIAL": "Aluguel",
            "CONTRATO DE PRESTAÇÃO DE SERVIÇOS": "Prestação de serviços",
            "CONTRATO DE PRESTAÇÃO DE SERVIÇOS ADVOCATÍCIOS": "Honorários",
            "INSTRUMENTO PARTICULAR DE COMPRA E VENDA": "Compra e venda",
        }
        for titulo, tipo in casos.items():
            with self.subTest(titulo):
                self.assertEqual(achar_tipo(contrato(titulo)).valor, tipo)

    def test_sem_titulo_claro_usa_os_papeis(self):
        self.assertEqual(achar_tipo(contrato("INSTRUMENTO PARTICULAR\nLOCADOR: Caio, CPF 1.")).valor, "Aluguel")

    def test_tipo_desconhecido_avisa(self):
        tipo = achar_tipo(contrato("CONTRATO DE COMODATO\nCOMODANTE: Caio."))
        self.assertIsNone(tipo.valor)
        self.assertIn("tipo", tipo.aviso)


if __name__ == "__main__":
    unittest.main()
