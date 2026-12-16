"""B3.4 (§2, #11): modelo, dimensão e métrica ficam fixados na coleção; abrir com outro modelo falha."""

import tempfile
import unittest

import chromadb

from equilibrium.bordas.chroma.colecao import ColecaoIncompativel, abrir_colecao_fixada

MODELO = "paraphrase-multilingual-MiniLM-L12-v2"


class TestColecaoFixada(unittest.TestCase):
    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.cliente = chromadb.PersistentClient(path=self._pasta.name)

    def tearDown(self):
        self._pasta.cleanup()

    def test_cria_com_modelo_dimensao_e_metrica(self):
        c = abrir_colecao_fixada(self.cliente, "momentos", MODELO, 384)
        self.assertEqual((c.metadata["embedding_modelo"], c.metadata["embedding_dim"], c.metadata["hnsw:space"]),
                         (MODELO, 384, "cosine"))

    def test_reabrir_com_o_mesmo_modelo_funciona(self):
        abrir_colecao_fixada(self.cliente, "momentos", MODELO, 384)
        self.assertEqual(abrir_colecao_fixada(self.cliente, "momentos", MODELO, 384).name, "momentos")

    def test_outro_modelo_falha_explicitamente(self):
        abrir_colecao_fixada(self.cliente, "momentos", MODELO, 384)
        with self.assertRaisesRegex(ColecaoIncompativel, "embedding_modelo"):
            abrir_colecao_fixada(self.cliente, "momentos", "outro-modelo", 384)

    def test_outra_dimensao_falha(self):
        abrir_colecao_fixada(self.cliente, "momentos", MODELO, 384)
        with self.assertRaisesRegex(ColecaoIncompativel, "embedding_dim"):
            abrir_colecao_fixada(self.cliente, "momentos", MODELO, 768)

    def test_outra_metrica_falha(self):
        self.cliente.get_or_create_collection("metrica-l2", metadata={"hnsw:space": "l2", "embedding_modelo": MODELO,
                                                              "embedding_dim": 384})
        with self.assertRaisesRegex(ColecaoIncompativel, "hnsw:space"):
            abrir_colecao_fixada(self.cliente, "metrica-l2", MODELO, 384)

    def test_colecao_antiga_sem_identificacao_e_fixada_ao_abrir(self):
        antiga = self.cliente.get_or_create_collection("legada", metadata={"hnsw:space": "cosine"})
        antiga.add(ids=["a"], documents=["x"], embeddings=[[0.1] * 384])
        c = abrir_colecao_fixada(self.cliente, "legada", MODELO, 384)
        self.assertEqual(c.metadata["embedding_modelo"], MODELO)
        self.assertEqual(c.count(), 1)  # os dados continuam
        with self.assertRaises(ColecaoIncompativel):
            abrir_colecao_fixada(self.cliente, "legada", "outro", 384)


if __name__ == "__main__":
    unittest.main()
