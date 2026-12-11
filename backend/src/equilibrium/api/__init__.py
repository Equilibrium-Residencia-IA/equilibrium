"""API HTTP do backend do Equilibrium (§3)."""

from equilibrium.api.app import criar_app

app = criar_app()

__all__ = ["app", "criar_app"]
