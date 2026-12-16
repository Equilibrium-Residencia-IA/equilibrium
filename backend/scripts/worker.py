"""Processo worker dos relatórios: publicador, reconciliador e consumo (§5, §7).

Na primeira versão o publicador e o reconciliador rodam no mesmo processo do
worker, em threads daemon. Cada thread de publicação abre a própria conexão com
o broker, porque o canal do pika não é compartilhável entre threads.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

# Permite rodar o script mesmo sem "pip install -e ./backend".
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas.broker.rabbitmq import BrokerRabbitMQ  # noqa: E402
from equilibrium.bordas.broker.reconciliador import reconciliar  # noqa: E402
from equilibrium.bordas.broker.worker import (  # noqa: E402
    processar_job,
    publicar_pendentes,
)
from equilibrium.bordas.chroma.momentos import MomentoRepoChroma  # noqa: E402
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres  # noqa: E402
from equilibrium.bordas.logs import configurar_logger, evento  # noqa: E402
from equilibrium.bordas.provedores import modo_fake, provedor_habilitado  # noqa: E402
from equilibrium.bordas.postgres.relatorios import LEASE, JobRepoPostgres  # noqa: E402

INTERVALO_PUBLICADOR = 5
INTERVALO_RECONCILIADOR = 30

_logger = configurar_logger(__name__)


def _publicador(job_repo) -> None:
    """Publica continuamente as mensagens pendentes da outbox."""
    broker = BrokerRabbitMQ()
    while True:
        try:
            total = publicar_pendentes(job_repo, broker)
            if total:
                evento(_logger, "worker.publicados", total=total)
        except Exception:
            evento(_logger, "worker.publicador_falhou")
        time.sleep(INTERVALO_PUBLICADOR)


def _reconciliador(job_repo) -> None:
    """Republica periodicamente os jobs com tentativa vencida."""
    broker = BrokerRabbitMQ()
    while True:
        try:
            total = reconciliar(job_repo, broker)
            if total:
                evento(_logger, "worker.republicados", total=total)
        except Exception:
            evento(_logger, "worker.reconciliador_falhou")
        time.sleep(INTERVALO_RECONCILIADOR)


def _reconciliador_acoes(acoes, momento_repo) -> None:
    """Resolve ações incertas de edição/exclusão de Momentos pelo estado real do ChromaDB (B3.3)."""
    from equilibrium.dominio.reconciliador import ReconciliadorAcoes

    from equilibrium.bordas.postgres.conta import ContaRepoPostgres

    reconciliador = ReconciliadorAcoes(acoes, momento_repo)
    _conta = ContaRepoPostgres(momento_repo)
    while True:
        try:
            resumo = reconciliador.executar()
            acoes.limpar_payloads_vencidos()  # decisão 5b: o payload não sobrevive à janela de desfazer
            _conta.retomar_pendentes()  # B6.4: conclui exclusão de conta que parou no meio
            if resumo.total:
                evento(_logger, "worker.acoes_reconciliadas", confirmadas=resumo.confirmadas,
                       descartadas=resumo.descartadas, inconclusivas=resumo.inconclusivas,
                       indisponiveis=resumo.indisponiveis)
        except Exception:
            evento(_logger, "worker.reconciliador_acoes_falhou")
        time.sleep(INTERVALO_RECONCILIADOR)


def _gerador_sintese():
    """Síntese validada (B5.6): modelo falso no modo local; Groq só com `HABILITAR_GROQ`; senão, sem síntese."""
    from equilibrium.agentes.analise.sintese import criar_gerador, texto_falso

    if modo_fake():
        return criar_gerador(texto_falso)
    if provedor_habilitado("groq"):
        from equilibrium.agentes.analise.agente import gerar_observacoes

        return criar_gerador(gerar_observacoes)
    return None  # relatório só com contagens, estado_sintese = indisponivel


def main() -> None:
    """Sobe as threads auxiliares e consome a fila no thread principal."""
    from equilibrium.bordas import logs

    logs.instalar_na_raiz()
    job_repo = JobRepoPostgres()
    if modo_fake():  # EQ_PROVIDERS=fake (só ENVIRONMENT=local): o mesmo Chroma local da API
        from equilibrium.modo_local import semente

        momento_repo = semente._repo_momentos_local()
    else:
        momento_repo = MomentoRepoChroma()
    acoes = AcaoRepoPostgres()
    broker = BrokerRabbitMQ()

    threading.Thread(
        target=_publicador, args=(job_repo,), name="publicador", daemon=True
    ).start()
    threading.Thread(
        target=_reconciliador, args=(job_repo,), name="reconciliador", daemon=True
    ).start()
    threading.Thread(
        target=_reconciliador_acoes, args=(acoes, momento_repo), name="reconciliador-acoes", daemon=True
    ).start()

    evento(_logger, "worker.iniciado")
    try:
        sintese = _gerador_sintese()
        broker.consumir(lambda job_id: processar_job(
            job_repo, momento_repo, job_id, gerar_observacoes=sintese, acoes=acoes,
            heartbeat_s=LEASE.total_seconds() / 3))
        broker.iniciar_consumo()
    except KeyboardInterrupt:
        pass
    finally:
        evento(_logger, "worker.parado")


if __name__ == "__main__":
    main()
