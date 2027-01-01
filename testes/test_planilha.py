import io
import unittest
from datetime import date, datetime

from openpyxl import load_workbook

from apoio import ficha
from analises import fazer_analises
from planilha import montar_planilha

HOJE = date(2026, 12, 31)


def abrir(*fichas):
    return load_workbook(io.BytesIO(montar_planilha(list(fichas), fazer_analises(list(fichas), HOJE))))


def linha(aba, numero=2):
    """Devolve a linha como dicionário: nome da coluna -> célula."""
    return {cabecalho.value: celula for cabecalho, celula in zip(aba[1], aba[numero])}


class Planilha(unittest.TestCase):
    def test_tem_as_seis_abas(self):
        self.assertEqual(
            abrir(ficha()).sheetnames, ["Resumo", "Contratos", "Partes", "Obrigações", "Cláusulas", "Trechos"]
        )

    def test_numeros_e_datas_sao_de_verdade(self):
        contrato = linha(abrir(ficha(
            valor_mensal=2350.0, vencimento="2027-08-01", dia_pagamento=5,
            multa_atraso=(10.0, "%"), multa_rescisao=(3, "aluguéis"),
        ))["Contratos"])  # fmt: skip
        self.assertEqual(contrato["Valor mensal"].value, 2350.0)
        self.assertEqual(contrato["Vencimento"].value, datetime(2027, 8, 1))
        self.assertEqual(contrato["Vencimento"].number_format, "dd/mm/yyyy")
        self.assertEqual((contrato["Multa por atraso"].value, contrato["Multa por atraso"].number_format), (0.1, "0%"))
        self.assertEqual(contrato["Multa por rescisão"].value, 3)
        self.assertIn("aluguéis", contrato["Multa por rescisão"].number_format)
        self.assertEqual(contrato["Dia do pagamento"].value, 5)

    def test_dado_que_falta_fica_vazio_com_motivo(self):
        contrato = linha(abrir(ficha(duvida="O número e o extenso são diferentes"))["Contratos"])
        self.assertIsNone(contrato["Valor mensal"].value)
        self.assertIn("extenso", contrato["Conferir"].value)

    def test_arquivo_com_erro_aparece(self):
        contrato = linha(abrir(ficha("ruim.pdf", tipo=None, erro="É uma imagem"))["Contratos"])
        self.assertEqual(contrato["Arquivo"].value, "ruim.pdf")
        self.assertEqual(contrato["Situação"].value, "não foi lido")
        self.assertIn("imagem", contrato["Conferir"].value)

    def test_texto_do_contrato_nunca_vira_formula(self):
        perigoso = '=HYPERLINK("http://exemplo.invalid","clique")'
        suspeita = ficha(perigoso, duvida=perigoso)
        suspeita["partes"] = [{"papel": "LOCADOR", "nome": perigoso, "documento": "", "trecho": "", "aviso": ""}]
        suspeita["obrigacoes"] = [{"parte": "LOCADOR", "texto": perigoso}]
        suspeita["clausulas"] = [{"nome": "Foro", "situacao": "confira", "trecho": perigoso}]
        suspeita["valor_total"]["trecho"] = perigoso
        encontrados = 0
        for aba in abrir(suspeita):
            for celulas in aba.iter_rows():
                for celula in celulas:
                    self.assertNotEqual(celula.data_type, "f", f"{aba.title}!{celula.coordinate}")
                    encontrados += perigoso in str(celula.value)
        self.assertGreaterEqual(encontrados, 6)

    def test_aceita_caracteres_que_o_excel_recusa_e_texto_enorme(self):
        estranha = ficha(duvida="antes\x0bdepois")
        estranha["obrigacoes"] = [{"parte": "LOCADOR", "texto": "a" * 40_000}]
        pasta = abrir(estranha)
        self.assertEqual(linha(pasta["Contratos"])["Conferir"].value, "antes depois")
        self.assertLessEqual(len(linha(pasta["Obrigações"])["Obrigação"].value), 32_767)

    def test_filtro_e_cabecalho_fixo(self):
        for aba in abrir(ficha("a"), ficha("b")).worksheets[1:]:
            with self.subTest(aba.title):
                self.assertEqual(aba.freeze_panes, "B2")
                self.assertTrue(aba.auto_filter.ref)

    def test_destaca_vencidos_e_os_proximos_60_dias(self):
        aba = abrir(
            ficha("vencido", vencimento="2026-12-01"), ficha("perto", vencimento="2027-02-20"),
            ficha("longe", vencimento="2027-03-20"), ficha("falta", faltam=["Foro"]),
        )["Contratos"]  # fmt: skip
        cores = [linha(aba, n)["Situação"].fill.fgColor.rgb for n in range(2, 5)]
        self.assertEqual(len(set(cores)), 3)
        falta = linha(aba, 5)["Cláusulas que faltam"]
        self.assertEqual(falta.value, "Foro")
        self.assertNotEqual(falta.fill.fgColor.rgb, linha(aba, 2)["Cláusulas que faltam"].fill.fgColor.rgb)

    def test_resumo_diz_o_dia_e_os_numeros(self):
        aba = abrir(ficha("a", vencimento="2026-12-01"), ficha("b"))["Resumo"]
        textos = [str(c.value) for celulas in aba.iter_rows() for c in celulas if c.value is not None]
        self.assertTrue(any("31/12/2026" in texto for texto in textos))
        self.assertIn("Contratos vencidos", textos)


class ResumoDosAssuntos(unittest.TestCase):
    def test_mostra_obrigacoes_e_aviso_previo(self):
        uma = ficha("a", rescisao="Pode sair.", aviso_previo=(30, "dias"))
        uma["obrigacoes"] = [{"parte": "LOCADORA", "texto": "Deverá pintar."}, {"parte": "LOCADORA", "texto": "Deverá limpar."}]
        fichas = [uma, ficha("b")]
        arquivo = montar_planilha(fichas, fazer_analises(fichas))
        linhas = [linha[:3] for linha in load_workbook(io.BytesIO(arquivo))["Resumo"].iter_rows(values_only=True)]
        self.assertIn(("Locador", 2, 1), linhas)
        self.assertIn(("30 dias", 1, None), linhas)
        self.assertIn(("Sem cláusula", 1, None), linhas)


if __name__ == "__main__":
    unittest.main()
