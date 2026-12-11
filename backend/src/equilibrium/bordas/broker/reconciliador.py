"""Reconciliador de tentativas vencidas: republica jobs perdidos pela fila (§5).

Um job cuja concessão expirou volta à fila para que um worker o reivindique de
novo. Nada é marcado como enviado aqui: a outbox tem o seu próprio publicador.
"""

from __future__ import annotations


def reconciliar(job_repo, broker) -> int:
    """Republica os jobs com tentativa vencida e devolve quantos foram enviados.

    A falha de publicação de um job não impede os demais; o próximo ciclo
    tenta novamente, relendo o estado do banco.
    """
    republicados = 0
    for job_id in job_repo.obter_reentregar():
        try:
            broker.publicar(job_id)
        except Exception:
            continue
        republicados += 1
    return republicados
