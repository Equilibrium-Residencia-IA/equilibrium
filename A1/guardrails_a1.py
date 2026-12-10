"""Ponte entre o Equilibrium e o pacote `guardrails` (regras clínicas em código).

- A1: `decidir_entrada_a1` (texto fixo sem chamar o agente) e `filtrar_resposta_a1`
  (bloqueia a resposta do agente antes de chegar à pessoa).
- Safeguard: `crise_detectada` reforça o JEV com as regras determinísticas de crise.
- Perfil e A2: `motivo_bloqueio` diz se um texto gerado viola algum guardrail.

A configuração é carregada uma vez. Se ela estiver inválida (por exemplo, um agente
afrouxando um guardrail obrigatório), a importação falha e o diário não sobe.
"""

import os
import sys
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from guardrails import Auditoria, DecisaoEntrada, DecisaoSaida, GuardrailPipeline  # noqa: E402

AGENTE_A1 = "A1"
# Auditoria em arquivo é opcional: defina GUARDRAILS_AUDITORIA no .env com um caminho
# (sugestão: RAG/guardrails_auditoria.jsonl, pasta já ignorada pelo git). Sem a variável,
# os eventos vão só para o logger "equilibrium.guardrails". Em nenhum caso o texto da
# pessoa é gravado: só regras acionadas e um hash da mensagem.


def _sem_llm(*_args) -> str:
    raise RuntimeError("O pipeline de guardrails não chama LLM no Equilibrium.")


@lru_cache(maxsize=1)
def pipeline() -> GuardrailPipeline:
    caminho = os.getenv("GUARDRAILS_AUDITORIA") or None
    return GuardrailPipeline(_sem_llm, auditoria=Auditoria(caminho))


def decidir_entrada_a1(mensagem: str) -> DecisaoEntrada:
    return pipeline().decidir_entrada(AGENTE_A1, mensagem)


def filtrar_resposta_a1(resposta: str, mensagem: str = "") -> DecisaoSaida:
    return pipeline().filtrar_saida(AGENTE_A1, resposta, contexto=mensagem)


def crise_detectada(mensagem: str) -> bool:
    """Reforço determinístico do safeguard: regras E-CRI-01/02 na mensagem."""
    try:
        return pipeline().decidir_entrada(AGENTE_A1, mensagem).guardrail == "crise"
    except Exception:
        return True  # falha fechada: na dúvida, interrompe com a orientação de ajuda


def motivo_bloqueio(agente: str, texto: str) -> str | None:
    """Motivo legível se o texto gerado viola um guardrail; None se está liberado."""
    try:
        deteccoes = pipeline().verificar_saida(agente, texto)
    except Exception as erro:
        return f"guardrails indisponíveis ({type(erro).__name__})"
    if not deteccoes:
        return None
    regras = ", ".join(sorted({d.regra_id for d in deteccoes}))
    return f"guardrail {deteccoes[0].guardrail} ({regras})"
