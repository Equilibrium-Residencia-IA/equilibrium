"""`GET`/`PUT /v1/perfil/onboarding` (§1, §3): anamnese determinística no mesmo Perfil do Chat.

- GET: versão publicada em uso, campos e o que já foi registrado para a conta.
- PUT: versão do formulário + respostas por ID de campo, cada uma com a revisão esperada
  (`null` só para criação nova). O lote é validado contra a versão e aplicado numa
  transação: revisão antiga, item arquivado ou excluído → 409 e nada muda. Valor idêntico
  não gera revisão. Campo omitido preserva o valor anterior.

As rotas servem a versão publicada em `formularios_anamnese` (hoje `anamnese-v1`, esquema em
`dominio/formularios/`). Campos sensíveis (sono) só existem com a flag ligada. Campos de escolha aceitam
`texto_livre`; "prefiro não responder" é omitir o campo; o campo `lista` (rede de apoio) devolve um item por
pessoa, e item ausente de um novo envio é preservado.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from equilibrium.api import auditoria, ids
from equilibrium.api.deps import obter_contexto
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.dominio import formulario_anamnese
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
    pergunta: str = ""
    obrigatorio: bool = False
    sensivel: bool = False
    ordem: int = 0
    regras: dict = Field(default_factory=dict)


class ItemResposta(BaseModel):
    memoria_id: ids.IdMemoria
    valor: Any = None
    texto: str
    texto_livre: str | None = None
    revisao: int
    estado: t.EstadoMemoria


class ListaResposta(BaseModel):
    """Campo `lista`: um item do Perfil por pessoa, cada um com a sua revisão."""

    itens: list[ItemResposta] = Field(default_factory=list)


class OnboardingResposta(BaseModel):
    versao_formulario: str | None = None
    campos: list[CampoResposta] = Field(default_factory=list)
    respostas: dict[str, ItemResposta | ListaResposta] = Field(default_factory=dict)


class RespostaCampo(BaseModel):
    valor: Any = None  # omitido só quando há `texto_livre`
    revisao_esperada: int | None = None
    texto_livre: str | None = None


class OnboardingRequest(BaseModel):
    versao_formulario: str
    respostas: dict[str, RespostaCampo]


def _hoje(contexto: t.Contexto, repo: OnboardingRepo) -> date:
    """Data de calendário no fuso da conta (§1, datas do domínio)."""
    return repo.data_local(contexto.usuario_id)


def _item(i: t.ItemOnboarding) -> ItemResposta:
    return ItemResposta(memoria_id=i.memoria_id, valor=i.valor, texto=i.texto, texto_livre=i.texto_livre,
                        revisao=i.revisao, estado=i.estado)


def _corpo(formulario: t.FormularioAnamnese, itens: list[t.ItemOnboarding]) -> OnboardingResposta:
    listas = {c.campo_id for c in formulario.campos if c.tipo == "lista"}
    respostas: dict[str, ItemResposta | ListaResposta] = {}
    for i in itens:
        if i.campo_id in listas:
            respostas.setdefault(i.campo_id, ListaResposta()).itens.append(_item(i))  # type: ignore[union-attr]
        else:
            respostas[i.campo_id] = _item(i)
    return OnboardingResposta(
        versao_formulario=formulario.versao,
        campos=[CampoResposta(campo_id=c.campo_id, chave_semantica=c.chave_semantica, tipo=c.tipo,
                              pergunta=c.pergunta, obrigatorio=bool((c.regras or {}).get("obrigatorio")),
                              sensivel=c.sensivel, ordem=c.ordem,
                              regras={k: v for k, v in (c.regras or {}).items() if k not in ("flag", "obrigatorio")})
                for c in formulario.campos],
        respostas=respostas,
    )


@router.get("/v1/perfil/onboarding", response_model=OnboardingResposta)
def consultar_onboarding(contexto: ContextoDep, repo: RepoDep) -> OnboardingResposta:
    formulario = repo.formulario()
    if formulario is None:
        return OnboardingResposta()  # nenhum questionário publicado ainda
    formulario = formulario_anamnese.visivel(formulario)
    return _corpo(formulario, repo.estado(contexto.usuario_id, formulario))


@router.put("/v1/perfil/onboarding", response_model=OnboardingResposta)
def gravar_onboarding(corpo: OnboardingRequest, request: Request, contexto: ContextoDep, repo: RepoDep):
    formulario = repo.formulario(corpo.versao_formulario)
    if formulario is None:
        raise NaoEncontrado("versão de formulário não publicada")
    formulario = formulario_anamnese.visivel(formulario)  # campo desligado por flag = campo desconhecido
    respostas = [t.RespostaOnboarding(campo_id=cid, valor=r.valor, revisao_esperada=r.revisao_esperada,
                                      texto_livre=r.texto_livre)
                 for cid, r in corpo.respostas.items()]
    erros = validar(formulario, respostas)
    if erros:
        return JSONResponse(status_code=422, content={
            "codigo": "respostas_invalidas", "mensagem": "Algumas respostas não passaram na validação.",
            "request_id": contexto.request_id, "campos": erros,
        })
    with auditoria.auditado(request, contexto, "onboarding.gravar", "formulario", corpo.versao_formulario):
        repo.aplicar(contexto.usuario_id, formulario, respostas, _hoje(contexto, repo))  # Conflito = 409: lote cancelado
    return _corpo(formulario, repo.estado(contexto.usuario_id, formulario))
