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
                   git_sha: str | None = None, backend: str = "chroma") -> tuple[dict, int]:
    """Executa a avaliação offline sobre as perguntas sem imprimir texto nem perguntas."""
    casos = []
    hits_1 = 0
    hits_4 = 0
    soma_mrr = 0.0
    rejeicoes = 0
    indisponiveis = 0

    for pergunta, esperadas, _tipo in no_escopo:
        status, trechos = indice.buscar(pergunta, limite=4)
        ids_trechos = [t.id for t in trechos]
        fontes = [t.fonte_id for t in trechos]
        if status == "indisponivel":
            indisponiveis += 1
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
        status, trechos = indice.buscar(pergunta, limite=4)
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
    conclusiva = indisponiveis == 0
    relatorio = {
        "status": "ok" if conclusiva else "inconclusivo",
        "conclusiva": conclusiva,
        "backend": backend,
        "versao_indice": versao_indice,
        "modelo": modelo,
        "hash_dataset": _hash_dataset(no_escopo, fora),
        "git_sha": git_sha,
        "metricas": {
            "total_perguntas": n_escopo + n_fora,
            "total_no_escopo": n_escopo,
            "total_fora_escopo": n_fora,
            "hit@1": round(hits_1 / n_escopo, 4) if n_escopo else 0.0,
            "hit@4": round(hits_4 / n_escopo, 4) if n_escopo else 0.0,
            "mrr@4": round(soma_mrr / n_escopo, 4) if n_escopo else 0.0,
            "rejeicoes_fora_escopo": rejeicoes,
            "taxa_rejeicao_fora_escopo": round(rejeicoes / n_fora, 4) if n_fora else 0.0,
            "indisponiveis": indisponiveis,
        },
        "casos": casos,
    }
    return relatorio, (0 if conclusiva else 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Avalia o RAG de referências em JSON.")
    parser.add_argument(
        "--backend",
        choices=("chroma", "pgvector"),
        default=None,
        help="Motor de referências (padrão: REFERENCIAS_BACKEND ou chroma).",
    )
    args = parser.parse_args(argv)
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
