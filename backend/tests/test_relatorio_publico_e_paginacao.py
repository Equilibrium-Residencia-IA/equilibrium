"""B5.7 resposta pública do relatório; B5.5 paginação estável da projeção do worker."""

import hashlib
import os
import unittest
from datetime import date
from unittest.mock import patch

import chromadb
from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.bordas.broker.worker import LeituraInconsistente, processar_job
from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

AUTH = {"Authorization": "Bearer x"}
CORPO = {"inicio": "2026-01-01", "fim": "2026-01-31", "sintese": False}


def cliente(repo, **extra):
    app = criar_app(job_repo=repo, resolver=lambda _tk: t.Contexto("u1", "d1", "req-1"), **extra)
    return TestClient(app, raise_server_exceptions=False)


class TestRespostaPublica(unittest.TestCase):
    def setUp(self):
        self.repo = fakes.FakeJobRepo()
        self.http = cliente(self.repo)

    def criar(self, corpo=CORPO, chave="k1"):
        return self.http.post("/v1/relatorios", json=corpo, headers={**AUTH, "Idempotency-Key": chave})

    def test_json_publico_nao_expoe_job_nem_diario(self):
        rid = self.criar().json()["relatorio_id"]
        for corpo in (self.http.get(f"/v1/relatorios/{rid}", headers=AUTH).json(),
                      self.http.get("/v1/relatorios", headers=AUTH).json()["itens"][0]):
            self.assertNotIn("job_id", corpo)
            self.assertNotIn("diario_id", corpo)
            self.assertIn("codigo_erro", corpo)
            self.assertIsNone(corpo["codigo_erro"])

    def test_relatorio_que_falhou_traz_o_codigo_sanitizado(self):
        rid = self.criar().json()["relatorio_id"]
        from dataclasses import replace

        for chave, r in list(self.repo.relatorios.items()):
            if r.id == rid:
                self.repo.relatorios[chave] = replace(r, estado="falhou", codigo_erro="tentativas_esgotadas")
        corpo = self.http.get(f"/v1/relatorios/{rid}", headers=AUTH).json()
        self.assertEqual((corpo["estado"], corpo["codigo_erro"]), ("falhou", "tentativas_esgotadas"))

    def test_intervalo_acima_do_limite_e_422_com_codigo(self):
        r = self.criar({**CORPO, "inicio": "2025-01-01", "fim": "2026-01-31"})  # 396 dias
        self.assertEqual((r.status_code, r.json()["codigo"]), (422, "intervalo_excedido"), r.text)
        self.assertEqual(self.repo.relatorios, {})
        ok = self.criar({**CORPO, "inicio": "2025-01-01", "fim": "2025-12-31"}, "k2")  # 365 dias
        self.assertEqual(ok.status_code, 202, ok.text)

    def test_limite_e_configuravel(self):
        with patch.dict(os.environ, {"RELATORIO_MAX_DIAS": "10"}):
            r = self.criar({**CORPO, "fim": "2026-01-15"})
        self.assertEqual((r.status_code, r.json()["codigo"]), (422, "intervalo_excedido"))


def embed(textos):
    return [[b / 255 for b in hashlib.sha256(x.encode()).digest()[:8]] for x in textos]


def momento(i, dia, diario="d1"):
    return t.Momento(id=f"m{i:03d}", diario_id=diario, revisao=1, resumo=f"resumo {i}", trecho_original="x",
                     categoria="outro", envolve_conflito=False, data_do_acontecimento=date(2026, 1, dia),
                     data_do_registro=date(2026, 1, dia), dia_ordinal=date(2026, 1, dia).toordinal(),
                     estado_classificacao="sem_rotulo")


class TestPaginacaoEstavel(unittest.TestCase):
    def setUp(self):
        colecao = chromadb.EphemeralClient().get_or_create_collection(f"m{id(self)}", metadata={"hnsw:space": "cosine"})
        self.repo = MomentoRepoChroma(colecao=colecao, embed=embed)
        for i in range(1, 8):
            self.repo.criar(momento(i, 1 + i % 3))

    def paginas(self, tamanho):
        with patch.dict(os.environ, {"RELATORIO_PAGINA": str(tamanho)}):
            cursor, ids, n = None, [], 0
            while True:
                p = self.repo.projecao_worker("d1", date(2026, 1, 1), date(2026, 1, 31), cursor)
                ids += [i["id"] for i in p.itens]
                n += 1
                cursor = p.proximo_cursor
                if not cursor:
                    return ids, n

    def test_paginas_cobrem_tudo_sem_repetir_nem_perder(self):
        ids, n = self.paginas(3)
        self.assertEqual(n, 3)
        self.assertEqual(sorted(ids), [f"m{i:03d}" for i in range(1, 8)])
        self.assertEqual(len(ids), len(set(ids)))

    def test_ordem_estavel_por_data_e_id(self):
        ids, _ = self.paginas(2)
        todos, _ = self.paginas(100)
        self.assertEqual(ids, todos)

    def test_insercao_entre_paginas_nao_repete_nem_pula_o_que_ja_foi_lido(self):
        with patch.dict(os.environ, {"RELATORIO_PAGINA": "3"}):
            p1 = self.repo.projecao_worker("d1", date(2026, 1, 1), date(2026, 1, 31), None)
            self.repo.criar(momento(99, 1))  # entra no começo da ordem, antes do cursor
            lidos = [i["id"] for i in p1.itens]
            cursor = p1.proximo_cursor
            while cursor:
                p = self.repo.projecao_worker("d1", date(2026, 1, 1), date(2026, 1, 31), cursor)
                lidos += [i["id"] for i in p.itens]
                cursor = p.proximo_cursor
        self.assertEqual(len(lidos), len(set(lidos)))  # nada repetido
        self.assertEqual(set(lidos), {f"m{i:03d}" for i in range(1, 8)})  # o novo (antes do cursor) não entra

    def test_outro_diario_nunca_entra(self):
        self.repo.criar(momento(50, 5, diario="d2"))
        ids, _ = self.paginas(3)
        self.assertNotIn("m050", ids)

    def test_cursor_invalido_e_rejeitado(self):
        with self.assertRaises(Exception):
            self.repo.projecao_worker("d1", date(2026, 1, 1), date(2026, 1, 31), "lixo")


class Jobs:
    def __init__(self):
        self.resultado, self.falhas, self.adiados = None, [], []

    def obter_job(self, _):
        return {"diario_id": "d1", "inicio": date(2026, 1, 1), "fim": date(2026, 1, 31), "sintese": False,
                "relatorio_id": "rel_1", "estado": "processando", "tentativas": 1}

    def reivindicar(self, _):
        return "tk"

    def concluir(self, _id, _tk, r):
        self.resultado = r

    def falhar(self, *a):
        self.falhas.append(a)

    def adiar(self, _id, _tk, codigo):
        self.adiados.append(codigo)
        return "adiado"


class Acoes:
    """Muda a revisão do diário depois da primeira página: a leitura inteira é descartada e refeita."""

    def __init__(self, muda_nas_primeiras=1):
        self.revisao, self.chamadas, self.muda = 1, 0, muda_nas_primeiras

    def estado_diario(self, _):
        self.chamadas += 1
        return t.EstadoDiario(revisao=self.revisao, pendentes=frozenset())


class Momentos:
    def __init__(self, acoes, edicoes):
        self.acoes, self.edicoes, self.leituras, self.paginas_lidas = acoes, edicoes, 0, 0

    def projecao_worker(self, _d, _i, _f, cursor=None):
        self.paginas_lidas += 1
        if cursor is None:
            self.leituras += 1
            if self.edicoes > 0:  # alguém edita um Momento entre a página 1 e a 2
                self.edicoes -= 1
                self.acoes.revisao += 1
            return t.Pagina(itens=[_item("a")], proximo_cursor="p2")
        return t.Pagina(itens=[_item("b")], proximo_cursor=None)


def _item(i):
    return {"id": i, "data_do_acontecimento": date(2026, 1, 5), "categoria": "outro", "envolve_conflito": False,
            "emocoes": [], "estado_classificacao": "sem_rotulo"}


class TestEdicaoEntrePaginas(unittest.TestCase):
    def test_edicao_entre_paginas_descarta_as_contagens_e_le_de_novo(self):
        acoes, jobs = Acoes(), Jobs()
        momentos = Momentos(acoes, edicoes=1)
        self.assertEqual(processar_job(jobs, momentos, "j", acoes=acoes), "concluido")
        self.assertEqual(momentos.leituras, 2)  # a primeira leitura foi descartada
        self.assertEqual(jobs.resultado.contagens["total"], 2)  # contou a leitura estável, sem duplicar
        self.assertEqual(jobs.resultado.revisao_diario, 2)

    def test_diario_que_nao_para_de_mudar_adia_o_job(self):
        acoes, jobs = Acoes(), Jobs()
        momentos = Momentos(acoes, edicoes=99)
        self.assertEqual(processar_job(jobs, momentos, "j", acoes=acoes), "adiado")
        self.assertEqual(jobs.adiados, ["leitura_inconsistente"])
        self.assertIsNone(jobs.resultado)


if __name__ == "__main__":
    unittest.main()
