"""Orquestração do envio de turno sem dependências HTTP."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Callable, Sequence

from equilibrium.bordas.erros import NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import ChatRepo

TurnoService = Callable[[t.Contexto, str], t.ResultadoTurno]
Reconciliador = Callable[[t.Contexto, t.Turno], t.ResultadoTurno]


@dataclass(frozen=True, slots=True)
class EnvioTurno:
    """Resultado do envio de um turno (funcional ou erro técnico)."""

    turno_id: str | None = None
    estado: t.EstadoTurno | None = None
    resposta: str = ""
    efeitos: Sequence[Any] = ()
    codigo: t.CodigoTurno | None = None
    apoio_proximo_disponivel: bool | None = None
    conversa_encerrada: bool = False


def _autorizar_conversa(repo: ChatRepo, usuario_id: str, conversa_id: str) -> None:
    conversa = repo.obter_ativa(usuario_id)
    if conversa is None or conversa.id != conversa_id:
        raise NaoEncontrado("Conversa não encontrada")


def _concluir(
    repo: ChatRepo,
    contexto: t.Contexto,
    turno: t.Turno,
    mensagem: str,
    decisao: t.ResultadoTurno,
    turno_service: TurnoService,
    reconciliador: Reconciliador | None,
) -> EnvioTurno:
    gravado = repo.concluir_turno(
        turno.id,
        decisao.estado,
        decisao.resposta,
        decisao.efeitos,
        codigo=decisao.codigo,
        mensagem_usuario=mensagem,
        encerrar_conversa=decisao.conversa_encerrada,
    )
    if not gravado:
        vigente = repo.obter_turno(turno.id)
        if vigente is None:
            raise NaoEncontrado("turno não encontrado")
        return _replay(
            repo, contexto, turno.conversa_id, vigente, mensagem, turno_service, reconciliador
        )
    if decisao.codigo is not None or decisao.estado is None:
        codigo = decisao.codigo or "turno_falhou"
        return EnvioTurno(turno_id=turno.id, efeitos=tuple(decisao.efeitos), codigo=codigo)
    return EnvioTurno(
        turno_id=turno.id,
        estado=decisao.estado,
        resposta=decisao.resposta,
        efeitos=tuple(decisao.efeitos),
        apoio_proximo_disponivel=(
            decisao.apoio_proximo_disponivel if decisao.estado == "interrompido_por_risco" else None
        ),
        conversa_encerrada=decisao.conversa_encerrada,
    )


def _replay(
    repo: ChatRepo,
    contexto: t.Contexto,
    conversa_id: str,
    turno: t.Turno,
    mensagem: str,
    turno_service: TurnoService,
    reconciliador: Reconciliador | None,
) -> EnvioTurno:
    if turno.estado is None and turno.codigo is None:
        turno = repo.encerrar_turno_abandonado(turno.id) or turno
    efeitos = tuple((turno.recibo or {}).get("efeitos", ()))
    if turno.codigo == "turno_em_reconciliacao":
        reconciliar = reconciliador if reconciliador is not None else getattr(turno_service, "reconciliar", None)
        if reconciliar is None:
            return EnvioTurno(turno_id=turno.id, efeitos=efeitos, codigo=turno.codigo)
        contexto_turno = replace(
            contexto, conversa_id=conversa_id, turno_id=turno.id, data_local=turno.data_local
        )
        decisao = reconciliar(contexto_turno, turno)
        if (turno.recibo or {}).get("abandonado") is True and decisao.codigo == "turno_em_reconciliacao":
            return EnvioTurno(
                turno_id=turno.id,
                efeitos=tuple(decisao.efeitos),
                codigo=decisao.codigo,
            )
        return _concluir(
            repo,
            contexto_turno,
            turno,
            mensagem,
            decisao,
            turno_service,
            reconciliador,
        )
    if turno.codigo is not None:
        return EnvioTurno(turno_id=turno.id, efeitos=efeitos, codigo=turno.codigo)
    if turno.estado is None:
        return EnvioTurno(turno_id=turno.id, codigo="turno_em_processamento")
    recibo = turno.recibo or {}
    return EnvioTurno(
        turno_id=turno.id,
        estado=turno.estado or "respondido",
        resposta=recibo.get("resposta", ""),
        efeitos=efeitos,
        apoio_proximo_disponivel=True if turno.estado == "interrompido_por_risco" else None,
        conversa_encerrada=bool(recibo.get("conversa_encerrada", False)),
    )


def enviar_turno(
    repo: ChatRepo,
    turno_service: TurnoService,
    contexto: t.Contexto,
    conversa_id: str,
    chave: str,
    hash_requisicao: str,
    mensagem: str,
    reconciliador: Reconciliador | None = None,
) -> EnvioTurno:
    """Reserva e conclui um turno (ou faz replay idempotente), sem camada HTTP."""
    _autorizar_conversa(repo, contexto.usuario_id, conversa_id)

    existente = repo.turno_por_chave(conversa_id, chave)
    if existente is not None:
        if existente.hash_requisicao != hash_requisicao:
            return EnvioTurno(turno_id=existente.id, codigo="chave_idempotencia_em_conflito")
        return _replay(
            repo, contexto, conversa_id, existente, mensagem, turno_service, reconciliador
        )

    resultado = repo.reservar_turno(conversa_id, chave, hash_requisicao)
    if isinstance(resultado, str):
        turno = repo.turno_por_chave(conversa_id, chave)
        return EnvioTurno(turno_id=turno.id if turno else None, codigo=resultado)
    if resultado.estado is not None or resultado.codigo is not None:
        return _replay(
            repo, contexto, conversa_id, resultado, mensagem, turno_service, reconciliador
        )

    turno = resultado
    contexto_turno = replace(
        contexto, conversa_id=conversa_id, turno_id=turno.id, data_local=turno.data_local
    )
    try:
        decisao = turno_service(contexto_turno, mensagem)
    except Exception:
        repo.concluir_turno(
            turno.id, None, "", (), codigo="turno_falhou", mensagem_usuario=mensagem
        )
        raise
    return _concluir(
        repo, contexto_turno, turno, mensagem, decisao, turno_service, reconciliador
    )
