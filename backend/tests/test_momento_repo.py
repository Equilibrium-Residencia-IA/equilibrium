"""Testes do `MomentoRepoChroma` com Chroma persistente em pasta temporária.

O embedding é um fake determinístico de 8 floats para não carregar o modelo.
"""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from datetime import date

import chromadb

from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t


def _embed(textos: list[str]) -> list[list[float]]:
    """Vetor determinístico de 8 floats derivado do hash do texto."""
    return [
        [byte / 255.0 for byte in hashlib.sha256(texto.encode("utf-8")).digest()[:8]]
        for texto in textos
    ]


class TestMomentoRepoChroma(unittest.TestCase):
    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.cliente = chromadb.PersistentClient(path=self._pasta.name)
        self.colecao = self.cliente.get_or_create_collection(
            "momentos", metadata={"hnsw:space": "cosine"}
        )
        self.repo = MomentoRepoChroma(colecao=self.colecao, embed=_embed)

    def tearDown(self):
        self._pasta.cleanup()

    def _momento(self, **campos) -> t.Momento:
        dados = {
            "id": "mom_1",
            "diario_id": "d1",
            "revisao": 1,
            "resumo": "Reunião difícil no trabalho",
            "trecho_original": "discuti com o chefe",
            "categoria": "trabalho_estudos",
            "envolve_conflito": True,
            "data_do_acontecimento": None,
            "data_do_registro": date(2026, 1, 1),
            "dia_ordinal": 0,
            "estado_classificacao": "classificada",
            "emocoes": [
                {"rotulo": "anger", "grupo": "anger", "score": 0.9, "origem": "classificada"}
            ],
        }
        dados.update(campos)
        acontecimento = dados["data_do_acontecimento"]
        if acontecimento is not None and "dia_ordinal" not in campos:
            dados["dia_ordinal"] = acontecimento.toordinal()
        return t.Momento(**dados)

    def test_criar_e_obter(self):
        momento = self._momento()
        efeito = self.repo.criar(momento)

        self.assertEqual(efeito.tipo, "momento_criado")
        self.assertEqual(efeito.recurso_id, momento.id)
        self.assertTrue(efeito.desfazivel)
        self.assertEqual(efeito.classificacao, "classificada")
        self.assertEqual(self.repo.obter("d1", momento.id), momento)

        # Data ausente é omitida do Chroma, nunca gravada como null.
        meta = self.colecao.get(ids=[momento.id])["metadatas"][0]
        self.assertNotIn("data_do_acontecimento", meta)
        self.assertNotIn("dia_ordinal", meta)

    def test_obter_nao_vaza_outro_diario(self):
        momento = self._momento()
        self.repo.criar(momento)
        self.assertIsNone(self.repo.obter("d2", momento.id))
        self.assertIsNone(self.repo.obter("d1", "inexistente"))

    def test_listar_por_intervalo_e_categoria(self):
        self.repo.criar(
            self._momento(
                id="jan", data_do_acontecimento=date(2026, 1, 10),
                data_do_registro=date(2026, 1, 11), categoria="relacoes",
            )
        )
        alvo = self._momento(
            id="fev", data_do_acontecimento=date(2026, 2, 5),
            data_do_registro=date(2026, 2, 6), categoria="trabalho_estudos",
        )
        self.repo.criar(alvo)
        self.repo.criar(
            self._momento(
                id="fev_outro", data_do_acontecimento=date(2026, 2, 20),
                data_do_registro=date(2026, 2, 21), categoria="relacoes",
            )
        )
        sem_data = self._momento(id="sem_data", data_do_registro=date(2026, 2, 7))
        self.repo.criar(sem_data)

        pagina = self.repo.listar("d1", date(2026, 2, 1), date(2026, 2, 28))
        self.assertEqual({m.id for m in pagina.itens}, {"fev", "fev_outro"})
        self.assertIsNone(pagina.proximo_cursor)
        self.assertEqual(pagina.itens[0].id, "fev")

        filtrada = self.repo.listar(
            "d1", date(2026, 2, 1), date(2026, 2, 28), categoria="trabalho_estudos"
        )
        self.assertEqual([m.id for m in filtrada.itens], ["fev"])

    def test_listar_nao_vaza_outro_diario(self):
        self.repo.criar(self._momento(id="meu", diario_id="d1"))
        self.repo.criar(self._momento(id="alheio", diario_id="d2"))

        ids = [m.id for m in self.repo.listar("d1", None, None).itens]
        self.assertEqual(ids, ["meu"])

    def test_editar_incrementa_revisao_e_novo_embedding(self):
        criado = self._momento()
        self.repo.criar(criado)
        editado = self.repo.editar(
            "d1", criado.id, 1,
            {"resumo": "Reunião tranquila", "envolve_conflito": False},
        )

        self.assertEqual(editado.revisao, 2)
        self.assertEqual(editado.resumo, "Reunião tranquila")
        self.assertFalse(editado.envolve_conflito)
        self.assertEqual(self.repo.obter("d1", criado.id), editado)
        self.assertEqual(
            self.colecao.get(ids=[criado.id])["documents"][0], "Reunião tranquila"
        )

        with self.assertRaises(Conflito):
            self.repo.editar("d1", criado.id, 1, {"resumo": "revisão velha"})
        with self.assertRaises(NaoEncontrado):
            self.repo.editar("d2", criado.id, 2, {"resumo": "invasão"})

    def test_editar_data_ausente_omite_chaves(self):
        criado = self._momento(
            data_do_acontecimento=date(2026, 3, 1),
            data_do_registro=date(2026, 3, 2),
        )
        self.repo.criar(criado)
        editado = self.repo.editar(
            "d1", criado.id, criado.revisao, {"data_do_acontecimento": None}
        )
        self.assertIsNone(editado.data_do_acontecimento)
        self.assertEqual(editado.dia_ordinal, 0)
        meta = self.colecao.get(ids=[criado.id])["metadatas"][0]
        self.assertNotIn("data_do_acontecimento", meta)
        self.assertNotIn("dia_ordinal", meta)

    def test_excluir(self):
        criado = self._momento()
        self.repo.criar(criado)
        self.repo.excluir("d1", criado.id, 1)
        self.assertIsNone(self.repo.obter("d1", criado.id))

        with self.assertRaises(NaoEncontrado):
            self.repo.excluir("d1", criado.id, 1)

        outro = self._momento(id="mom_2")
        self.repo.criar(outro)
        with self.assertRaises(Conflito):
            self.repo.excluir("d1", outro.id, 2)
        with self.assertRaises(NaoEncontrado):
            self.repo.excluir("d2", outro.id, 1)

    def test_buscar_semantico_isolado_por_diario(self):
        self.repo.criar(
            self._momento(id="meu", diario_id="d1", resumo="Ansiedade antes da prova")
        )
        self.repo.criar(
            self._momento(id="alheio", diario_id="d2", resumo="Ansiedade antes da prova")
        )

        achados = self.repo.buscar_semantico("d1", "prova e ansiedade")
        self.assertEqual([m.id for m in achados], ["meu"])

        filtrados = self.repo.buscar_semantico(
            "d1", "prova", categoria="relacoes"
        )
        self.assertEqual(filtrados, [])

    def test_projecao_worker_sem_texto(self):
        self.repo.criar(
            self._momento(
                id="jan", data_do_acontecimento=date(2026, 1, 10),
                data_do_registro=date(2026, 1, 11),
            )
        )
        self.repo.criar(
            self._momento(
                id="fev", data_do_acontecimento=date(2026, 2, 5),
                data_do_registro=date(2026, 2, 6),
            )
        )

        pagina = self.repo.projecao_worker("d1", date(2026, 2, 1), date(2026, 2, 28))
        self.assertEqual(len(pagina.itens), 1)
        item = pagina.itens[0]
        self.assertEqual(
            set(item),
            {
                "id",
                "data_do_acontecimento",
                "data_do_registro",
                "categoria",
                "envolve_conflito",
                "emocoes",
                "estado_classificacao",
                "resumo",
                "trecho_original",
            },
        )
        self.assertIn("resumo", item)
        self.assertIn("trecho_original", item)
        self.assertNotIn("embedding", item)
        self.assertEqual(item["id"], "fev")
        self.assertEqual(item["data_do_acontecimento"], date(2026, 2, 5))


if __name__ == "__main__":
    unittest.main()
