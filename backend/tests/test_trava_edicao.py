"""B2.6 (§3, §5): edições e desfazer do mesmo Momento são serializados e verificam a revisão esperada."""

import tempfile
import threading
import time
import unittest
from uuid import uuid4

import chromadb
from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

from test_momento_repo import _embed

AUTH = {"Authorization": "Bearer x"}


def embed_lento(textos):
    time.sleep(0.4)  # abre a janela entre "checar a revisão" e "gravar"
    return _embed(textos)


class TestTravaDeEdicao(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s)"
                                         " RETURNING id", (self.externo,)).fetchone()[0])
            c.execute("INSERT INTO diarios (usuario_id) VALUES (%s)", (self.usuario,))
            self.diario = str(c.execute("SELECT id FROM diarios WHERE usuario_id = %s", (self.usuario,)).fetchone()[0])
        self._pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        colecao = chromadb.PersistentClient(path=self._pasta.name).get_or_create_collection(
            "momentos", metadata={"hnsw:space": "cosine"})
        self.repo = MomentoRepoChroma(colecao=colecao, embed=_embed)
        self.repo.criar(t.Momento("mom-1", self.diario, 1, "Resumo", "trecho", "outro", False, None,
                                  __import__("datetime").date(2026, 12, 10), 0, "sem_rotulo"))
        self.repo._embed = embed_lento
        app = criar_app(momento_repo=self.repo, acao_repo=AcaoRepoPostgres(), classificacao=fakes.FakeClassificacao(),
                        resolver=lambda _tk: t.Contexto(usuario_id=self.usuario, diario_id=self.diario, request_id="r"))
        self.http = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        self._pasta.cleanup()
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def _simultaneos(self, *chamadas):
        resultados = [None] * len(chamadas)
        barreira = threading.Barrier(len(chamadas))

        def rodar(i, chamada):
            barreira.wait()
            resultados[i] = chamada()

        fios = [threading.Thread(target=rodar, args=(i, c)) for i, c in enumerate(chamadas)]
        [f.start() for f in fios]
        [f.join() for f in fios]
        return resultados

    def test_duas_edicoes_com_a_mesma_revisao_uma_200_e_uma_409(self):
        editar = lambda resumo: (lambda: self.http.patch("/v1/momentos/mom-1", headers=AUTH,  # noqa: E731
                                                          json={"revisao": 1, "resumo": resumo}))
        r = self._simultaneos(editar("Versão A"), editar("Versão B"))
        self.assertEqual(sorted(x.status_code for x in r), [200, 409], [x.text for x in r])
        vencedora = next(x for x in r if x.status_code == 200).json()["resumo"]
        atual = self.repo.obter(self.diario, "mom-1")
        self.assertEqual((atual.revisao, atual.resumo), (2, vencedora))  # sem atualização perdida

    def test_editar_e_excluir_ao_mesmo_tempo_nao_deixam_acao_confirmada_dupla(self):
        r = self._simultaneos(
            lambda: self.http.patch("/v1/momentos/mom-1", headers=AUTH, json={"revisao": 1, "resumo": "Novo"}),
            lambda: self.http.request("DELETE", "/v1/momentos/mom-1", headers=AUTH, json={"revisao": 1}))
        vitorias = [x for x in r if x.status_code in (200, 204)]
        derrotas = [x for x in r if x.status_code in (404, 409)]
        self.assertEqual((len(vitorias), len(derrotas)), (1, 1), [x.status_code for x in r])  # exatamente uma vence

    def test_travas_de_momentos_diferentes_nao_se_bloqueiam(self):
        acoes = AcaoRepoPostgres()
        inicio = time.perf_counter()
        with acoes.travar("momento:d:a"):
            with acoes.travar("momento:d:b"):
                pass
        self.assertLess(time.perf_counter() - inicio, 1.0)


if __name__ == "__main__":
    unittest.main()
