"""Provedores falsos e determinísticos para o modo local (decisão 16): Groq, JEV, Places e referências.

Sem rede, sem chaves, sem ler variáveis `*_API_KEY`. Os ganchos de `simulacao` mudam o comportamento por
requisição. Os textos são sintéticos.
"""

from __future__ import annotations

import hashlib
import re

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from equilibrium.dominio import tipos as t
from equilibrium.modo_local import simulacao

RESPOSTA_CONVERSA = "Estou aqui com você. Quer me contar mais?"
RESPOSTA_REGISTRO = "Anotei isso no seu diário. Quer me contar como você se sentiu?"
_NEGATIVAS = ("triste", "mal ", "chor", "cansad", "ansios", "medo", "briguei")


class ModeloDeterministico(BaseChatModel):
    """Registra um Momento quando a fala parece um relato (3+ palavras, sem pergunta); senão, só conversa."""

    @property
    def _llm_type(self) -> str:
        return "local-deterministico"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        if messages and isinstance(messages[-1], ToolMessage):
            if simulacao.ativa("falha_apos_gravacao"):
                raise RuntimeError("falha simulada depois da gravação")
            return _resposta(AIMessage(RESPOSTA_REGISTRO))
        fala = next((m.content for m in reversed(messages) if isinstance(m, HumanMessage)), "")
        fala = fala if isinstance(fala, str) else ""
        palavras = re.findall(r"\w+", fala)
        if len(palavras) < 3 or "?" in fala:
            return _resposta(AIMessage(RESPOSTA_CONVERSA))
        chamada = {"name": "registrar_momento", "type": "tool_call",
                   "id": "call_" + hashlib.sha256(fala.encode()).hexdigest()[:12],
                   "args": {"trecho_original": fala.strip(), "resumo": fala.strip()[:160], "categoria": "outro",
                            "envolve_conflito": False}}
        return _resposta(AIMessage("", tool_calls=[chamada]))


def _resposta(mensagem: AIMessage) -> ChatResult:
    return ChatResult(generations=[ChatGeneration(message=mensagem)])


class TriagemLocal:
    def avaliar(self, mensagem: str) -> t.DecisaoTriagem:
        if simulacao.ativa("triagem_indisponivel"):
            return "indisponivel"
        return "alerta" if simulacao.ativa("triagem_alerta") else "liberado"

    def avaliar_contexto(self, historico: list[str], mensagem: str) -> t.DecisaoTriagem:
        return "alerta" if simulacao.ativa("triagem_alerta") else "liberado"


class ClassificacaoLocal:
    def classificar(self, trecho: str):
        if simulacao.ativa("classificacao_indisponivel"):
            return "indisponivel", []
        negativo = any(p in trecho.casefold() + " " for p in _NEGATIVAS)
        rotulo = "sadness" if negativo else "joy"
        return "classificada", [{"rotulo": rotulo, "grupo": rotulo, "score": 0.8, "origem": "classificada"}]


class PlacesLocal:
    _UNIDADES = (
        t.UnidadeApoio("pl_upa", "UPA", "UPA Exemplo (sintética)", "Rua dos Testes, 100", 900),
        t.UnidadeApoio("pl_ubs", "UBS", "UBS Exemplo (sintética)", "Av. Fictícia, 200", 1500),
        t.UnidadeApoio("pl_caps", "CAPS", "CAPS Exemplo (sintético)", "Praça Inventada, 300", 2300),
    )

    def buscar(self, latitude: float, longitude: float) -> t.ResultadoApoioProximo:
        if simulacao.ativa("places_indisponivel"):
            return t.ResultadoApoioProximo(estado="indisponivel")
        if simulacao.ativa("places_sem_resultados"):
            return t.ResultadoApoioProximo(estado="sem_resultados")
        if simulacao.ativa("places_parcial"):
            return t.ResultadoApoioProximo(estado="parcial", categorias_indisponiveis=["CAPS"],
                                           unidades=list(self._UNIDADES[:2]))
        return t.ResultadoApoioProximo(estado="encontrado", unidades=list(self._UNIDADES))


class ReferenciasLocal:
    """Uma referência sintética fixa: o corpus real exige o índice e o modelo de embeddings."""

    _TRECHO = t.TrechoReferencia(
        id="ref_local_1", texto="Texto sintético de referência para o modo local.", fonte_id="local",
        titulo="Referência sintética", secao="1", limitacao="Conteúdo fictício, só para desenvolvimento.",
        versao_corpus="local", score=0.9)

    def buscar(self, pergunta: str, limite: int = 4):
        return "ok", [self._TRECHO][:limite]


def embed_local(textos: list[str]) -> list[list[float]]:
    """Embedding determinístico de 384 dimensões a partir do hash (sem modelo, sem rede)."""
    saida = []
    for texto in textos:
        bruto = b""
        contador = 0
        while len(bruto) < 384:
            bruto += hashlib.sha256(f"{contador}:{texto}".encode()).digest()
            contador += 1
        saida.append([b / 255.0 for b in bruto[:384]])
    return saida


def criar_provedores() -> dict:
    """Conjunto de falsos para montar o serviço de turno e a API."""
    return {"modelo": ModeloDeterministico(), "triagem": TriagemLocal(), "classificacao": ClassificacaoLocal(),
            "places": PlacesLocal(), "referencias": ReferenciasLocal()}
