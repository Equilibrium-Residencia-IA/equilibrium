"""`POST /v1/acoes/{id}/desfazer` (§3): reverte uma gravação automática do turno.

Regras (§3 e §2 "acoes_dominio"):
- a ação precisa ser da conta (senão 404) e estar `confirmado`, dentro da janela (senão 409);
- a revisão atual do recurso precisa ser a que a ação produziu: uma edição posterior
  prevalece e o desfazer devolve 409 sem mexer em nada;
- Momento criado → excluído; memória criada → excluída; memória atualizada → volta ao
  texto anterior (nova revisão).
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from equilibrium.acoes.servico import desfazer_acao
from equilibrium.api.deps import obter_contexto
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import AcaoRepo

router = APIRouter()


def acao_repo(request: Request) -> AcaoRepo:
    repo = getattr(request.app.state, "acao_repo", None)
    if repo is None:
        raise RuntimeError("AcaoRepo não configurado no app")
    return repo


ContextoDep = Annotated[t.Contexto, Depends(obter_contexto)]
AcaoRepoDep = Annotated[AcaoRepo, Depends(acao_repo)]


class DesfazerResposta(BaseModel):
    acao_id: str
    estado: t.EstadoAcao
    tipo: t.TipoEfeito
    recurso_id: str


@router.post("/v1/acoes/{acao_id}/desfazer", response_model=DesfazerResposta)
def desfazer(acao_id: str, request: Request, contexto: ContextoDep, acoes: AcaoRepoDep) -> DesfazerResposta:
    resultado = desfazer_acao(
        contexto=contexto,
        acao_id=acao_id,
        acoes=acoes,
        momento_repo=getattr(request.app.state, "momento_repo", None),
        escrita_momentos=getattr(request.app.state, "escrita_momentos", None),
        perfil_repo=getattr(request.app.state, "perfil_repo", None),
        transacao_perfil=getattr(request.app.state, "transacao_perfil", None),
        agora=datetime.now(timezone.utc),
    )
    return DesfazerResposta(**asdict(resultado))
