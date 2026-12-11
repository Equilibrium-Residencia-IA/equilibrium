"""Rotas HTTP do backend (§3). A identidade chega resolvida em `Contexto`."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from datetime import date
from typing import Annotated, Callable

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from equilibrium.api.deps import ContextoDep, RepoDep
from equilibrium.bordas.erros import NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import ChatRepo

router = APIRouter()


# --- Schemas -------------------------------------------------------------

class ContaResposta(BaseModel):
    usuario_id: str
    diario_id: str


class ConversaResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    estado: str
    inicio: str | None = None
    encerramento: str | None = None


class MensagemResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    ordem: int
    papel: t.PapelMensagem
    texto: str
    turno_id: str | None = None


class ChatAtivoResposta(BaseModel):
    conversa: ConversaResposta | None = None
    mensagens: list[MensagemResposta] = Field(default_factory=list)
    proximo_cursor: str | None = None


class SubstituirChatRequest(BaseModel):
    conversa_esperada: str | None
    confirmar_exclusao: bool


class MensagensResposta(BaseModel):
    itens: list[MensagemResposta] = Field(default_factory=list)
    proximo_cursor: str | None = None


class TurnoRequest(BaseModel):
    mensagem: str = Field(min_length=1)


class EfeitoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    acao_id: str
    tipo: t.TipoEfeito
    recurso_id: str
    resumo: str
    data_do_acontecimento: date | None = None
    data_do_registro: date | None = None
    classificacao: t.EstadoClassificacao | None = None
    desfazivel: bool = False


class TurnoResposta(BaseModel):
    turno_id: str
    estado: t.EstadoTurno
    resposta: str
    efeitos: list[EfeitoResposta] = Field(default_factory=list)


# --- Serviço de turno (substituível) -------------------------------------

@dataclass(frozen=True)
class ResultadoTurno:
    """Decisão devolvida pelo serviço de turno."""

    estado: t.EstadoTurno = "respondido"
    resposta: str = "resposta provisória"
    efeitos: tuple[t.Efeito, ...] = ()


def turno_provisorio(contexto: t.Contexto, mensagem: str) -> ResultadoTurno:
    """Stub do serviço de turno real, que será entregue pela trilha A."""
    return ResultadoTurno()


TurnoService = Callable[[t.Contexto, str], ResultadoTurno]


# --- Auxiliares ----------------------------------------------------------

_STATUS_CODIGO_TURNO = {
    "turno_em_processamento": 409,
    "turno_em_reconciliacao": 409,
    "chave_idempotencia_em_conflito": 409,
    "turno_falhou": 503,
}

_MENSAGENS_CODIGO_TURNO = {
    "turno_em_processamento": "O turno ainda está em processamento.",
    "turno_em_reconciliacao": "O turno está em reconciliação.",
    "chave_idempotencia_em_conflito": "A chave de idempotência foi reutilizada com outro corpo.",
    "turno_falhou": "Falha técnica ao processar o turno.",
}


def _conversa_autorizada(repo: ChatRepo, usuario_id: str, conversa_id: str) -> t.Conversa:
    """Confirma que a conversa existe e está ativa para o usuário (senão 404)."""
    conversa = repo.obter_ativa(usuario_id)
    if conversa is None or conversa.id != conversa_id:
        raise NaoEncontrado("Conversa não encontrada")
    return conversa


def _hash_corpo(corpo: BaseModel) -> str:
    canonico = json.dumps(
        corpo.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def _resposta_turno(turno: t.Turno) -> TurnoResposta:
    recibo = turno.recibo or {}
    return TurnoResposta(
        turno_id=turno.id,
        estado=turno.estado or "respondido",
        resposta=recibo.get("resposta", ""),
        efeitos=[EfeitoResposta.model_validate(e) for e in recibo.get("efeitos", [])],
    )


def _erro_codigo(request_id: str, codigo: t.CodigoTurno, turno_id: str | None) -> JSONResponse:
    corpo = {
        "codigo": codigo,
        "mensagem": _MENSAGENS_CODIGO_TURNO[codigo],
        "request_id": request_id,
    }
    if turno_id:
        corpo["turno_id"] = turno_id
    return JSONResponse(status_code=_STATUS_CODIGO_TURNO[codigo], content=corpo)


# --- Rotas ---------------------------------------------------------------

@router.get("/health")
def health() -> dict:
    """Sonda de vida do processo."""
    return {"status": "ok"}


@router.get("/v1/me", response_model=ContaResposta)
def me(contexto: ContextoDep) -> ContaResposta:
    """Dados básicos da conta autenticada."""
    return ContaResposta(usuario_id=contexto.usuario_id, diario_id=contexto.diario_id)


@router.get("/v1/chat/ativo", response_model=ChatAtivoResposta)
def chat_ativo(contexto: ContextoDep, repo: RepoDep) -> ChatAtivoResposta:
    """Conversa ativa e primeiro lote de mensagens, ou `conversa: null`."""
    conversa = repo.obter_ativa(contexto.usuario_id)
    if conversa is None:
        return ChatAtivoResposta()
    pagina = repo.listar_mensagens(conversa.id, None)
    return ChatAtivoResposta(
        conversa=ConversaResposta.model_validate(conversa),
        mensagens=[MensagemResposta.model_validate(m) for m in pagina.itens],
        proximo_cursor=pagina.proximo_cursor,
    )


@router.post("/v1/chat/ativo", response_model=ConversaResposta)
def substituir_chat(
    corpo: SubstituirChatRequest, contexto: ContextoDep, repo: RepoDep
) -> ConversaResposta:
    """Cria ou substitui a conversa ativa (conflito de estado → 409)."""
    conversa = repo.substituir(contexto.usuario_id, corpo.conversa_esperada, corpo.confirmar_exclusao)
    return ConversaResposta.model_validate(conversa)


@router.get("/v1/chats/{conversa_id}/mensagens", response_model=MensagensResposta)
def mensagens(
    conversa_id: str, contexto: ContextoDep, repo: RepoDep, cursor: str | None = None
) -> MensagensResposta:
    """Histórico visível e paginado da conversa autorizada."""
    _conversa_autorizada(repo, contexto.usuario_id, conversa_id)
    pagina = repo.listar_mensagens(conversa_id, cursor)
    return MensagensResposta(
        itens=[MensagemResposta.model_validate(m) for m in pagina.itens],
        proximo_cursor=pagina.proximo_cursor,
    )


@router.post("/v1/chats/{conversa_id}/turnos", response_model=TurnoResposta)
def criar_turno(
    conversa_id: str,
    corpo: TurnoRequest,
    request: Request,
    contexto: ContextoDep,
    repo: RepoDep,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> TurnoResposta | JSONResponse:
    """Reserva e conclui um turno, devolvendo a decisão e os efeitos confirmados."""
    _conversa_autorizada(repo, contexto.usuario_id, conversa_id)
    hash_requisicao = _hash_corpo(corpo)

    existente = repo.turno_por_chave(conversa_id, idempotency_key)
    if existente is not None:
        if existente.hash_requisicao != hash_requisicao:
            return _erro_codigo(contexto.request_id, "chave_idempotencia_em_conflito", existente.id)
        if existente.codigo is not None:
            return _erro_codigo(contexto.request_id, existente.codigo, existente.id)
        if existente.estado is None:
            return _erro_codigo(contexto.request_id, "turno_em_processamento", existente.id)
        return _resposta_turno(existente)

    resultado = repo.reservar_turno(conversa_id, idempotency_key, hash_requisicao)
    if isinstance(resultado, str):
        turno = repo.turno_por_chave(conversa_id, idempotency_key)
        return _erro_codigo(contexto.request_id, resultado, turno.id if turno else None)
    if resultado.estado is not None:
        return _resposta_turno(resultado)

    turno = resultado
    contexto_turno = replace(contexto, conversa_id=conversa_id, turno_id=turno.id)
    decisao = request.app.state.turno_service(contexto_turno, corpo.mensagem)
    repo.concluir_turno(turno.id, decisao.estado, decisao.resposta, decisao.efeitos)

    return TurnoResposta(
        turno_id=turno.id,
        estado=decisao.estado,
        resposta=decisao.resposta,
        efeitos=[EfeitoResposta.model_validate(e) for e in decisao.efeitos],
    )
