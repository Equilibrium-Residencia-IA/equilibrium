import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "A1"))

import conhecimento  # noqa: E402


class ColecaoFalsa:
    """Devolve um resultado por embedding recebido, como o Chroma faz."""

    def count(self):
        return 2

    def query(self, query_embeddings, n_results, include):
        por_texto = {
            0: (["a", "b"], ["doc a", "doc b"], [0.2, 0.5]),  # hipótese
            1: (["b", "c"], ["doc b", "doc c"], [0.4, 0.9]),  # pergunta
        }
        linhas = [por_texto[i] for i in range(len(query_embeddings))]
        return {
            "ids": [l[0] for l in linhas],
            "documents": [l[1] for l in linhas],
            "metadatas": [[{"fonte_id": i} for i in l[0]] for l in linhas],
            "distances": [l[2] for l in linhas],
        }


def embed_falso(textos):
    return [[0.0]] * len(textos)


class TestHyde(unittest.TestCase):
    def buscar(self, gerador, **kw):
        with mock.patch.object(conhecimento.armazenamento, "embed", embed_falso):
            return conhecimento.buscar(ColecaoFalsa(), "pergunta", gerador=gerador, **kw)

    def test_sem_gerador_usa_so_a_pergunta(self):
        # só um embedding => só a linha da hipótese do fake; o ponto é não chamar gerador
        achados = self.buscar(None, min_score=0.0)
        self.assertEqual([m["fonte_id"] for _, m, _ in achados], ["a", "b"])

    def test_hyde_une_resultados_e_mantem_melhor_score(self):
        achados = self.buscar(lambda p: "trecho hipotético", min_score=0.0, top_k=3)
        ids = [m["fonte_id"] for _, m, _ in achados]
        scores = {m["fonte_id"]: round(s, 2) for _, m, s in achados}
        self.assertEqual(ids, ["a", "b", "c"])
        self.assertEqual(scores["b"], 0.6)  # melhor entre 0.5 (hipótese) e 0.6 (pergunta)

    def test_min_score_continua_filtrando(self):
        achados = self.buscar(lambda p: "x", min_score=0.7)
        self.assertEqual([m["fonte_id"] for _, m, _ in achados], ["a"])

    def test_falha_do_llm_cai_para_a_pergunta(self):
        def quebra(_):
            raise RuntimeError("401")

        achados = self.buscar(quebra, min_score=0.0)
        self.assertEqual([m["fonte_id"] for _, m, _ in achados], ["a", "b"])

    def test_hipotese_vazia_cai_para_a_pergunta(self):
        achados = self.buscar(lambda p: "", min_score=0.0)
        self.assertEqual([m["fonte_id"] for _, m, _ in achados], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
