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

from equilibrium.agentes.analise.agente import gerar_observacoes_do_job  # noqa: E402
from equilibrium.bordas.broker.rabbitmq import BrokerRabbitMQ  # noqa: E402
from equilibrium.bordas.broker.reconciliador import reconciliar  # noqa: E402
from equilibrium.bordas.broker.worker import (  # noqa: E402
    processar_job,
    publicar_pendentes,
)
from equilibrium.bordas.chroma.momentos import MomentoRepoChroma  # noqa: E402
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres  # noqa: E402
from equilibrium.bordas.logs import configurar_logger, evento  # noqa: E402
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres  # noqa: E402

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
    """Republica periodicamente jobs sem reivindicação ou com tentativa vencida."""
    broker = BrokerRabbitMQ()
    while True:
        try:
            total = reconciliar(job_repo, broker)
            if total:
                evento(_logger, "worker.republicados", total=total)
        except Exception:
            evento(_logger, "worker.reconciliador_falhou")
        time.sleep(INTERVALO_RECONCILIADOR)


def main() -> None:
    """Sobe as threads auxiliares e consome a fila no thread principal."""
    job_repo = JobRepoPostgres()
    momento_repo = MomentoRepoChroma()
    acoes = AcaoRepoPostgres()
    broker = BrokerRabbitMQ()

    threading.Thread(
        target=_publicador, args=(job_repo,), name="publicador", daemon=True
    ).start()
    threading.Thread(
        target=_reconciliador, args=(job_repo,), name="reconciliador", daemon=True
    ).start()

    evento(_logger, "worker.iniciado")
    try:
        broker.consumir(
            lambda job_id: processar_job(
                job_repo, momento_repo, job_id,
                gerar_observacoes=gerar_observacoes_do_job,
                acoes=acoes,
            )
        )
        broker.iniciar_consumo()
    except KeyboardInterrupt:
        pass
    finally:
        evento(_logger, "worker.parado")


if __name__ == "__main__":
    main()
