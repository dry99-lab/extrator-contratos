import base64
import http.client
import io
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path

from openpyxl import load_workbook

import apoio  # noqa: F401  (ensina o Python a achar os arquivos do projeto)
from regras.obrigatorias import ARQUIVO, ler_lista
from servidor import criar_servidor

CONTRATO = """CONTRATO DE LOCAÇÃO
LOCADOR: Bento Leal, CPF 111.111.111-11.
LOCATÁRIA: Lívia </script><b>Amaral, CPF 222.222.222-22.
DO PRAZO
O prazo é de 12 meses, com início em 01/02/2026.
"""


def arquivo(nome, texto=CONTRATO):
    return {"nome": nome, "dados": base64.b64encode(texto.encode()).decode()}


class TesteDoServidor(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.resultados = Path(pasta.name) / "resultados"
        # Uma cópia da lista, para os testes não mudarem a lista de verdade.
        self.lista = Path(pasta.name) / "clausulas.json"
        self.lista.write_bytes(ARQUIVO.read_bytes())
        self.servidor = criar_servidor(self.resultados, lista=self.lista)
        threading.Thread(target=self.servidor.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)

    def pedir(self, metodo, caminho, dados=None, **trocar):
        cabecalhos = {"Host": self.servidor.site, "Cookie": f"chave={self.servidor.chave}", "X-Extrator": "1"}
        cabecalhos.update({nome.replace("_", "-"): valor for nome, valor in trocar.items()})
        conexao = http.client.HTTPConnection("127.0.0.1", self.servidor.server_port, timeout=20)
        self.addCleanup(conexao.close)
        corpo = None if dados is None else json.dumps(dados)
        conexao.request(metodo, caminho, corpo, {n: v for n, v in cabecalhos.items() if v is not None})
        resposta = conexao.getresponse()
        return resposta, resposta.read()

    def analisar(self, *arquivos):
        resposta, corpo = self.pedir("POST", "/analisar", {"arquivos": list(arquivos)})
        self.assertEqual(resposta.status, 200, corpo)
        return json.loads(corpo)["pagina"]


class Protecao(TesteDoServidor):
    def test_sem_a_chave_nao_mostra_nada(self):
        for cookie in (None, "chave=errada", "outra=1"):
            with self.subTest(cookie):
                self.assertEqual(self.pedir("GET", "/", Cookie=cookie)[0].status, 403)

    def test_a_chave_do_endereco_vira_cookie(self):
        caminho = self.servidor.endereco.split(self.servidor.site)[1]
        resposta, _ = self.pedir("GET", caminho, Cookie=None)
        self.assertEqual((resposta.status, resposta.headers["Location"]), (303, "/"))
        self.assertIn("HttpOnly", resposta.headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", resposta.headers["Set-Cookie"])

    def test_recusa_outro_endereco(self):
        self.assertEqual(self.pedir("GET", "/", Host="site-estranho.example")[0].status, 403)

    def test_recusa_pedido_de_outro_site(self):
        resposta, _ = self.pedir("POST", "/exemplos", {"quais": "teste"}, X_Extrator=None)
        self.assertEqual(resposta.status, 403)
        self.assertFalse(self.resultados.exists())

    def test_nao_abre_arquivo_de_outra_pasta(self):
        self.analisar(arquivo("a.txt"))
        (self.resultados.parent / "segredo.json").write_text("{}", encoding="utf-8")
        for nome in ("../segredo.json", "..%2Fsegredo.json", "..%5Csegredo.json", "nao-existe.json"):
            for tela in ("/analises/", "/planilha/"):
                with self.subTest(tela + nome):
                    self.assertEqual(self.pedir("GET", tela + nome)[0].status, 404)
            self.assertEqual(self.pedir("POST", "/apagar", {"nome": nome})[0].status, 404)

    def test_paginas_so_usam_o_que_vem_nelas(self):
        resposta, _ = self.pedir("GET", "/")
        self.assertIn("default-src 'none'", resposta.headers["Content-Security-Policy"])
        self.assertEqual(resposta.headers["Cache-Control"], "no-store")


class TelaNova(TesteDoServidor):
    def dados(self, pagina):
        corpo = self.pedir("GET", pagina)[1].decode()
        return json.loads(re.search(r'id="dados">(.*?)</script>', corpo, re.S)[1])

    def test_o_texto_do_contrato_vem_so_quando_pedem(self):
        pagina = self.analisar(arquivo("a.txt"), arquivo("b.txt"))
        self.assertNotIn("texto", self.dados(pagina)["fichas"][0])
        resposta, corpo = self.pedir("GET", pagina.replace("/analises/", "/texto/") + "/1")
        self.assertEqual(resposta.status, 200)
        self.assertEqual(json.loads(corpo)[0]["pedacos"][0][0], "CONTRATO DE LOCAÇÃO")

    def test_texto_que_nao_existe(self):
        pagina = self.analisar(arquivo("a.txt")).replace("/analises/", "/texto/")
        for fim in ("/1", "/-1", "/x", "", "/0/0"):
            with self.subTest(fim):
                self.assertEqual(self.pedir("GET", pagina + fim)[0].status, 404)
        self.assertEqual(self.pedir("GET", pagina + "/0", Cookie=None)[0].status, 403)

    def test_abre_analise_antiga_sem_texto(self):
        pagina = self.analisar(arquivo("a.txt"))
        salvo = next(self.resultados.iterdir())
        fichas = json.loads(salvo.read_text(encoding="utf-8"))
        del fichas[0]["texto"]
        salvo.write_text(json.dumps(fichas), encoding="utf-8")
        self.assertEqual(self.pedir("GET", pagina)[0].status, 200)
        resposta, corpo = self.pedir("GET", pagina.replace("/analises/", "/texto/") + "/0")
        self.assertEqual((resposta.status, json.loads(corpo)), (200, []))

    def test_mudar_a_lista_reconfere_a_analise_aberta(self):
        pagina = self.analisar(arquivo("a.txt"))
        nome = next(self.resultados.iterdir()).name
        hora = next(self.resultados.iterdir()).stat().st_mtime
        antes = [c["nome"] for c in self.dados(pagina)["fichas"][0]["clausulas"]]
        self.assertIn("Foro", antes)
        resposta, corpo = self.pedir(
            "POST", "/clausulas", {"obrigatorias": {"Aluguel": ["Prazo", "Seguro"]}, "novas": {"Seguro": ["seguro"]}, "analise": nome}
        )
        self.assertEqual(resposta.status, 200, corpo)
        self.assertEqual(json.loads(corpo), {"reconferidos": 1, "antigos": 0})
        self.assertEqual([c["nome"] for c in self.dados(pagina)["fichas"][0]["clausulas"]], ["Prazo", "Seguro"])
        self.assertEqual(ler_lista(self.lista)["obrigatorias"]["Aluguel"], ["Prazo", "Seguro"])
        self.assertAlmostEqual(next(self.resultados.iterdir()).stat().st_mtime, hora, 2)  # não muda a ordem do histórico

    def test_lista_de_clausulas_para_a_tela(self):
        resposta, corpo = self.pedir("GET", "/clausulas")
        self.assertEqual(resposta.status, 200)
        self.assertIn("Foro", json.loads(corpo)["nomes"])
        self.assertIn("Partes", json.loads(corpo)["nomes"])
        self.assertIn("Outro", json.loads(corpo)["obrigatorias"])

    def test_lista_errada_explica_e_nao_grava(self):
        antes = self.lista.read_bytes()
        for pedido in ({}, {"obrigatorias": {"Aluguel": ["Inventada"]}}, {"obrigatorias": {}, "analise": "../x.json"}):
            with self.subTest(pedido):
                resposta, corpo = self.pedir("POST", "/clausulas", pedido)
                self.assertIn(resposta.status, (400, 404))
                self.assertTrue(json.loads(corpo)["erro"])
                self.assertEqual(self.lista.read_bytes(), antes)
        self.assertEqual(self.pedir("POST", "/clausulas", {"obrigatorias": {}}, X_Extrator=None)[0].status, 403)

    def test_andamento(self):
        self.assertEqual(json.loads(self.pedir("GET", "/andamento")[1]), {"feitos": 0, "total": 0})
        self.analisar(arquivo("a.txt"), arquivo("b.txt"))
        self.assertEqual(json.loads(self.pedir("GET", "/andamento")[1]), {"feitos": 2, "total": 2})


class Uso(TesteDoServidor):
    def test_analisa_varios_e_mostra_o_painel(self):
        pagina = self.analisar(arquivo("a.txt"), arquivo("b.docx", "não é Word"))
        resposta, corpo = self.pedir("GET", pagina)
        self.assertEqual(resposta.status, 200)
        dados = json.loads(re.search(r'id="dados">(.*?)</script>', corpo.decode(), re.S)[1])
        self.assertEqual([f["arquivo"] for f in dados["fichas"]], ["a.txt", "b.docx"])
        self.assertEqual(dados["analise"]["numeros"]["lidos"], 1)

    def test_texto_do_contrato_nao_vira_codigo_na_pagina(self):
        _, corpo = self.pedir("GET", self.analisar(arquivo("a.txt")))
        self.assertNotIn("</script><b>", corpo.decode())
        self.assertIn("Amaral", corpo.decode())

    def test_dois_arquivos_com_o_mesmo_nome(self):
        _, corpo = self.pedir("GET", self.analisar(arquivo("a.txt"), arquivo("a.txt", "CONTRATO\nOutro.")))
        dados = json.loads(re.search(r'id="dados">(.*?)</script>', corpo.decode(), re.S)[1])
        self.assertEqual(len(dados["fichas"]), 2)
        self.assertNotEqual(dados["fichas"][0]["partes"], dados["fichas"][1]["partes"])

    def test_baixa_a_planilha(self):
        pagina = self.analisar(arquivo("a.txt"))
        resposta, corpo = self.pedir("GET", pagina.replace("/analises/", "/planilha/"))
        self.assertEqual(resposta.status, 200)
        self.assertIn("attachment", resposta.headers["Content-Disposition"])
        self.assertIn(".xlsx", resposta.headers["Content-Disposition"])
        self.assertEqual(load_workbook(io.BytesIO(corpo))["Contratos"]["A2"].value, "a.txt")

    def test_exemplos(self):
        for quais, quantos in (("teste", 12), ("carteira", 60)):
            with self.subTest(quais):
                resposta, corpo = self.pedir("POST", "/exemplos", {"quais": quais})
                self.assertEqual(resposta.status, 200, corpo)
                _, pagina = self.pedir("GET", json.loads(corpo)["pagina"])
                dados = json.loads(re.search(r'id="dados">(.*?)</script>', pagina.decode(), re.S)[1])
                self.assertEqual(len(dados["fichas"]), quantos)

    def test_historico_e_apagar(self):
        pagina = self.analisar(arquivo("meu contrato.txt"))
        self.assertIn("meu contrato.txt", self.pedir("GET", "/")[1].decode())
        nome = [p.name for p in self.resultados.iterdir()][0]
        self.assertEqual(self.pedir("POST", "/apagar", {"nome": nome})[0].status, 200)
        self.assertEqual(list(self.resultados.iterdir()), [])
        self.assertEqual(self.pedir("GET", pagina)[0].status, 404)

    def test_pedidos_errados_explicam(self):
        for caminho, dados in (
            ("/analisar", {"arquivos": []}),
            ("/analisar", {"arquivos": "a.txt"}),
            ("/analisar", {"arquivos": [{"nome": "a.txt", "dados": "###"}]}),
            ("/exemplos", {"quais": "outros"}),
            ("/analisar", ["lista"]),
        ):
            with self.subTest(dados):
                resposta, corpo = self.pedir("POST", caminho, dados)
                self.assertEqual(resposta.status, 400)
                self.assertTrue(json.loads(corpo)["erro"])

    def test_contratos_enviados_nao_ficam_guardados(self):
        self.analisar(arquivo("a.txt"))
        self.assertEqual([p.suffix for p in self.resultados.iterdir()], [".json"])


if __name__ == "__main__":
    unittest.main()
