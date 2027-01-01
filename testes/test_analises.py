import json
import tempfile
import unittest
from collections import Counter, defaultdict
from datetime import date, timedelta

from apoio import ficha
from analises import fazer_analises

HOJE = date(2026, 12, 31)


def analisar(*fichas):
    return fazer_analises(list(fichas), HOJE)


class Vencimentos(unittest.TestCase):
    def test_separa_por_dias_que_faltam(self):
        datas = ["2026-12-30", "2026-12-31", "2027-01-30", "2027-01-31", "2027-03-01", "2027-03-31", "2027-04-01", None]
        analise = analisar(*(ficha(f"{n}.txt", vencimento=data) for n, data in enumerate(datas)))
        self.assertEqual(
            [contrato["situacao"] for contrato in analise["contratos"]],
            ["vencido", "até 30 dias", "até 30 dias", "31 a 60 dias", "31 a 60 dias", "61 a 90 dias",
             "mais de 90 dias", "sem data"],
        )
        self.assertEqual(analise["contratos"][1]["dias"], 0)

    def test_doze_meses_com_zeros_e_o_que_ficou_de_fora(self):
        analise = analisar(
            ficha("a", vencimento="2027-01-10"), ficha("b", vencimento="2027-01-20"),
            ficha("c", vencimento="2026-12-31"), ficha("d", vencimento="2028-05-01"),
            ficha("e", vencimento="2026-12-01"), ficha("f"), ficha("g", erro="Não abriu"),
        )["vencimentos"]
        self.assertEqual(len(analise["meses"]), 12)
        self.assertEqual(analise["meses"][0], {"mes": "2026-12", "contratos": 1})
        self.assertEqual(analise["meses"][1], {"mes": "2027-01", "contratos": 2})
        self.assertEqual(analise["meses"][2]["contratos"], 0)
        self.assertEqual((analise["depois"], analise["vencidos"], analise["sem_data"]), (1, 1, 1))


class Valores(unittest.TestCase):
    def test_nao_mistura_mensal_com_total(self):
        linhas = analisar(
            ficha("a", valor_mensal=1000.0), ficha("b", valor_mensal=500.5),
            ficha("c", tipo="Honorários", valor_total=6000.0, valor_mensal=600.0), ficha("d"),
        )["valores"]
        aluguel, honorarios = linhas
        self.assertEqual(aluguel["tipo"], "Aluguel")
        self.assertEqual((aluguel["soma_mensal"], aluguel["com_mensal"]), (1500.5, 2))
        self.assertEqual((aluguel["soma_total"], aluguel["com_total"], aluguel["contratos"]), (0.0, 0, 3))
        self.assertEqual((honorarios["soma_total"], honorarios["soma_mensal"]), (6000.0, 600.0))


class Multas(unittest.TestCase):
    def linha(self, *multas, tipo="Aluguel"):
        fichas = [ficha(f"{n}.txt", tipo=tipo, multa_atraso=multa) for n, multa in enumerate(multas)]
        return next(m for m in analisar(*fichas)["multas"] if m["campo"] == "multa_atraso")

    def test_mostra_a_mais_comum_e_as_muito_diferentes(self):
        dez = (10.0, "%")
        linha = self.linha(dez, dez, dez, (20.0, "%"), (12.0, "%"), (5.0, "%"), None)
        self.assertEqual((linha["valor"], linha["unidade"], linha["iguais"], linha["com_multa"]), (10.0, "%", 3, 6))
        self.assertEqual([fora["arquivo"] for fora in linha["diferentes"]], ["3.txt", "5.txt"])
        self.assertEqual(linha["sem_multa"], 1)

    def test_com_menos_de_cinco_nao_compara(self):
        linha = self.linha((10.0, "%"), (10.0, "%"), (10.0, "%"), (50.0, "%"))
        self.assertEqual(linha["diferentes"], [])
        self.assertIn("pelo menos 5", linha["motivo"])

    def test_empate_nao_tem_mais_comum(self):
        linha = self.linha(*[(2.0, "%")] * 3, *[(10.0, "%")] * 3)
        self.assertIsNone(linha["valor"])
        self.assertEqual(linha["diferentes"], [])
        self.assertIn("empate", linha["motivo"])

    def test_nao_compara_porcentagem_com_reais(self):
        linha = self.linha(*[(10.0, "%")] * 5, (500.0, "R$"))
        self.assertEqual(linha["diferentes"], [])
        self.assertEqual(linha["outra_unidade"], 1)


class Clausulas(unittest.TestCase):
    def test_conta_as_que_mais_faltam(self):
        linhas = analisar(
            ficha("a", faltam=["Foro"]), ficha("b", faltam=["Foro", "Multa"]), ficha("c", erro="Não abriu")
        )["clausulas"]
        self.assertEqual([(c["nome"], c["faltam"], c["contratos"]) for c in linhas], [("Foro", 2, 2), ("Multa", 1, 2)])


class OlharPrimeiro(unittest.TestCase):
    def test_diz_o_motivo_e_ordena_pelo_mais_urgente(self):
        lista = analisar(
            ficha("vencido", vencimento="2026-10-01"),
            ficha("tranquilo", vencimento="2028-01-01"),
            ficha("duvida", duvida="O número e o extenso são diferentes"),
            ficha("vence logo", vencimento="2027-01-10"),
            ficha("sem clausulas", faltam=["Foro", "Multa", "Rescisão"]),
            ficha("erro", erro="Não abriu"),
        )["olhar_primeiro"]
        self.assertEqual(
            [item["arquivo"] for item in lista], ["erro", "vence logo", "duvida", "sem clausulas", "vencido"]
        )
        self.assertIn("10/01/2027", lista[1]["motivos"][0])
        self.assertIn("10 dias", lista[1]["motivos"][0])
        self.assertIn("Foro", lista[3]["motivos"][0])

    def test_datas_perto_de_hoje_vem_antes(self):
        """Quem acabou de vencer pede atenção agora; quem venceu há muito tempo pode esperar."""
        lista = analisar(
            ficha("venceu faz tempo", vencimento="2024-05-01"),
            ficha("vence em 45 dias", vencimento="2027-02-14"),
            ficha("duvida", duvida="Dois valores diferentes"),
            ficha("venceu há 17 dias", vencimento="2026-12-14"),
            ficha("vence em 80 dias", vencimento="2027-03-21"),
            ficha("vence em 5 dias", vencimento="2027-01-05"),
        )["olhar_primeiro"]
        self.assertEqual(
            [item["arquivo"] for item in lista],
            ["vence em 5 dias", "venceu há 17 dias", "duvida", "vence em 45 dias", "venceu faz tempo"],
        )
        self.assertIn("45 dias", lista[3]["motivos"][0])

    def test_motivo_nao_termina_com_ponto(self):
        """A tela e a planilha juntam os motivos com ponto: um ponto a mais ficaria dobrado."""
        lista = analisar(ficha("erro", erro="Não encontrei nenhum texto."))["olhar_primeiro"]
        self.assertEqual(lista[0]["motivos"], ["Não encontrei nenhum texto"])

    def test_multa_diferente_entra_na_lista(self):
        iguais = [ficha(f"{n}", multa_rescisao=(3, "aluguéis")) for n in range(5)]
        lista = analisar(*iguais, ficha("alta", multa_rescisao=(12, "aluguéis")))["olhar_primeiro"]
        self.assertEqual([item["arquivo"] for item in lista], ["alta"])
        self.assertIn("12 aluguéis", lista[0]["motivos"][0])
        self.assertIn("3 aluguéis", lista[0]["motivos"][0])


class Geral(unittest.TestCase):
    def test_vira_json_e_aceita_lista_so_com_erro(self):
        json.dumps(analisar(ficha("a", erro="Não abriu")), allow_nan=False)
        json.dumps(analisar(), allow_nan=False)

    def test_numeros_principais(self):
        numeros = analisar(
            ficha("a", vencimento="2026-01-01"), ficha("b", vencimento="2027-01-05", duvida="Confira"),
            ficha("c", erro="Não abriu"), ficha("d", faltam=["Foro"]),
        )["numeros"]
        self.assertEqual(
            numeros,
            {"contratos": 4, "lidos": 3, "vencidos": 1, "vencem_em_90": 1, "com_duvida": 2, "sem_clausula": 1},
        )


class CarteiraInventada(unittest.TestCase):
    """Confere o painel por outro caminho: soma os dados sorteados, sem passar
    pelos contratos, pelas regras nem pelo pandas."""

    @classmethod
    def setUpClass(cls):
        from pathlib import Path

        from extrator import analisar_varios
        from gerar_carteira import gravar_carteira, sortear

        cls.sorteados = sortear()
        with tempfile.TemporaryDirectory() as pasta:
            caminhos = gravar_carteira(Path(pasta))
            cls.fichas = analisar_varios(caminhos)
        cls.analise = fazer_analises(cls.fichas, HOJE)

    def test_sao_sempre_os_mesmos(self):
        from gerar_carteira import sortear

        self.assertEqual(len(self.sorteados), 60)
        self.assertEqual(self.sorteados, sortear())

    def test_ninguem_assina_no_futuro(self):
        # O primeiro uso do projeto foi em 31/12/2026.
        self.assertLessEqual(max(s["assinatura"] for s in self.sorteados), HOJE)

    def test_documentos_sao_falsos(self):
        from gerar_carteira import documento_valido

        self.assertTrue(documento_valido("529.982.247-25"))  # exemplo conhecido, para provar que a conta funciona
        for sorteado in self.sorteados:
            for _, _, documento in sorteado["partes"]:
                self.assertFalse(documento_valido(documento), documento)

    def test_valores_por_tipo(self):
        somas = defaultdict(lambda: [0, 0.0, 0.0])
        for s in self.sorteados:
            somas[s["tipo"]][0] += 1
            somas[s["tipo"]][1] += s["valor_total"] or 0
            somas[s["tipo"]][2] += s["valor_mensal"] or 0
        for linha in self.analise["valores"]:
            with self.subTest(linha["tipo"]):
                certo = somas.pop(linha["tipo"])
                self.assertEqual(linha["contratos"], certo[0])
                self.assertAlmostEqual(linha["soma_total"], certo[1], 2)
                self.assertAlmostEqual(linha["soma_mensal"], certo[2], 2)
        self.assertEqual(dict(somas), {})

    def test_vencimentos(self):
        datas = [s["vencimento"] for s in self.sorteados if s["vencimento"]]
        self.assertEqual(self.analise["numeros"]["vencidos"], sum(d < HOJE for d in datas))
        self.assertEqual(
            self.analise["numeros"]["vencem_em_90"], sum(HOJE <= d <= HOJE + timedelta(days=90) for d in datas)
        )
        por_mes = Counter(f"{d:%Y-%m}" for d in datas if d >= HOJE)
        for mes in self.analise["vencimentos"]["meses"]:
            self.assertEqual(mes["contratos"], por_mes[mes["mes"]], mes["mes"])

    def test_multas_mais_comuns(self):
        for linha in self.analise["multas"]:
            multas = Counter(
                s[linha["campo"]] for s in self.sorteados if s["tipo"] == linha["tipo"] and s[linha["campo"]]
            )
            with self.subTest(linha["tipo"] + linha["campo"]):
                self.assertEqual(linha["com_multa"], sum(multas.values()))
                if linha["valor"] is not None:
                    self.assertEqual((linha["valor"], linha["unidade"]), multas.most_common(1)[0][0])

    def test_clausulas_que_faltam(self):
        certas = Counter(nome for s in self.sorteados for nome in s["faltam"])
        self.assertEqual({c["nome"]: c["faltam"] for c in self.analise["clausulas"]}, dict(certas))


if __name__ == "__main__":
    unittest.main()
