"""Piloto local de avaliação do RAG de referências.

Uso:
    AMBIENTE=dev HF_HUB_OFFLINE=1 .venv/bin/python -B backend/scripts/avaliar_ia.py
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

BACKEND_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BACKEND_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


@dataclass(frozen=True)
class _PonteiroFixo:
    """Mantém a coleção ativa fixa durante a rodada sem alterar o ponteiro."""

    _ativa: str | None

    def ativa(self) -> str | None:
        return self._ativa


class _IndiceIndisponivel:
    """Retorna indisponivel para todas as consultas quando não há versão ativa."""

    def buscar(self, pergunta: str, limite: int = 4):
        return "indisponivel", []


def _resolver_backend(opcao: str | None) -> str:
    backend = opcao if opcao is not None else os.getenv("REFERENCIAS_BACKEND")
    if backend is None:
        return "chroma"
    if backend not in ("chroma", "pgvector"):
        raise ValueError(f"Backend de referências desconhecido: {backend!r}")
    return backend


def _hash_dataset(no_escopo: list, fora: list) -> str:
    normalizado = {
        "no_escopo": [[p, sorted(esperadas), tipo] for p, esperadas, tipo in no_escopo],
        "fora": list(fora),
    }
    bruto = json.dumps(normalizado, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()


def _git_sha() -> str | None:
    try:
        r = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=BACKEND_DIR.parent,
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        return r.stdout.strip() or None
    except Exception:
        return None


def avaliar_rodada(indice, no_escopo: list, fora: list, *, versao_indice: str | None, modelo: str,
                   git_sha: str | None = None, backend: str = "chroma",
                   limiar: float | None = None, top_k: int = 4,
                   chunk_size: int | None = None, min_chunk: int | None = None) -> tuple[dict, int]:
    """Executa a avaliação offline sobre as perguntas sem imprimir texto nem perguntas."""
    from equilibrium.integracoes.referencias import CHUNK_SIZE, MIN_CHUNK, MIN_SCORE

    limiar = MIN_SCORE if limiar is None else limiar
    chunk_size = CHUNK_SIZE if chunk_size is None else chunk_size
    min_chunk = MIN_CHUNK if min_chunk is None else min_chunk

    casos = []
    hits_1 = 0
    hits_4 = 0
    soma_mrr = 0.0
    rejeicoes = 0
    indisponiveis = 0
    indisponiveis_no_escopo = 0

    for pergunta, esperadas, _tipo in no_escopo:
        status, trechos = indice.buscar(pergunta, limite=top_k)
        ids_trechos = [t.id for t in trechos]
        fontes = [t.fonte_id for t in trechos]
        if status == "indisponivel":
            indisponiveis += 1
            indisponiveis_no_escopo += 1
        elif status == "ok" and fontes:
            if fontes[0] in esperadas:
                hits_1 += 1
            if any(f in esperadas for f in fontes[:4]):
                hits_4 += 1
            for pos, fonte in enumerate(fontes[:4], start=1):
                if fonte in esperadas:
                    soma_mrr += 1.0 / pos
                    break
        casos.append({
            "id": f"escopo_{hashlib.sha256(pergunta.encode('utf-8')).hexdigest()[:16]}",
            "escopo": "no_escopo",
            "status": status,
            "ids_trechos": ids_trechos,
            "fontes": fontes,
        })

    for pergunta in fora:
        status, trechos = indice.buscar(pergunta, limite=top_k)
        if status == "indisponivel":
            indisponiveis += 1
        elif status == "sem_resultados":
            rejeicoes += 1
        casos.append({
            "id": f"fora_{hashlib.sha256(pergunta.encode('utf-8')).hexdigest()[:16]}",
            "escopo": "fora_escopo",
            "status": status,
            "ids_trechos": [t.id for t in trechos],
            "fontes": [t.fonte_id for t in trechos],
        })

    n_escopo = len(no_escopo)
    n_fora = len(fora)
    validos_no_escopo = n_escopo - indisponiveis_no_escopo
    conclusiva = indisponiveis == 0
    relatorio = {
        "status": "ok" if conclusiva else "inconclusivo",
        "conclusiva": conclusiva,
        "backend": backend,
        "versao_indice": versao_indice,
        "modelo": modelo,
        "hash_dataset": _hash_dataset(no_escopo, fora),
        "git_sha": git_sha,
        "limiar": limiar,
        "top_k": top_k,
        "chunk_size": chunk_size,
        "min_chunk": min_chunk,
        "metricas": {
            "total_perguntas": n_escopo + n_fora,
            "total_no_escopo": n_escopo,
            "total_fora_escopo": n_fora,
            "hit@1": round(hits_1 / validos_no_escopo, 4) if validos_no_escopo > 0 else 0.0,
            "hit@4": round(hits_4 / validos_no_escopo, 4) if validos_no_escopo > 0 else 0.0,
            "mrr@4": round(soma_mrr / validos_no_escopo, 4) if validos_no_escopo > 0 else 0.0,
            "rejeicoes_fora_escopo": rejeicoes,
            "taxa_rejeicao_fora_escopo": round(rejeicoes / n_fora, 4) if n_fora else 0.0,
            "indisponiveis": indisponiveis,
        },
        "casos": casos,
    }
    return relatorio, (0 if conclusiva else 1)


def comparar_rodadas(arq_a: Path, arq_b: Path) -> tuple[dict, int]:
    """Compara duas execuções por pergunta e métricas, retornando (relatorio, exit_code)."""
    rel_a = json.loads(arq_a.read_text(encoding="utf-8"))
    rel_b = json.loads(arq_b.read_text(encoding="utf-8"))
    casos_a = {c["id"]: c for c in rel_a.get("casos", [])}
    casos_b = {c["id"]: c for c in rel_b.get("casos", [])}
    todos_ids = sorted(set(casos_a) | set(casos_b))

    divergencias = []
    for cid in todos_ids:
        ca = casos_a.get(cid)
        cb = casos_b.get(cid)
        if ca is None or cb is None:
            divergencias.append({"id": cid, "motivo": "caso_ausente", "antes": ca is not None, "depois": cb is not None})
            continue
        ids_a = ca.get("ids_trechos", [])
        ids_b = cb.get("ids_trechos", [])
        fontes_a = ca.get("fontes", [])
        fontes_b = cb.get("fontes", [])
        status_diff = ca.get("status") != cb.get("status")
        ids_diff = set(ids_a) != set(ids_b)
        ordem_diff = ids_a != ids_b and not ids_diff
        perda_fonte = sorted(set(fontes_a) - set(fontes_b))
        if status_diff or ids_diff or ordem_diff or perda_fonte:
            divergencias.append({
                "id": cid,
                "status": {"antes": ca.get("status"), "depois": cb.get("status")},
                "ids_trechos": {"antes": ids_a, "depois": ids_b},
                "ordem_alterada": ordem_diff or (ids_a != ids_b),
                "perda_fonte_aceita": perda_fonte,
            })

    equivalente = len(divergencias) == 0
    resultado = {
        "equivalente": equivalente,
        "metricas": {
            "antes": rel_a.get("metricas", {}),
            "depois": rel_b.get("metricas", {}),
        },
        "total_divergencias": len(divergencias),
        "divergencias": divergencias,
    }
    return resultado, (0 if equivalente else 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Avalia o RAG de referências em JSON.")
    parser.add_argument(
        "--backend",
        choices=("chroma", "pgvector"),
        default=None,
        help="Motor de referências (padrão: REFERENCIAS_BACKEND ou chroma).",
    )
    parser.add_argument(
        "--comparar",
        nargs=2,
        metavar=("ARQ_A", "ARQ_B"),
        help="Compara dois relatórios JSON de avaliação.",
    )
    args = parser.parse_args(argv)
    if args.comparar:
        resultado, codigo = comparar_rodadas(Path(args.comparar[0]), Path(args.comparar[1]))
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
        return codigo
    backend = _resolver_backend(args.backend)

    from equilibrium.integracoes import armazenamento, avaliacao_referencias

    if backend == "chroma":
        from equilibrium.integracoes.referencias import IndiceReferencias, Ponteiro, cliente_padrao

        versao_ativa = Ponteiro().ativa()
        indice = (
            IndiceReferencias(cliente_padrao(), armazenamento.embed, _PonteiroFixo(versao_ativa))
            if versao_ativa is not None
            else _IndiceIndisponivel()
        )
    else:
        from equilibrium.rag.referencias_pgvector import IndiceReferenciasPgvector
        from equilibrium.rag.repositorio_pgvector import RepositorioPgvector

        repo = RepositorioPgvector()
        versao_ativa = repo.ativa()
        indice = (
            IndiceReferenciasPgvector(repo, armazenamento.embed, versao=versao_ativa)
            if versao_ativa is not None
            else _IndiceIndisponivel()
        )

    no_escopo, fora = avaliacao_referencias._perguntas()
    relatorio, codigo = avaliar_rodada(
        indice,
        no_escopo,
        fora,
        versao_indice=versao_ativa,
        modelo=armazenamento.MODELO_EMBEDDING,
        git_sha=_git_sha(),
        backend=backend,
    )
    print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    return codigo


if __name__ == "__main__":
    sys.exit(main())
