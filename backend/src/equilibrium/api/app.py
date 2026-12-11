"""Fábrica da aplicação FastAPI (§3)."""

from __future__ import annotations

from typing import Callable

from fastapi import FastAPI

from equilibrium.api import erros
from equilibrium.api.middleware import CorrelacaoMiddleware
from equilibrium.api.rotas import TurnoService, router, turno_provisorio
from equilibrium.api.rotas_momentos import router as momentos_router
from equilibrium.api.rotas_perfil import router as perfil_router
from equilibrium.api.rotas_relatorios import router as relatorios_router
from equilibrium.api.rotas_saude import router as saude_router
from equilibrium.bordas.identidade import resolver_identidade as resolver_padrao
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import ChatRepo, JobRepo, MomentoRepo, PerfilRepo


def criar_app(
    repo: ChatRepo | None = None,
    perfil_repo: PerfilRepo | None = None,
    momento_repo: MomentoRepo | None = None,
    job_repo: JobRepo | None = None,
    turno_service: TurnoService | None = None,
    resolver: Callable[[str], t.Contexto] | None = None,
) -> FastAPI:
    """Monta a API com `ChatRepo`, `PerfilRepo`, `MomentoRepo`, `JobRepo`, serviço de
    turno e resolvedor de identidade injetáveis."""
    app = FastAPI(title="Equilibrium API", version="0.1.0")
    app.state.repo = repo
    app.state.perfil_repo = perfil_repo
    app.state.momento_repo = momento_repo
    app.state.job_repo = job_repo
    app.state.turno_service = turno_service or turno_provisorio
    app.state.resolver_identidade = resolver or resolver_padrao
    erros.registrar_handlers(app)
    app.add_middleware(CorrelacaoMiddleware)
    app.include_router(router)
    app.include_router(saude_router)
    app.include_router(perfil_router)
    app.include_router(momentos_router)
    app.include_router(relatorios_router)
    return app
