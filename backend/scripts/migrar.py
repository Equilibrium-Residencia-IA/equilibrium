"""Aplica e reverte `backend/migrations` (B3.8, decisão 4 com runner próprio).

Convenção: `NNNN_nome.sql` sobe e `NNNN_nome.down.sql` desfaz. Cada arquivo aplicado fica em
`schema_migrations` com o checksum SHA-256 do conteúdo: editar uma migração já aplicada falha, em vez de
divergir em silêncio (crie uma migração nova). Bases anteriores ao checksum são adotadas na primeira execução.

    python backend/scripts/migrar.py                  # aplica as pendentes
    python backend/scripts/migrar.py --reverter N     # desfaz as N últimas aplicadas
    python backend/scripts/migrar.py --reverter-tudo  # desfaz todas

`EQ_MIGRACOES_DIR` troca a pasta (testes).
"""

import argparse
import hashlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas.db import conectar  # noqa: E402


def _pasta() -> Path:
    return Path(os.environ.get("EQ_MIGRACOES_DIR") or Path(__file__).resolve().parents[1] / "migrations")


def comandos(sql: str) -> list[str]:
    """Remove linhas de comentário `--` e devolve os comandos separados por `;`."""
    sem_comentarios = "\n".join(
        linha for linha in sql.splitlines() if not linha.lstrip().startswith("--")
    )
    return [comando.strip() for comando in sem_comentarios.split(";") if comando.strip()]


def _checksum(arquivo: Path) -> str:
    return hashlib.sha256(arquivo.read_bytes()).hexdigest()


def _subidas(pasta: Path) -> list[Path]:
    return sorted(f for f in pasta.glob("*.sql") if not f.name.endswith(".down.sql"))


def _preparar(cur) -> None:
    cur.execute("CREATE TABLE IF NOT EXISTS schema_migrations ("
                " arquivo text PRIMARY KEY, aplicada_em timestamptz NOT NULL DEFAULT now())")
    cur.execute("ALTER TABLE schema_migrations ADD COLUMN IF NOT EXISTS checksum text")


def migrar() -> None:
    """Aplica as pendentes; confere o checksum das já aplicadas."""
    pasta = _pasta()
    with conectar() as conexao:
        with conexao.cursor() as cur:
            _preparar(cur)
            aplicadas = dict(cur.execute("SELECT arquivo, checksum FROM schema_migrations").fetchall())
            for arquivo in _subidas(pasta):
                soma = _checksum(arquivo)
                if arquivo.name in aplicadas:
                    anterior = aplicadas[arquivo.name]
                    if anterior is None:  # base anterior ao B3.8: adota o conteúdo atual
                        cur.execute("UPDATE schema_migrations SET checksum = %s WHERE arquivo = %s", (soma, arquivo.name))
                    elif anterior != soma:
                        raise SystemExit(f"checksum divergente em {arquivo.name}: a migração foi editada depois de "
                                         "aplicada. Restaure o arquivo e crie uma migração nova.")
                    print(f"[pulado] {arquivo.name}")
                    continue
                for comando in comandos(arquivo.read_text(encoding="utf-8")):
                    cur.execute(comando)
                cur.execute("INSERT INTO schema_migrations (arquivo, checksum) VALUES (%s, %s)", (arquivo.name, soma))
                print(f"[aplicado] {arquivo.name}")


def reverter(quantas: int | None) -> None:
    """Desfaz as `quantas` últimas migrações aplicadas (todas se None), da mais nova para a mais antiga."""
    pasta = _pasta()
    with conectar() as conexao:
        with conexao.cursor() as cur:
            _preparar(cur)
            aplicadas = [l[0] for l in cur.execute("SELECT arquivo FROM schema_migrations ORDER BY arquivo DESC")]
            for nome in aplicadas[: quantas if quantas is not None else len(aplicadas)]:
                descida = pasta / nome.replace(".sql", ".down.sql")
                if not descida.exists():
                    raise SystemExit(f"sem reversão para {nome}: crie {descida.name}")
                for comando in comandos(descida.read_text(encoding="utf-8")):
                    cur.execute(comando)
                cur.execute("DELETE FROM schema_migrations WHERE arquivo = %s", (nome,))
                print(f"[revertido] {nome}")


if __name__ == "__main__":
    analisador = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grupo = analisador.add_mutually_exclusive_group()
    grupo.add_argument("--reverter", type=int, metavar="N")
    grupo.add_argument("--reverter-tudo", action="store_true")
    args = analisador.parse_args()
    if args.reverter_tudo:
        reverter(None)
    elif args.reverter:
        reverter(args.reverter)
    else:
        migrar()
