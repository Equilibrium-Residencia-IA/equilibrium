"""API HTTP do backend do Equilibrium (§3).

Para subir com as bordas reais: `uvicorn equilibrium.api.principal:app`.
Os testes usam `criar_app(...)` com fakes.
"""

from equilibrium.api.app import criar_app, criar_app_producao

__all__ = ["criar_app", "criar_app_producao"]
