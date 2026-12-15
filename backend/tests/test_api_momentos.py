"""Testes HTTP dos Momentos, com `FakeMomentoRepo` injetado (§3)."""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import date

from fastapi import FastAPI
from fastapi.testclient import TestClient

from equilibrium.api.erros import registrar_handlers
from equilibrium.api.rotas_momentos import router
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.fakes import FakeMomentoRepo


class FakeMomentoRepoEstrito(FakeMomentoRepo):
    """FakeMomentoRepo com checagens de posse e revisão do contrato."""

    def _autorizado(self, diario_id, momento_id, revisao=None):
        atual = self.momentos.get((diario_id, momento_id))
        if atual is None:
            raise NaoEncontrado("momento não encontrado")
        if revisao is not None and atual.revisao != revisao:
            raise Conflito("revisão divergente")
        return atual

    def obter(self, diario_id, momento_id):
        return self.momentos.get((diario_id, momento_id))

    def listar(self, diario_id, inicio=None, fim=None, categoria=None, cursor=None):
        itens = [m for (d, _), m in self.momentos.items() if d == diario_id]
        itens = [
            m for m in itens
            if (inicio is None or m.data_do_acontecimento is None
                or m.data_do_acontecimento >= inicio)
            and (fim is None or m.data_do_acontecimento is None
                 or m.data_do_acontecimento <= fim)
            and (categoria is None or m.categoria == categoria)
        ]
        return t.Pagina(itens=sorted(itens, key=lambda m: m.id))

    def editar(self, diario_id, momento_id, revisao, campos):
        atual = self._autorizado(diario_id, momento_id, revisao)
        novo = replace(atual, **campos, revisao=revisao + 1)
        self.momentos[(diario_id, momento_id)] = novo
        return novo

    def excluir(self, diario_id, momento_id, revisao):
        self._autorizado(diario_id, momento_id, revisao)
        self.momentos.pop((diario_id, momento_id), None)


def _resolver(token: str) -> t.Contexto:
    return t.Contexto(usuario_id="u1", diario_id="d1", request_id="req-momentos")


def _momento(**campos) -> t.Momento:
    dados = {
        "id": "mom_1",
        "diario_id": "d1",
        "revisao": 1,
        "resumo": "Reunião difícil no trabalho",
        "trecho_original": "discuti com o chefe",
        "categoria": "trabalho_estudos",
        "envolve_conflito": True,
        "data_do_acontecimento": date(2026, 1, 10),
        "data_do_registro": date(2026, 1, 11),
        "dia_ordinal": date(2026, 1, 10).toordinal(),
        "estado_classificacao": "classificada",
        "emocoes": [
            {"rotulo": "anger", "grupo": "anger", "score": 0.9, "origem": "classificada"}
        ],
    }
    dados.update(campos)
    return t.Momento(**dados)


class TestApiMomentos(unittest.TestCase):
    def setUp(self):
        self.repo = FakeMomentoRepoEstrito()
        app = FastAPI()
        app.state.momento_repo = self.repo
        app.state.resolver_identidade = _resolver
        registrar_handlers(app)
        app.include_router(router)
        self.client = TestClient(app)
        self.auth = {"Authorization": "Bearer token-u1"}

    def _semear(self, **campos) -> t.Momento:
        momento = _momento(**campos)
        self.repo.momentos[(momento.diario_id, momento.id)] = momento
        return momento

    def test_listar_momentos(self):
        self._semear(id="mom_1")
        self._semear(id="mom_2", resumo="Outro momento")
        self._semear(id="mom_alheio", diario_id="d2")

        resposta = self.client.get("/v1/momentos", headers=self.auth)
        self.assertEqual(resposta.status_code, 200, resposta.text)
        corpo = resposta.json()
        self.assertEqual([m["id"] for m in corpo["itens"]], ["mom_1", "mom_2"])
        self.assertIsNone(corpo["proximo_cursor"])
        self.assertEqual(corpo["itens"][0]["data_do_acontecimento"], "2026-01-10")
        self.assertEqual(corpo["itens"][0]["emocoes"][0]["rotulo"], "anger")
        self.assertEqual(corpo["itens"][0]["revisao"], 1)

    def test_obter_momento(self):
        self._semear()

        resposta = self.client.get("/v1/momentos/mom_1", headers=self.auth)
        self.assertEqual(resposta.status_code, 200, resposta.text)
        corpo = resposta.json()
        self.assertEqual(corpo["id"], "mom_1")
        self.assertEqual(corpo["resumo"], "Reunião difícil no trabalho")
        self.assertEqual(corpo["trecho_original"], "discuti com o chefe")
        self.assertEqual(corpo["categoria"], "trabalho_estudos")
        self.assertTrue(corpo["envolve_conflito"])
        self.assertEqual(corpo["estado_classificacao"], "classificada")
        self.assertEqual(corpo["data_do_registro"], "2026-01-11")
        self.assertEqual(corpo["revisao"], 1)

    def test_editar_momento(self):
        self._semear()

        resposta = self.client.patch(
            "/v1/momentos/mom_1",
            json={"revisao": 1, "resumo": "Reunião tranquila", "envolve_conflito": False},
            headers=self.auth,
        )
        self.assertEqual(resposta.status_code, 200, resposta.text)
        corpo = resposta.json()
        self.assertEqual(corpo["resumo"], "Reunião tranquila")
        self.assertFalse(corpo["envolve_conflito"])
        self.assertEqual(corpo["revisao"], 2)
        self.assertEqual(self.repo.momentos[("d1", "mom_1")].revisao, 2)

        antiga = self.client.patch(
            "/v1/momentos/mom_1",
            json={"revisao": 1, "resumo": "revisão velha"},
            headers=self.auth,
        )
        self.assertEqual(antiga.status_code, 409)
        self.assertEqual(antiga.json()["codigo"], "conflito")
        self.assertEqual(antiga.json()["request_id"], "req-momentos")

    def test_excluir_momento(self):
        self._semear()

        obsoleta = self.client.request(
            "DELETE", "/v1/momentos/mom_1", json={"revisao": 99}, headers=self.auth
        )
        self.assertEqual(obsoleta.status_code, 409)
        self.assertIn(("d1", "mom_1"), self.repo.momentos)

        resposta = self.client.request(
            "DELETE", "/v1/momentos/mom_1", json={"revisao": 1}, headers=self.auth
        )
        self.assertEqual(resposta.status_code, 204, resposta.text)
        self.assertEqual(self.repo.momentos, {})

        inexistente = self.client.request(
            "DELETE", "/v1/momentos/mom_1", json={"revisao": 1}, headers=self.auth
        )
        self.assertEqual(inexistente.status_code, 404)

    def test_momento_de_outro_diario_retorna_404(self):
        momento = self._semear(id="mom_u2", diario_id="d2")

        resposta = self.client.get(f"/v1/momentos/{momento.id}", headers=self.auth)
        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(resposta.json()["codigo"], "nao_encontrado")

        resposta = self.client.patch(
            f"/v1/momentos/{momento.id}",
            json={"revisao": momento.revisao, "resumo": "invasão"},
            headers=self.auth,
        )
        self.assertEqual(resposta.status_code, 404)

        resposta = self.client.request(
            "DELETE",
            f"/v1/momentos/{momento.id}",
            json={"revisao": momento.revisao},
            headers=self.auth,
        )
        self.assertEqual(resposta.status_code, 404)

    def test_editar_trecho_com_revisao_obsoleta_ou_inexistente_nao_chama_classificador(self):
        from unittest.mock import MagicMock

        self._semear()
        classificador = MagicMock()
        self.client.app.state.classificacao = classificador

        conflito = self.client.patch(
            "/v1/momentos/mom_1",
            json={"revisao": 99, "trecho_original": "Trecho alterado"},
            headers=self.auth,
        )
        self.assertEqual(conflito.status_code, 409)
        classificador.classificar.assert_not_called()

        inexistente = self.client.patch(
            "/v1/momentos/mom_inexistente",
            json={"revisao": 1, "trecho_original": "Trecho alterado"},
            headers=self.auth,
        )
        self.assertEqual(inexistente.status_code, 404)
        classificador.classificar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
