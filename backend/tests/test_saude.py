"""Testes da sonda de prontidão com dependências simuladas (§7)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from equilibrium.api import rotas_saude


class _ConexaoFalsa:
    """Conexão mínima que registra o fechamento."""

    def __init__(self) -> None:
        self.fechada = False

    def execute(self, _sql: str) -> None:
        return None

    def close(self) -> None:
        self.fechada = True


def _cliente() -> TestClient:
    app = FastAPI()
    app.include_router(rotas_saude.router)
    return TestClient(app)


class TestReady(unittest.TestCase):
    def test_tudo_ok(self):
        conexao = _ConexaoFalsa()
        with patch.object(rotas_saude, "conectar", return_value=conexao), patch.object(
            rotas_saude.pika, "BlockingConnection", return_value=_ConexaoFalsa()
        ):
            resposta = _cliente().get("/ready")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(
            resposta.json(),
            {
                "status": "ok",
                "dependencies": {"postgres": "ok", "rabbitmq": "ok"},
            },
        )
        self.assertTrue(conexao.fechada)

    def test_postgres_indisponivel(self):
        with patch.object(
            rotas_saude, "conectar", side_effect=RuntimeError("senha secreta")
        ), patch.object(
            rotas_saude.pika, "BlockingConnection", return_value=_ConexaoFalsa()
        ):
            resposta = _cliente().get("/ready")
        self.assertEqual(resposta.status_code, 503)
        self.assertEqual(
            resposta.json(),
            {
                "status": "degraded",
                "dependencies": {"postgres": "falha", "rabbitmq": "ok"},
            },
        )
        self.assertNotIn("senha secreta", resposta.text)

    def test_rabbitmq_indisponivel(self):
        with patch.object(
            rotas_saude, "conectar", return_value=_ConexaoFalsa()
        ), patch.object(
            rotas_saude.pika,
            "BlockingConnection",
            side_effect=RuntimeError("amqp://guest:guest@localhost"),
        ):
            resposta = _cliente().get("/ready")
        self.assertEqual(resposta.status_code, 503)
        self.assertEqual(
            resposta.json(),
            {
                "status": "degraded",
                "dependencies": {"postgres": "ok", "rabbitmq": "falha"},
            },
        )
        self.assertNotIn("guest", resposta.text)


if __name__ == "__main__":
    unittest.main()
