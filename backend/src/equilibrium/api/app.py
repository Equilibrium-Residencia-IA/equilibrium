"""Fábrica da aplicação FastAPI (§3)."""

from __future__ import annotations

import os
from typing import Any, Callable

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from equilibrium.api import erros
from equilibrium.api.middleware import CorrelacaoMiddleware
from equilibrium.api.rotas import TurnoService, router, turno_provisorio
from equilibrium.api.rotas_acoes import router as acoes_router
from equilibrium.api.rotas_auth import router as auth_router
from equilibrium.api.rotas_apoio import LimitadorPorUsuario
from equilibrium.api.rotas_apoio import router as apoio_router
from equilibrium.api.rotas_onboarding import router as onboarding_router
from equilibrium.api.rotas_momentos import router as momentos_router
from equilibrium.api.rotas_perfil import router as perfil_router
from equilibrium.api.rotas_relatorios import router as relatorios_router
from equilibrium.api.rotas_saude import router as saude_router
from equilibrium.bordas.identidade import resolver_identidade as resolver_padrao
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import (
    AcaoRepo,
    ChatRepo,
    Classificacao,
    JobRepo,
    MomentoRepo,
    OnboardingRepo,
    PerfilRepo,
    Places,
)


def criar_app(
    repo: ChatRepo | None = None,
    perfil_repo: PerfilRepo | None = None,
    momento_repo: MomentoRepo | None = None,
    job_repo: JobRepo | None = None,
    turno_service: TurnoService | None = None,
    resolver: Callable[[str], t.Contexto] | None = None,
    acao_repo: AcaoRepo | None = None,
    classificacao: Classificacao | None = None,
    places: Places | None = None,
    onboarding_repo: OnboardingRepo | None = None,
    transacao_perfil: Callable | None = None,
    escrita_momentos=None,
) -> FastAPI:
    """Monta a API com `ChatRepo`, `PerfilRepo`, `MomentoRepo`, `JobRepo`, serviço de
    turno e resolvedor de identidade injetáveis."""
    app = FastAPI(title="Equilibrium API", version="0.1.0")
    app.state.repo = repo
    app.state.perfil_repo = perfil_repo
    app.state.transacao_perfil = transacao_perfil
    app.state.momento_repo = momento_repo
    app.state.escrita_momentos = escrita_momentos
    app.state.job_repo = job_repo
    app.state.acao_repo = acao_repo
    app.state.classificacao = classificacao
    app.state.places = places
    app.state.onboarding_repo = onboarding_repo
    app.state.limitador_apoio = LimitadorPorUsuario()
    app.state.turno_service = turno_service or turno_provisorio
    app.state.resolver_identidade = resolver or resolver_padrao
    erros.registrar_handlers(app)
    app.add_middleware(CorrelacaoMiddleware)
    origens_raw = (os.getenv("CORS_ORIGINS") or "").strip()
    origens = [o.strip() for o in origens_raw.split(",") if o.strip()] if origens_raw else (
        ["*"] if os.getenv("AMBIENTE", "dev") == "dev" else []
    )
    if origens:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origens,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.include_router(router)
    app.include_router(saude_router)
    app.include_router(perfil_router)
    app.include_router(momentos_router)
    app.include_router(relatorios_router)
    app.include_router(acoes_router)
    app.include_router(apoio_router)
    app.include_router(onboarding_router)
    app.include_router(auth_router)
    return app


def criar_app_producao() -> FastAPI:
    """API com as bordas reais e o serviço de turno do Assistente do Diário.

    Provedores externos só recebem dados com `HABILITAR_<DESTINO>` ligado (§6): sem
    `HABILITAR_JEV`, a triagem fica indisponível (o turno devolve a orientação); sem
    `HABILITAR_GROQ`, o turno falha antes do modelo, sem efeitos; sem `HABILITAR_PLACES`,
    a busca de apoio próximo responde `indisponivel`.
    """
    from equilibrium.agentes.anamnese_checkin.assistente import Limites
    from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
    from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
    from equilibrium.bordas.postgres.chat import ChatRepoPostgres
    from equilibrium.bordas.postgres.onboarding import OnboardingRepoPostgres
    from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres, transacao_perfil
    from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
    from equilibrium.bordas.postgres.telemetria import TelemetriaRepoPostgres
    from equilibrium.bordas.provedores import provedor_habilitado
    from equilibrium.config import modelos_groq
    from equilibrium.integracoes import armazenamento
    from equilibrium.integracoes.apoio_proximo import PlacesGoogle
    from equilibrium.integracoes.referencias import IndiceReferencias, cliente_padrao
    from equilibrium.jev.adaptadores import ClassificacaoJEV, TriagemJEV, classificacao_jev_padrao
    from equilibrium.momentos.fabrica import criar_escrita_momentos, criar_momento_repo

    def _criar_modelo(nome_modelo: str, max_retries: int):
        if not provedor_habilitado("groq"):
            raise RuntimeError("Envio ao Groq não habilitado neste ambiente")
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=nome_modelo,
            temperature=0.2,
            timeout=float(os.getenv("PRAZO_MODELO_SEGUNDOS", "30")),
            max_retries=max_retries,
        )

    modelos = modelos_groq()
    tentativas_ultimo = int(os.getenv("TENTATIVAS_MODELO", "1"))

    jev = provedor_habilitado("jev")
    triagem = TriagemJEV() if jev else TriagemJEV(classificar=lambda _texto: None)
    classificacao = classificacao_jev_padrao() if jev else ClassificacaoJEV(
        classificar=lambda _texto: ("indisponivel", []))

    chat, acoes, perfil = ChatRepoPostgres(), AcaoRepoPostgres(), PerfilRepoPostgres()
    momentos = criar_momento_repo()
    escrita_momentos = criar_escrita_momentos()
    backend_refs = os.getenv("REFERENCIAS_BACKEND")
    referencias: Any
    if backend_refs is None or backend_refs == "chroma":
        referencias = IndiceReferencias(cliente_padrao(), armazenamento.embed)
    elif backend_refs == "pgvector":
        from equilibrium.rag.referencias_pgvector import IndiceReferenciasPgvector
        from equilibrium.rag.repositorio_pgvector import RepositorioPgvector

        referencias = IndiceReferenciasPgvector(RepositorioPgvector(), armazenamento.embed)
    else:
        raise ValueError(f"REFERENCIAS_BACKEND desconhecido: {backend_refs!r}")

    servico = ServicoTurno(
        chat=chat, acoes=acoes, momentos=momentos, perfil=perfil, triagem=triagem,
        classificacao=classificacao, referencias=referencias,
        modelo=lambda: _criar_modelo(modelos[0], 0 if len(modelos) > 1 else tentativas_ultimo),
        modelos_fallback=[
            (lambda m=m, r=(tentativas_ultimo if i == len(modelos) - 1 else 0): _criar_modelo(m, r))
            for i, m in enumerate(modelos[1:], start=1)
        ],
        limites=Limites(prazo_turno_segundos=float(os.getenv("PRAZO_TURNO_SEGUNDOS", "60"))),
        minimizar=os.getenv("MINIMIZAR_GROQ", "0") == "1",
        transacao_perfil=transacao_perfil,
        escrita_momentos=escrita_momentos,
        telemetria=TelemetriaRepoPostgres(),
        nomes_modelos=modelos,
    )
    return criar_app(
        repo=chat, perfil_repo=perfil, momento_repo=momentos, job_repo=JobRepoPostgres(),
        turno_service=servico, acao_repo=acoes, classificacao=classificacao, places=PlacesGoogle(),
        onboarding_repo=OnboardingRepoPostgres(),
        transacao_perfil=transacao_perfil,
        escrita_momentos=escrita_momentos,
    )
