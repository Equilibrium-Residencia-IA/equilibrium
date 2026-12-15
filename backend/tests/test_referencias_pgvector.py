"""Testes de integração do `RepositorioPgvector` contra PostgreSQL descartável."""

from __future__ import annotations

import os
import unittest
from contextlib import contextmanager
from uuid import uuid4

from equilibrium.bordas.db import conectar
from equilibrium.rag.repositorio_pgvector import RepositorioPgvector


def _vetor(indice_ativo: int, valor: float = 1.0) -> list[float]:
    """Cria vetor normalizável de 384 floats com pico em `indice_ativo`."""
    dados = [0.0] * 384
    dados[indice_ativo] = valor
    return dados


@unittest.skipUnless(
    os.getenv("TESTAR_PGVECTOR") == "1",
    "TESTAR_PGVECTOR=1 requerido para testes PostgreSQL",
)
class TestRepositorioPgvector(unittest.TestCase):
    """Cobre versionamento, isolamento, busca cosseno e publicação singleton."""

    def setUp(self):
        self._cm = conectar()
        self._conn = self._cm.__enter__()
        with self._conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.execute(
                "UPDATE referencias_publicacao SET ativa = NULL, anterior = NULL"
            )
        self.repo = RepositorioPgvector(conectar_fn=self._conectar_teste)

    def tearDown(self):
        try:
            self._conn.rollback()
        finally:
            self._cm.__exit__(None, None, None)

    @contextmanager
    def _conectar_teste(self):
        yield self._conn

    def _nova_versao_id(self, prefixo: str = "v") -> str:
        return f"{prefixo}-{uuid4().hex}"

    def test_dois_indices_ids_repetidos_e_isolamento(self):
        v1 = self._nova_versao_id("v1")
        v2 = self._nova_versao_id("v2")

        self.repo.gravar_versao(
            v1,
            "corpus-1",
            "modelo-a",
            {"dim": 384},
            [("t1", "texto v1", {"origem": "v1"}, _vetor(0))],
        )
        self.repo.gravar_versao(
            v2,
            "corpus-2",
            "modelo-a",
            {"dim": 384},
            [("t1", "texto v2", {"origem": "v2"}, _vetor(0))],
        )

        res_v1 = self.repo.buscar(v1, _vetor(0), 5)
        res_v2 = self.repo.buscar(v2, _vetor(0), 5)

        self.assertEqual(len(res_v1), 1)
        self.assertEqual(res_v1[0][0], "t1")
        self.assertEqual(res_v1[0][1], "texto v1")
        self.assertEqual(res_v1[0][2], {"origem": "v1"})

        self.assertEqual(len(res_v2), 1)
        self.assertEqual(res_v2[0][0], "t1")
        self.assertEqual(res_v2[0][1], "texto v2")
        self.assertEqual(res_v2[0][2], {"origem": "v2"})

    def test_cosine_exact_top_e_limite(self):
        v1 = self._nova_versao_id("cos")
        consulta = _vetor(0)
        quase_igual = [0.9, 0.43588989, *([0.0] * 382)]
        ortogonal = _vetor(1)

        self.repo.gravar_versao(
            v1,
            "corpus-cos",
            "modelo-a",
            {"metrica": "cosine"},
            [
                ("ortogonal", "texto ortogonal", {"rank": 3}, ortogonal),
                ("exato", "texto exato", {"rank": 1}, consulta),
                ("proximo", "texto proximo", {"rank": 2}, quase_igual),
            ],
        )

        top2 = self.repo.buscar(v1, consulta, 2)
        self.assertEqual(len(top2), 2)
        self.assertEqual([item[0] for item in top2], ["exato", "proximo"])
        self.assertAlmostEqual(top2[0][3], 0.0, places=5)
        self.assertLess(top2[0][3], top2[1][3])

    def test_versao_repetida_identica_idempotente(self):
        v1 = self._nova_versao_id("idem")
        trechos = [("t1", "texto fixo", {"k": "v"}, _vetor(2))]

        self.repo.gravar_versao(v1, "c1", "m1", {"a": 1}, trechos)
        self.repo.gravar_versao(v1, "c1", "m1", {"a": 1}, trechos)

        resultados = self.repo.buscar(v1, _vetor(2), 10)
        self.assertEqual(len(resultados), 1)
        self.assertEqual(resultados[0][0], "t1")

    def test_divergencia_rejeitada_sem_alteracao(self):
        v1 = self._nova_versao_id("div")
        self.repo.gravar_versao(
            v1,
            "c1",
            "m1",
            {"a": 1},
            [("t1", "original", {"v": 1}, _vetor(3))],
        )

        with self.assertRaises(Exception):
            self.repo.gravar_versao(
                v1,
                "c2-divergente",
                "m1",
                {"a": 1},
                [("t1", "alterado", {"v": 2}, _vetor(3))],
            )

        resultados = self.repo.buscar(v1, _vetor(3), 5)
        self.assertEqual(len(resultados), 1)
        self.assertEqual(resultados[0][1], "original")
        self.assertEqual(resultados[0][2], {"v": 1})

    def test_transacao_falha_em_lote_e_nao_altera_ativo(self):
        v_ativa = self._nova_versao_id("ativa")
        self.repo.gravar_versao(
            v_ativa,
            "c-ativa",
            "m1",
            {},
            [("t0", "ativo", {}, _vetor(0))],
        )
        self.repo.marcar_validada(v_ativa)
        self.repo.ativar(v_ativa)
        self.assertEqual(self.repo.ativa(), v_ativa)

        v_falha = self._nova_versao_id("falha")
        with self.assertRaises(Exception):
            self.repo.gravar_versao(
                v_falha,
                "c-falha",
                "m1",
                {},
                [
                    ("t1", "valido", {}, _vetor(1)),
                    ("t2", "dimensao invalida", {}, [1.0, 2.0, 3.0]),
                ],
            )

        self.assertEqual(self.repo.ativa(), v_ativa)
        self.assertEqual(self.repo.buscar(v_falha, _vetor(1), 5), [])

    def test_reverter_sem_destino_e_apos_duas_publicacoes(self):
        with self.assertRaises(Exception):
            self.repo.reverter()

        v1 = self._nova_versao_id("pub1")
        v2 = self._nova_versao_id("pub2")
        self.repo.gravar_versao(v1, "c1", "m1", {}, [("t1", "um", {}, _vetor(0))])
        self.repo.gravar_versao(v2, "c2", "m1", {}, [("t2", "dois", {}, _vetor(1))])

        self.repo.marcar_validada(v1)
        self.repo.ativar(v1)
        self.assertEqual(self.repo.ativa(), v1)

        self.repo.marcar_validada(v2)
        self.repo.ativar(v2)
        self.assertEqual(self.repo.ativa(), v2)

        self.repo.reverter()
        self.assertEqual(self.repo.ativa(), v1)

    def test_ativar_rejeita_candidata_nao_validada(self):
        v1 = self._nova_versao_id("naoval")
        self.repo.gravar_versao(v1, "c1", "m1", {}, [("t1", "um", {}, _vetor(0))])

        with self.assertRaises(Exception):
            self.repo.ativar(v1)

        self.assertIsNone(self.repo.ativa())


if __name__ == "__main__":
    unittest.main()


class TestIndiceReferenciasPgvectorQueryUnica(unittest.TestCase):
    def _repo_com_rows(self, rows):
        from equilibrium.rag.repositorio_pgvector import RepositorioPgvector

        chamadas = {"conectar": 0}

        class _Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params=None):
                pass

            def fetchall(self):
                return rows

        class _Conn:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def cursor(self):
                return _Cursor()

        def _conectar():
            chamadas["conectar"] += 1
            return _Conn()

        return RepositorioPgvector(conectar_fn=_conectar), chamadas

    def test_buscar_sem_versao_faz_uma_ida_e_distingue_status(self):
        from equilibrium.rag.referencias_pgvector import IndiceReferenciasPgvector

        embed = lambda textos: [[1.0, 0.0]]
        meta = {
            "fonte_id": "f1",
            "titulo": "T1",
            "secao": "S1",
            "limitacao": "L1",
            "versao": "v1",
        }

        # 1) Sem versão ativa -> indisponivel, 1 conexão
        repo, chamadas = self._repo_com_rows([(None, None, None, None)])
        status, trechos = IndiceReferenciasPgvector(repo, embed).buscar("ansiedade")
        self.assertEqual(status, "indisponivel")
        self.assertEqual(trechos, [])
        self.assertEqual(chamadas["conectar"], 1)

        # 2) Com versão ativa, mas sem trechos -> sem_resultados, 1 conexão
        repo, chamadas = self._repo_com_rows([("v1", None, None, None)])
        status, trechos = IndiceReferenciasPgvector(repo, embed).buscar("ansiedade")
        self.assertEqual(status, "sem_resultados")
        self.assertEqual(trechos, [])
        self.assertEqual(chamadas["conectar"], 1)

        # 3) Com versão ativa e trecho acima do limiar 0.40 -> ok, 1 conexão
        repo, chamadas = self._repo_com_rows([("v1", "id1", "texto 1", meta, 0.25)])
        status, trechos = IndiceReferenciasPgvector(repo, embed).buscar("ansiedade")
        self.assertEqual(status, "ok")
        self.assertEqual(len(trechos), 1)
        self.assertEqual(trechos[0].id, "id1")
        self.assertEqual(trechos[0].score, 0.75)
        self.assertEqual(chamadas["conectar"], 1)
