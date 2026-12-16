"""Logs estruturados em JSON e correlação de requisições (§7).

Cada registro vira uma linha JSON com os campos fixos de operação e os extras da LISTA PERMITIDA
(`CAMPOS_PERMITIDOS`). Texto livre, traceback e qualquer campo fora da lista nunca saem: só o nome do campo
descartado aparece, em `campos_descartados`. Use `evento(logger, "dominio.acao", campo=valor)`.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any

from equilibrium.bordas import ambiente

SERVICO = os.getenv("SERVICO", "api")
VERSAO = os.getenv("VERSAO", "0.1.0")

_REQUEST_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)
_TRACE_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "trace_id", default=None
)

# Campos fixos de toda linha (a correlação vem do contexto, nunca do chamador).
CAMPOS_FIXOS = frozenset({"timestamp", "level", "event", "service", "environment", "version", "request_id", "trace_id"})

# LISTA PERMITIDA (§7): só estes nomes de campo saem em um log. Ids opacos, enums, contagens e durações.
# Texto de conversa, argumentos e resultados de ferramentas, coordenadas, tokens, prompts e mensagens de exceção
# NÃO têm campo aqui. Qualquer outro nome é descartado e só o NOME aparece em `campos_descartados`.
CAMPOS_PERMITIDOS = frozenset({
    "acao", "acao_id", "agente", "attempt_id", "codigo", "confirmadas", "descartadas", "desfecho", "duracao_ms",
    "duration_ms", "efeitos", "erro", "estado", "ferramenta", "guardrail", "guardrail_evento", "hash_mensagem",
    "inconclusivas", "indisponiveis", "job_id", "local", "logger", "mensagens_apagadas", "method", "origem", "path",
    "prompt_versao", "recurso_id", "recurso_tipo", "resultado", "status", "tentativa", "total", "turno_id",
})

_NOME_DE_CAMPO = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,40}$")
_MAX_VALOR = 200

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
    """Uma linha JSON por registro, só com campos fixos e campos da lista permitida (nunca texto livre).

    A mensagem do `logging`, os argumentos, `exc_info` e o traceback NUNCA são escritos: podem carregar conteúdo da
    pessoa. Chamadas fora de `evento()` viram `log.nao_estruturado` com o nome do logger e o nível.
    """

    def format(self, record: logging.LogRecord) -> str:
        request_id, trace_id = correlacao_atual()
        dados: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "event": getattr(record, "event", None) or "log.nao_estruturado",
            "service": SERVICO,
            "environment": ambiente.rotulo(),
            "version": VERSAO,
            "request_id": request_id,
            "trace_id": trace_id,
        }
        if not hasattr(record, "event"):
            dados["logger"] = record.name[:80]
        descartados = []
        for chave, valor in record.__dict__.items():
            if chave in _CAMPOS_RESERVADOS or chave in CAMPOS_FIXOS or chave == "logger":
                continue
            escalar = valor is None or isinstance(valor, (str, int, float, bool))
            if chave in CAMPOS_PERMITIDOS and escalar:
                dados[chave] = valor[:_MAX_VALOR] if isinstance(valor, str) else valor
            elif _NOME_DE_CAMPO.match(chave):
                descartados.append(chave)
        if descartados:
            dados["campos_descartados"] = ",".join(sorted(descartados))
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


def evento(logger: logging.Logger, event: str, *, nivel: int = logging.INFO, **campos: Any) -> None:
    """Registra um evento operacional (nome literal, campos da lista permitida) no nível pedido."""
    logger.log(nivel, event, extra={"event": event, **campos})


def instalar_na_raiz(nivel: int = logging.INFO, fluxo=None) -> None:
    """Põe o formatador seguro no logger raiz (idempotente): logs de bibliotecas também viram JSON, sem mensagem.

    Bibliotecas que registram URLs ou erros (httpx, urllib3, chromadb) deixam de poder escrever texto livre. Rebaixa
    os loggers de rede para WARNING para não gerar um evento por requisição.
    """
    raiz = logging.getLogger()
    if not any(getattr(h, "_equilibrium_json", False) for h in raiz.handlers):
        handler = logging.StreamHandler(fluxo or sys.stdout)
        handler.setFormatter(JSONFormatter())
        handler._equilibrium_json = True  # type: ignore[attr-defined]
        raiz.addHandler(handler)
    raiz.setLevel(nivel)
    for nome in ("httpx", "httpcore", "urllib3", "chromadb", "posthog"):
        logging.getLogger(nome).setLevel(logging.WARNING)
