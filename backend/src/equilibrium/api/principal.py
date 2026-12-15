"""Entrada ASGI da API com as bordas reais: `uvicorn equilibrium.api.principal:app`."""

import os

from equilibrium.api.app import criar_app_producao
from equilibrium.api.rotas import turno_provisorio
from equilibrium.guardrails import carregar_textos

if os.getenv("AMBIENTE") != "dev":
    carregar_textos(exigir_aprovacao=True)

app = criar_app_producao()
if getattr(app.state, "turno_service", None) in (None, turno_provisorio):
    raise RuntimeError("Produção exige turno_service real.")
