"""E4/B4.1: o ponteiro do índice de referências vive no PostgreSQL, sem arquivo local."""

import os
import tempfile
import unittest
from pathlib import Path

import chromadb
import psycopg

from equilibrium.bordas.db import conectar
from equilibrium.integracoes import referencias as R
from test_referencias import embed_falso


@unittest.skipUnless(os.getenv("EQ_SUITE_ISOLADA") == "1", "mexe no ponteiro global; só no banco efêmero")
class TestPonteiroPostgres(unittest.TestCase):
    def setUp(self):
        with conectar() as c:
            c.execute("DELETE FROM indices_referencia")
        self.p = R.PonteiroPostgres()

    def test_sem_nada_ativo(self):
        self.assertIsNone(self.p.ativa())
        self.assertEqual(self.p.ler(), {})
        with self.assertRaises(ValueError):
            self.p.reverter()

    def test_ativar_trocar_e_reverter(self):
        self.p.ativar("referencias_a")
        self.assertEqual((self.p.ativa(), self.p.ler()["anterior"]), ("referencias_a", None))
        self.p.ativar("referencias_b")
        self.assertEqual((self.p.ativa(), self.p.ler()["anterior"]), ("referencias_b", "referencias_a"))
        self.assertEqual(self.p.reverter(), "referencias_a")
        self.assertEqual((self.p.ativa(), self.p.ler()["anterior"]), ("referencias_a", "referencias_b"))
        self.assertEqual(self.p.reverter(), "referencias_b")  # reverter de novo volta ao outro

    def test_reativar_a_mesma_colecao_nao_perde_o_anterior(self):
        self.p.ativar("referencias_a")
        self.p.ativar("referencias_b")
        self.p.ativar("referencias_b")
        self.assertEqual((self.p.ativa(), self.p.ler()["anterior"]), ("referencias_b", "referencias_a"))

    def test_no_maximo_uma_ativa_e_uma_anterior(self):
        for nome in ("referencias_a", "referencias_b", "referencias_c"):
            self.p.ativar(nome)
        with conectar() as c:
            estados = sorted(l[0] for l in c.execute("SELECT estado FROM indices_referencia"))
        self.assertEqual(estados, ["anterior", "ativa", "inativa"])
        with self.assertRaises(psycopg.errors.UniqueViolation), conectar() as c:
            c.execute("UPDATE indices_referencia SET estado = 'ativa' WHERE estado = 'inativa'")

    def test_outra_instancia_enxerga_a_ativacao(self):
        self.p.ativar("referencias_a")
        self.assertEqual(R.PonteiroPostgres().ativa(), "referencias_a")  # estado compartilhado, não em memória

    def test_ativar_reverter_e_consultar_sem_arquivo_local(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
            pasta = Path(pasta)
            cliente = chromadb.PersistentClient(path=str(pasta / "chroma"))
            antes = R.PONTEIRO.read_bytes() if R.PONTEIRO.exists() else None
            nome, problemas = R.Indexador(cliente, embed_falso, self.p).construir_validar_ativar()
            self.assertEqual(problemas, [])
            self.assertEqual(self.p.ativa(), nome)
            indice = R.IndiceReferencias(cliente, embed_falso, self.p, min_score=-1)
            self.assertEqual(indice.buscar("estresse")[0], "ok")
            self.assertEqual(list(pasta.glob("*.json")), [])
            # o ponteiro em arquivo do repositório não foi tocado
            self.assertEqual(R.PONTEIRO.read_bytes() if R.PONTEIRO.exists() else None, antes)
            self.assertEqual(R.ponteiro_padrao().ativa(), nome)

    def test_ponteiro_padrao_e_o_postgres_e_o_arquivo_so_por_variavel(self):
        antigo = os.environ.pop("EQ_PONTEIRO_INDICE", None)
        try:
            self.assertIsInstance(R.ponteiro_padrao(), R.PonteiroPostgres)
            os.environ["EQ_PONTEIRO_INDICE"] = "arquivo"
            self.assertIsInstance(R.ponteiro_padrao(), R.Ponteiro)
        finally:
            os.environ.pop("EQ_PONTEIRO_INDICE", None)
            if antigo is not None:
                os.environ["EQ_PONTEIRO_INDICE"] = antigo


if __name__ == "__main__":
    unittest.main()
