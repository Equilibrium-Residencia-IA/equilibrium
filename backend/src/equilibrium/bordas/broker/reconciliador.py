"""Republica jobs sem reivindicação ou com tentativa vencida (§5)."""

from __future__ import annotations


from equilibrium.bordas.broker.worker import _publicar_lote


def reconciliar(job_repo, broker) -> int:
    """Republica os jobs elegíveis e devolve quantos foram confirmados.

    A falha de publicação de um job não impede os demais; o próximo ciclo
    tenta novamente, relendo o estado do banco.
    """
    return _publicar_lote(job_repo, broker, job_repo.obter_reentregar())
