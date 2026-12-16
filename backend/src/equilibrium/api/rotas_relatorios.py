"""Rotas HTTP dos Relatórios (§3, §5). Identidade e repositório vêm por dependência.

O roteador é autônomo: o wiring em `app.py` injeta `JobRepo` em
`app.state.job_repo` e inclui este `router`.
"""

from __future__ import annotations

import hashlib
import os
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from equilibrium.api import ids
from equilibrium.api.deps import obter_contexto
from equilibrium.api.limites_http import LimitePagina
from equilibrium import limites
from equilibrium.bordas.erros import EntradaInvalida, NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import JobRepo

router = APIRouter()


def _max_dias() -> int:
    """Tamanho máximo do período do relatório (decisão 9: 366 dias; configurável)."""
    return limites.atuais().relatorio_max_dias


def job_repo(request: Request) -> JobRepo:
    """Devolve o `JobRepo` configurado no app."""
    repo = getattr(request.app.state, "job_repo", None)
    if repo is None:
        raise RuntimeError("JobRepo não configurado no app")
    return repo


ContextoDep = Annotated[t.Contexto, Depends(obter_contexto)]
JobRepoDep = Annotated[JobRepo, Depends(job_repo)]


# --- Schemas -------------------------------------------------------------

class CriarRelatorioRequest(BaseModel):
    """Período inclusivo e opção de síntese do pedido."""

    inicio: date
    fim: date
    sintese: bool = False

    @model_validator(mode="after")
    def _periodo_valido(self) -> "CriarRelatorioRequest":
        if self.inicio > self.fim:
            raise ValueError("inicio deve ser menor ou igual a fim")
        return self


class RelatorioResposta(BaseModel):
    """Estado, cobertura e resultado de um relatório."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    periodo_inicio: date
    periodo_fim: date
    estado: t.EstadoRelatorio
    revisao_diario: int | None = None
    contagens: dict = Field(default_factory=dict)
    cobertura: dict = Field(default_factory=dict)
    estado_sintese: str | None = None
    observacoes: str | None = None
    gerado_em: str | None = None
    codigo_erro: str | None = None


class RelatoriosResposta(BaseModel):
    itens: list[RelatorioResposta] = Field(default_factory=list)
    proximo_cursor: str | None = None


class CriarRelatorioResposta(BaseModel):
    relatorio_id: str
    estado: t.EstadoRelatorio


# --- Rotas ---------------------------------------------------------------

@router.post("/v1/relatorios", status_code=202, response_model=CriarRelatorioResposta)
def criar_relatorio(
    corpo: CriarRelatorioRequest,
    contexto: ContextoDep,
    repo: JobRepoDep,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> CriarRelatorioResposta:
    """Registra o pedido de relatório e devolve o ID público para consulta."""
    dias = (corpo.fim - corpo.inicio).days + 1
    if dias > _max_dias():
        raise EntradaInvalida(f"O período pode ter no máximo {_max_dias()} dias.", codigo="intervalo_excedido")
    hash_pedido = hashlib.sha256(corpo.model_dump_json().encode("utf-8")).hexdigest()
    relatorio = repo.criar(
        contexto.diario_id,
        corpo.inicio,
        corpo.fim,
        corpo.sintese,
        idempotency_key,
        hash_pedido,
    )
    return CriarRelatorioResposta(relatorio_id=relatorio.id, estado=relatorio.estado)


@router.get("/v1/relatorios", response_model=RelatoriosResposta)
def listar_relatorios(
    contexto: ContextoDep, repo: JobRepoDep, limite: LimitePagina, cursor: str | None = None,
) -> RelatoriosResposta:
    """Lista os pedidos do diário, dos mais recentes para os mais antigos, em páginas por cursor."""
    pagina = repo.listar_pagina(contexto.diario_id, cursor, limite)
    return RelatoriosResposta(
        itens=[RelatorioResposta.model_validate(r) for r in pagina.itens], proximo_cursor=pagina.proximo_cursor
    )


@router.get("/v1/relatorios/{relatorio_id}", response_model=RelatorioResposta)
def consultar_relatorio(
    relatorio_id: str, contexto: ContextoDep, repo: JobRepoDep
) -> RelatorioResposta:
    """Consulta um pedido autorizado; ausente ou de outro diário é 404."""
    relatorio = repo.consultar(contexto.diario_id, relatorio_id)
    if relatorio is None:
        raise NaoEncontrado("relatório não encontrado")
    return RelatorioResposta.model_validate(relatorio)
