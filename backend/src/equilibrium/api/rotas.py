"""Rotas HTTP do backend (§3). A identidade chega resolvida em `Contexto`."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import date
from typing import Annotated, Any, Callable, cast

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from equilibrium.agentes.anamnese_checkin.prompt import montar_saudacao
from equilibrium.api.deps import ContextoDep, RepoDep
from equilibrium.bordas.erros import NaoEncontrado
from equilibrium.chat.turno import enviar_turno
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
    # Só em `interrompido_por_risco`: o cliente pode oferecer a busca de apoio próximo (§4).
    apoio_proximo_disponivel: bool | None = None
    conversa_encerrada: bool = False


# --- Serviço de turno (substituível) -------------------------------------

ResultadoTurno = t.ResultadoTurno  # o tipo vive no domínio; nome mantido por compatibilidade


def turno_provisorio(contexto: t.Contexto, mensagem: str) -> ResultadoTurno:
    """Resposta fixa para montar a API sem o assistente (testes da camada HTTP).

    Em produção, `criar_app_producao` injeta o `ServicoTurno` real.
    """
    return ResultadoTurno(resposta="resposta provisória")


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


def _erro_codigo(
    request_id: str, codigo: t.CodigoTurno, turno_id: str | None, efeitos: Sequence[Any] = ()
) -> JSONResponse:
    """Erro técnico do turno. Em reconciliação e falha, leva os efeitos já confirmados (§3)."""
    corpo: dict[str, Any] = {
        "codigo": codigo,
        "mensagem": _MENSAGENS_CODIGO_TURNO[codigo],
        "request_id": request_id,
    }
    if turno_id:
        corpo["turno_id"] = turno_id
    if codigo in ("turno_em_reconciliacao", "turno_falhou"):
        corpo["efeitos"] = [EfeitoResposta.model_validate(e).model_dump(mode="json") for e in efeitos]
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
    corpo: SubstituirChatRequest, request: Request, contexto: ContextoDep, repo: RepoDep
) -> ConversaResposta:
    """Cria ou substitui a conversa ativa (conflito de estado → 409) já com saudação inicial."""
    nome: str | None = None
    memorias: list[t.MemoriaPerfil] = []
    perfil_repo = getattr(request.app.state, "perfil_repo", None)
    if perfil_repo is not None:
        try:
            memorias = list(perfil_repo.listar(contexto.usuario_id, estado="ativo"))
            for mem in memorias:
                if mem.chave_semantica == "nome_preferencia" or mem.tipo == "nome":
                    nome = mem.texto
                    break
        except Exception:  # noqa: BLE001
            nome = None
    conversa = repo.substituir(
        contexto.usuario_id,
        cast(str, corpo.conversa_esperada),
        corpo.confirmar_exclusao,
        saudacao_inicial=montar_saudacao(nome, memorias),
    )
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
    resultado = enviar_turno(
        repo=repo,
        turno_service=request.app.state.turno_service,
        contexto=contexto,
        conversa_id=conversa_id,
        chave=idempotency_key,
        hash_requisicao=_hash_corpo(corpo),
        mensagem=corpo.mensagem,
    )
    if resultado.codigo is not None or resultado.estado is None:
        codigo = resultado.codigo or "turno_falhou"
        return _erro_codigo(contexto.request_id, codigo, resultado.turno_id, resultado.efeitos)
    return TurnoResposta(
        turno_id=resultado.turno_id or "",
        estado=resultado.estado,
        resposta=resultado.resposta,
        efeitos=[EfeitoResposta.model_validate(e) for e in resultado.efeitos],
        apoio_proximo_disponivel=resultado.apoio_proximo_disponivel,
        conversa_encerrada=resultado.conversa_encerrada,
    )
