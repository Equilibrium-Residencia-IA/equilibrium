"""Limites configuráveis e publicados (§3, decisão 9). Fonte única: a API aplica e `GET /v1/limites` publica o mesmo valor.

Cada limite vem de uma variável de ambiente; valor ausente, não numérico ou menor que o mínimo cai no padrão
(configuração errada nunca derruba a API nem abre um limite). Lido a cada chamada: barato e fácil de testar.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass


def _numero(nome: str, padrao: float, minimo: float = 1, tipo=int):
    try:
        valor = tipo(os.getenv(nome, "").strip() or padrao)
    except ValueError:
        return tipo(padrao)
    return valor if valor >= minimo else tipo(padrao)


@dataclass(frozen=True)
class Limites:
    mensagem_max_caracteres: int      # MENSAGEM_MAX_CARACTERES
    pagina_padrao: int                # PAGINA_PADRAO
    pagina_maxima: int                # PAGINA_MAXIMA
    relatorio_max_dias: int           # RELATORIO_MAX_DIAS (período de um relatório)
    consulta_max_dias: int            # CONSULTA_MAX_DIAS (filtro de datas das listagens)
    desfazer_horas: float             # DESFAZER_JANELA_HORAS
    apoio_validade_minutos: int       # APOIO_JANELA_MINUTOS (validade da autorização de /v1/apoio-proximo)
    apoio_buscas_por_janela: int      # APOIO_LIMITE_BUSCAS
    apoio_janela_segundos: int        # APOIO_LIMITE_JANELA_SEGUNDOS

    def publicar(self) -> dict:
        return asdict(self)


def atuais() -> Limites:
    return Limites(
        mensagem_max_caracteres=_numero("MENSAGEM_MAX_CARACTERES", 4000),
        pagina_padrao=_numero("PAGINA_PADRAO", 20),
        pagina_maxima=_numero("PAGINA_MAXIMA", 100),
        relatorio_max_dias=_numero("RELATORIO_MAX_DIAS", 366),
        consulta_max_dias=_numero("CONSULTA_MAX_DIAS", 366),
        desfazer_horas=_numero("DESFAZER_JANELA_HORAS", 24, tipo=float),
        apoio_validade_minutos=_numero("APOIO_JANELA_MINUTOS", 15),
        apoio_buscas_por_janela=_numero("APOIO_LIMITE_BUSCAS", 5),
        apoio_janela_segundos=_numero("APOIO_LIMITE_JANELA_SEGUNDOS", 600),
    )
