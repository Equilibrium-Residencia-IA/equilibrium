"""Fábrica do Assistente do Diário com `create_agent` (E1).

- Modelo injetável: Groq em produção, modelo falso nos testes (sem chaves nem rede).
- `context_schema=ContextoAssistente`: identidade e fala chegam pelo runtime.
- Prompt dinâmico: `assistente-diario-v1` + data local + Perfil autorizado.
- Limites por turno: 6 chamadas ao modelo e 8 execuções de ferramenta (configuráveis).
- Telemetria só com metadados: nome da ferramenta, duração e resultado sanitizado.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, replace

from langchain.agents import create_agent
from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ModelRequest,
    ToolCallLimitMiddleware,
    before_model,
    dynamic_prompt,
    wrap_model_call,
    wrap_tool_call,
)

from equilibrium.agentes.anamnese_checkin.ferramentas import ContextoAssistente, Servicos, criar_ferramentas
from equilibrium.agentes.anamnese_checkin.prompt import PROMPT_ID, montar_system_prompt
from equilibrium.bordas.logs import evento

_LOG = logging.getLogger("equilibrium.assistente")


@dataclass(frozen=True)
class Limites:
    mensagens_recentes: int = 12
    memorias_perfil: int = 8
    chamadas_modelo: int = 6
    chamadas_ferramenta: int = 8
    prazo_turno_segundos: float = 60.0  # do início do agente à última chamada ao modelo


class PrazoEsgotado(Exception):
    """O turno passou do prazo configurado: nada é confirmado."""


@dynamic_prompt
def _prompt_do_turno(request: ModelRequest) -> str:
    ctx: ContextoAssistente = request.runtime.context
    memorias, trechos = ctx.memorias, None
    if ctx.minimizador is not None:
        # Perfil e fala também vão tratados; o modelo cita a fala pelas referências.
        memorias = tuple(replace(m, texto=ctx.minimizador.tratar(m.texto)) for m in ctx.memorias)
        trechos = {ref: ctx.minimizador.tratar(texto) for ref, texto in ctx.trechos.items()}
    return montar_system_prompt(ctx.data_local, memorias, ctx.instrucoes, trechos, ctx.roteiro)


@wrap_model_call
def _minimizar_envio(request, handler):
    """Aplica a minimização a tudo o que vai ao provedor em cada chamada (§4, §6), inclusive
    resultados de ferramentas. O original fica no backend para validar a origem dos registros.
    Se o filtro falhar, a exceção sobe e o turno falha sem enviar o texto bruto."""
    ctx: ContextoAssistente = request.runtime.context
    if ctx.minimizador is None:
        return handler(request)
    tratadas = [
        m.model_copy(update={"content": ctx.minimizador.tratar(m.content)}) if isinstance(m.content, str) else m
        for m in request.messages
    ]
    return handler(request.override(messages=tratadas))


@before_model
def _prazo_do_turno(state, runtime):
    prazo = runtime.context.prazo
    if prazo is not None and time.monotonic() > prazo:
        raise PrazoEsgotado
    return None


@before_model(can_jump_to=["end"])
def _parar_apos_sinal_de_risco(state, runtime):
    """`sinalizar_risco` encerra a geração mesmo quando veio junto de outras ferramentas."""
    if runtime.context.coletor.risco_sinalizado:
        return {"jump_to": "end"}
    return None


@wrap_tool_call
def _telemetria_ferramentas(request, handler):
    """Registra nome, duração e status. Nunca argumentos, resultados ou texto de exceção."""
    nome = request.tool_call.get("name")
    ctx = getattr(request.runtime, "context", None)
    inicio = time.perf_counter()
    try:
        resultado = handler(request)
    except Exception as erro:
        evento(_LOG, "ferramenta.falhou", nivel=logging.WARNING, ferramenta=nome, turno_id=getattr(ctx, "turno_id", None),
               erro=type(erro).__name__, duracao_ms=round((time.perf_counter() - inicio) * 1000))
        raise
    status = None
    try:
        status = json.loads(getattr(resultado, "content", "") or "{}").get("status")
    except (TypeError, ValueError, AttributeError):
        pass
    evento(_LOG, "ferramenta.concluida", ferramenta=nome, turno_id=getattr(ctx, "turno_id", None), status=status,
           duracao_ms=round((time.perf_counter() - inicio) * 1000), prompt_versao=PROMPT_ID)
    return resultado


def criar_assistente(modelo, servicos: Servicos, limites: Limites = Limites()):
    """Agente compilado. Uma invocação por turno aceito, sem checkpointer (sem retomada no meio)."""
    return create_agent(
        modelo,
        criar_ferramentas(servicos),
        middleware=[
            _parar_apos_sinal_de_risco,
            _prazo_do_turno,
            _prompt_do_turno,
            _minimizar_envio,
            _telemetria_ferramentas,
            ModelCallLimitMiddleware(run_limit=limites.chamadas_modelo, exit_behavior="error"),
            ToolCallLimitMiddleware(run_limit=limites.chamadas_ferramenta, exit_behavior="continue"),
        ],
        context_schema=ContextoAssistente,
        name=PROMPT_ID,
    )
