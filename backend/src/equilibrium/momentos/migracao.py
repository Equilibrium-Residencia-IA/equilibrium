"""Migração offline de Momentos por `diario_id` entre ChromaDB e PostgreSQL (pgvector)."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections.abc import Sequence
from contextlib import contextmanager
from typing import Any, Iterator, cast
from uuid import UUID

import chromadb
import psycopg

from equilibrium.bordas.chroma.momentos import (
    COLECAO_MOMENTOS,
    _metadados,
    _momento,
)
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito
from equilibrium.bordas.postgres.momentos import MomentoRepoPostgres
from equilibrium.dominio import tipos as t
from equilibrium.integracoes import armazenamento

_MARCADOR_ROLLBACK = "equilibrium:rollback_momentos"


@contextmanager
def _transacao_pg(conexao: psycopg.Connection | None) -> Iterator[psycopg.Connection]:
    if conexao is not None:
        yield conexao
    else:
        with conectar() as conn:
            yield conn


def _vetores_iguais(a: Sequence[float], b: Sequence[float]) -> bool:
    if len(a) != len(b):
        return False
    return all(math.isclose(float(x), float(y), rel_tol=1e-6, abs_tol=1e-6) for x, y in zip(a, b))


def _ler_chroma(
    colecao: chromadb.Collection, diario_id: str
) -> dict[str, tuple[t.Momento, list[float]]]:
    dados = colecao.get(
        where={"diario_id": diario_id},
        include=["documents", "metadatas", "embeddings"],
    )
    resultado: dict[str, tuple[t.Momento, list[float]]] = {}
    documents = dados["documents"] or []
    metadatas = dados["metadatas"] or []
    embeddings = dados["embeddings"]
    if embeddings is None:
        embeddings = []
    for momento_id, resumo, meta, emb in zip(
        dados["ids"], documents, metadatas, embeddings
    ):
        resultado[momento_id] = (
            _momento(momento_id, resumo, dict(meta)),
            [float(x) for x in emb],
        )
    return resultado


def _ler_pg(
    conn: psycopg.Connection, diario_id: str
) -> dict[str, tuple[t.Momento, list[float]]]:
    repo = MomentoRepoPostgres(conn)
    momentos = {m.id: m for m in repo.listar(diario_id).itens}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, embedding::text FROM momentos WHERE diario_id = %s",
            (diario_id,),
        )
        vetores = {str(row[0]): [float(x) for x in json.loads(row[1])] for row in cur.fetchall()}
    return {mid: (m, vetores[mid]) for mid, m in momentos.items()}


def _validar_equivalencia(
    origem: dict[str, tuple[t.Momento, list[float]]],
    destino: dict[str, tuple[t.Momento, list[float]]],
) -> None:
    if set(origem) != set(destino):
        raise Conflito("divergência de registros entre origem e destino")
    for momento_id, (m_orig, v_orig) in origem.items():
        m_dest, v_dest = destino[momento_id]
        if m_orig != m_dest:
            raise Conflito("divergência de conteúdo entre origem e destino")
        if not _vetores_iguais(v_orig, v_dest):
            raise Conflito("divergência de vetor entre origem e destino")


def _colecoes_proibidas() -> set[str]:
    proibidas = {COLECAO_MOMENTOS}
    ativa = os.environ.get("MOMENTOS_COLECAO_CHROMA", "").strip()
    if ativa:
        proibidas.add(ativa)
    return proibidas


def _validar_colecao_rollback(colecao: chromadb.Collection) -> None:
    if colecao.name in _colecoes_proibidas():
        raise ValueError("exportação recusa a coleção original ou ativa")
    meta = colecao.metadata or {}
    if meta.get(_MARCADOR_ROLLBACK) is not True:
        raise Conflito("coleção destino não possui marcador de rollback")


def importar(
    colecao: chromadb.Collection,
    diario_id: str,
    *,
    conexao: psycopg.Connection | None = None,
) -> int:
    """Importa Momentos de `diario_id` do Chroma para o PostgreSQL em transação única."""
    UUID(diario_id)
    origem = _ler_chroma(colecao, diario_id)
    with _transacao_pg(conexao) as conn:
        repo = MomentoRepoPostgres(conn)
        for momento, vetor in origem.values():
            repo.criar(momento, embedding=vetor, preservar_revisao=True)
        destino = _ler_pg(conn, diario_id)
        _validar_equivalencia(origem, destino)
    return len(origem)


def exportar(
    colecao: chromadb.Collection,
    diario_id: str,
    *,
    conexao: psycopg.Connection | None = None,
) -> int:
    """Exporta Momentos de `diario_id` do PostgreSQL para coleção Chroma de rollback."""
    UUID(diario_id)
    _validar_colecao_rollback(colecao)

    with _transacao_pg(conexao) as conn:
        origem = _ler_pg(conn, diario_id)

    if origem:
        ids_origem = list(origem.keys())
        existentes = colecao.get(ids=ids_origem, include=["metadatas"])
        for meta in existentes["metadatas"] or []:
            if meta.get("diario_id") != diario_id:
                raise Conflito("colisão de registro com outro diário na coleção de rollback")

        existentes_diario = _ler_chroma(colecao, diario_id)
        if existentes_diario:
            _validar_equivalencia(origem, existentes_diario)
            return len(origem)

        itens = list(origem.values())
        colecao.add(
            ids=[m.id for m, _ in itens],
            documents=[m.resumo for m, _ in itens],
            embeddings=cast(Any, [v for _, v in itens]),
            metadatas=[_metadados(m) for m, _ in itens],
        )

    destino = _ler_chroma(colecao, diario_id)
    _validar_equivalencia(origem, destino)
    return len(origem)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migração offline de Momentos por diário.")
    sub = parser.add_subparsers(dest="comando", required=True)

    for nome in ("importar", "exportar"):
        p = sub.add_parser(nome)
        p.add_argument("--diario-id", required=True, help="UUID do diário.")
        p.add_argument("--colecao", required=True, help="Nome explícito da coleção Chroma.")

    args = parser.parse_args(argv)
    try:
        UUID(args.diario_id)
        cliente = chromadb.PersistentClient(path=str(armazenamento.STATE_DIR / "chroma"))
        if args.comando == "importar":
            colecao = cliente.get_collection(name=args.colecao)
            total = importar(colecao, args.diario_id)
        else:
            if args.colecao in _colecoes_proibidas():
                raise ValueError("exportação recusa a coleção original ou ativa")
            colecao = cliente.get_or_create_collection(
                name=args.colecao,
                metadata={"hnsw:space": "cosine", _MARCADOR_ROLLBACK: True},
            )
            total = exportar(colecao, args.diario_id)
    except Exception as exc:
        print(f"erro na migração ({type(exc).__name__})", file=sys.stderr)
        return 1

    print(f"{args.comando}: {total} momento(s) processado(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
