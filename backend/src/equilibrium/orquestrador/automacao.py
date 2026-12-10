"""Integração não bloqueante entre o A1 e o processamento automático do A2."""

import logging
from threading import Thread
from typing import Callable

logger = logging.getLogger("equilibrium.a1")



def disparar_a2(
    executar: Callable[[], object] | None = None,
) -> Thread:
    """Agenda o A2 em segundo plano e registra qualquer falha sem afetar o chat."""
    if executar is None:
        from equilibrium.agentes.analise.worker import executar_analise_automatica

        executar = executar_analise_automatica

    def tarefa() -> None:
        try:
            executar()
        except Exception as erro:
            logger.exception("falha ao disparar o A2: %s", erro)

    thread = Thread(target=tarefa, name="a2-automatico", daemon=True)
    thread.start()
    return thread
