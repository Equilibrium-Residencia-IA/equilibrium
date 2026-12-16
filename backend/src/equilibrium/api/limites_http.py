"""Dependências HTTP que aplicam os limites configuráveis (§3). Excesso é 422 com `codigo`, `mensagem` e `request_id`."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import Depends, Query

from equilibrium import limites
from equilibrium.bordas.erros import EntradaInvalida


def limite_pagina(limite: Annotated[int | None, Query(description="Itens por página (padrão e máximo em /v1/limites)")] = None) -> int:
    atuais = limites.atuais()
    if limite is None:
        return min(atuais.pagina_padrao, atuais.pagina_maxima)
    if limite < 1 or limite > atuais.pagina_maxima:
        raise EntradaInvalida(f"limite deve estar entre 1 e {atuais.pagina_maxima}.", codigo="limite_invalido")
    return limite


LimitePagina = Annotated[int, Depends(limite_pagina)]


def validar_intervalo(inicio: date | None, fim: date | None, maximo_dias: int) -> None:
    """`inicio` e `fim` são inclusivos. Só valida quando os dois vêm."""
    if inicio is None or fim is None:
        return
    if fim < inicio:
        raise EntradaInvalida("fim não pode ser anterior a inicio.", codigo="intervalo_invalido")
    if (fim - inicio).days + 1 > maximo_dias:
        raise EntradaInvalida(f"O intervalo pode ter no máximo {maximo_dias} dias.", codigo="intervalo_excedido")
