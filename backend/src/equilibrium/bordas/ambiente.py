"""Ambiente de execução (decisão 15).

`ENVIRONMENT` é o nome novo; `AMBIENTE` continua valendo como alias. Se as duas existem e divergem,
`ENVIRONMENT` vence. `dev` é o mesmo que `local`. **Fail-closed:** tudo que existe só para desenvolvimento
(token de DEV, ganchos de simulação, cabeçalhos de depuração, provedores falsos, CORS local, segredo JWT de
dev) exige `local` explícito. Variável ausente, vazia ou com valor desconhecido se comporta como produção.
Lê o ambiente a cada chamada (os testes trocam as variáveis).
"""

from __future__ import annotations

import os

LOCAL, HOMOLOGACAO, PRODUCAO, DESCONHECIDO = "local", "homologacao", "producao", "desconhecido"

_NORMALIZADO = {"local": LOCAL, "dev": LOCAL, "homologacao": HOMOLOGACAO, "producao": PRODUCAO}


def resolvido() -> str:
    """`local`, `homologacao`, `producao` ou `desconhecido` (nunca levanta)."""
    bruto = os.getenv("ENVIRONMENT")
    if bruto is None or not bruto.strip():
        bruto = os.getenv("AMBIENTE", "")
    return _NORMALIZADO.get(bruto.strip().casefold(), DESCONHECIDO)


def rotulo() -> str:
    """Valor bruto para o campo `environment` dos logs (só informativo; `dev` se nada estiver definido).

    Não decide nada: quem decide é `resolvido()`/`e_local()`, que tratam ausência como produção.
    """
    for nome in ("ENVIRONMENT", "AMBIENTE"):
        valor = os.getenv(nome, "").strip()
        if valor:
            return valor
    return "dev"


def e_local() -> bool:
    return resolvido() == LOCAL


def exigir_local(recurso: str) -> None:
    """Recusa o recurso de desenvolvimento fora de `local` (sem revelar valores de ambiente)."""
    if not e_local():
        raise RuntimeError(f"{recurso} só existe com ENVIRONMENT=local")
