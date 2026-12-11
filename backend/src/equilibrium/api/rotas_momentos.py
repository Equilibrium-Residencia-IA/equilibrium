"""Rotas HTTP dos Momentos (§3). Identidade e repositório vêm por dependência.

O roteador é autônomo: o wiring em `app.py` injeta `MomentoRepo` em
`app.state.momento_repo` e inclui este `router`.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from equilibrium.api.deps import obter_contexto
from equilibrium.bordas.erros import NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import MomentoRepo

router = APIRouter()


def momento_repo(request: Request) -> MomentoRepo:
    """Devolve o `MomentoRepo` configurado no app."""
    repo = getattr(request.app.state, "momento_repo", None)
    if repo is None:
        raise RuntimeError("MomentoRepo não configurado no app")
    return repo


ContextoDep = Annotated[t.Contexto, Depends(obter_contexto)]
MomentoRepoDep = Annotated[MomentoRepo, Depends(momento_repo)]


# --- Schemas -------------------------------------------------------------

class MomentoResposta(BaseModel):
    """Campos públicos de um Momento."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    resumo: str
    trecho_original: str
    categoria: t.Categoria
    envolve_conflito: bool
    data_do_acontecimento: date | None = None
    data_do_registro: date
    estado_classificacao: t.EstadoClassificacao
    emocoes: list[dict] = Field(default_factory=list)


class MomentosResposta(BaseModel):
    itens: list[MomentoResposta] = Field(default_factory=list)
    proximo_cursor: str | None = None


class EditarMomentoRequest(BaseModel):
    """Revisão esperada e campos a alterar; omitidos permanecem como estão."""

    revisao: int
    resumo: str | None = None
    trecho_original: str | None = None
    categoria: t.Categoria | None = None
    envolve_conflito: bool | None = None
    data_do_acontecimento: date | None = None
    data_do_registro: date | None = None
    estado_classificacao: t.EstadoClassificacao | None = None
    emocoes: list[dict] | None = None


class RevisaoRequest(BaseModel):
    revisao: int


# --- Rotas ---------------------------------------------------------------

@router.get("/v1/momentos", response_model=MomentosResposta)
def listar_momentos(
    contexto: ContextoDep,
    repo: MomentoRepoDep,
    inicio: date | None = None,
    fim: date | None = None,
    categoria: str | None = None,
    cursor: str | None = None,
) -> MomentosResposta:
    """Lista os Momentos do diário, com filtros de data e categoria."""
    pagina = repo.listar(contexto.diario_id, inicio, fim, categoria, cursor)
    return MomentosResposta(
        itens=[MomentoResposta.model_validate(m) for m in pagina.itens],
        proximo_cursor=pagina.proximo_cursor,
    )


@router.get("/v1/momentos/{id}", response_model=MomentoResposta)
def obter_momento(id: str, contexto: ContextoDep, repo: MomentoRepoDep) -> MomentoResposta:
    """Consulta um Momento autorizado (ausente ou de outro diário → 404)."""
    momento = repo.obter(contexto.diario_id, id)
    if momento is None:
        raise NaoEncontrado("momento não encontrado")
    return MomentoResposta.model_validate(momento)


@router.patch("/v1/momentos/{id}", response_model=MomentoResposta)
def editar_momento(
    id: str, corpo: EditarMomentoRequest, contexto: ContextoDep, repo: MomentoRepoDep
) -> MomentoResposta:
    """Corrige um Momento autorizado, exigindo a revisão esperada."""
    campos = {
        campo: valor
        for campo, valor in corpo.model_dump(exclude_unset=True).items()
        if campo != "revisao" and (valor is not None or campo == "data_do_acontecimento")
    }
    momento = repo.editar(contexto.diario_id, id, corpo.revisao, campos)
    return MomentoResposta.model_validate(momento)


@router.delete("/v1/momentos/{id}", status_code=204)
def excluir_momento(
    id: str, corpo: RevisaoRequest, contexto: ContextoDep, repo: MomentoRepoDep
) -> None:
    """Remove um Momento autorizado, exigindo a revisão esperada."""
    repo.excluir(contexto.diario_id, id, corpo.revisao)
