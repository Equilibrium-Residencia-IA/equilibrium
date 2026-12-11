"""Sondas de prontidão: dependências essenciais (§7)."""

from __future__ import annotations

import os

import pika
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from equilibrium.bordas.db import conectar

router = APIRouter()

_RABBITMQ_URL_PADRAO = "amqp://guest:guest@localhost:5672/%2f"


def _postgres_ok() -> bool:
    """Confirma uma consulta trivial no PostgreSQL."""
    try:
        conexao = conectar()
        try:
            conexao.execute("SELECT 1")
        finally:
            conexao.close()
        return True
    except Exception:
        return False


def _rabbitmq_ok() -> bool:
    """Abre e fecha uma conexão com o RabbitMQ."""
    try:
        url = os.getenv("RABBITMQ_URL", _RABBITMQ_URL_PADRAO)
        conexao = pika.BlockingConnection(pika.URLParameters(url))
        conexao.close()
        return True
    except Exception:
        return False


@router.get("/ready", response_model=None)
def ready() -> dict | JSONResponse:
    """Informa o estado das dependências essenciais sem expor configuração interna."""
    dependencias = {
        "postgres": "ok" if _postgres_ok() else "falha",
        "rabbitmq": "ok" if _rabbitmq_ok() else "falha",
    }
    if all(estado == "ok" for estado in dependencias.values()):
        return {"status": "ok", "dependencies": dependencias}
    return JSONResponse(
        status_code=503,
        content={"status": "degraded", "dependencies": dependencias},
    )
