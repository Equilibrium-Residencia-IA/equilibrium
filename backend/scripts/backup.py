"""Backup coordenado (B6.7): pausa mutações, reconcilia, tira o snapshot e grava manifesto + marcador COMPLETO.

    python backend/scripts/backup.py [--destino PASTA]      # padrão: EQ_BACKUP_DIR ou /backups

Os arquivos têm dados pessoais em texto claro: cifre a cópia fora do servidor. O registro de exclusões de conta
(EQ_REGISTRO_EXCLUSOES) não entra aqui e precisa de cópia própria. Veja docs/RESTAURACAO.md.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas.chroma.cliente import criar_cliente  # noqa: E402
from equilibrium.bordas.chroma.colecao import abrir_colecao_fixada  # noqa: E402
from equilibrium.bordas.chroma.momentos import DIMENSAO_EMBEDDING, MomentoRepoChroma  # noqa: E402
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres  # noqa: E402
from equilibrium.config import DADOS_DIR  # noqa: E402
from equilibrium.dominio.reconciliador import ReconciliadorAcoes  # noqa: E402
from equilibrium.integracoes import armazenamento  # noqa: E402
from equilibrium.operacao import backup  # noqa: E402

if __name__ == "__main__":
    analisador = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    analisador.add_argument("--destino", default=os.getenv("EQ_BACKUP_DIR", "/backups"))
    args = analisador.parse_args()
    colecao = abrir_colecao_fixada(criar_cliente(DADOS_DIR / "chroma"), "momentos", armazenamento.MODELO_EMBEDDING, DIMENSAO_EMBEDDING)
    reconciliador = ReconciliadorAcoes(AcaoRepoPostgres(), MomentoRepoChroma(colecao))
    pasta = backup.executar(Path(args.destino), colecao=colecao, reconciliador=reconciliador)
    print(f"[backup] completo em {pasta}")
