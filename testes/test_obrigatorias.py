import json
import tempfile
import unittest
from pathlib import Path

from apoio import PASTA, contrato
from regras.obrigatorias import (CONFIRA, ENCONTRADA, NAO_ENCONTRADA, ErroNaLista, conferir_clausulas, ler_lista, mudar_lista)

LISTA = {
    "obrigatorias": {"Aluguel": ["Foro", "Multa", "Objeto"], "Outro": ["Foro"]},
    "como_reconhecer": {
        "Foro": {"titulo": ["foro"], "texto": ["eleito o foro"], "pista": ["comarca"]},
        "Multa": {"titulo": ["multa"], "texto": ["multa de"], "pista": []},
        "Objeto": {"titulo": ["objeto"], "texto": ["tem por objeto"], "pista": ["prestará serviços"]},
    },
}


def situacoes(texto, tipo="Aluguel", lista=LISTA):
    return {c.nome: c.situacao for c in conferir_clausulas(contrato("CONTRATO\n" + texto), tipo, [], lista)}


class ClausulasQueFaltam(unittest.TestCase):
    def test_pelo_titulo(self):
        self.assertEqual(situacoes("DO FORO\nRecife/PE.")["Foro"], ENCONTRADA)

    def test_pelo_texto(self):
        self.assertEqual(situacoes("Fica eleito o foro de Recife.")["Foro"], ENCONTRADA)

    def test_so_uma_pista_pede_para_conferir(self):
        self.assertEqual(situacoes("Imóvel na comarca de Recife.")["Foro"], CONFIRA)

    def test_nao_encontrada(self):
        self.assertEqual(situacoes("Nada consta.")["Multa"], NAO_ENCONTRADA)

    def test_multas_de_transito_nao_contam(self):
        self.assertEqual(situacoes("Multas de trânsito são da VENDEDORA.")["Multa"], NAO_ENCONTRADA)

    def test_titulo_sem_texto_pede_para_conferir(self):
        self.assertEqual(situacoes("DO FORO\nDA MULTA\nMulta de 2%.")["Foro"], CONFIRA)

    def test_dado_ja_encontrado_prova_que_a_clausula_existe(self):
        clausulas = contrato("CONTRATO\nQuem atrasar paga 2% a mais.")
        provas = {"Multa": "Quem atrasar paga 2% a mais."}
        situacao = {c.nome: c for c in conferir_clausulas(clausulas, "Aluguel", [], LISTA, provas)}
        self.assertEqual(situacao["Multa"].situacao, ENCONTRADA)
        self.assertEqual(situacao["Multa"].trecho, provas["Multa"])

    def test_cada_tipo_tem_a_sua_lista(self):
        self.assertEqual(list(situacoes("Nada.", tipo="Outro")), ["Foro"])

    def test_tipo_desconhecido_usa_a_lista_outro(self):
        self.assertEqual(list(situacoes("Nada.", tipo=None)), ["Foro"])


class ArquivoDaLista(unittest.TestCase):
    def test_o_arquivo_do_projeto_esta_completo(self):
        lista = ler_lista()
        self.assertEqual(
            set(lista["obrigatorias"]),
            {"Aluguel", "Prestação de serviços", "Compra e venda", "Honorários", "Outro"},
        )

    def erro(self, texto):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = Path(pasta) / "lista.json"
            caminho.write_text(texto, encoding="utf-8")
            with self.assertRaises(ErroNaLista) as contexto:
                ler_lista(caminho)
        return str(contexto.exception)

    def test_erro_de_digitacao_diz_a_linha(self):
        self.assertIn("linha 2", self.erro('{\n "obrigatorias": {,}\n}'))

    def test_clausula_sem_explicacao_diz_o_nome(self):
        lista = {"obrigatorias": {"Outro": ["Sigilo"]}, "como_reconhecer": {}}
        self.assertIn("Sigilo", self.erro(json.dumps(lista)))


class MudarALista(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.caminho = Path(pasta.name) / "lista.json"
        self.caminho.write_text((PASTA / "clausulas_obrigatorias.json").read_text(encoding="utf-8"), encoding="utf-8")

    def test_grava_as_escolhas_e_mantem_o_resto(self):
        antes = ler_lista(self.caminho)
        mudar_lista({"Aluguel": ["Foro", "Seguro"]}, {"Seguro": ["seguro", "apólice"]}, self.caminho)
        depois = ler_lista(self.caminho)
        self.assertEqual(depois["obrigatorias"]["Aluguel"], ["Foro", "Seguro"])
        self.assertEqual(depois["como_reconhecer"]["Seguro"], {"titulo": ["seguro", "apólice"], "texto": ["seguro", "apólice"]})
        self.assertEqual(depois["obrigatorias"]["Honorários"], antes["obrigatorias"]["Honorários"])
        self.assertEqual(depois["leia_antes"], antes["leia_antes"])
        # O arquivo continua fácil de ler: cada lista curta em uma linha só.
        gravado = self.caminho.read_bytes().decode("utf-8")
        self.assertIn('"Aluguel": ["Foro", "Seguro"],\n', gravado)

    def test_escolha_errada_nao_estraga_o_arquivo(self):
        antes = self.caminho.read_bytes()
        for escolhas, novas in (
            ({"Aluguel": ["Não existe"]}, {}), ({"Aluguel": "Foro"}, {}), ({"Tipo novo": ["Foro"]}, {}),
            ({}, {"Seguro": []}), ({}, {"  ": ["a"]}), ({}, {"Foro": ["outra coisa"]}), ([], {}), ({}, []),
        ):  # fmt: skip
            with self.subTest(escolhas=escolhas, novas=novas):
                with self.assertRaises(ErroNaLista):
                    mudar_lista(escolhas, novas, self.caminho)
                self.assertEqual(self.caminho.read_bytes(), antes)

    def test_tipo_sem_nenhuma_clausula_obrigatoria(self):
        lista = {**LISTA, "obrigatorias": {"Aluguel": [], "Outro": ["Foro"]}}
        self.assertEqual(situacoes("DO OBJETO\nUma casa.", lista=lista), {})


if __name__ == "__main__":
    unittest.main()
