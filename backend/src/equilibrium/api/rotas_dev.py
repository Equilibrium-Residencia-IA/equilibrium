"""Recursos só de desenvolvimento (2.D): token de DEV, ganchos de simulação, cabeçalhos de depuração e CORS.

`instalar()` só é chamado com `ENVIRONMENT=local` (ver `criar_app`); fora disso nada disto existe (404).
É o único ponto a trocar quando houver provedor de identidade real (decisão 1).
"""

from __future__ import annotations

import os

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from equilibrium.bordas import ambiente
from equilibrium.bordas.identidade import emitir_token
from equilibrium.modo_local import semente, simulacao

ORIGEM_PADRAO = "http://localhost:5173"


class TokenDevRequest(BaseModel):
    conta: str


class _DepuracaoMiddleware(BaseHTTPMiddleware):
    """Lê `X-Debug-Simulate` e devolve `X-Debug-Trace-Id` e `X-Debug-Manifest-Hash`."""

    async def dispatch(self, request, call_next):
        try:
            nomes = simulacao.interpretar(request.headers.get("X-Debug-Simulate", ""))
        except ValueError as erro:
            return JSONResponse(status_code=422, content={
                "codigo": "simulacao_desconhecida", "mensagem": f"Gancho de simulação desconhecido: {erro}",
                "request_id": request.headers.get("X-Request-Id", "")})
        token = simulacao.definir(nomes)
        try:
            resposta = await call_next(request)
        finally:
            simulacao.restaurar(token)
        from equilibrium.rastreabilidade import manifesto

        resposta.headers["X-Debug-Trace-Id"] = getattr(request.state, "trace_id", "") or ""
        resposta.headers["X-Debug-Manifest-Hash"] = manifesto.do_processo()["manifest_hash"]
        return resposta


def instalar(app: FastAPI) -> None:
    ambiente.exigir_local("recursos de DEV")
    roteador = APIRouter()

    @roteador.post("/dev/token", include_in_schema=False)
    def token_dev(corpo: TokenDevRequest) -> dict:
        if corpo.conta not in semente.CONTAS:
            raise HTTPException(status_code=404, detail="Conta de desenvolvimento não encontrada")
        usuario_id = semente.usuario_da_conta(corpo.conta)
        if usuario_id is None:
            raise HTTPException(status_code=404, detail="Conta não semeada: rode python backend/scripts/semear.py")
        return {"token": emitir_token(usuario_id)}

    app.include_router(roteador)
    app.add_middleware(_DepuracaoMiddleware)
    origens = [o.strip() for o in os.getenv("CORS_ORIGENS", ORIGEM_PADRAO).split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware, allow_origins=origens, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-Id", "X-Trace-Id",
                       "X-Debug-Simulate"],
        expose_headers=["X-Request-Id", "X-Debug-Trace-Id", "X-Debug-Manifest-Hash"])
