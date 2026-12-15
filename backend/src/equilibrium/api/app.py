"""Fábrica da aplicação FastAPI (§3)."""

from __future__ import annotations

import os
from typing import Callable

from fastapi import FastAPI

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
from equilibrium.bordas.identidade_supabase import criar_resolvedor_supabase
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
    if resolver is not None:
        app.state.resolver_identidade = resolver
    elif (supabase_url := os.getenv("SUPABASE_AUTH_URL")) is not None:
        app.state.resolver_identidade = criar_resolvedor_supabase(supabase_url)
    else:
        app.state.resolver_identidade = resolver_padrao
    erros.registrar_handlers(app)
    app.add_middleware(CorrelacaoMiddleware)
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
    from equilibrium.bordas.provedores import provedor_habilitado
    from equilibrium.config import GROQ_MODELO
    from equilibrium.integracoes import armazenamento
    from equilibrium.integracoes.apoio_proximo import PlacesGoogle
    from equilibrium.integracoes.referencias import IndiceReferencias, cliente_padrao
    from equilibrium.jev.adaptadores import ClassificacaoJEV, TriagemJEV, classificacao_jev_padrao
    from equilibrium.momentos.fabrica import criar_escrita_momentos, criar_momento_repo

    def _modelo():
        if not provedor_habilitado("groq"):
            raise RuntimeError("Envio ao Groq não habilitado neste ambiente")
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=GROQ_MODELO,
            temperature=0.6,
            timeout=float(os.getenv("PRAZO_MODELO_SEGUNDOS", "30")),
            max_retries=int(os.getenv("TENTATIVAS_MODELO", "2")),
        )

    jev = provedor_habilitado("jev")
    triagem = TriagemJEV() if jev else TriagemJEV(classificar=lambda _texto: None)
    classificacao = classificacao_jev_padrao() if jev else ClassificacaoJEV(
        classificar=lambda _texto: ("indisponivel", []))

    chat, acoes, perfil = ChatRepoPostgres(), AcaoRepoPostgres(), PerfilRepoPostgres()
    momentos = criar_momento_repo()
    escrita_momentos = criar_escrita_momentos()
    backend_refs = os.getenv("REFERENCIAS_BACKEND")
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
        modelo=_modelo,
        limites=Limites(prazo_turno_segundos=float(os.getenv("PRAZO_TURNO_SEGUNDOS", "60"))),
        minimizar=os.getenv("MINIMIZAR_GROQ", "0") == "1",
        transacao_perfil=transacao_perfil,
        escrita_momentos=escrita_momentos,
    )
    if servico is None:
        raise RuntimeError("Serviço de turno real é obrigatório em produção.")
    return criar_app(
        repo=chat, perfil_repo=perfil, momento_repo=momentos, job_repo=JobRepoPostgres(),
        turno_service=servico, acao_repo=acoes, classificacao=classificacao, places=PlacesGoogle(),
        onboarding_repo=OnboardingRepoPostgres(),
        transacao_perfil=transacao_perfil,
        escrita_momentos=escrita_momentos,
    )
