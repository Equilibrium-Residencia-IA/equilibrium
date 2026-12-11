"""Entrada ASGI da API com as bordas reais: `uvicorn equilibrium.api.principal:app`."""

from equilibrium.api.app import criar_app_producao

app = criar_app_producao()
