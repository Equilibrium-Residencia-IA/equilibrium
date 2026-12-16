"""Consentimento dos Termos (decisão 10a, §6): `GET/POST /v1/me/consentimentos` e `DELETE /v1/me/consentimentos/{finalidade}`.

Duas finalidades separadas (`termos_e_privacidade` e `dados_de_saude`), sempre por versão do termo. O aceite vale
só para a versão vigente. Aceitar é idempotente. Cada operação é auditada, sem conteúdo pessoal. Nesta primeira
versão a API informa o estado do consentimento, mas não bloqueia as demais rotas por falta de aceite (decisão de
produto pendente: quem aplica o bloqueio é o cliente).
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from equilibrium.api import auditoria
from equilibrium.api.deps import ContextoDep
from equilibrium.bordas.erros import EntradaInvalida, NaoEncontrado
from equilibrium.dominio import consentimentos as c

router = APIRouter()


class ConsentimentoItem(BaseModel):
    finalidade: str
    versao: str
    aceito_em: datetime


class ConsentimentosResposta(BaseModel):
    versao_vigente: str
    finalidades_exigidas: list[str]
    itens: list[ConsentimentoItem]
    completo: bool = Field(description="Verdadeiro quando todas as finalidades da versão vigente estão aceitas.")


class AceiteRequest(BaseModel):
    versao: str = Field(min_length=1, max_length=64)
    finalidades: list[str] = Field(min_length=1, max_length=len(c.FINALIDADES))


def _repo(request: Request) -> c.ConsentimentoRepo:
    repo = getattr(request.app.state, "consentimento_repo", None)
    if repo is None:
        raise RuntimeError("ConsentimentoRepo não configurado no app")
    return repo


def _estado(repo: c.ConsentimentoRepo, usuario_id: str) -> ConsentimentosResposta:
    itens = c.vigentes(repo.listar(usuario_id))
    return ConsentimentosResposta(
        versao_vigente=c.versao_vigente(), finalidades_exigidas=list(c.FINALIDADES),
        itens=[ConsentimentoItem(finalidade=i.finalidade, versao=i.versao, aceito_em=i.aceito_em) for i in itens],
        completo=c.completo(itens))


@router.get("/v1/me/consentimentos", response_model=ConsentimentosResposta)
def consultar(request: Request, contexto: ContextoDep) -> ConsentimentosResposta:
    """Estado do consentimento da conta para a versão vigente do termo."""
    return _estado(_repo(request), contexto.usuario_id)


@router.post("/v1/me/consentimentos", response_model=ConsentimentosResposta)
def aceitar(corpo: AceiteRequest, request: Request, contexto: ContextoDep) -> ConsentimentosResposta:
    """Registra o aceite de uma ou mais finalidades da versão vigente. Repetir o mesmo aceite é inofensivo."""
    if corpo.versao != c.versao_vigente():
        raise EntradaInvalida("Esta não é a versão vigente dos termos.", codigo="versao_desatualizada")
    finalidades = list(dict.fromkeys(corpo.finalidades))
    if any(f not in c.FINALIDADES for f in finalidades):
        raise EntradaInvalida("Finalidade de consentimento desconhecida.", codigo="finalidade_invalida")
    repo = _repo(request)
    with auditoria.auditado(request, contexto, "consentimento.aceitar", "consentimento", ",".join(finalidades)):
        repo.aceitar(contexto.usuario_id, corpo.versao, finalidades, contexto.request_id)
    return _estado(repo, contexto.usuario_id)


@router.delete("/v1/me/consentimentos/{finalidade}", response_model=ConsentimentosResposta)
def revogar(finalidade: str, request: Request, contexto: ContextoDep) -> ConsentimentosResposta:
    """Retira o consentimento de uma finalidade da versão vigente. 404 se não havia aceite ativo."""
    if finalidade not in c.FINALIDADES:
        raise NaoEncontrado("consentimento não encontrado")
    repo = _repo(request)
    with auditoria.auditado(request, contexto, "consentimento.revogar", "consentimento", finalidade):
        if not repo.revogar(contexto.usuario_id, finalidade, c.versao_vigente()):
            raise NaoEncontrado("consentimento não encontrado")
    return _estado(repo, contexto.usuario_id)
