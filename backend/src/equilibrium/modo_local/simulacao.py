"""Ganchos de simulação de falha (2.D). Só o middleware de DEV os ativa, e só em `ENVIRONMENT=local`.

Cabeçalho `X-Debug-Simulate: a,b`. Os provedores falsos e o repositório de relatórios consultam `ativa()`;
fora do middleware de DEV o conjunto está sempre vazio, então o código de produção nunca muda de caminho.
"""

from __future__ import annotations

import contextvars

SIMULACOES = frozenset({
    "triagem_alerta", "triagem_indisponivel", "classificacao_indisponivel", "falha_apos_gravacao",
    "places_parcial", "places_sem_resultados", "places_indisponivel", "broker_lento",
})

_ATIVAS: contextvars.ContextVar[frozenset[str]] = contextvars.ContextVar("simulacoes", default=frozenset())


def interpretar(cabecalho: str) -> frozenset[str]:
    """Nomes do cabeçalho; levanta ValueError se algum não existir."""
    nomes = frozenset(n.strip() for n in cabecalho.split(",") if n.strip())
    desconhecidos = nomes - SIMULACOES
    if desconhecidos:
        raise ValueError(", ".join(sorted(desconhecidos)))
    return nomes


def definir(nomes: frozenset[str]) -> contextvars.Token:
    return _ATIVAS.set(nomes)


def restaurar(token: contextvars.Token) -> None:
    _ATIVAS.reset(token)


def ativa(nome: str) -> bool:
    return nome in _ATIVAS.get()
