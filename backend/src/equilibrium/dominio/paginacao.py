"""Paginação por cursor opaco (§3, decisão 9): padrão 20 por página, máximo 100, configurável por ambiente.

O cursor é a última chave de ordenação vista (ex.: data de registro e ID), codificada em base64url. Páginas por
chave (keyset) não repetem nem omitem itens já lidos quando entram itens novos.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from collections.abc import Callable, Iterable
from typing import TypeVar

from equilibrium import limites
from equilibrium.bordas.erros import EntradaInvalida
from equilibrium.dominio import tipos as t

T = TypeVar("T")


def padrao() -> int:
    return limites.atuais().pagina_padrao


def maximo() -> int:
    return limites.atuais().pagina_maxima


def normalizar_limite(limite: int | None) -> int:
    return padrao() if limite is None else max(1, min(limite, maximo()))


def codificar(*partes: str) -> str:
    return base64.urlsafe_b64encode(json.dumps(list(partes)).encode()).decode().rstrip("=")


def decodificar(cursor: str, partes: int | None = None) -> list[str]:
    """Chave do cursor; `EntradaInvalida` (422 `cursor_invalido`) se não for um cursor nosso."""
    try:
        bruto = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        chave = json.loads(bruto)
        if not isinstance(chave, list) or not all(isinstance(p, str) for p in chave) or not chave:
            raise ValueError
        if partes is not None and len(chave) != partes:
            raise ValueError
        return chave
    except (ValueError, binascii.Error, UnicodeDecodeError):
        raise EntradaInvalida("Cursor inválido.", codigo="cursor_invalido") from None


def paginar(itens: Iterable[T], chave: Callable[[T], tuple[str, ...]], cursor: str | None, limite: int | None,
            reverso: bool = False) -> t.Pagina[T]:
    """Pagina uma lista em memória (usado pelos fakes e por leituras sem índice)."""
    ordenados = sorted(itens, key=chave, reverse=reverso)
    if cursor:
        ultimo = tuple(decodificar(cursor, len(chave(ordenados[0])) if ordenados else None))
        ordenados = [i for i in ordenados if (chave(i) < ultimo if reverso else chave(i) > ultimo)]
    n = normalizar_limite(limite)
    pagina = ordenados[:n]
    proximo = codificar(*chave(pagina[-1])) if len(ordenados) > n else None
    return t.Pagina(itens=pagina, proximo_cursor=proximo)
