"""Habilitação explícita de provedores externos (§6)."""

from __future__ import annotations

import os

_VERDADEIROS = frozenset({"true", "1", "sim", "yes"})


def provedor_habilitado(destino: str) -> bool:
    """Só habilita o destino quando `HABILITAR_<DESTINO>` autoriza explicitamente."""
    valor = os.getenv(f"HABILITAR_{destino.upper()}", "")
    return valor.lower() in _VERDADEIROS
