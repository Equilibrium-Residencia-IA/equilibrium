"""`POST /v1/acoes/{id}/desfazer` (§3): reverte uma gravação automática do turno.

Regras (§3 e §2 "acoes_dominio"):
- a ação precisa ser da conta (senão 404) e estar `confirmado`, dentro da janela (senão 409);
- a revisão atual do recurso precisa ser a que a ação produziu: uma edição posterior
  prevalece e o desfazer devolve 409 sem mexer em nada;
- Momento criado → excluído; memória criada → excluída; memória atualizada → volta ao
  texto anterior (nova revisão).
"""

from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from equilibrium.api.deps import obter_contexto
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import AcaoRepo, PerfilRepo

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


def _tipo(acao: t.Acao) -> t.TipoEfeito:
    if acao.dominio == "momentos":
        return "momento_criado"
    return "memoria_perfil_criada" if acao.operacao == "criar" else "memoria_perfil_atualizada"


def _acao_desfazivel(acoes: AcaoRepo, contexto: t.Contexto, acao_id: str) -> t.Acao:
    acao = acoes.obter(contexto.usuario_id, acao_id)
    if acao is None or acao.diario_id != contexto.diario_id:
        raise NaoEncontrado("ação não encontrada")
    if acao.operacao not in ("criar", "atualizar"):
        raise Conflito("só gravações automáticas do turno podem ser desfeitas")
    if acao.estado == "desfeita":
        raise Conflito("ação já desfeita")
    if acao.estado != "confirmado":
        raise Conflito("ação ainda não confirmada")
    if acao.vence_em and datetime.fromisoformat(acao.vence_em) < datetime.now(timezone.utc):
        raise Conflito("prazo para desfazer encerrado")
    return acao


def _desfazer_perfil(repo: PerfilRepo, contexto: t.Contexto, acao: t.Acao) -> None:
    atual = next((m for m in repo.listar(contexto.usuario_id, None) if m.id == acao.alvo_id), None)
    if atual is None:
        raise NaoEncontrado("memória não encontrada")
    if atual.revisao != acao.revisao_efetivada:
        raise Conflito("a memória foi alterada depois da gravação")
    if acao.operacao == "criar":
        repo.excluir(contexto.usuario_id, acao.alvo_id, atual.revisao)
    else:
        anterior = acao.payload.get("declarado_em_anterior")
        repo.editar(contexto.usuario_id, acao.alvo_id, atual.revisao, {
            "texto": acao.payload["texto_anterior"],
            "declarado_em": datetime.fromisoformat(anterior).date() if anterior else None,
        })


@router.post("/v1/acoes/{acao_id}/desfazer", response_model=DesfazerResposta)
def desfazer(acao_id: str, request: Request, contexto: ContextoDep, acoes: AcaoRepoDep) -> DesfazerResposta:
    acao = _acao_desfazivel(acoes, contexto, acao_id)
    if acao.dominio == "momentos":
        repo = request.app.state.momento_repo
        atual = repo.obter(contexto.diario_id, acao.alvo_id)
        if atual is None:
            raise NaoEncontrado("registro não encontrado")
        if atual.revisao != acao.revisao_efetivada:
            raise Conflito("o registro foi alterado depois da gravação")
        repo.excluir(contexto.diario_id, acao.alvo_id, atual.revisao)
        acoes.marcar(acao.id, "desfeita")
    else:
        transacao = request.app.state.transacao_perfil
        with transacao() if transacao else nullcontext((request.app.state.perfil_repo, acoes)) as (perfil, acoes_tx):
            _desfazer_perfil(perfil, contexto, acao)
            acoes_tx.marcar(acao.id, "desfeita")

    return DesfazerResposta(acao_id=acao.id, estado="desfeita", tipo=_tipo(acao), recurso_id=acao.alvo_id)
