"""Republica jobs sem reivindicação ou com tentativa vencida (§5)."""

from __future__ import annotations


def reconciliar(job_repo, broker) -> int:
    """Republica os jobs elegíveis e devolve quantos foram confirmados.

    A falha de publicação de um job não impede os demais; o próximo ciclo
    tenta novamente, relendo o estado do banco.
    """
    republicados = 0
    for job_id in job_repo.obter_reentregar():
        try:
            broker.publicar(job_id)
        except Exception:
            continue
        job_repo.marcar_enviada(job_id)
        republicados += 1
    return republicados
