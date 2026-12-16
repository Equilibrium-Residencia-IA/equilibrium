"""Rotas HTTP do backend (§3). A identidade chega resolvida em `Contexto`."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import date
from typing import Annotated, Callable

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_serializer

from equilibrium import limites
from equilibrium.api import auditoria, ids
from equilibrium.api.deps import ContextoDep, RepoDep
import logging

from equilibrium.bordas.erros import EntradaInvalida, ErroDominio, NaoEncontrado
from equilibrium.bordas.logs import evento
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import ChatRepo

router = APIRouter()
_LOG = logging.getLogger(__name__)


# --- Schemas -------------------------------------------------------------

class ContaResposta(BaseModel):
    usuario_id: ids.IdUsuario
    diario_id: ids.IdDiario


class ConversaResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: ids.IdConversa
    estado: str
    inicio: str | None = None
    encerramento: str | None = None


class MensagemResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: ids.IdMensagem
    ordem: int
    papel: t.PapelMensagem
    texto: str
    turno_id: ids.IdTurno | None = None


class ChatAtivoResposta(BaseModel):
    conversa: ConversaResposta | None = None
    mensagens: list[MensagemResposta] = Field(default_factory=list)
    proximo_cursor: str | None = None


class SubstituirChatRequest(BaseModel):
    conversa_esperada: ids.EntradaConversa | None
    confirmar_exclusao: bool


class MensagensResposta(BaseModel):
    itens: list[MensagemResposta] = Field(default_factory=list)
    proximo_cursor: str | None = None


class TurnoRequest(BaseModel):
    mensagem: str = Field(min_length=1)


class EfeitoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    acao_id: ids.IdAcao
    tipo: t.TipoEfeito
    recurso_id: str
    resumo: str
    data_do_acontecimento: date | None = None
    data_do_registro: date | None = None
    classificacao: t.EstadoClassificacao | None = None
    desfazivel: bool = False

    @field_serializer("recurso_id")
    def _recurso(self, valor: str) -> str:
        return ids.publico("mom" if self.tipo == "momento_criado" else "mem", valor)


class TurnoResposta(BaseModel):
    turno_id: ids.IdTurno
    estado: t.EstadoTurno
    resposta: str
    efeitos: list[EfeitoResposta] = Field(default_factory=list)
    # Só em `interrompido_por_risco`: o cliente pode oferecer a busca de apoio próximo (§4).
    apoio_proximo_disponivel: bool | None = None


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


def _resposta_turno(turno: t.Turno) -> TurnoResposta:
    recibo = turno.recibo or {}
    return TurnoResposta(
        turno_id=turno.id,
        estado=turno.estado or "respondido",
        resposta=recibo.get("resposta", ""),
        efeitos=[EfeitoResposta.model_validate(e) for e in recibo.get("efeitos", [])],
        # Interrupção por risco só acontece com alerta confirmado, que é o critério de
        # elegibilidade da busca de apoio próximo (§4); a validade é checada no endpoint.
        apoio_proximo_disponivel=True if turno.estado == "interrompido_por_risco" else None,
    )


def _erro_codigo(
    request_id: str, codigo: t.CodigoTurno, turno_id: str | None, efeitos: list | tuple = ()
) -> JSONResponse:
    """Erro técnico do turno. Em reconciliação e falha, leva os efeitos já confirmados (§3)."""
    corpo = {
        "codigo": codigo,
        "mensagem": _MENSAGENS_CODIGO_TURNO[codigo],
        "request_id": request_id,
    }
    if turno_id:
        corpo["turno_id"] = ids.publico("trn", turno_id)
    if codigo in ("turno_em_reconciliacao", "turno_falhou"):
        corpo["efeitos"] = [EfeitoResposta.model_validate(e).model_dump(mode="json") for e in efeitos]
    return JSONResponse(status_code=_STATUS_CODIGO_TURNO[codigo], content=corpo)


def _concluir(
    request: Request, repo: ChatRepo, contexto: t.Contexto, turno: t.Turno, mensagem: str,
    decisao: t.ResultadoTurno,
) -> TurnoResposta | JSONResponse:
    """Grava o recibo da decisão e monta a resposta HTTP (funcional ou técnica)."""
    repo.concluir_turno(
        turno.id, decisao.estado, decisao.resposta, decisao.efeitos,
        codigo=decisao.codigo, mensagem_usuario=mensagem,
    )
    if decisao.codigo is not None or decisao.estado is None:
        codigo = decisao.codigo or "turno_falhou"
        return _erro_codigo(contexto.request_id, codigo, turno.id, decisao.efeitos)
    auditoria.registrar_efeitos(request, contexto, decisao.efeitos)
    return TurnoResposta(
        turno_id=turno.id,
        estado=decisao.estado,
        resposta=decisao.resposta,
        efeitos=[EfeitoResposta.model_validate(e) for e in decisao.efeitos],
        apoio_proximo_disponivel=(
            decisao.apoio_proximo_disponivel if decisao.estado == "interrompido_por_risco" else None
        ),
    )


# --- Rotas ---------------------------------------------------------------

@router.get("/health")
def health() -> dict:
    """Sonda de vida do processo."""
    return {"status": "ok"}


class LimitesResposta(BaseModel):
    """Limites vigentes (§3). Configuração do servidor: os valores podem mudar entre versões, então leia daqui."""

    mensagem_max_caracteres: int
    pagina_padrao: int
    pagina_maxima: int
    relatorio_max_dias: int
    consulta_max_dias: int
    desfazer_horas: float
    apoio_validade_minutos: int
    apoio_buscas_por_janela: int
    apoio_janela_segundos: int


@router.get("/v1/limites", response_model=LimitesResposta)
def publicar_limites() -> LimitesResposta:
    """Publica os limites aplicados pela API (mensagem, paginação, intervalos e janelas). Não exige sessão."""
    return LimitesResposta(**limites.atuais().publicar())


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


class ConcluirRequest(BaseModel):
    confirmar_exclusao: bool = False


class ConclusaoResposta(BaseModel):
    estado: str = "concluida"
    mensagens_apagadas: int


@router.post("/v1/chats/{conversa_id}/concluir", response_model=ConclusaoResposta)
def concluir_chat(
    conversa_id: ids.EntradaConversa,
    corpo: ConcluirRequest,
    request: Request,
    contexto: ContextoDep,
    repo: RepoDep,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> ConclusaoResposta:
    """Conclui o check-in e apaga a conversa na hora (Adendo A).

    Momentos, Memórias do Perfil e relatórios não são afetados. Mesma chave devolve o mesmo resultado; chat de
    outra conta, inexistente ou já concluído é 404; turno em andamento é 409 e nada é apagado.
    """
    if not corpo.confirmar_exclusao:
        raise EntradaInvalida("Confirme a exclusão da conversa para concluir.", codigo="confirmacao_obrigatoria")
    try:
        with auditoria.auditado(request, contexto, "chat.concluir", "conversa", ids.publico("cnv", conversa_id)):
            resultado = repo.concluir(contexto.usuario_id, conversa_id, idempotency_key)
    except ErroDominio as erro:
        # Auditoria sem conteúdo: só o desfecho.
        evento(_LOG, "chat.conclusao_recusada", resultado=getattr(erro, "codigo", None) or type(erro).__name__)
        raise
    evento(_LOG, "chat.concluido", mensagens_apagadas=resultado.mensagens_apagadas, resultado="ok")
    return ConclusaoResposta(mensagens_apagadas=resultado.mensagens_apagadas)


@router.get("/v1/chats/{conversa_id}/mensagens", response_model=MensagensResposta)
def mensagens(
    conversa_id: ids.EntradaConversa, contexto: ContextoDep, repo: RepoDep, cursor: str | None = None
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
    conversa_id: ids.EntradaConversa,
    corpo: TurnoRequest,
    request: Request,
    contexto: ContextoDep,
    repo: RepoDep,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> TurnoResposta | JSONResponse:
    """Reserva e conclui um turno, devolvendo a decisão e os efeitos confirmados."""
    _conversa_autorizada(repo, contexto.usuario_id, conversa_id)
    maximo = limites.atuais().mensagem_max_caracteres
    if len(corpo.mensagem) > maximo:  # antes de qualquer reserva: o turno recusado não deixa rastro
        raise EntradaInvalida(f"A mensagem pode ter no máximo {maximo} caracteres.", codigo="mensagem_longa")
    hash_requisicao = _hash_corpo(corpo)

    existente = repo.turno_por_chave(conversa_id, idempotency_key)
    if existente is not None:
        if existente.hash_requisicao != hash_requisicao:
            return _erro_codigo(contexto.request_id, "chave_idempotencia_em_conflito", existente.id)
        if existente.estado is not None or existente.codigo is not None:
            return _replay(request, repo, contexto, conversa_id, existente, corpo.mensagem)
        # Sem recibo: ainda em processamento ou abandonado. Quem decide é o repositório (janela de abandono).

    resultado = repo.reservar_turno(conversa_id, idempotency_key, hash_requisicao)
    if isinstance(resultado, str):
        turno = repo.turno_por_chave(conversa_id, idempotency_key)
        return _erro_codigo(contexto.request_id, resultado, turno.id if turno else None)
    if resultado.estado is not None or resultado.codigo is not None:
        return _replay(request, repo, contexto, conversa_id, resultado, corpo.mensagem)

    turno = resultado
    contexto_turno = replace(
        contexto, conversa_id=conversa_id, turno_id=turno.id, data_local=_data_local(turno)
    )
    decisao = request.app.state.turno_service(contexto_turno, corpo.mensagem)
    return _concluir(request, repo, contexto_turno, turno, corpo.mensagem, decisao)


def _data_local(turno: t.Turno):
    """Data local do turno; sem fuso válido é None (relativas não resolvem; o registro usa a data UTC)."""
    return turno.data_local if turno.fuso_resolvido else None


def _replay(
    request: Request, repo: ChatRepo, contexto: t.Contexto, conversa_id: str, turno: t.Turno,
    mensagem: str,
) -> TurnoResposta | JSONResponse:
    """Reenvio com a mesma chave: devolve o recibo, nunca chama o modelo de novo (§4).

    Turno em reconciliação: o serviço verifica as escritas incertas pelo mesmo ID e, se
    resolvidas, o turno é concluído com o recibo final.
    """
    efeitos = (turno.recibo or {}).get("efeitos", [])
    if turno.codigo == "turno_em_reconciliacao":
        reconciliar = getattr(request.app.state.turno_service, "reconciliar", None)
        if reconciliar is None:
            return _erro_codigo(contexto.request_id, turno.codigo, turno.id, efeitos)
        contexto_turno = replace(
            contexto, conversa_id=conversa_id, turno_id=turno.id, data_local=_data_local(turno)
        )
        return _concluir(request, repo, contexto_turno, turno, mensagem, reconciliar(contexto_turno, turno))
    if turno.codigo is not None:
        return _erro_codigo(contexto.request_id, turno.codigo, turno.id, efeitos)
    if turno.estado is None:
        return _erro_codigo(contexto.request_id, "turno_em_processamento", turno.id)
    return _resposta_turno(turno)
