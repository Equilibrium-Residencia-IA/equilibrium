"""Rotas HTTP do Perfil (§1, §3). Identidade e repositório vêm por dependência.

O roteador é autônomo: o wiring em `app.py` injeta `PerfilRepo` em
`app.state.perfil_repo` e inclui este `router`.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from equilibrium.api import auditoria, ids
from equilibrium.api.deps import obter_contexto
from equilibrium.api.limites_http import LimitePagina
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import PerfilRepo

router = APIRouter()


def perfil_repo(request: Request) -> PerfilRepo:
    """Devolve o `PerfilRepo` configurado no app."""
    repo = getattr(request.app.state, "perfil_repo", None)
    if repo is None:
        raise RuntimeError("PerfilRepo não configurado no app")
    return repo


ContextoDep = Annotated[t.Contexto, Depends(obter_contexto)]
PerfilRepoDep = Annotated[PerfilRepo, Depends(perfil_repo)]


# --- Schemas -------------------------------------------------------------

class MemoriaResposta(BaseModel):
    """Item do Perfil com os campos de `MemoriaPerfil`."""

    model_config = ConfigDict(from_attributes=True)

    id: ids.IdMemoria
    usuario_id: ids.IdUsuario
    tipo: str
    texto: str
    origem: t.OrigemMemoria
    estado: t.EstadoMemoria
    prioritario: bool
    declarado_em: date | None = None
    atualizado_em: date | None = None
    revisao: int
    chave_semantica: str | None = None
    versao_formulario: str | None = None


class MemoriasResposta(BaseModel):
    itens: list[MemoriaResposta] = Field(default_factory=list)
    proximo_cursor: str | None = None


class CriarMemoriaRequest(BaseModel):
    tipo: str = Field(min_length=1)
    texto: str = Field(min_length=1)
    origem: t.OrigemMemoria
    prioritario: bool = False
    chave_semantica: str | None = None


class EditarMemoriaRequest(BaseModel):
    revisao: int
    texto: str | None = None
    tipo: str | None = None
    prioritario: bool | None = None
    chave_semantica: str | None = None
    estado: t.EstadoMemoria | None = None  # `arquivado` tira do contexto automático; `ativo` restaura (#14)


class RevisaoRequest(BaseModel):
    revisao: int


# --- Rotas ---------------------------------------------------------------

@router.get("/v1/perfil/memorias", response_model=MemoriasResposta)
def listar_memorias(
    contexto: ContextoDep,
    repo: PerfilRepoDep,
    limite: LimitePagina,
    estado: t.EstadoMemoria | None = None,
    cursor: str | None = None,
) -> MemoriasResposta:
    """Lista as memórias do usuário, com filtro opcional por estado, em páginas por cursor."""
    pagina = repo.listar_pagina(contexto.usuario_id, estado, cursor, limite)
    return MemoriasResposta(itens=[MemoriaResposta.model_validate(m) for m in pagina.itens],
                            proximo_cursor=pagina.proximo_cursor)


@router.post("/v1/perfil/memorias", response_model=MemoriaResposta, status_code=201)
def criar_memoria(
    corpo: CriarMemoriaRequest, request: Request, contexto: ContextoDep, repo: PerfilRepoDep
) -> MemoriaResposta:
    """Inclui explicitamente uma memória no Perfil do usuário."""
    memoria = repo.criar(
        t.MemoriaPerfil(
            id="",  # o repositório gera o UUID
            usuario_id=contexto.usuario_id,
            tipo=corpo.tipo,
            texto=corpo.texto,
            origem=corpo.origem,
            prioritario=corpo.prioritario,
            chave_semantica=corpo.chave_semantica,
        )
    )
    auditoria.registrar(request, contexto, "perfil.criar", "memoria", ids.publico("mem", memoria.id))
    return MemoriaResposta.model_validate(memoria)


@router.patch("/v1/perfil/memorias/{id}", response_model=MemoriaResposta)
def editar_memoria(
    id: ids.EntradaMemoria, corpo: EditarMemoriaRequest, request: Request, contexto: ContextoDep,
    repo: PerfilRepoDep,
) -> MemoriaResposta:
    """Corrige uma memória autorizada, exigindo a revisão esperada."""
    campos = {
        campo: valor
        for campo, valor in corpo.model_dump(exclude_unset=True).items()
        if campo != "revisao" and (valor is not None or campo == "chave_semantica")
    }
    with auditoria.auditado(request, contexto, "perfil.editar", "memoria", ids.publico("mem", id)):
        memoria = repo.editar(contexto.usuario_id, id, corpo.revisao, campos)
    return MemoriaResposta.model_validate(memoria)


@router.delete("/v1/perfil/memorias/{id}", status_code=204)
def excluir_memoria(
    id: ids.EntradaMemoria, corpo: RevisaoRequest, request: Request, contexto: ContextoDep, repo: PerfilRepoDep
) -> None:
    """Remove uma memória autorizada, exigindo a revisão esperada."""
    with auditoria.auditado(request, contexto, "perfil.excluir", "memoria", ids.publico("mem", id)):
        repo.excluir(contexto.usuario_id, id, corpo.revisao)
