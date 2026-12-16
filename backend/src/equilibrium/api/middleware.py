"""Middleware de correlação de requisições (§7)."""

from __future__ import annotations

import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response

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
        request.state.trace_id = trace_id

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
        response.headers.setdefault("X-Request-Id", request_id)
        return response


_MUTACOES = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class ManutencaoMiddleware(BaseHTTPMiddleware):
    """Durante backup ou restauração recusa mutações com 503 `manutencao`; leituras e sondas seguem (B6.7).

    Sem `app.state.manutencao` (testes, modo sem banco) não consulta nada. Se a consulta falhar, não bloqueia:
    a indisponibilidade do banco já aparece como 503 nas próprias rotas.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        verificador = getattr(request.app.state, "manutencao", None)
        if verificador is not None and request.method in _MUTACOES:
            try:
                pausada = await run_in_threadpool(verificador)
            except Exception:  # noqa: BLE001
                pausada = False
            if pausada:
                request_id = getattr(request.state, "request_id", None) or str(uuid.uuid4())
                return JSONResponse(
                    status_code=503, headers={"Retry-After": "30", "X-Request-Id": request_id},
                    content={"codigo": "manutencao", "mensagem": "Manutenção em andamento. Tente novamente em instantes.",
                             "request_id": request_id})
        return await call_next(request)
