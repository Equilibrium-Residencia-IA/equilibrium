"""Curadoria do Perfil (§1): equivalência de assunto e seleção de contexto por relevância.

Heurística determinística e local, sem modelo: compara os conjuntos de palavras de conteúdo
(sem acento, sem palavras funcionais). Os limiares são propostas a calibrar com casos reais
em homologação:

- `LIMIAR_EQUIVALENTE`: a proposta diz o mesmo que um item ativo (não grava; preserva o ID);
- `LIMIAR_AMBIGUO`: mesmo assunto com conteúdo diferente (possível correção). Sem `memoria_id`
  a ferramenta devolve `requer_esclarecimento` e o Perfil anterior fica como está.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from datetime import date

from equilibrium.dominio.tipos import MemoriaPerfil

LIMIAR_EQUIVALENTE = 0.75
LIMIAR_AMBIGUO = 0.40

# Tipos de uso geral: entram no contexto de todo turno (§1, regra 5).
_TIPOS_GERAIS = ("preferencia", "identificacao", "limite")

_FUNCIONAIS = frozenset("""
a o as os um uma uns umas de da do das dos em no na nos nas e eh que quem me mim eu minha meu minhas meus
se para pra por com ao aos à sua seu suas seus nao ja so mas ou como esta esse essa isso aquilo foi ser ha
""".split())


def _sem_acento(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().casefold()


def palavras(texto: str) -> frozenset[str]:
    """Palavras de conteúdo do texto."""
    return frozenset(p for p in re.findall(r"\w+", _sem_acento(texto)) if p not in _FUNCIONAIS)


def similaridade(a: str, b: str) -> float:
    pa, pb = palavras(a), palavras(b)
    uniao = pa | pb
    return len(pa & pb) / len(uniao) if uniao else 0.0


def equivalente(a: str, b: str) -> bool:
    return similaridade(a, b) >= LIMIAR_EQUIVALENTE


def comparar(texto: str, ativos: Iterable[MemoriaPerfil]) -> tuple[str, MemoriaPerfil | None]:
    """("equivalente" | "ambigua" | "nova", item mais parecido) frente aos itens ativos."""
    melhor, melhor_nota = None, 0.0
    for item in ativos:
        nota = similaridade(texto, item.texto)
        if nota > melhor_nota:
            melhor, melhor_nota = item, nota
    if melhor_nota >= LIMIAR_EQUIVALENTE:
        return "equivalente", melhor
    if melhor_nota >= LIMIAR_AMBIGUO:
        return "ambigua", melhor
    return "nova", None


def _geral(item: MemoriaPerfil) -> bool:
    return _sem_acento(item.tipo).startswith(_TIPOS_GERAIS)


def selecionar_contexto(ativos: Sequence[MemoriaPerfil], mensagem: str, limite: int) -> list[MemoriaPerfil]:
    """Itens do turno: uso geral primeiro, depois os mais ligados ao assunto da fala; no empate,
    prioridade escolhida pela pessoa e data de atualização (§1, regra 5)."""
    assunto = palavras(mensagem)

    def chave(item: MemoriaPerfil):
        relevancia = len(assunto & palavras(item.texto))
        return (not _geral(item), -relevancia, not item.prioritario, -(item.atualizado_em or date.min).toordinal())

    return sorted(ativos, key=chave)[:limite]
