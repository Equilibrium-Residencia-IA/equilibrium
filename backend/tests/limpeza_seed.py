"""Limpeza dos dados que o seed cria, só na suíte isolada (nunca apaga a base de desenvolvimento)."""

import os

from equilibrium.bordas.db import conectar


def limpar_seed_se_isolado() -> None:
    if os.getenv("EQ_SUITE_ISOLADA") != "1":
        return
    with conectar() as c:
        c.execute("DELETE FROM usuarios WHERE emissor_identidade = 'dev'")
