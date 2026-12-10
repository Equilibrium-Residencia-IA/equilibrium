"""Execução automática e interna do A2."""

import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from equilibrium.integracoes import armazenamento
from equilibrium.agentes.analise.agregador import (
    STORE_DIR,
    gerar_relatorio,
    listar_relatorios,
    salvar_relatorio,
)
from equilibrium.agentes.analise.schema import Relatorio

from equilibrium.config import DADOS_DIR

LOG_DIR = DADOS_DIR
LOG_PATH = LOG_DIR / "a2.log"


def configurar_log() -> logging.Logger:
    logger = logging.getLogger("equilibrium.a2")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    return logger


def periodo_mensal_agora(agora: datetime | None = None) -> tuple[str, str]:
    atual = agora or datetime.now()
    inicio = atual.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if atual.month == 12:
        fim = atual.replace(year=atual.year + 1, month=1, day=1)
    else:
        fim = atual.replace(month=atual.month + 1, day=1)
    fim = (fim - timedelta(microseconds=1))
    return inicio.isoformat(), fim.isoformat()


def relatorio_existente(
    periodo_inicio: str,
    periodo_fim: str,
    pasta: Path = STORE_DIR,
) -> Relatorio | None:
    for relatorio in listar_relatorios(pasta):
        if (
            relatorio["periodo_inicio"] == periodo_inicio
            and relatorio["periodo_fim"] == periodo_fim
        ):
            return relatorio
    return None


def executar_analise_automatica(
    periodo_inicio: str | None = None,
    periodo_fim: str | None = None,
    forcar: bool = False,
    colecao=None,
    pasta_relatorios: Path = STORE_DIR,
    gerar: Callable[[str], str] | None = None,
) -> Relatorio | None:
    """Executa o worker A2 sem interface ou mensagens livres."""
    logger = configurar_log()
    inicio, fim = periodo_mensal_agora()
    inicio = periodo_inicio or inicio
    fim = periodo_fim or fim

    try:
        if not forcar:
            existente = relatorio_existente(inicio, fim, pasta_relatorios)
            if existente is not None:
                return None

        colecao_aberta = colecao or armazenamento.abrir_colecao()
        kwargs = {}
        if gerar is not None:
            kwargs["gerar"] = gerar
        relatorio = gerar_relatorio(
            colecao_aberta,
            inicio,
            fim,
            **kwargs,
        )
        salvar_relatorio(relatorio, pasta_relatorios)
        logger.info(
            "relatorio gerado periodo=%s..%s entradas=%d",
            inicio,
            fim,
            relatorio["total_entradas"],
        )
        return relatorio
    except Exception as erro:
        logger.exception("falha na análise automática do A2: %s", erro)
        return None
