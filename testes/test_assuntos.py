"""Os assuntos da tela: cada um arruma os contratos em grupos e diz quais pedem atenção."""

import tempfile
import unittest
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from apoio import ficha
from analises import fazer_analises
from assuntos import papel_neutro
from extrator import analisar_varios
from gerar_carteira import gravar_carteira, sortear
from regras.obrigacoes import NAO_ESTA_CLARO, tem_prazo

HOJE = date(2026, 12, 31)


def assuntos(*fichas, tipo=""):
    return {a["id"]: a for a in fazer_analises(list(fichas), HOJE)["assuntos"][tipo]}


def grupos(modo):
    return {g["nome"]: g["numeros"] for g in modo["grupos"] if g["numeros"]}


def com_obrigacoes(nome, *obrigacoes, **campos):
    pronta = ficha(nome, **campos)
    pronta["obrigacoes"] = [{"parte": parte, "texto": texto} for parte, texto in obrigacoes]
    return pronta


class CadaAssunto(unittest.TestCase):
    def test_todos_os_contratos_aparecem_uma_vez_em_cada_assunto(self):
        fichas = [ficha("a", vencimento="2026-12-01"), ficha("b", erro="Não abriu"), ficha("c", faltam=["Foro"])]
        for nome, assunto in assuntos(*fichas).items():
            for modo in assunto["modos"]:
                with self.subTest(nome + modo["nome"]):
                    self.assertEqual(sorted(n for g in modo["grupos"] for n in g["numeros"]), [0, 1, 2])

    def test_vencimentos(self):
        assunto = assuntos(
            ficha("a", vencimento="2026-12-01"), ficha("b", vencimento="2027-02-10"), ficha("c", vencimento="2027-06-10"),
            ficha("d", vencimento="2030-06-10"), ficha("e"),
        )["vencimentos"]  # fmt: skip
        modo = assunto["modos"][0]
        self.assertEqual(grupos(modo), {"Já venceu": [0], "fev": [1], "jun": [2], "Depois": [3], "Sem data": [4]})
        self.assertEqual(assunto["alertas"], [0, 1])
        self.assertEqual(modo["frase"], "1 contrato já venceu e 1 vence nos próximos 60 dias.")

    def test_multas_separa_atraso_e_rescisao(self):
        fichas = [ficha(str(n), multa_atraso=(10.0, "%")) for n in range(5)]
        fichas += [ficha("alta", multa_atraso=(30.0, "%"), multa_rescisao=(3, "aluguéis")), ficha("nada")]
        atraso, rescisao = assuntos(*fichas)["multas"]["modos"]
        self.assertEqual(grupos(atraso), {"Sem multa": [6], "10%": [0, 1, 2, 3, 4], "30%": [5]})
        self.assertEqual(atraso["alertas"], [5])
        self.assertIn("1 contrato tem multa por atraso muito diferente", atraso["frase"])
        self.assertEqual(grupos(rescisao)["3 aluguéis"], [5])
        self.assertIn("poucos", rescisao["frase"])

    def test_obrigacoes(self):
        assunto = assuntos(
            com_obrigacoes("a", ("LOCATÁRIA", "A LOCATÁRIA deverá pagar."), ("LOCADOR", "Entregará em até 5 dias.")),
            com_obrigacoes("b", ("LOCATÁRIO", "O LOCATÁRIO deverá pagar."), (NAO_ESTA_CLARO, "Deverá ser feito.")),
            com_obrigacoes("c", ("LOCADOR", "O LOCADOR deverá pintar.")),
            com_obrigacoes("d"),
        )["obrigacoes"]
        modo = assunto["modos"][0]
        self.assertEqual(assunto["alertas"], [1])
        self.assertEqual(
            grupos(modo), {"Falta dizer quem": [1], "Com prazo": [0], "Sem prazo": [2], "Nenhuma": [3]}
        )
        quem = {item["nome"]: (item["valor"], item["numeros"]) for item in modo["fatos"]["itens"]}
        self.assertEqual(quem["Locador"], (2, [0, 2]))
        self.assertEqual(sum(valor for valor, _ in quem.values()), 5)
        self.assertIn("5 obrigações", modo["frase"])

    def test_rescisao(self):
        assunto = assuntos(
            ficha("a", rescisao="Pode sair.", aviso_previo=(30, "dias"), multa_rescisao=(3, "aluguéis")),
            ficha("b", rescisao="Pode sair.", aviso_previo=(30, "dias")), ficha("c", rescisao="Pode sair."), ficha("d"),
        )["rescisao"]  # fmt: skip
        modo = assunto["modos"][0]
        self.assertEqual(grupos(modo), {"Sem cláusula": [3], "Sem aviso escrito": [2], "30 dias": [0, 1]})
        self.assertEqual(assunto["alertas"], [3])
        self.assertEqual({i["nome"]: i["numeros"] for i in modo["fatos"]["itens"]},
                         {"Com multa para sair": [0], "Sem multa escrita": [1, 2], "Sem a cláusula": [3]})  # fmt: skip

    def test_valores_nao_mistura_mensal_com_total(self):
        duvidoso = ficha("c")
        duvidoso["valor_mensal"].update(aviso="O número e o extenso são diferentes", duvida=True)
        mensal, total = assuntos(
            ficha("a", valor_mensal=1500.0), ficha("b", valor_mensal=500.0, valor_total=6000.0), duvidoso
        )["valores"]["modos"]
        self.assertIn("R$ 2.000,00", mensal["frase"])
        self.assertIn("R$ 6.000,00", total["frase"])
        self.assertEqual(grupos(mensal), {"até R$ 1 mil": [1], "R$ 1 a 2 mil": [0], "Com dúvida": [2]})
        self.assertEqual(mensal["alertas"], [2])
        self.assertEqual(total["alertas"], [])

    def test_valor_no_limite_da_faixa(self):
        mensal = assuntos(ficha("a", valor_mensal=1000.0), ficha("b", valor_mensal=1000.01))["valores"]["modos"][0]
        self.assertEqual(grupos(mensal), {"até R$ 1 mil": [0], "R$ 1 a 2 mil": [1]})

    def test_clausulas(self):
        assunto = assuntos(ficha("a", faltam=["Foro"]), ficha("b", faltam=["Foro", "Multa"]), ficha("c"))["clausulas"]
        self.assertEqual(grupos(assunto["modos"][0]), {"Tem todas": [2], "Falta 1": [0], "Faltam 2": [1]})
        self.assertEqual(assunto["modos"][0]["fatos"]["itens"][0]["numeros"], [0, 1])
        self.assertEqual(assunto["modos"][0]["frase"], "2 de 3 contratos estão sem alguma cláusula da sua lista.")

    def test_resumo_leva_aos_outros_assuntos(self):
        resumo = assuntos(ficha("a", faltam=["Foro"]), ficha("b", erro="Não abriu"))["resumo"]
        self.assertEqual(resumo["alertas"], [1])
        self.assertEqual({i["ir"]: i["valor"] for i in resumo["modos"][0]["fatos"]["itens"]}["clausulas"], 1)

    def test_sem_nenhum_contrato_lido(self):
        for assunto in assuntos(ficha("a", erro="Não abriu")).values():
            self.assertTrue(all(modo["frase"] for modo in assunto["modos"]))

    def test_papel_no_masculino_e_no_feminino_contam_juntos(self):
        for a, b in (("LOCATÁRIA", "LOCATÁRIO"), ("CONTRATADAS", "CONTRATADO"), ("VENDEDORA", "VENDEDORES"),
                     ("CONTRATANTES", "CONTRATANTE")):  # fmt: skip
            self.assertEqual(papel_neutro(a), papel_neutro(b))
        self.assertNotEqual(papel_neutro("LOCADOR"), papel_neutro("LOCATÁRIO"))

    def test_prazo_da_obrigacao(self):
        for texto in ("Deverá entregar em até 15 (quinze) dias.", "Pagará no prazo de cinco dias.", "Entregará até 10/02/2027."):
            self.assertTrue(tem_prazo(texto), texto)
        for texto in ("Deverá manter o endereço atualizado.", "Deverá conservar 2 salas.", "Atenderá 3 dias por semana."):
            self.assertFalse(tem_prazo(texto), texto)


class CarteiraPorTipo(unittest.TestCase):
    """Confere os assuntos com os dados sorteados, sem passar pelas regras."""

    @classmethod
    def setUpClass(cls):
        cls.sorteados = sortear()
        with tempfile.TemporaryDirectory() as pasta:
            cls.fichas = analisar_varios(gravar_carteira(Path(pasta)))
        cls.analise = fazer_analises(cls.fichas, HOJE)

    def modo(self, assunto, numero=0, tipo=""):
        return next(a for a in self.analise["assuntos"][tipo] if a["id"] == assunto)["modos"][numero]

    def test_todas_as_obrigacoes_sorteadas_foram_encontradas(self):
        for sorteado, pronta in zip(self.sorteados, self.fichas):
            achadas = [(o["parte"], o["texto"]) for o in pronta["obrigacoes"]]
            for obrigacao in sorteado["obrigacoes"]:
                self.assertIn(obrigacao, achadas, sorteado["arquivo"])

    def test_obrigacoes_sem_dono(self):
        certos = [n for n, s in enumerate(self.sorteados) if NAO_ESTA_CLARO in [parte for parte, _ in s["obrigacoes"]]]
        self.assertTrue(0 < len(certos) < 30)
        self.assertEqual(self.modo("obrigacoes")["alertas"], certos)

    def test_aviso_previo(self):
        certos = Counter(f"{s['aviso']} dias" if s["aviso"] else "Sem cláusula" for s in self.sorteados)
        self.assertEqual({nome: len(n) for nome, n in grupos(self.modo("rescisao")).items()}, dict(certos))

    def test_vencimentos_em_60_dias(self):
        certos = [n for n, s in enumerate(self.sorteados) if s["vencimento"] and s["vencimento"] <= HOJE + timedelta(60)]
        self.assertEqual(self.modo("vencimentos")["alertas"], certos)

    def test_cada_tipo_mostra_so_os_contratos_dele(self):
        tipos = Counter(s["tipo"] for s in self.sorteados)
        self.assertEqual(set(self.analise["assuntos"]), {"", *tipos})
        for tipo, quantos in tipos.items():
            certos = [n for n, s in enumerate(self.sorteados) if s["tipo"] == tipo]
            for assunto in self.analise["assuntos"][tipo]:
                achados = sorted(n for g in assunto["modos"][0]["grupos"] for n in g["numeros"])
                self.assertEqual(achados, certos, f"{tipo}, {assunto['id']}")
            self.assertEqual(len(certos), quantos)

    def test_soma_mensal_por_tipo(self):
        for item in self.modo("valores")["fatos"]["itens"]:
            certo = sum(s["valor_mensal"] or 0 for s in self.sorteados if s["tipo"] == item["nome"])
            self.assertAlmostEqual(item["valor"], certo, 2)


if __name__ == "__main__":
    unittest.main()
