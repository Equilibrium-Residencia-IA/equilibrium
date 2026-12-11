"""Aplica `backend/migrations/*.sql` em ordem de nome, uma vez por arquivo.

Registra cada arquivo aplicado em `schema_migrations`; rodar de novo não reaplica.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas.db import conectar  # noqa: E402

MIGRACOES = Path(__file__).resolve().parents[1] / "migrations"


def comandos(sql: str) -> list[str]:
    """Remove linhas de comentário `--` e devolve os comandos separados por `;`."""
    sem_comentarios = "\n".join(
        linha for linha in sql.splitlines() if not linha.lstrip().startswith("--")
    )
    return [comando.strip() for comando in sem_comentarios.split(";") if comando.strip()]


def migrar() -> None:
    """Aplica as migrações pendentes e informa o que foi feito."""
    with conectar() as conexao:
        with conexao.cursor() as cur:
            cur.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " arquivo text PRIMARY KEY, aplicada_em timestamptz NOT NULL DEFAULT now())"
            )
            aplicadas = {
                linha[0] for linha in cur.execute("SELECT arquivo FROM schema_migrations")
            }
            for arquivo in sorted(MIGRACOES.glob("*.sql")):
                if arquivo.name in aplicadas:
                    print(f"[pulado] {arquivo.name}")
                    continue
                for comando in comandos(arquivo.read_text(encoding="utf-8")):
                    cur.execute(comando)
                cur.execute(
                    "INSERT INTO schema_migrations (arquivo) VALUES (%s)", (arquivo.name,)
                )
                print(f"[aplicado] {arquivo.name}")


if __name__ == "__main__":
    migrar()
