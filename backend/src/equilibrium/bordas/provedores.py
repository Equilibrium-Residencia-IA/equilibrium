"""Habilitação explícita de provedores externos (§6) e modo de provedores falsos (decisão 16)."""

from __future__ import annotations

import os

from equilibrium.bordas import ambiente

_VERDADEIROS = frozenset({"true", "1", "sim", "yes"})


def modo_fake() -> bool:
    """`EQ_PROVIDERS=fake` troca Groq, JEV e Places por falsos. Recusa com `RuntimeError` fora de `local`."""
    if os.getenv("EQ_PROVIDERS", "").strip().casefold() != "fake":
        return False
    ambiente.exigir_local("EQ_PROVIDERS=fake")
    return True


def provedor_habilitado(destino: str) -> bool:
    """Só habilita o destino quando `HABILITAR_<DESTINO>` autoriza explicitamente.

    No modo fake, nenhum provedor real é chamado, então todos contam como habilitados (os `HABILITAR_*`
    não são alterados).
    """
    if modo_fake():
        return True
    valor = os.getenv(f"HABILITAR_{destino.upper()}", "")
    return valor.lower() in _VERDADEIROS
