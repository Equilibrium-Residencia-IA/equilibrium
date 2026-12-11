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
from dataclasses import dataclass

from langchain.agents import create_agent
from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ModelRequest,
    ToolCallLimitMiddleware,
    before_model,
    dynamic_prompt,
    wrap_tool_call,
)

from equilibrium.agentes.anamnese_checkin.ferramentas import ContextoAssistente, Servicos, criar_ferramentas
from equilibrium.agentes.anamnese_checkin.prompt import PROMPT_ID, montar_system_prompt

_LOG = logging.getLogger("equilibrium.assistente")


@dataclass(frozen=True)
class Limites:
    mensagens_recentes: int = 12
    memorias_perfil: int = 8
    chamadas_modelo: int = 6
    chamadas_ferramenta: int = 8


@dynamic_prompt
def _prompt_do_turno(request: ModelRequest) -> str:
    ctx: ContextoAssistente = request.runtime.context
    return montar_system_prompt(ctx.data_local, ctx.memorias, ctx.instrucoes)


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
        _LOG.warning("ferramenta=%s turno=%s erro=%s duracao_ms=%.0f", nome, getattr(ctx, "turno_id", None),
                     type(erro).__name__, (time.perf_counter() - inicio) * 1000)
        raise
    status = None
    try:
        status = json.loads(getattr(resultado, "content", "") or "{}").get("status")
    except (TypeError, ValueError, AttributeError):
        pass
    _LOG.info("ferramenta=%s turno=%s status=%s duracao_ms=%.0f prompt=%s", nome, getattr(ctx, "turno_id", None),
              status, (time.perf_counter() - inicio) * 1000, PROMPT_ID)
    return resultado


def criar_assistente(modelo, servicos: Servicos, limites: Limites = Limites()):
    """Agente compilado. Uma invocação por turno aceito, sem checkpointer (sem retomada no meio)."""
    return create_agent(
        modelo,
        criar_ferramentas(servicos),
        middleware=[
            _parar_apos_sinal_de_risco,
            _prompt_do_turno,
            _telemetria_ferramentas,
            ModelCallLimitMiddleware(run_limit=limites.chamadas_modelo, exit_behavior="error"),
            ToolCallLimitMiddleware(run_limit=limites.chamadas_ferramenta, exit_behavior="continue"),
        ],
        context_schema=ContextoAssistente,
        name=PROMPT_ID,
    )
