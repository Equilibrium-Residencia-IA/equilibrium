"""Processo worker dos relatórios: publicador, reconciliador e consumo (§5, §7).

Na primeira versão o publicador e o reconciliador rodam no mesmo processo do
worker, em threads daemon. Cada thread de publicação abre a própria conexão com
o broker, porque o canal do pika não é compartilhável entre threads.
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pika
import psycopg

# Permite rodar o script mesmo sem "pip install -e ./backend".
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.relatorios.sintese import gerar_observacoes_do_job  # noqa: E402
from equilibrium.bordas.broker.rabbitmq import BrokerRabbitMQ  # noqa: E402
from equilibrium.bordas.broker.reconciliador import reconciliar  # noqa: E402
from equilibrium.bordas.broker.worker import (  # noqa: E402
    processar_job,
    publicar_pendentes,
)
from equilibrium.momentos.fabrica import criar_momento_repo  # noqa: E402
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres  # noqa: E402
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres  # noqa: E402
from equilibrium.bordas.logs import configurar_logger, evento  # noqa: E402
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres  # noqa: E402
from equilibrium.bordas.postgres.telemetria import TelemetriaRepoPostgres  # noqa: E402

INTERVALO_PUBLICADOR = 5
INTERVALO_RECONCILIADOR = 30
BACKOFF_INICIAL = 1
BACKOFF_MAXIMO = 30
TEMPO_CONSUMO_ESTAVEL = 30

_logger = configurar_logger(__name__)


def _publicador(job_repo) -> None:
    """Publica continuamente as mensagens pendentes da outbox."""
    broker = BrokerRabbitMQ()
    while True:
        try:
            total = publicar_pendentes(job_repo, broker)
            if total:
                evento(_logger, "worker.publicados", total=total)
        except Exception as exc:
            evento(_logger, "worker.publicador_falhou", erro=type(exc).__name__)
            broker.fechar()
        time.sleep(INTERVALO_PUBLICADOR)


def _reconciliador(job_repo) -> None:
    """Republica periodicamente jobs sem reivindicação ou com tentativa vencida."""
    broker = BrokerRabbitMQ()
    while True:
        try:
            total = reconciliar(job_repo, broker)
            if total:
                evento(_logger, "worker.republicados", total=total)
        except Exception as exc:
            evento(_logger, "worker.reconciliador_falhou", erro=type(exc).__name__)
            broker.fechar()
        time.sleep(INTERVALO_RECONCILIADOR)


def _consumir_com_reconexao(callback: Callable[[str], None]) -> None:
    """Consome a fila reconectando com backoff exponencial em quedas AMQP."""
    espera = BACKOFF_INICIAL
    while True:
        inicio = None
        broker = BrokerRabbitMQ()
        try:
            broker.consumir(callback)
            inicio = time.monotonic()
            broker.iniciar_consumo()
            return
        except (
            pika.exceptions.ProbableAuthenticationError,
            pika.exceptions.ProbableAccessDeniedError,
        ):
            raise
        except (
            pika.exceptions.AMQPConnectionError,
            pika.exceptions.AMQPChannelError,
            psycopg.OperationalError,
            OSError,
        ) as exc:
            if inicio is not None and isinstance(exc, OSError):
                raise
            if inicio is not None and time.monotonic() - inicio >= TEMPO_CONSUMO_ESTAVEL:
                espera = BACKOFF_INICIAL
            evento(
                _logger,
                "worker.reconectando",
                espera=espera,
                erro=type(exc).__name__,
            )
        finally:
            broker.fechar()
        time.sleep(espera)
        espera = min(espera * 2, BACKOFF_MAXIMO)


def main() -> None:
    """Sobe as threads auxiliares e consome a fila no thread principal."""
    job_repo = JobRepoPostgres()
    momento_repo = criar_momento_repo()
    acoes = AcaoRepoPostgres()
    perfil_repo = PerfilRepoPostgres()
    telemetria = TelemetriaRepoPostgres()

    threading.Thread(
        target=_publicador, args=(job_repo,), name="publicador", daemon=True
    ).start()
    threading.Thread(
        target=_reconciliador, args=(job_repo,), name="reconciliador", daemon=True
    ).start()

    evento(_logger, "worker.iniciado")
    try:
        _consumir_com_reconexao(
            lambda job_id: processar_job(
                job_repo, momento_repo, job_id,
                gerar_observacoes=gerar_observacoes_do_job,
                acoes=acoes,
                perfil_repo=perfil_repo,
                telemetria=telemetria,
            )
        )
    except KeyboardInterrupt:
        pass
    finally:
        evento(_logger, "worker.parado")


if __name__ == "__main__":
    main()
