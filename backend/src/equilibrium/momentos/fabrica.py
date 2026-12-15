"""Fábrica de backend de Momentos (`MOMENTOS_BACKEND`: chroma | postgres)."""

from __future__ import annotations

import os

from equilibrium.dominio.portas import MomentoRepo


def backend_momentos() -> str:
    """Retorna o backend configurado em `MOMENTOS_BACKEND` (padrão `chroma`)."""
    backend = os.getenv("MOMENTOS_BACKEND") or "chroma"
    if backend not in ("chroma", "postgres"):
        raise ValueError(f"MOMENTOS_BACKEND desconhecido: {backend!r}")
    return backend


def criar_momento_repo(embed=None) -> MomentoRepo:
    """Instancia o `MomentoRepo` conforme `MOMENTOS_BACKEND`."""
    if backend_momentos() == "postgres":
        from equilibrium.bordas.postgres.momentos import MomentoRepoPostgres

        return MomentoRepoPostgres(embed=embed)
    from equilibrium.bordas.chroma.momentos import MomentoRepoChroma

    colecao = os.getenv("MOMENTOS_COLECAO_CHROMA")
    if colecao:
        from equilibrium.integracoes.referencias import cliente_padrao

        return MomentoRepoChroma(colecao=cliente_padrao().get_collection(name=colecao))
    return MomentoRepoChroma()


def criar_escrita_momentos(embed=None):
    """Instancia `EscritaMomentosPostgres` quando `MOMENTOS_BACKEND=postgres`, senão `None`."""
    if backend_momentos() == "postgres":
        from equilibrium.momentos.escrita_postgres import EscritaMomentosPostgres

        return EscritaMomentosPostgres(embed=embed)
    return None
