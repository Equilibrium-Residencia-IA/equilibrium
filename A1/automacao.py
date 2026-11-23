"""Integração não bloqueante entre o A1 e o processamento automático do A2."""

import logging
import sys
from threading import Thread
from pathlib import Path
from typing import Callable

logger = logging.getLogger("equilibrium.a1")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def disparar_a2(
    executar: Callable[[], object] | None = None,
) -> Thread:
    """Agenda o A2 em segundo plano e registra qualquer falha sem afetar o chat."""
    if executar is None:
        from A2.worker import executar_analise_automatica

        executar = executar_analise_automatica

    def tarefa() -> None:
        try:
            executar()
        except Exception as erro:
            logger.exception("falha ao disparar o A2: %s", erro)

    thread = Thread(target=tarefa, name="a2-automatico", daemon=True)
    thread.start()
    return thread
