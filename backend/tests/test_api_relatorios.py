"""Testes HTTP dos Relatórios, com `FakeJobRepo` injetado (§3, §5)."""

from __future__ import annotations

import unittest
from datetime import date

from fastapi import FastAPI
from fastapi.testclient import TestClient

from equilibrium.api.erros import registrar_handlers
from equilibrium.api.rotas_relatorios import router
from equilibrium.dominio import tipos as t
from equilibrium.dominio.fakes import FakeJobRepo

_CORPO = {"inicio": "2026-01-01", "fim": "2026-01-31", "sintese": True}


def _resolver(token: str) -> t.Contexto:
    return t.Contexto(usuario_id="u1", diario_id="d1", request_id="req-relatorio")


class TestApiRelatorios(unittest.TestCase):
    def setUp(self):
        self.repo = FakeJobRepo()
        app = FastAPI()
        app.state.job_repo = self.repo
        app.state.resolver_identidade = _resolver
        registrar_handlers(app)
        app.include_router(router)
        self.client = TestClient(app)
        self.auth = {"Authorization": "Bearer token-u1"}

    def _criar(self, chave: str = "chave-1", **corpo) -> dict:
        resposta = self.client.post(
            "/v1/relatorios",
            json={**_CORPO, **corpo},
            headers={**self.auth, "Idempotency-Key": chave},
        )
        self.assertEqual(resposta.status_code, 202, resposta.text)
        return resposta.json()

    def test_post_cria_e_exige_chave_de_idempotencia(self):
        criado = self._criar()
        self.assertTrue(criado["relatorio_id"].startswith("rel_"))
        self.assertEqual(criado["estado"], "pendente")

        sem_chave = self.client.post("/v1/relatorios", json=_CORPO, headers=self.auth)
        self.assertEqual(sem_chave.status_code, 422)

    def test_post_repetido_devolve_o_mesmo_relatorio(self):
        primeiro = self._criar(chave="mesma")
        segundo = self._criar(chave="mesma")
        self.assertEqual(segundo["relatorio_id"], primeiro["relatorio_id"])
        self.assertEqual(len(self.repo.relatorios), 1)

    def test_periodo_invertido_e_rejeitado(self):
        resposta = self.client.post(
            "/v1/relatorios",
            json={"inicio": "2026-02-01", "fim": "2026-01-01"},
            headers={**self.auth, "Idempotency-Key": "invertido"},
        )
        self.assertEqual(resposta.status_code, 422)

    def test_get_lista(self):
        primeiro = self._criar(chave="um")
        segundo = self._criar(chave="dois")
        resposta = self.client.get("/v1/relatorios", headers=self.auth)
        self.assertEqual(resposta.status_code, 200, resposta.text)
        ids = {r["id"] for r in resposta.json()["itens"]}
        self.assertEqual(ids, {primeiro["relatorio_id"], segundo["relatorio_id"]})

    def test_get_por_id(self):
        criado = self._criar()
        resposta = self.client.get(
            f"/v1/relatorios/{criado['relatorio_id']}", headers=self.auth
        )
        self.assertEqual(resposta.status_code, 200, resposta.text)
        corpo = resposta.json()
        self.assertEqual(corpo["id"], criado["relatorio_id"])
        self.assertEqual(corpo["estado"], "pendente")
        self.assertEqual(corpo["periodo_inicio"], "2026-01-01")
        self.assertEqual(corpo["periodo_fim"], "2026-01-31")

    def test_get_de_outro_diario_e_inexistente_retorna_404(self):
        de_outro = self.repo.criar(
            "d2", date(2026, 1, 1), date(2026, 1, 31), True
        )
        resposta = self.client.get(f"/v1/relatorios/{de_outro.id}", headers=self.auth)
        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(resposta.json()["codigo"], "nao_encontrado")

        inexistente = self.client.get("/v1/relatorios/rel_inexistente", headers=self.auth)
        self.assertEqual(inexistente.status_code, 404)

        itens = self.client.get("/v1/relatorios", headers=self.auth).json()["itens"]
        self.assertEqual(itens, [])


if __name__ == "__main__":
    unittest.main()
