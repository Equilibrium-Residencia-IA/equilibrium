from __future__ import annotations

from datetime import datetime, timedelta

from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import ChatRepo


def _conflito(mensagem: str, codigo: str) -> Conflito:
    erro = Conflito(mensagem)
    setattr(erro, "codigo", codigo)
    return erro


def validar_elegibilidade(
    repo: ChatRepo,
    contexto: t.Contexto,
    turno_id: str,
    agora: datetime,
    janela: timedelta,
) -> t.Turno:
    turno = repo.obter_turno(turno_id)
    conversa = repo.obter_ativa(contexto.usuario_id)
    if turno is None or conversa is None or turno.conversa_id != conversa.id:
        raise NaoEncontrado("turno não encontrado")
    if turno.estado != "interrompido_por_risco":
        raise _conflito("o turno não tem alerta de triagem", "sem_elegibilidade")
    criado = datetime.fromisoformat(turno.criado_em) if turno.criado_em else None
    if criado is None or agora - criado > janela:
        raise _conflito("a busca de apoio próximo expirou para este turno", "elegibilidade_expirada")
    return turno
