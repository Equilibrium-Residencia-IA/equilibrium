"""Modelo de chat roteirizado para testes do assistente (sem chaves nem rede).

Cada chamada devolve a próxima resposta do roteiro. Uma resposta pode ser texto, uma
lista de chamadas de ferramenta `[("registrar_momento", {...}), ...]` ou uma exceção.
"""

from __future__ import annotations

import itertools
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

_ids = itertools.count(1)


class ModeloRoteirizado(BaseChatModel):
    roteiro: list[Any] = Field(default_factory=list)
    chamadas: list[list[Any]] = Field(default_factory=list)  # mensagens recebidas em cada chamada

    @property
    def _llm_type(self) -> str:
        return "roteirizado"

    def bind_tools(self, tools, **kwargs):  # ferramentas são aceitas e ignoradas
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.chamadas.append(list(messages))
        if not self.roteiro:
            raise RuntimeError("roteiro do modelo falso esgotado")
        passo = self.roteiro.pop(0)
        if isinstance(passo, Exception):
            raise passo
        if isinstance(passo, str):
            mensagem = AIMessage(passo)
        else:
            mensagem = AIMessage("", tool_calls=[
                {"name": nome, "args": args, "id": f"call_{next(_ids)}", "type": "tool_call"} for nome, args in passo
            ])
        return ChatResult(generations=[ChatGeneration(message=mensagem)])
