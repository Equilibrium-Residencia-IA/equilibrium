"""Aplica `backend/migrations/*.sql` em ordem de nome, uma vez por arquivo.

Registra cada arquivo aplicado em `schema_migrations`; rodar de novo não reaplica.
"""

import argparse
import os
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas.db import conectar  # noqa: E402

MIGRACOES = Path(__file__).resolve().parents[1] / "migrations"
MIGRACOES_PGVECTOR = {
    "0008_referencias_pgvector.sql",
    "0009_momentos_pgvector.sql",
}


def comandos(sql: str) -> list[str]:
    """Remove linhas de comentário `--` e devolve os comandos separados por `;`."""
    sem_comentarios = "\n".join(
        linha for linha in sql.splitlines() if not linha.lstrip().startswith("--")
    )
    return [comando.strip() for comando in sem_comentarios.split(";") if comando.strip()]


def _pgvector_exigido(flag_pgvector: bool) -> bool:
    return (
        flag_pgvector
        or os.environ.get("MOMENTOS_BACKEND", "").strip().lower() == "postgres"
        or os.environ.get("REFERENCIAS_BACKEND", "").strip().lower() == "pgvector"
    )


def _estado_pgvector(cur) -> tuple[bool, bool]:
    instalada = (
        cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'").fetchone() is not None
    )
    disponivel = instalada or (
        cur.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'").fetchone()
        is not None
    )
    return instalada, disponivel


def _preparar_pgvector_chroma(cur) -> bool:
    """Tenta habilitar pgvector em modo Chroma sem exigir privilégio de instalação."""
    cur.execute("SAVEPOINT sp_pgvector")
    try:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
    except psycopg.errors.InsufficientPrivilege:
        cur.execute("ROLLBACK TO SAVEPOINT sp_pgvector")
        cur.execute("RELEASE SAVEPOINT sp_pgvector")
        return False
    cur.execute("RELEASE SAVEPOINT sp_pgvector")
    return True


def _pgvector_pronto(cur, pgvector_obrigatorio: bool) -> bool:
    """Decide se as migrações pgvector devem rodar ou ser adiadas."""
    instalada, disponivel = _estado_pgvector(cur)
    if not disponivel:
        if pgvector_obrigatorio:
            raise RuntimeError(
                "Extensão pgvector indisponível no PostgreSQL, "
                "mas exigida por --pgvector ou pelos backends configurados."
            )
        return False
    if instalada or pgvector_obrigatorio:
        return True
    return _preparar_pgvector_chroma(cur)


def migrar(exigir_pgvector: bool = False) -> None:
    """Aplica as migrações pendentes e informa o que foi feito."""
    pgvector_obrigatorio = _pgvector_exigido(exigir_pgvector)
    with conectar() as conexao:
        with conexao.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(74219831)")
            try:
                cur.execute(
                    "CREATE TABLE IF NOT EXISTS schema_migrations ("
                    " arquivo text PRIMARY KEY, aplicada_em timestamptz NOT NULL DEFAULT now())"
                )
                aplicadas = {
                    linha[0] for linha in cur.execute("SELECT arquivo FROM schema_migrations")
                }
                pgvector_pronto: bool | None = None
                for arquivo in sorted(MIGRACOES.glob("*.sql")):
                    if arquivo.name in aplicadas:
                        print(f"[pulado] {arquivo.name}")
                        continue
                    if arquivo.name in MIGRACOES_PGVECTOR:
                        if pgvector_pronto is None:
                            pgvector_pronto = _pgvector_pronto(cur, pgvector_obrigatorio)
                        if not pgvector_pronto:
                            print(f"[adiado] {arquivo.name} (pgvector indisponível)")
                            continue
                    for comando in comandos(arquivo.read_text(encoding="utf-8")):
                        cur.execute(comando)
                    cur.execute(
                        "INSERT INTO schema_migrations (arquivo) VALUES (%s)", (arquivo.name,)
                    )
                    print(f"[aplicado] {arquivo.name}")
            finally:
                cur.execute("SELECT pg_advisory_unlock(74219831)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Aplica migrações SQL pendentes.")
    parser.add_argument(
        "--pgvector",
        action="store_true",
        help="Exige pgvector disponível e aplica as migrações vetoriais.",
    )
    args = parser.parse_args()
    migrar(exigir_pgvector=args.pgvector)


if __name__ == "__main__":
    main()
