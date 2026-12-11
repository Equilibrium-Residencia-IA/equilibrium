"""Handlers de erro da API no contrato `codigo`/`mensagem`/`request_id` (§3)."""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from equilibrium.bordas.erros import Conflito, ErroDominio, NaoAutorizado, NaoEncontrado

logger = logging.getLogger(__name__)

_MENSAGENS = {
    401: "Sessão inválida",
    404: "Recurso não encontrado",
    409: "Conflito com o estado atual",
    500: "Erro interno",
}


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or str(uuid.uuid4())


def _resposta(request: Request, status: int, codigo: str, mensagem: str) -> JSONResponse:
    corpo = {"codigo": codigo, "mensagem": mensagem, "request_id": _request_id(request)}
    return JSONResponse(status_code=status, content=corpo)


def registrar_handlers(app: FastAPI) -> None:
    """Registra os handlers de exceção de domínio e o genérico."""

    @app.exception_handler(NaoAutorizado)
    async def _nao_autorizado(request: Request, exc: NaoAutorizado) -> JSONResponse:
        return _resposta(request, 401, "nao_autorizado", str(exc) or _MENSAGENS[401])

    @app.exception_handler(NaoEncontrado)
    async def _nao_encontrado(request: Request, exc: NaoEncontrado) -> JSONResponse:
        return _resposta(request, 404, "nao_encontrado", str(exc) or _MENSAGENS[404])

    @app.exception_handler(Conflito)
    async def _conflito(request: Request, exc: Conflito) -> JSONResponse:
        codigo = getattr(exc, "codigo", None) or "conflito"
        return _resposta(request, 409, codigo, str(exc) or _MENSAGENS[409])

    @app.exception_handler(ErroDominio)
    async def _erro_dominio(request: Request, exc: ErroDominio) -> JSONResponse:
        logger.warning("erro de domínio não mapeado: %r", exc)
        return _resposta(request, 400, "requisicao_invalida", "Requisição inválida")

    @app.exception_handler(Exception)
    async def _erro_interno(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("falha não tratada na API")
        return _resposta(request, 500, "erro_interno", _MENSAGENS[500])
