"""Matriz de desidentificação por destino (Adendo C), versionada em `politica.json`.

A versão e o hash da matriz entram no manifesto de execução. Uma mudança de matriz é uma mudança de
comportamento e precisa de versão nova.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ARQUIVO = Path(__file__).with_name("politica.json")
# Relatório da comparação de decisões de risco com e sem minimização; a triagem só liga com ele (decisão 6).
RELATORIO_REGRESSAO = Path(__file__).resolve().parents[4] / "qa" / "desidentificacao" / "regressao_triagem.json"


class PoliticaInvalida(ValueError):
    """Destino ou matriz inexistente ou malformada."""


@dataclass(frozen=True)
class Destino:
    nome: str
    texto_livre: bool = True
    categorias: tuple[str, ...] = ()
    ativo: dict[str, bool] = field(default_factory=dict)
    variavel: str | None = None
    exige_relatorio_regressao: bool = False


@dataclass(frozen=True)
class Politica:
    versao: str
    hash: str
    grupos: dict[str, tuple[str, ...]]
    destinos: dict[str, Destino]

    def destino(self, nome: str) -> Destino:
        try:
            return self.destinos[nome]
        except KeyError:
            raise PoliticaInvalida(f"destino desconhecido: {nome}") from None


@lru_cache(maxsize=1)
def carregar() -> Politica:
    bruto = ARQUIVO.read_bytes()
    dados = json.loads(bruto)
    grupos = {nome: tuple(tipos) for nome, tipos in dados["grupos"].items()}
    destinos = {}
    for nome, d in dados["destinos"].items():
        livre = d.get("texto_livre", True)
        tipos = tuple(t for g in d.get("categorias", ()) for t in grupos[g])
        destinos[nome] = Destino(nome, livre, tipos, dict(d.get("ativo", {})), d.get("variavel"),
                                 bool(d.get("exige_relatorio_regressao")))
    return Politica(dados["versao"], hashlib.sha256(bruto).hexdigest()[:12], grupos, destinos)


def categorias(*grupos: str) -> frozenset[str]:
    """Tipos de identificador de um ou mais grupos da matriz (`estruturados`, `enderecos`, `nomes`, `locais`)."""
    pol = carregar()
    try:
        return frozenset(t for g in grupos for t in pol.grupos[g])
    except KeyError as erro:
        raise PoliticaInvalida(f"grupo desconhecido: {erro.args[0]}") from None
