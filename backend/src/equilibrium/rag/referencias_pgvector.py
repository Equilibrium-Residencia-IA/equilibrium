from __future__ import annotations

from equilibrium.dominio.tipos import StatusLeitura, TrechoReferencia
from equilibrium.rag.indexador import Embedder
from equilibrium.rag.referencias import MIN_SCORE


class IndiceReferenciasPgvector:
    """Implementação da porta `Referencias` sobre `RepositorioPgvector`."""

    def __init__(
        self,
        repo,
        embed: Embedder,
        versao: str | None = None,
        min_score: float = MIN_SCORE,
    ):
        self.repo = repo
        self.embed = embed
        self.versao = versao
        self.min_score = min_score

    def buscar(self, pergunta: str, limite: int = 4) -> tuple[StatusLeitura, list[TrechoReferencia]]:
        try:
            id_versao = self.versao or self.repo.ativa()
            if not id_versao or not pergunta.strip():
                return ("indisponivel" if not id_versao else "sem_resultados"), []
            bruto = self.embed([pergunta])[0]
            vetor = [float(v) for v in (bruto.tolist() if hasattr(bruto, "tolist") else bruto)]
            resultados = self.repo.buscar(id_versao, vetor, limite)
        except Exception:  # noqa: BLE001
            return "indisponivel", []
        trechos = [
            TrechoReferencia(
                id=id_,
                texto=doc,
                fonte_id=meta["fonte_id"],
                titulo=meta["titulo"],
                secao=meta["secao"],
                limitacao=meta["limitacao"],
                versao_corpus=meta["versao"],
                score=round(1 - dist, 3),
            )
            for id_, doc, meta, dist in resultados
            if 1 - dist >= self.min_score
        ]
        return ("ok" if trechos else "sem_resultados"), trechos
