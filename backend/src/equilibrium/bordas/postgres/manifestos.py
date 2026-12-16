"""Grava o manifesto de execução (registro deduplicado) e devolve a referência para turnos e jobs."""

from __future__ import annotations

import json

from psycopg.types.json import Jsonb


def registrar(cur) -> str:
    """Insere o manifesto do processo se ainda não existir (na transação de `cur`) e devolve o hash."""
    from equilibrium.rastreabilidade import manifesto

    m = manifesto.do_processo()
    cur.execute(
        "INSERT INTO manifestos_execucao (manifest_hash, conteudo) VALUES (%s, %s)"
        " ON CONFLICT (manifest_hash) DO NOTHING",
        (m["manifest_hash"], Jsonb(json.loads(json.dumps(m["conteudo"])))),
    )
    return m["manifest_hash"]
