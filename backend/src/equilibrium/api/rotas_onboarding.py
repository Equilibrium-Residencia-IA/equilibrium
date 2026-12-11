"""`GET`/`PUT /v1/perfil/onboarding` (§1, §3): anamnese determinística no mesmo Perfil do Chat.

- GET: versão publicada em uso, campos e o que já foi registrado para a conta.
- PUT: versão do formulário + respostas por ID de campo, cada uma com a revisão esperada
  (`null` só para criação nova). O lote é validado contra a versão e aplicado numa
  transação: revisão antiga, item arquivado ou excluído → 409 e nada muda. Valor idêntico
  não gera revisão. Campo omitido preserva o valor anterior.

O esquema concreto dos campos depende do questionário, que ainda está em aberto: as rotas
servem qualquer versão publicada em `formularios_anamnese`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from equilibrium.api.deps import obter_contexto
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.onboarding import validar
from equilibrium.dominio.portas import OnboardingRepo

router = APIRouter()


def onboarding_repo(request: Request) -> OnboardingRepo:
    repo = getattr(request.app.state, "onboarding_repo", None)
    if repo is None:
        raise RuntimeError("OnboardingRepo não configurado no app")
    return repo


ContextoDep = Annotated[t.Contexto, Depends(obter_contexto)]
RepoDep = Annotated[OnboardingRepo, Depends(onboarding_repo)]


class CampoResposta(BaseModel):
    campo_id: str
    chave_semantica: str
    tipo: t.TipoCampo
    regras: dict = Field(default_factory=dict)


class ItemResposta(BaseModel):
    memoria_id: str
    valor: Any = None
    texto: str
    revisao: int
    estado: t.EstadoMemoria


class OnboardingResposta(BaseModel):
    versao_formulario: str | None = None
    campos: list[CampoResposta] = Field(default_factory=list)
    respostas: dict[str, ItemResposta] = Field(default_factory=dict)


class RespostaCampo(BaseModel):
    valor: Any
    revisao_esperada: int | None = None


class OnboardingRequest(BaseModel):
    versao_formulario: str
    respostas: dict[str, RespostaCampo]


def _corpo(formulario: t.FormularioAnamnese, itens: list[t.ItemOnboarding]) -> OnboardingResposta:
    return OnboardingResposta(
        versao_formulario=formulario.versao,
        campos=[CampoResposta(campo_id=c.campo_id, chave_semantica=c.chave_semantica, tipo=c.tipo,
                              regras=c.regras) for c in formulario.campos],
        respostas={i.campo_id: ItemResposta(memoria_id=i.memoria_id, valor=i.valor, texto=i.texto,
                                            revisao=i.revisao, estado=i.estado) for i in itens},
    )


@router.get("/v1/perfil/onboarding", response_model=OnboardingResposta)
def consultar_onboarding(contexto: ContextoDep, repo: RepoDep) -> OnboardingResposta:
    formulario = repo.formulario()
    if formulario is None:
        return OnboardingResposta()  # nenhum questionário publicado ainda
    return _corpo(formulario, repo.estado(contexto.usuario_id, formulario))


@router.put("/v1/perfil/onboarding", response_model=OnboardingResposta)
def gravar_onboarding(corpo: OnboardingRequest, contexto: ContextoDep, repo: RepoDep):
    formulario = repo.formulario(corpo.versao_formulario)
    if formulario is None:
        raise NaoEncontrado("versão de formulário não publicada")
    respostas = [t.RespostaOnboarding(campo_id=cid, valor=r.valor, revisao_esperada=r.revisao_esperada)
                 for cid, r in corpo.respostas.items()]
    erros = validar(formulario, respostas)
    if erros:
        return JSONResponse(status_code=422, content={
            "codigo": "respostas_invalidas", "mensagem": "Algumas respostas não passaram na validação.",
            "request_id": contexto.request_id, "campos": erros,
        })
    try:
        repo.aplicar(contexto.usuario_id, formulario, respostas, datetime.now(timezone.utc).date())
    except Conflito:
        raise  # 409: lote cancelado inteiro
    return _corpo(formulario, repo.estado(contexto.usuario_id, formulario))
