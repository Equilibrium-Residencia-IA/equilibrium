"""Middleware de correlação de requisições (§7)."""

from __future__ import annotations

import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from equilibrium.bordas.logs import configurar_logger, definir_correlacao, evento

_logger = configurar_logger(__name__)


class CorrelacaoMiddleware(BaseHTTPMiddleware):
    """Propaga `request_id`/`trace_id` e registra início e fim da requisição.

    Os identificadores vêm de `X-Request-Id` e `X-Trace-Id` ou são gerados
    localmente. Corpo, query e headers nunca são registrados.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Resolve a correlação, executa a rota e mede a duração."""
        request_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
        trace_id = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
        definir_correlacao(request_id, trace_id)
        request.state.request_id = request_id

        evento(_logger, "request.started", method=request.method, path=request.url.path)
        inicio = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - inicio) * 1000, 2)
        evento(
            _logger,
            "request.completed",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=duration_ms,
        )
        return response
