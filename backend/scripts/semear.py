"""Cria contas de desenvolvimento e um diário para cada uma (idempotente)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas.db import conectar  # noqa: E402

EMISSOR = "dev"
IDS_EXTERNOS = ("dev-1", "dev-2")


def semear() -> None:
    """Garante os usuários `dev-1`/`dev-2` e seus diários, sem duplicar."""
    with conectar() as conexao:
        with conexao.cursor() as cur:
            for id_externo in IDS_EXTERNOS:
                cur.execute(
                    "INSERT INTO usuarios (emissor_identidade, id_externo)"
                    " VALUES (%s, %s) ON CONFLICT (emissor_identidade, id_externo)"
                    " DO NOTHING RETURNING id",
                    (EMISSOR, id_externo),
                )
                linha = cur.fetchone()
                if linha is None:
                    cur.execute(
                        "SELECT id FROM usuarios WHERE emissor_identidade = %s"
                        " AND id_externo = %s",
                        (EMISSOR, id_externo),
                    )
                    linha = cur.fetchone()
                usuario_id = linha[0]
                cur.execute(
                    "INSERT INTO diarios (usuario_id) VALUES (%s)"
                    " ON CONFLICT (usuario_id) DO NOTHING",
                    (usuario_id,),
                )
                print(f"[ok] {EMISSOR}/{id_externo} -> usuario {usuario_id}")


if __name__ == "__main__":
    semear()
