"""Testes de integração da injeção opcional `escrita_momentos` na API."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from equilibrium.api.erros import registrar_handlers
from equilibrium.api.rotas_acoes import router as acoes_router
from equilibrium.api.rotas_momentos import router as momentos_router
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t


def _resolver(token: str) -> t.Contexto:
    return t.Contexto(usuario_id="u1", diario_id="d1", request_id="req-int")


def _momento(**campos) -> t.Momento:
    dados = {
        "id": "mom_1",
        "diario_id": "d1",
        "revisao": 2,
        "resumo": "Resumo atualizado",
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


def _acao_confirmada(**campos) -> t.Acao:
    vence = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
    dados = {
        "id": "acao_1",
        "usuario_id": "u1",
        "diario_id": "d1",
        "turno_id": "t1",
        "dominio": "momentos",
        "operacao": "criar",
        "alvo_id": "mom_1",
        "estado": "confirmado",
        "revisao_efetivada": 1,
        "vence_em": vence,
    }
    dados.update(campos)
    return t.Acao(**dados)


class TestMomentosIntegracaoApi(unittest.TestCase):
    """Garante delegação atômica para `escrita_momentos` sem escrita dupla."""

    def setUp(self):
        self.momento_repo = MagicMock()
        self.acao_repo = MagicMock()
        self.escrita = MagicMock()

        app = FastAPI()
        registrar_handlers(app)
        app.include_router(momentos_router)
        app.include_router(acoes_router)
        app.state.resolver_identidade = _resolver
        app.state.momento_repo = self.momento_repo
        app.state.acao_repo = self.acao_repo
        app.state.escrita_momentos = self.escrita

        self.client = TestClient(app)
        self.headers = {"Authorization": "Bearer tok"}

    def test_patch_delega_para_escrita_sem_escrita_dupla(self):
        self.escrita.editar.return_value = _momento(resumo="Novo resumo", revisao=2)

        resp = self.client.patch(
            "/v1/momentos/mom_1",
            json={"revisao": 1, "resumo": "Novo resumo"},
            headers=self.headers,
        )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["id"], "mom_1")
        self.assertEqual(body["revisao"], 2)
        self.assertEqual(body["resumo"], "Novo resumo")

        self.escrita.editar.assert_called_once()
        acao, campos = self.escrita.editar.call_args.args
        self.assertEqual(acao.dominio, "momentos")
        self.assertEqual(acao.operacao, "editar")
        self.assertEqual(acao.alvo_id, "mom_1")
        self.assertEqual(acao.revisao_esperada, 1)
        self.assertEqual(campos, {"resumo": "Novo resumo"})

        self.momento_repo.editar.assert_not_called()
        self.acao_repo.registrar.assert_not_called()
        self.acao_repo.marcar.assert_not_called()

    def test_patch_propaga_erros_http(self):
        self.escrita.editar.side_effect = Conflito("revisão divergente")
        resp = self.client.patch(
            "/v1/momentos/mom_1",
            json={"revisao": 99, "resumo": "X"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 409)

        self.escrita.editar.side_effect = NaoEncontrado("momento não encontrado")
        resp = self.client.patch(
            "/v1/momentos/mom_1",
            json={"revisao": 1, "resumo": "X"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 404)

    def test_delete_delega_para_escrita_sem_escrita_dupla(self):
        resp = self.client.request(
            "DELETE",
            "/v1/momentos/mom_1",
            json={"revisao": 1},
            headers=self.headers,
        )

        self.assertEqual(resp.status_code, 204)
        self.escrita.excluir.assert_called_once()
        (acao,) = self.escrita.excluir.call_args.args
        self.assertEqual(acao.dominio, "momentos")
        self.assertEqual(acao.operacao, "excluir")
        self.assertEqual(acao.alvo_id, "mom_1")
        self.assertEqual(acao.revisao_esperada, 1)

        self.momento_repo.excluir.assert_not_called()
        self.acao_repo.registrar.assert_not_called()
        self.acao_repo.marcar.assert_not_called()

    def test_delete_propaga_conflito(self):
        self.escrita.excluir.side_effect = Conflito("revisão divergente")
        resp = self.client.request(
            "DELETE",
            "/v1/momentos/mom_1",
            json={"revisao": 99},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 409)

    def test_desfazer_delega_para_escrita_sem_marcar_separado(self):
        acao = _acao_confirmada()
        self.acao_repo.obter.return_value = acao

        resp = self.client.post("/v1/acoes/acao_1/desfazer", headers=self.headers)

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.json(),
            {
                "acao_id": "acao_1",
                "estado": "desfeita",
                "tipo": "momento_criado",
                "recurso_id": "mom_1",
            },
        )
        self.escrita.desfazer.assert_called_once_with(acao)
        self.momento_repo.excluir.assert_not_called()
        self.acao_repo.marcar.assert_not_called()

    def test_desfazer_propaga_conflito_da_escrita(self):
        self.acao_repo.obter.return_value = _acao_confirmada()
        self.escrita.desfazer.side_effect = Conflito("o registro foi alterado depois da gravação")

        resp = self.client.post("/v1/acoes/acao_1/desfazer", headers=self.headers)

        self.assertEqual(resp.status_code, 409)
        self.acao_repo.marcar.assert_not_called()
