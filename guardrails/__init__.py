"""Guardrails clínicos do Equilibrium: regras determinísticas de entrada e saída.

Uso no A1: ver A1/guardrails_a1.py. Documentação: QA_Guardrails/01_Documentacao.
"""
from .config import ConfigInvalida, carregar_politicas, carregar_textos
from .normalizacao import normalizar
from .pipeline import (Auditoria, Contexto, DecisaoEntrada, DecisaoSaida, Etapa, GuardrailPipeline,
                       Resultado)
from .regras import REGRAS_ENTRADA, REGRAS_SAIDA, avaliar

__all__ = ["Auditoria", "ConfigInvalida", "Contexto", "DecisaoEntrada", "DecisaoSaida", "Etapa",
           "GuardrailPipeline", "REGRAS_ENTRADA", "REGRAS_SAIDA", "Resultado", "avaliar",
           "carregar_politicas", "carregar_textos", "normalizar"]
