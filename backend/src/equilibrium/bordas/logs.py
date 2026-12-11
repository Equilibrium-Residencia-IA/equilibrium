"""Logs estruturados em JSON e correlação de requisições (§7).

Cada registro vira uma linha JSON com os campos fixos de operação e os extras
escalares passados pelo chamador. Valores sensíveis e tipos compostos são
descartados para não expor conteúdo pessoal nem segredos.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Any

SERVICO = os.getenv("SERVICO", "api")
AMBIENTE = os.getenv("AMBIENTE", "dev")
VERSAO = os.getenv("VERSAO", "0.1.0")

_REQUEST_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)
_TRACE_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "trace_id", default=None
)

# Chaves que nunca entram em log rotineiro, mesmo que passadas por engano.
_CHAVES_SENSIVEIS = frozenset({"body", "texto", "prompt", "token", "coordenadas"})

# Atributos criados pelo próprio logging; não são campos de evento.
_CAMPOS_RESERVADOS = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "taskName",
        "message",
        "asctime",
        "event",
    }
)


def definir_correlacao(request_id: str | None, trace_id: str | None) -> None:
    """Define os identificadores de correlação do contexto atual."""
    _REQUEST_ID.set(request_id)
    _TRACE_ID.set(trace_id)


def correlacao_atual() -> tuple[str | None, str | None]:
    """Devolve `(request_id, trace_id)` vigentes no contexto atual."""
    return _REQUEST_ID.get(), _TRACE_ID.get()


class JSONFormatter(logging.Formatter):
    """Formata cada registro como uma linha JSON com os campos fixos de operação."""

    def format(self, record: logging.LogRecord) -> str:
        """Serializa o registro, preservando apenas extras escalares e não sensíveis."""
        request_id, trace_id = correlacao_atual()
        dados: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "event": getattr(record, "event", record.getMessage()),
            "service": SERVICO,
            "environment": AMBIENTE,
            "version": VERSAO,
            "request_id": request_id,
            "trace_id": trace_id,
        }
        for chave, valor in record.__dict__.items():
            if chave in _CAMPOS_RESERVADOS or chave.lower() in _CHAVES_SENSIVEIS:
                continue
            if valor is None or isinstance(valor, (str, int, float, bool)):
                dados[chave] = valor
        return json.dumps(dados, ensure_ascii=False)


def configurar_logger(nome: str) -> logging.Logger:
    """Devolve o logger com um único handler JSON em stdout."""
    logger = logging.getLogger(nome)
    logger.setLevel(logging.INFO)
    if not any(getattr(handler, "_equilibrium_json", False) for handler in logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JSONFormatter())
        handler._equilibrium_json = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
    logger.propagate = False
    return logger


def evento(logger: logging.Logger, event: str, **campos: Any) -> None:
    """Registra um evento operacional com os campos extras informados."""
    logger.info(event, extra={"event": event, **campos})
