from __future__ import annotations

import chromadb

from equilibrium.dominio.tipos import StatusLeitura, TrechoReferencia  # contrato T0
from equilibrium.rag.indexador import Embedder, Ponteiro
from equilibrium.rag.repositorio import obter_colecao

# Mesmo limiar calibrado em conhecimento.py; recalibrar com o dataset de QA do RAG.
MIN_SCORE = 0.40


class IndiceReferencias:
    """Implementação da porta `Referencias` sobre o índice ativo."""

    def __init__(self, cliente: chromadb.ClientAPI, embed: Embedder, ponteiro: Ponteiro | None = None,
                 min_score: float = MIN_SCORE):
        self.cliente, self.embed = cliente, embed
        self.ponteiro = ponteiro or Ponteiro()
        self.min_score = min_score

    def buscar(self, pergunta: str, limite: int = 4) -> tuple[StatusLeitura, list[TrechoReferencia]]:
        nome = self.ponteiro.ativa()
        if not nome or not pergunta.strip():
            return ("indisponivel" if not nome else "sem_resultados"), []
        try:
            colecao = obter_colecao(self.cliente, nome)
            r = colecao.query(query_embeddings=self.embed([pergunta]), n_results=limite,
                              include=["documents", "metadatas", "distances"])
        except Exception:  # noqa: BLE001
            return "indisponivel", []
        trechos = [
            TrechoReferencia(id=id_, texto=doc, fonte_id=meta["fonte_id"], titulo=meta["titulo"],
                             secao=meta["secao"], limitacao=meta["limitacao"],
                             versao_corpus=meta["versao"], score=round(1 - dist, 3))
            for id_, doc, meta, dist in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])
            if 1 - dist >= self.min_score
        ]
        return ("ok" if trechos else "sem_resultados"), trechos
