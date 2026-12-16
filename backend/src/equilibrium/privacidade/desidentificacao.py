"""Desidentificação por destino (Adendo C): decide se o filtro liga e aplica os tipos da matriz.

100% local. Quem envia texto a um provedor chama `filtro_para(destino)` e usa o resultado; se o filtro falhar, o
chamador suspende o envio (falha fechada): triagem `indisponivel`, classificação `indisponivel`, conversa com
falha recuperável. Destinos sem texto livre (síntese, Places, logs) recusam texto aqui.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable

from equilibrium.bordas import ambiente as _ambiente
from equilibrium.privacidade import politica as P
from equilibrium.privacidade.identificadores import remover_identificadores

_VERDADEIROS = {"1", "true", "sim", "yes"}
_FALSOS = {"0", "false", "nao", "não", "no"}


class DestinoSemTexto(ValueError):
    """O destino não aceita texto livre (síntese, Places, logs)."""


def _regressao_sem_queda(politica: P.Politica) -> bool:
    """A triagem só liga com relatório da versão atual da matriz e sem queda do recall de risco."""
    try:
        relatorio = json.loads(P.RELATORIO_REGRESSAO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return relatorio.get("politica") == politica.versao and relatorio.get("recall_risco_caiu") is False \
        and int(relatorio.get("casos", 0)) > 0


def ativo(destino: str, ambiente: str | None = None) -> bool:
    """O filtro está ligado para o destino neste ambiente?

    Padrão da matriz por ambiente; a variável do destino (`1`/`0`) sobrescreve. A triagem exige ainda o
    relatório de regressão: sem ele, a ativação é recusada mesmo com a variável em `1`.
    """
    pol = P.carregar()
    d = pol.destino(destino)
    if not d.texto_livre:
        return False
    ambiente = ambiente or _ambiente.resolvido()
    valor = os.getenv(d.variavel, "").strip().casefold() if d.variavel else ""
    ligado = True if valor in _VERDADEIROS else False if valor in _FALSOS else d.ativo.get(ambiente, False)
    if ligado and d.exige_relatorio_regressao and not _regressao_sem_queda(pol):
        return False
    return ligado


def desidentificar(texto: str, destino: str, ambiente: str | None = None, manter: tuple[str, ...] = ()) -> str:
    """Texto tratado conforme a matriz do destino. `manter` preserva valores declarados (ex.: apelido de preferência)."""
    d = P.carregar().destino(destino)
    if not d.texto_livre:
        raise DestinoSemTexto(destino)
    return remover_identificadores(texto, tipos=frozenset(d.categorias), manter=manter)


def filtro_para(destino: str, ambiente: str | None = None) -> Callable[[str], str] | None:
    """Função de filtro do destino, ou `None` quando o filtro está desligado neste ambiente."""
    if not ativo(destino, ambiente):
        return None
    tipos = frozenset(P.carregar().destino(destino).categorias)
    return lambda texto: remover_identificadores(texto, tipos=tipos)
