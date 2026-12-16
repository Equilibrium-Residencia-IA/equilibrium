"""Reaplica o apagamento de toda conversa do índice de exclusões (`exclusoes_conversa`).

Rode depois de restaurar um backup e **antes de reabrir o tráfego** (§6, Adendo A): o backup antigo ainda tem
as mensagens e os recibos de conversas já concluídas ou substituídas, e esta rotina os apaga de novo.
É idempotente. Cópias de segurança só perdem a conversa quando a rotação delas expirar.

    python backend/scripts/reaplicar_exclusoes.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas.chroma.momentos import MomentoRepoChroma  # noqa: E402
from equilibrium.bordas.postgres.chat import ChatRepoPostgres  # noqa: E402
from equilibrium.bordas.postgres.conta import ContaRepoPostgres  # noqa: E402

if __name__ == "__main__":
    print(f"[reaplicado] {ChatRepoPostgres().reaplicar_exclusoes()} conversa(s) com conteúdo apagado de novo")
    # Contas excluídas voltam com o backup: apaga de novo no PostgreSQL e no ChromaDB (B6.4, REQ-11).
    print(f"[reaplicado] {ContaRepoPostgres(MomentoRepoChroma()).reaplicar_exclusoes()} conta(s) excluída(s) apagada(s) de novo")
