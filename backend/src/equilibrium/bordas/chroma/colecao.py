"""Abertura de coleção do ChromaDB com modelo de embedding, dimensão e métrica fixados (§2, #11).

Trocar o modelo de embedding sem reindexar deixa a busca errada sem avisar; por isso a coleção guarda
quem a criou e a abertura com outra combinação falha de forma explícita. Coleções antigas, criadas sem
essa identificação, são fixadas com a combinação atual na primeira abertura (os dados permanecem).
"""

from __future__ import annotations

import chromadb

METRICA = "cosine"


class ColecaoIncompativel(RuntimeError):
    """A coleção existente foi criada com outro modelo, dimensão ou métrica."""


def abrir_colecao_fixada(
    cliente: chromadb.ClientAPI, nome: str, modelo: str, dimensao: int, metrica: str = METRICA
) -> chromadb.Collection:
    esperado = {"embedding_modelo": modelo, "embedding_dim": dimensao, "hnsw:space": metrica}
    colecao = cliente.get_or_create_collection(nome, metadata=esperado)
    atual = colecao.metadata or {}
    if "embedding_modelo" not in atual:
        # Coleção anterior à fixação: assume a combinação atual e grava (a métrica é imutável no Chroma).
        if atual.get("hnsw:space", metrica) != metrica:
            raise ColecaoIncompativel(f"{nome}: hnsw:space={atual.get('hnsw:space')!r}, esperado {metrica!r}")
        colecao.modify(metadata={k: v for k, v in esperado.items() if k != "hnsw:space"})
        return colecao
    for chave, valor in esperado.items():
        if atual.get(chave) != valor:
            raise ColecaoIncompativel(
                f"{nome}: {chave}={atual.get(chave)!r} na coleção, mas o código usa {valor!r}; "
                "reindexe numa coleção nova em vez de misturar embeddings."
            )
    return colecao
