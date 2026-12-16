"""Sondas de prontidão: dependências essenciais (§7)."""

from __future__ import annotations

import os

import pika
from fastapi import APIRouter, Request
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


def _chroma_ok(request: Request) -> bool:
    """O repositório de Momentos responde (`verificar()`); fakes sem `verificar` contam como ok."""
    repo = getattr(request.app.state, "momento_repo", None)
    if not repo:
        return False
    verificar = getattr(repo, "verificar", None)
    if verificar is None:
        return True
    try:
        verificar()
        return True
    except Exception:  # noqa: BLE001 - sem detalhe interno na resposta
        return False


def _por_funcao(funcao: str, dependencias: dict[str, bool]) -> dict | JSONResponse:
    estados = {nome: "ok" if ok else "falha" for nome, ok in dependencias.items()}
    if all(dependencias.values()):
        return {"funcao": funcao, "status": "ok", "dependencies": estados}
    return JSONResponse(status_code=503, content={"funcao": funcao, "status": "degradado", "dependencies": estados})


@router.get("/ready/chat", response_model=None)
def ready_chat(request: Request) -> dict | JSONResponse:
    """Chat: PostgreSQL e ChromaDB. O broker não entra (turno e Momentos não dependem dele)."""
    return _por_funcao("chat", {"postgres": _postgres_ok(), "chroma": _chroma_ok(request)})


@router.get("/ready/relatorios", response_model=None)
def ready_relatorios(request: Request) -> dict | JSONResponse:
    """Relatórios: PostgreSQL, ChromaDB (leitura de Momentos) e RabbitMQ."""
    return _por_funcao("relatorios", {"postgres": _postgres_ok(), "chroma": _chroma_ok(request),
                                      "rabbitmq": _rabbitmq_ok()})
