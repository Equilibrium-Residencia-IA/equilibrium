"""Dependências HTTP: identidade autenticada e repositório de chat."""

from __future__ import annotations

from dataclasses import replace
from typing import Annotated

from fastapi import Depends, Header, Request

from equilibrium.bordas.erros import NaoAutorizado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import ChatRepo


def obter_contexto(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> t.Contexto:
    """Lê `Authorization: Bearer <token>` e resolve o `Contexto` da conta."""
    if not authorization:
        raise NaoAutorizado("Sessão ausente")
    esquema, _, token = authorization.partition(" ")
    if esquema.lower() != "bearer" or not token.strip():
        raise NaoAutorizado("Sessão inválida")
    contexto = request.app.state.resolver_identidade(token.strip())
    # Um só request_id por requisição: o do middleware (cabeçalho, corpo de erro e logs). O do resolvedor é descartado.
    return replace(contexto, request_id=getattr(request.state, "request_id", None) or contexto.request_id)


def obter_repo(request: Request) -> ChatRepo:
    """Devolve o `ChatRepo` configurado no app."""
    repo = getattr(request.app.state, "repo", None)
    if repo is None:
        raise RuntimeError("ChatRepo não configurado no app")
    return repo


ContextoDep = Annotated[t.Contexto, Depends(obter_contexto)]
RepoDep = Annotated[ChatRepo, Depends(obter_repo)]
