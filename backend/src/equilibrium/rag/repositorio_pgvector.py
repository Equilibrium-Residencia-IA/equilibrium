from __future__ import annotations

from collections.abc import Callable, Sequence
import json
import math
import struct
from typing import Any

import psycopg

from equilibrium.bordas.db import conectar

Trecho = tuple[str, str, dict[str, Any], Sequence[float]]


def _serializar_vetor(vetor: Sequence[float]) -> str:
    valores: list[float] = []
    for item in vetor:
        val = float(item)
        if not math.isfinite(val):
            raise ValueError("Vetor deve conter apenas floats finitos.")
        valores.append(val)
    return json.dumps(valores, allow_nan=False)


def _normalizar_float4(vetor: Sequence[float]) -> tuple[float, ...]:
    return tuple(struct.unpack("f", struct.pack("f", float(x)))[0] for x in vetor)


class RepositorioPgvector:
    """Repositório pgvector para versões imutáveis de referências e publicação atômica."""

    def __init__(self, conectar_fn: Callable[[], psycopg.Connection] = conectar) -> None:
        self._conectar = conectar_fn

    def gravar_versao(
        self,
        id_versao: str,
        versao_corpus: str,
        modelo: str,
        configuracao: dict[str, Any],
        trechos: Sequence[Trecho],
    ) -> None:
        trechos_normalizados = [
            (
                t_id,
                texto,
                metadados,
                _serializar_vetor(embedding),
                _normalizar_float4(embedding),
            )
            for t_id, texto, metadados, embedding in trechos
        ]
        config_json = json.dumps(configuracao, allow_nan=False)

        with self._conectar() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT versao_corpus, modelo, configuracao, quantidade
                        FROM referencias_versoes
                        WHERE id = %s
                        FOR UPDATE
                        """,
                        (id_versao,),
                    )
                    existente = cur.fetchone()
                    if existente is not None:
                        ex_corpus, ex_modelo, ex_config, ex_qtd = existente
                        if (
                            ex_corpus != versao_corpus
                            or ex_modelo != modelo
                            or ex_config != configuracao
                            or ex_qtd != len(trechos_normalizados)
                        ):
                            raise ValueError(f"Versão '{id_versao}' já existe com conteúdo diferente.")

                        cur.execute(
                            """
                            SELECT id, texto, metadados, embedding::text
                            FROM referencias_trechos
                            WHERE versao_id = %s
                            ORDER BY id ASC
                            """,
                            (id_versao,),
                        )
                        existentes_trechos = [
                            (r[0], r[1], r[2], _normalizar_float4(json.loads(r[3])))
                            for r in cur.fetchall()
                        ]
                        novos_comparaveis = sorted(
                            ((t[0], t[1], t[2], t[4]) for t in trechos_normalizados),
                            key=lambda item: item[0],
                        )
                        if existentes_trechos != novos_comparaveis:
                            raise ValueError(f"Versão '{id_versao}' já existe com trechos diferentes.")
                        return

                    cur.execute(
                        """
                        INSERT INTO referencias_versoes (id, versao_corpus, modelo, configuracao, quantidade)
                        VALUES (%s, %s, %s, %s::jsonb, %s)
                        """,
                        (id_versao, versao_corpus, modelo, config_json, len(trechos_normalizados)),
                    )
                    if trechos_normalizados:
                        cur.executemany(
                            """
                            INSERT INTO referencias_trechos (versao_id, id, texto, metadados, embedding)
                            VALUES (%s, %s, %s, %s::jsonb, %s::vector)
                            """,
                            [
                                (
                                    id_versao,
                                    t_id,
                                    texto,
                                    json.dumps(metadados, allow_nan=False),
                                    vetor_json,
                                )
                                for t_id, texto, metadados, vetor_json, _ in trechos_normalizados
                            ],
                        )

    def marcar_validada(self, id_versao: str) -> None:
        with self._conectar() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE referencias_versoes v
                        SET validada = true
                        WHERE v.id = %s
                          AND v.quantidade > 0
                          AND v.quantidade = (
                              SELECT COUNT(*)
                              FROM referencias_trechos t
                              WHERE t.versao_id = v.id
                          )
                        RETURNING v.id
                        """,
                        (id_versao,),
                    )
                    if cur.fetchone() is None:
                        raise ValueError(
                            f"Versão '{id_versao}' não pode ser marcada como validada."
                        )

    def quantidade(self, id_versao: str) -> int:
        with self._conectar() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM referencias_trechos WHERE versao_id = %s",
                    (id_versao,),
                )
                row = cur.fetchone()
                return int(row[0]) if row is not None else 0

    def ativar(self, id_versao: str) -> None:
        with self._conectar() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext('referencias_publicacao'))")
                    cur.execute(
                        "SELECT validada FROM referencias_versoes WHERE id = %s",
                        (id_versao,),
                    )
                    versao = cur.fetchone()
                    if versao is None:
                        raise ValueError(f"Versão '{id_versao}' não encontrada.")
                    if not versao[0]:
                        raise ValueError(f"Versão '{id_versao}' não está validada.")

                    cur.execute(
                        "SELECT ativa FROM referencias_publicacao WHERE singleton = true FOR UPDATE"
                    )
                    row = cur.fetchone()
                    if row is None:
                        cur.execute(
                            """
                            INSERT INTO referencias_publicacao (singleton, ativa, anterior)
                            VALUES (true, %s, NULL)
                            """,
                            (id_versao,),
                        )
                    elif row[0] != id_versao:
                        cur.execute(
                            """
                            UPDATE referencias_publicacao
                            SET anterior = ativa, ativa = %s
                            WHERE singleton = true
                            """,
                            (id_versao,),
                        )

    def reverter(self) -> str:
        with self._conectar() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext('referencias_publicacao'))")
                    cur.execute(
                        "SELECT ativa, anterior FROM referencias_publicacao WHERE singleton = true FOR UPDATE"
                    )
                    row = cur.fetchone()
                    if row is None or row[1] is None:
                        raise ValueError("Não há versão anterior para reverter.")
                    ativa_atual, anterior = row
                    cur.execute(
                        """
                        UPDATE referencias_publicacao
                        SET ativa = %s, anterior = %s
                        WHERE singleton = true
                        """,
                        (anterior, ativa_atual),
                    )
                    return anterior

    def ativa(self) -> str | None:
        with self._conectar() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT ativa FROM referencias_publicacao WHERE singleton = true")
                row = cur.fetchone()
                return row[0] if row is not None else None

    def buscar(
        self,
        id_versao: str,
        vetor: Sequence[float],
        limite: int,
    ) -> list[tuple[str, str, dict[str, Any], float]]:
        vetor_json = _serializar_vetor(vetor)
        with self._conectar() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, texto, metadados, (embedding <=> %s::vector) AS distancia
                    FROM referencias_trechos
                    WHERE versao_id = %s
                    ORDER BY distancia ASC, id ASC
                    LIMIT %s
                    """,
                    (vetor_json, id_versao, limite),
                )
                return [(r[0], r[1], r[2], float(r[3])) for r in cur.fetchall()]

    def buscar_ativa(
        self,
        vetor: Sequence[float],
        limite: int,
    ) -> list[tuple[str, str, dict[str, Any], float]] | None:
        """Busca trechos na versão ativa em query única; retorna None se não houver versão ativa."""
        vetor_json = _serializar_vetor(vetor)
        with self._conectar() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT p.ativa, t.id, t.texto, t.metadados, (t.embedding <=> %s::vector) AS distancia
                    FROM referencias_publicacao p
                    LEFT JOIN referencias_trechos t ON t.versao_id = p.ativa
                    WHERE p.singleton = true
                    ORDER BY distancia ASC NULLS LAST, t.id ASC NULLS LAST
                    LIMIT %s
                    """,
                    (vetor_json, limite),
                )
                rows = cur.fetchall()
        if not rows or rows[0][0] is None:
            return None
        return [(r[1], r[2], r[3], float(r[4])) for r in rows if r[1] is not None]
