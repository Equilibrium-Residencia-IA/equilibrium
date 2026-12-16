"""Handlers de erro da API no contrato `codigo`/`mensagem`/`request_id` (§3)."""

from __future__ import annotations

import json
import logging
import traceback
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from equilibrium.bordas.logs import evento
from equilibrium.bordas.erros import (
    Conflito,
    EntradaInvalida,
    ErroDominio,
    LimiteExcedido,
    NaoAutorizado,
    NaoEncontrado,
)

logger = logging.getLogger(__name__)

_MENSAGENS = {
    401: "Sessão inválida",
    404: "Recurso não encontrado",
    409: "Conflito com o estado atual",
    422: "Entrada inválida",
    429: "Limite excedido",
    500: "Erro interno",
    503: "Serviço temporariamente indisponível",
}

_CODIGOS_HTTP = {401: "nao_autorizado", 404: "nao_encontrado", 405: "metodo_nao_permitido", 409: "conflito",
                 413: "entrada_grande_demais", 422: "validacao", 429: "limite"}


def _dependencia_fora(exc: BaseException) -> bool:
    """Falha técnica de dependência (PostgreSQL, ChromaDB, broker): vira 503 sem detalhe interno."""
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return True
    nome = f"{type(exc).__module__}.{type(exc).__name__}"
    return nome.startswith(("psycopg.OperationalError", "psycopg.errors.", "pika.exceptions.", "chromadb.errors."))


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or str(uuid.uuid4())


def _resposta(request: Request, status: int, codigo: str, mensagem: str) -> JSONResponse:
    corpo = {"codigo": codigo, "mensagem": mensagem, "request_id": _request_id(request)}
    return JSONResponse(status_code=status, content=corpo, headers={"X-Request-Id": corpo["request_id"]})


def registrar_handlers(app: FastAPI) -> None:
    """Registra os handlers de exceção de domínio e o genérico."""

    @app.exception_handler(RequestValidationError)
    async def _validacao(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Nunca ecoa o valor enviado (`input`): pode ser conteúdo pessoal. Só local e tipo do erro.
        detalhes = [{"campo": ".".join(str(p) for p in e["loc"]), "tipo": e["type"]} for e in exc.errors()]
        ausente = next((e for e in exc.errors() if e["type"] == "missing" and e["loc"][-1:] == ("Idempotency-Key",)
                        or (e["type"] == "missing" and "idempotency-key" in [str(p).lower() for p in e["loc"]])), None)
        if ausente is not None:
            resposta = _resposta(request, 422, "idempotency_key_ausente", "Informe o cabeçalho Idempotency-Key.")
        else:
            resposta = _resposta(request, 422, "validacao", _MENSAGENS[422])
        corpo = json.loads(resposta.body)
        corpo["detalhes"] = detalhes
        return JSONResponse(status_code=422, content=corpo, headers={"X-Request-Id": corpo["request_id"]})

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        codigo = _CODIGOS_HTTP.get(exc.status_code, "requisicao_invalida" if exc.status_code < 500 else "erro_interno")
        return _resposta(request, exc.status_code, codigo, _MENSAGENS.get(exc.status_code, "Requisição não atendida"))

    @app.exception_handler(EntradaInvalida)
    async def _entrada_invalida(request: Request, exc: EntradaInvalida) -> JSONResponse:
        return _resposta(request, 422, exc.codigo, str(exc) or _MENSAGENS[422])

    @app.exception_handler(LimiteExcedido)
    async def _limite(request: Request, exc: LimiteExcedido) -> JSONResponse:
        return _resposta(request, 429, "limite", str(exc) or _MENSAGENS[429])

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
        evento(logger, "api.erro_dominio_nao_mapeado", nivel=logging.WARNING, erro=type(exc).__name__)
        return _resposta(request, 400, "requisicao_invalida", "Requisição inválida")

    @app.exception_handler(Exception)
    async def _erro_interno(request: Request, exc: Exception) -> JSONResponse:
        if _dependencia_fora(exc):
            evento(logger, "api.dependencia_indisponivel", nivel=logging.WARNING, erro=type(exc).__name__)
            return _resposta(request, 503, "dependencia_indisponivel", _MENSAGENS[503])
        # Sem a mensagem da exceção nem o traceback completo: podem carregar conteúdo de pessoa (§7).
        quadro = traceback.extract_tb(exc.__traceback__)[-1:] if exc.__traceback__ else []
        onde = f"{quadro[0].filename.rsplit('/', 1)[-1].rsplit(chr(92), 1)[-1]}:{quadro[0].lineno}" if quadro else "?"
        evento(logger, "api.falha_nao_tratada", nivel=logging.ERROR, erro=type(exc).__name__, local=onde)
        return _resposta(request, 500, "erro_interno", _MENSAGENS[500])
