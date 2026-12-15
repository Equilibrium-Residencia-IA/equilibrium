"""Testes unittest offline para carregamento concorrente de embeddings em equilibrium.rag.embeddings."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest
from unittest.mock import patch

from equilibrium.rag import embeddings


class _FakeVetor:
    def __init__(self, valores):
        self._valores = valores

    def tolist(self):
        return list(self._valores)


class TestRagEmbeddingsConcorrente(unittest.TestCase):
    def test_carregamento_unico_e_resultado_por_chamada_concorrente(self):
        instancias = 0
        chamadas_encode = []

        class _FakeEncoder:
            def encode(self, textos, normalize_embeddings=False, **_kwargs):
                chamadas_encode.append((list(textos), normalize_embeddings))
                return _FakeVetor([[float(len(t)), 1.0] for t in textos])

        def _criar_encoder(*_args, **_kwargs):
            nonlocal instancias
            instancias += 1
            return _FakeEncoder()

        barreira = Barrier(4, timeout=5.0)
        entradas = [["alfa"], ["beta2"], ["gamma3"], ["delta45"]]

        def _executar(textos):
            barreira.wait()
            return embeddings.embed(textos)

        with (
            patch.object(embeddings, "_modelo", None),
            patch.object(embeddings, "SentenceTransformer", side_effect=_criar_encoder),
        ):
            with ThreadPoolExecutor(max_workers=4) as pool:
                resultados = list(pool.map(_executar, entradas))

        self.assertEqual(instancias, 1)
        self.assertEqual(len(chamadas_encode), 4)
        self.assertTrue(all(norm is True for _, norm in chamadas_encode))
        self.assertEqual(
            resultados,
            [[[4.0, 1.0]], [[5.0, 1.0]], [[6.0, 1.0]], [[7.0, 1.0]]],
        )


if __name__ == "__main__":
    unittest.main()
