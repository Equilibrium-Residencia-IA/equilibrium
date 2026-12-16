"""Cria as contas sintéticas `dev-1`/`dev-2` com dados de exemplo (idempotente). Só com ENVIRONMENT=local.

Uso: python backend/scripts/semear.py   (rodar de novo não duplica nada)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas import ambiente  # noqa: E402
from equilibrium.modo_local import semente  # noqa: E402


def semear() -> None:
    ambiente.exigir_local("a semeadura de contas sintéticas")
    semente.semear()
    for conta, usuario_id in semente.semear_contas().items():
        print(f"[ok] {semente.EMISSOR}/{conta} -> usuario {usuario_id}")


if __name__ == "__main__":
    semear()
