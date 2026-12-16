"""Roda a suíte do backend num banco PostgreSQL efêmero (E0/B0.1).

Cria `eq_teste_<hex>` no mesmo servidor, aplica as migrações, roda
`unittest discover` apontando `DATABASE_URL` para ele e apaga o banco no fim.
A base de desenvolvimento nunca é tocada. Uso, a partir da raiz:

    python backend/scripts/testar.py [-v] [argumentos extras do unittest]
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "backend" / "src"))

PREFIXO = "eq_teste_"


def nome_banco_efemero() -> str:
    return f"{PREFIXO}{uuid.uuid4().hex[:10]}"


def exigir_banco_de_teste(nome: str) -> None:
    """Só bancos com o prefixo de teste podem ser criados ou apagados aqui."""
    if not nome.startswith(PREFIXO):
        raise ValueError(f"recusado: {nome!r} não é um banco de teste")


def url_para_banco(url: str, nome: str) -> str:
    partes = urlsplit(url)
    return urlunsplit(partes._replace(path=f"/{nome}"))


def main(argv: list[str]) -> int:
    import psycopg

    from equilibrium.bordas.db import DATABASE_URL  # carrega o .env

    nome = nome_banco_efemero()
    exigir_banco_de_teste(nome)
    url_admin = url_para_banco(DATABASE_URL, "postgres")
    url_teste = url_para_banco(DATABASE_URL, nome)

    with psycopg.connect(url_admin, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{nome}"')
    print(f"[testar] banco efêmero {nome}", flush=True)
    try:
        ambiente = {**os.environ, "DATABASE_URL": url_teste, "EQ_SUITE_ISOLADA": "1"}
        migracao = subprocess.run(
            [sys.executable, str(RAIZ / "backend" / "scripts" / "migrar.py")], env=ambiente, cwd=RAIZ
        )
        if migracao.returncode != 0:
            return migracao.returncode
        extra = argv or []
        return subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "backend/tests", *extra],
            env=ambiente, cwd=RAIZ,
        ).returncode
    finally:
        exigir_banco_de_teste(nome)
        with psycopg.connect(url_admin, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{nome}" WITH (FORCE)')
        print(f"[testar] banco {nome} removido", flush=True)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
