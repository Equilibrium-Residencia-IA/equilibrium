"""Rotas de autenticação local (§3)."""

from __future__ import annotations

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from equilibrium.autenticacao import local as auth_local

router = APIRouter(prefix="/v1/auth", tags=["auth"])


class CredenciaisPayload(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    senha: str = Field(min_length=8, max_length=128)


class RefreshPayload(BaseModel):
    refresh_token: str


@router.post("/cadastro", status_code=201)
def cadastro(payload: CredenciaisPayload) -> dict[str, str]:
    return auth_local.cadastrar(payload.email, payload.senha)


@router.post("/login", status_code=200)
def login(payload: CredenciaisPayload) -> dict[str, str]:
    return auth_local.entrar(payload.email, payload.senha)


@router.post("/renovar", status_code=200)
def renovar(payload: RefreshPayload) -> dict[str, str]:
    return auth_local.renovar(payload.refresh_token)


@router.post("/sair", status_code=204)
def sair(payload: RefreshPayload) -> Response:
    auth_local.sair(payload.refresh_token)
    return Response(status_code=204)
