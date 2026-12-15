"""Políticas e operações de desfazer ações automáticas do turno."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import AcaoRepo, MomentoRepo, PerfilRepo


@dataclass(frozen=True)
class ResultadoDesfazer:
    acao_id: str
    estado: t.EstadoAcao
    tipo: t.TipoEfeito
    recurso_id: str


def _tipo(acao: t.Acao) -> t.TipoEfeito:
    if acao.dominio == "momentos":
        return "momento_criado"
    return "memoria_perfil_criada" if acao.operacao == "criar" else "memoria_perfil_atualizada"


def _acao_desfazivel(acoes: AcaoRepo, contexto: t.Contexto, acao_id: str, agora: datetime) -> t.Acao:
    acao = acoes.obter(contexto.usuario_id, acao_id)
    if acao is None or acao.diario_id != contexto.diario_id:
        raise NaoEncontrado("ação não encontrada")
    if acao.operacao not in ("criar", "atualizar"):
        raise Conflito("só gravações automáticas do turno podem ser desfeitas")
    if acao.estado == "desfeita":
        raise Conflito("ação já desfeita")
    if acao.estado != "confirmado":
        raise Conflito("ação ainda não confirmada")
    if acao.vence_em and datetime.fromisoformat(acao.vence_em) < agora:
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
            "revisao_sincronizacao": acao.payload.get("revisao_sincronizacao_anterior"),
        })


def desfazer_acao(
    *,
    contexto: t.Contexto,
    acao_id: str,
    acoes: AcaoRepo,
    momento_repo: MomentoRepo | None = None,
    escrita_momentos: Any = None,
    perfil_repo: PerfilRepo | None = None,
    transacao_perfil: Callable[[], AbstractContextManager[tuple[PerfilRepo, AcaoRepo]]] | None = None,
    agora: datetime,
) -> ResultadoDesfazer:
    acao = _acao_desfazivel(acoes, contexto, acao_id, agora)
    if acao.dominio == "momentos":
        if escrita_momentos is not None:
            escrita_momentos.desfazer(acao)
        else:
            if momento_repo is None:
                raise RuntimeError("MomentoRepo não configurado")
            atual = momento_repo.obter(contexto.diario_id, acao.alvo_id)
            if atual is None:
                raise NaoEncontrado("registro não encontrado")
            if atual.revisao != acao.revisao_efetivada:
                raise Conflito("o registro foi alterado depois da gravação")
            momento_repo.excluir(contexto.diario_id, acao.alvo_id, atual.revisao)
            acoes.marcar(acao.id, "desfeita")
    else:
        if transacao_perfil is None and perfil_repo is None:
            raise RuntimeError("PerfilRepo não configurado")
        with transacao_perfil() if transacao_perfil else nullcontext((perfil_repo, acoes)) as (perfil, acoes_tx):
            assert perfil is not None
            _desfazer_perfil(perfil, contexto, acao)
            acoes_tx.marcar(acao.id, "desfeita")

    return ResultadoDesfazer(acao_id=acao.id, estado="desfeita", tipo=_tipo(acao), recurso_id=acao.alvo_id)
