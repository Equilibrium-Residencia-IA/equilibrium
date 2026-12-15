"""Bootstrap idempotente do índice de referências no boot da API."""

from __future__ import annotations

import hashlib
import json
import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas.db import conectar  # noqa: E402
from equilibrium.rag.corpus import CHUNK_SIZE, MIN_CHUNK, ler_corpus  # noqa: E402
from equilibrium.rag.embeddings import embed  # noqa: E402
from equilibrium.rag.indexador import Indexador, Ponteiro  # noqa: E402
from equilibrium.rag.repositorio import cliente_padrao  # noqa: E402
from equilibrium.rag.repositorio_pgvector import RepositorioPgvector  # noqa: E402

LOCK_ID = 74219832
LOTE = 128


def _fingerprint(versao_corpus: str, trechos: list[tuple[str, str, dict, list[float]]]) -> str:
    h = hashlib.sha256()
    h.update(json.dumps({"versao_corpus": versao_corpus}, sort_keys=True).encode("utf-8"))
    for id_, texto, meta, emb in sorted(trechos, key=lambda x: x[0]):
        vetor = [struct.unpack("f", struct.pack("f", float(v)))[0] for v in emb]
        payload = json.dumps(
            {"id": id_, "texto": texto, "meta": meta, "vetor": vetor},
            sort_keys=True,
            ensure_ascii=False,
        )
        h.update(payload.encode("utf-8"))
    return h.hexdigest()[:16]


def _bootstrap_pgvector() -> None:
    repo = RepositorioPgvector()
    if repo.ativa():
        print("[ok] referências pgvector já ativas")
        return
    with conectar() as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        try:
            if repo.ativa():
                print("[ok] referências pgvector já ativas")
                return
            versao_corpus, trechos_corpus = ler_corpus()
            trechos: list[tuple[str, str, dict, list[float]]] = []
            for inicio in range(0, len(trechos_corpus), LOTE):
                lote = trechos_corpus[inicio:inicio + LOTE]
                embs = embed([f"{t.titulo} — {t.secao}: {t.texto}" for t in lote])
                for t, vec in zip(lote, embs):
                    meta = {
                        "fonte_id": t.fonte_id, "titulo": t.titulo, "secao": t.secao,
                        "limitacao": t.limitacao, "arquivo": t.arquivo, "versao": versao_corpus,
                    }
                    trechos.append((t.id, t.texto, meta, [float(v) for v in vec]))
            id_versao = _fingerprint(versao_corpus, trechos)
            configuracao = {"chunk_size": CHUNK_SIZE, "min_chunk": MIN_CHUNK, "normalizado": True}
            repo.gravar_versao(
                id_versao, versao_corpus, "paraphrase-multilingual-MiniLM-L12-v2", configuracao, trechos
            )
            repo.marcar_validada(id_versao)
            repo.ativar(id_versao)
            print(f"[ok] referências pgvector ativadas: {id_versao} ({len(trechos)} trechos)")
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))


def _bootstrap_chroma() -> None:
    ponteiro = Ponteiro()
    if ponteiro.ativa():
        print("[ok] referências chroma já ativas")
        return
    idx = Indexador(cliente_padrao(), embed, ponteiro=ponteiro)
    nome, trechos = idx.construir()
    problemas = idx.validar(nome, trechos)
    if problemas:
        raise RuntimeError(f"índice chroma inválido: {problemas}")
    ponteiro.ativar(nome)
    print(f"[ok] referências chroma ativadas: {nome} ({len(trechos)} trechos)")


def main() -> int:
    if os.getenv("PULAR_BOOTSTRAP") == "1":
        print("[pulado] PULAR_BOOTSTRAP=1")
        return 0
    backend = os.getenv("REFERENCIAS_BACKEND", "chroma").strip().lower()
    if backend == "pgvector":
        _bootstrap_pgvector()
    else:
        _bootstrap_chroma()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
