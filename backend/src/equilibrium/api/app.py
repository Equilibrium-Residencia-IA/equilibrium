"""Fábrica da aplicação FastAPI (§3)."""

from __future__ import annotations

import os
from typing import Callable

from fastapi import FastAPI

from equilibrium.api import erros
from equilibrium.api import ids, openapi
from equilibrium.api.middleware import CorrelacaoMiddleware, ManutencaoMiddleware
from equilibrium.api.rotas import TurnoService, router, turno_provisorio
from equilibrium.api.rotas_acoes import router as acoes_router
from equilibrium.api.rotas_apoio import LimitadorPorUsuario
from equilibrium.api.rotas_apoio import router as apoio_router
from equilibrium.api.rotas_auth import router as auth_router
from equilibrium.api.rotas_consentimentos import router as consentimentos_router
from equilibrium.api.rotas_conta import router as conta_router
from equilibrium.api.rotas_onboarding import router as onboarding_router
from equilibrium.api.rotas_momentos import router as momentos_router
from equilibrium.api.rotas_perfil import router as perfil_router
from equilibrium.api.rotas_relatorios import router as relatorios_router
from equilibrium.api.rotas_saude import router as saude_router
from equilibrium.bordas import ambiente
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
    conta_repo=None,
    auditoria=None,
    manutencao: Callable[[], bool] | None = None,
    consentimento_repo=None,
    credenciais_repo=None,
) -> FastAPI:
    """Monta a API com `ChatRepo`, `PerfilRepo`, `MomentoRepo`, `JobRepo`, serviço de
    turno e resolvedor de identidade injetáveis."""
    app = FastAPI(title="Equilibrium API", version="0.1.0", description=ids.DESCRICAO)
    openapi.instalar(app)
    app.state.repo = repo
    app.state.perfil_repo = perfil_repo
    app.state.momento_repo = momento_repo
    app.state.job_repo = job_repo
    app.state.acao_repo = acao_repo
    app.state.classificacao = classificacao
    app.state.places = places
    app.state.onboarding_repo = onboarding_repo
    app.state.conta_repo = conta_repo
    app.state.auditoria = auditoria
    app.state.manutencao = manutencao
    app.state.consentimento_repo = consentimento_repo
    app.state.credenciais_repo = credenciais_repo
    app.state.limitador_apoio = LimitadorPorUsuario()
    app.state.turno_service = turno_service or turno_provisorio
    app.state.resolver_identidade = resolver or resolver_padrao
    erros.registrar_handlers(app)
    app.add_middleware(ManutencaoMiddleware)  # por dentro da correlação: o 503 já carrega o request_id
    app.add_middleware(CorrelacaoMiddleware)
    app.include_router(router)
    app.include_router(saude_router)
    app.include_router(perfil_router)
    app.include_router(momentos_router)
    app.include_router(relatorios_router)
    app.include_router(acoes_router)
    app.include_router(apoio_router)
    app.include_router(onboarding_router)
    app.include_router(consentimentos_router)
    app.include_router(auth_router)
    app.include_router(conta_router)
    if ambiente.e_local():  # fail-closed: só com ENVIRONMENT=local (ou AMBIENTE=dev) explícito
        from equilibrium.api import rotas_dev

        rotas_dev.instalar(app)
    return app


def _roteiro_do_checkin():
    """Roteiro de 5 etapas do check-in. `EQ_ROTEIRO=0` volta à conversa livre (padrão: ligado)."""
    if os.getenv("EQ_ROTEIRO", "1").strip().casefold() in ("0", "false", "nao", "não", "off"):
        return None
    from equilibrium.agentes.anamnese_checkin.roteiro import Roteiro
    from equilibrium.agentes.anamnese_checkin.turno import ORIENTACAO_INDISPONIVEL, ORIENTACAO_RISCO

    return Roteiro(orientacoes_fixas=(ORIENTACAO_RISCO, ORIENTACAO_INDISPONIVEL))


def criar_app_producao() -> FastAPI:
    """API com as bordas reais e o serviço de turno do Assistente do Diário.

    Provedores externos só recebem dados com `HABILITAR_<DESTINO>` ligado (§6): sem
    `HABILITAR_JEV`, a triagem fica indisponível (o turno devolve a orientação); sem
    `HABILITAR_GROQ`, o turno falha antes do modelo, sem efeitos; sem `HABILITAR_PLACES`,
    a busca de apoio próximo responde `indisponivel`.
    """
    from equilibrium.agentes.anamnese_checkin.assistente import Limites
    from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
    from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
    from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
    from equilibrium.bordas.postgres.auditoria import AuditoriaPostgres
    from equilibrium.bordas.postgres.conta import ContaRepoPostgres
    from equilibrium.bordas.postgres.consentimentos import ConsentimentoRepoPostgres
    from equilibrium.bordas.postgres.credenciais import CredenciaisRepoPostgres
    from equilibrium.operacao import manutencao
    from equilibrium.bordas.postgres.chat import ChatRepoPostgres
    from equilibrium.bordas.postgres.onboarding import OnboardingRepoPostgres
    from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
    from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
    from equilibrium.bordas.provedores import modo_fake, provedor_habilitado
    from equilibrium.integracoes import armazenamento
    from equilibrium.integracoes.apoio_proximo import PlacesGoogle
    from equilibrium.integracoes.referencias import IndiceReferencias, cliente_padrao
    from equilibrium.jev.adaptadores import ClassificacaoJEV, TriagemJEV, classificacao_jev_padrao, triagem_jev_padrao
    from equilibrium.privacidade import desidentificacao

    from equilibrium.bordas import logs

    logs.instalar_na_raiz()  # logs de bibliotecas também saem em JSON, sem texto livre (§7)
    fake = modo_fake()  # EQ_PROVIDERS=fake: só com ENVIRONMENT=local; nenhum provedor real, nenhuma chave lida
    chat, acoes, perfil = ChatRepoPostgres(), AcaoRepoPostgres(), PerfilRepoPostgres()
    limites = Limites(prazo_turno_segundos=float(os.getenv("PRAZO_TURNO_SEGUNDOS", "60")))
    if fake:
        from equilibrium.modo_local import provedores_falsos, semente

        falsos = provedores_falsos.criar_provedores()
        momentos, classificacao, places = semente._repo_momentos_local(), falsos["classificacao"], falsos["places"]
        servico = ServicoTurno(
            chat=chat, acoes=acoes, momentos=momentos, perfil=perfil, triagem=falsos["triagem"],
            classificacao=classificacao, referencias=falsos["referencias"], modelo=falsos["modelo"], limites=limites,
            roteiro=_roteiro_do_checkin())
    else:
        def _modelo():
            if not provedor_habilitado("groq"):
                raise RuntimeError("Envio ao Groq não habilitado neste ambiente")
            from langchain_groq import ChatGroq

            return ChatGroq(
                model=os.getenv("GROQ_MODELO", "openai/gpt-oss-120b"),
                temperature=0.6,
                timeout=float(os.getenv("PRAZO_MODELO_SEGUNDOS", "30")),
                max_retries=int(os.getenv("TENTATIVAS_MODELO", "2")),
            )

        jev = provedor_habilitado("jev")
        triagem = triagem_jev_padrao() if jev else TriagemJEV(classificar=lambda _texto: None)
        classificacao = classificacao_jev_padrao() if jev else ClassificacaoJEV(
            classificar=lambda _texto: ("indisponivel", []))
        momentos, places = MomentoRepoChroma(), PlacesGoogle()
        servico = ServicoTurno(
            chat=chat, acoes=acoes, momentos=momentos, perfil=perfil, triagem=triagem,
            classificacao=classificacao, referencias=IndiceReferencias(cliente_padrao(), armazenamento.embed),
            modelo=_modelo, limites=limites, minimizar=desidentificacao.ativo("groq_conversa"),
            roteiro=_roteiro_do_checkin())
    return criar_app(
        repo=chat, perfil_repo=perfil, momento_repo=momentos, job_repo=JobRepoPostgres(),
        turno_service=servico, acao_repo=acoes, classificacao=classificacao, places=places,
        onboarding_repo=OnboardingRepoPostgres(), conta_repo=ContaRepoPostgres(momentos), auditoria=AuditoriaPostgres(), manutencao=manutencao.ativa,
        consentimento_repo=ConsentimentoRepoPostgres(),
        credenciais_repo=CredenciaisRepoPostgres(),
    )
