"""Pausa de mutações (B6.7). Enquanto ligada, a API recusa POST/PUT/PATCH/DELETE com 503 `manutencao`.

O sinalizador mora no PostgreSQL para valer em todas as instâncias; a API o consulta com cache curto. Leituras e
sondas seguem funcionando. Backup e restauração ligam a pausa; só quem ligou desliga.
"""

from __future__ import annotations

import time

import psycopg

from equilibrium.bordas.db import conectar

_cache: tuple[bool, float] | None = None


def _abrir(url: str | None):
    return psycopg.connect(url) if url else conectar()


def definir(ligada: bool, motivo: str = "", url: str | None = None) -> None:
    global _cache
    with _abrir(url) as c:
        c.execute("INSERT INTO controle_operacao (chave, valor, motivo) VALUES ('manutencao', %s, %s)"
                  " ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor, motivo = EXCLUDED.motivo, atualizado_em = now()",
                  ("ligada" if ligada else "desligada", motivo[:120] or None))
    _cache = None


def ativa(ttl: float = 2.0, url: str | None = None) -> bool:
    """Consulta o sinalizador, com cache de `ttl` segundos (0 = sempre consulta)."""
    global _cache
    agora = time.monotonic()
    if ttl and _cache is not None and agora - _cache[1] < ttl:
        return _cache[0]
    with _abrir(url) as c:
        linha = c.execute("SELECT valor FROM controle_operacao WHERE chave = 'manutencao'").fetchone()
    valor = linha is not None and linha[0] == "ligada"
    _cache = (valor, agora)
    return valor


def definir_restauracao(estado: str, url: str | None = None) -> None:
    with _abrir(url) as c:
        c.execute("INSERT INTO controle_operacao (chave, valor) VALUES ('restauracao', %s)"
                  " ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor, atualizado_em = now()", (estado,))
