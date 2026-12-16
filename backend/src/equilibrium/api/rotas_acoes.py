"""`POST /v1/acoes/{id}/desfazer` (§3): reverte uma gravação automática do turno.

Regras (§3 e §2 "acoes_dominio"):
- a ação precisa ser da conta (senão 404) e estar `confirmado`, dentro da janela (senão 409);
- a revisão atual do recurso precisa ser a que a ação produziu: uma edição posterior
  prevalece e o desfazer devolve 409 sem mexer em nada;
- Momento criado → excluído; memória criada → excluída; memória atualizada → volta ao
  texto anterior (nova revisão).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, field_serializer

from equilibrium.api import auditoria, ids
from equilibrium.api.deps import obter_contexto
from equilibrium.bordas.erros import Conflito, NaoEncontrado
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
    acao_id: ids.IdAcao
    estado: t.EstadoAcao
    tipo: t.TipoEfeito
    recurso_id: str

    @field_serializer("recurso_id")
    def _recurso(self, valor: str) -> str:
        return ids.publico("mom" if self.tipo == "momento_criado" else "mem", valor)


def _tipo(acao: t.Acao) -> t.TipoEfeito:
    if acao.dominio == "momentos":
        return "momento_criado"
    return "memoria_perfil_criada" if acao.operacao == "criar" else "memoria_perfil_atualizada"


@router.post("/v1/acoes/{acao_id}/desfazer", response_model=DesfazerResposta)
def desfazer(acao_id: ids.EntradaAcao, request: Request, contexto: ContextoDep, acoes: AcaoRepoDep) -> DesfazerResposta:
    with auditoria.auditado(request, contexto, "acao.desfazer", "acao", ids.publico("act", acao_id)):
        return _desfazer(acao_id, request, contexto, acoes)


def _desfazer(acao_id: str, request: Request, contexto: ContextoDep, acoes: AcaoRepoDep) -> DesfazerResposta:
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

    revisao = acao.revisao_efetivada
    if acao.dominio == "momentos":
        repo = request.app.state.momento_repo
        with acoes.travar(f"momento:{contexto.diario_id}:{acao.alvo_id}"):  # mesma trava das edições (§3)
            atual = repo.obter(contexto.diario_id, acao.alvo_id)
            if atual is None:
                raise NaoEncontrado("registro não encontrado")
            if atual.revisao != revisao:
                raise Conflito("o registro foi alterado depois da gravação")
            repo.excluir(contexto.diario_id, acao.alvo_id, atual.revisao)
    else:
        repo = request.app.state.perfil_repo
        atual = next((m for m in repo.listar(contexto.usuario_id, None) if m.id == acao.alvo_id), None)
        if atual is None:
            raise NaoEncontrado("memória não encontrada")
        if atual.revisao != revisao:
            raise Conflito("a memória foi alterada depois da gravação")
        if acao.operacao == "criar":
            repo.excluir(contexto.usuario_id, acao.alvo_id, atual.revisao)
        else:
            anterior = acao.payload.get("declarado_em_anterior")
            repo.editar(contexto.usuario_id, acao.alvo_id, atual.revisao, {
                "texto": acao.payload["texto_anterior"],
                "declarado_em": datetime.fromisoformat(anterior).date() if anterior else None,
            })

    acoes.marcar(acao.id, "desfeita")
    return DesfazerResposta(acao_id=acao.id, estado="desfeita", tipo=_tipo(acao), recurso_id=acao.alvo_id)
