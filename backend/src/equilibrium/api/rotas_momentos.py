"""Rotas HTTP dos Momentos (§3). Identidade e repositório vêm por dependência.

O roteador é autônomo: o wiring em `app.py` injeta `MomentoRepo` em
`app.state.momento_repo` e inclui este `router`.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from equilibrium.api import auditoria, ids
from equilibrium.api.deps import obter_contexto
from equilibrium.api.limites_http import LimitePagina, validar_intervalo
from equilibrium import limites
from equilibrium.bordas.erros import Conflito, NaoEncontrado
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

    id: ids.IdMomento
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
    # Classificação e emoções não são editáveis pelo cliente: são inferência do JEV (§4).


class RevisaoRequest(BaseModel):
    revisao: int


# --- Rotas ---------------------------------------------------------------

@router.get("/v1/momentos", response_model=MomentosResposta)
def listar_momentos(
    contexto: ContextoDep,
    repo: MomentoRepoDep,
    limite: LimitePagina,
    inicio: date | None = None,
    fim: date | None = None,
    categoria: str | None = None,
    cursor: str | None = None,
) -> MomentosResposta:
    """Lista os Momentos do diário, com filtros de data e categoria, em páginas por cursor (padrão 20, máx. 100)."""
    validar_intervalo(inicio, fim, limites.atuais().consulta_max_dias)
    pagina = repo.listar(contexto.diario_id, inicio, fim, categoria, cursor, limite)
    return MomentosResposta(
        itens=[MomentoResposta.model_validate(m) for m in pagina.itens],
        proximo_cursor=pagina.proximo_cursor,
    )


@router.get("/v1/momentos/{id}", response_model=MomentoResposta)
def obter_momento(id: ids.EntradaMomento, contexto: ContextoDep, repo: MomentoRepoDep) -> MomentoResposta:
    """Consulta um Momento autorizado (ausente ou de outro diário → 404)."""
    momento = repo.obter(contexto.diario_id, id)
    if momento is None:
        raise NaoEncontrado("momento não encontrado")
    return MomentoResposta.model_validate(momento)


@router.patch("/v1/momentos/{id}", response_model=MomentoResposta)
def editar_momento(
    id: ids.EntradaMomento, corpo: EditarMomentoRequest, request: Request, contexto: ContextoDep,
    repo: MomentoRepoDep,
) -> MomentoResposta:
    """Corrige um Momento autorizado, exigindo a revisão esperada."""
    campos = {
        campo: valor
        for campo, valor in corpo.model_dump(exclude_unset=True).items()
        if campo != "revisao" and (valor is not None or campo == "data_do_acontecimento")
    }
    if "trecho_original" in campos:
        atual = repo.obter(contexto.diario_id, id)
        if atual is not None and atual.trecho_original != campos["trecho_original"]:
            # Editar o trecho invalida os rótulos antigos e reclassifica a nova revisão (§4).
            # Sem classificador ou com falha: lista vazia e `indisponivel`.
            campos["estado_classificacao"], campos["emocoes"] = _reclassificar(
                request, campos["trecho_original"]
            )
    with auditoria.auditado(request, contexto, "momento.editar", "momento", ids.publico("mom", id)):
        momento = _com_acao(request, contexto, id, "editar", corpo.revisao,
                            lambda: repo.editar(contexto.diario_id, id, corpo.revisao, campos))
    return MomentoResposta.model_validate(momento)


def _reclassificar(request: Request, trecho: str) -> tuple[t.EstadoClassificacao, list]:
    classificacao = getattr(request.app.state, "classificacao", None)
    if classificacao is None:
        return "indisponivel", []
    try:
        estado, emocoes = classificacao.classificar(trecho)
    except Exception:  # noqa: BLE001
        return "indisponivel", []
    return estado, (list(emocoes) if estado == "classificada" else [])


@router.delete("/v1/momentos/{id}", status_code=204)
def excluir_momento(
    id: ids.EntradaMomento, corpo: RevisaoRequest, request: Request, contexto: ContextoDep, repo: MomentoRepoDep
) -> None:
    """Remove um Momento autorizado, exigindo a revisão esperada."""
    with auditoria.auditado(request, contexto, "momento.excluir", "momento", ids.publico("mom", id)):
        _com_acao(request, contexto, id, "excluir", corpo.revisao,
                  lambda: repo.excluir(contexto.diario_id, id, corpo.revisao))


def _com_acao(request: Request, contexto: t.Contexto, momento_id: str, operacao: t.OperacaoAcao,
              revisao: int, escrever):
    """Protocolo de escrita da §5: ação pendente antes de mexer no ChromaDB, confirmada depois.

    A confirmação sobe a revisão do diário (o worker usa isso para não misturar revisões).
    Recusa antes de escrever (404, 409, campo inválido) descarta a ação; qualquer outra
    falha deixa a ação incerta, fora da projeção do worker até a reconciliação.
    """
    acoes = getattr(request.app.state, "acao_repo", None)
    if acoes is None:
        return escrever()
    # Edições, exclusões e desfazer do mesmo Momento são serializados (§3); a revisão é checada dentro da trava.
    with acoes.travar(f"momento:{contexto.diario_id}:{momento_id}"):
        return _escrever_com_acao(acoes, contexto, momento_id, operacao, revisao, escrever)


def _escrever_com_acao(acoes, contexto: t.Contexto, momento_id: str, operacao: t.OperacaoAcao, revisao: int,
                       escrever):
    acao = acoes.registrar(t.Acao(
        id=str(uuid.uuid4()), usuario_id=contexto.usuario_id, diario_id=contexto.diario_id, turno_id=None,
        dominio="momentos", operacao=operacao, alvo_id=momento_id, revisao_esperada=revisao,
    ))
    try:
        resultado = escrever()
    except (NaoEncontrado, Conflito, ValueError):
        acoes.marcar(acao.id, "descartada")
        raise
    except Exception:
        acoes.marcar(acao.id, "incerto")
        raise
    acoes.marcar(acao.id, "confirmado", getattr(resultado, "revisao", None))
    return resultado
