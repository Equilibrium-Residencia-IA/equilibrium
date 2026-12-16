"""Implementação PostgreSQL + pgvector do port `MomentoRepo` (§2, §3, §5)."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date
from typing import Any

import psycopg
from psycopg.rows import dict_row

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.integracoes import armazenamento

Embed = Callable[[list[str]], list[list[float]]]

_MAX_BUSCA_SEMANTICA = 50

_COLUNAS = (
    "id, diario_id, revisao, resumo, trecho_original, categoria,"
    " envolve_conflito, data_do_acontecimento, data_do_registro,"
    " estado_classificacao, emocoes"
)

_CAMPOS_EDITAVEIS = {
    "resumo",
    "trecho_original",
    "categoria",
    "envolve_conflito",
    "data_do_acontecimento",
    "data_do_registro",
    "estado_classificacao",
    "emocoes",
}


def _serializar_vetor(vetor: Sequence[float]) -> str:
    valores: list[float] = []
    for item in vetor:
        val = float(item)
        if not math.isfinite(val):
            raise ValueError("Vetor deve conter apenas floats finitos.")
        valores.append(val)
    return json.dumps(valores, allow_nan=False)


def _momento(linha: dict[str, Any]) -> t.Momento:
    data_acontecimento = linha["data_do_acontecimento"]
    return t.Momento(
        id=str(linha["id"]),
        diario_id=str(linha["diario_id"]),
        revisao=int(linha["revisao"]),
        resumo=linha["resumo"],
        trecho_original=linha["trecho_original"],
        categoria=linha["categoria"],
        envolve_conflito=bool(linha["envolve_conflito"]),
        data_do_acontecimento=data_acontecimento,
        data_do_registro=linha["data_do_registro"],
        dia_ordinal=data_acontecimento.toordinal() if data_acontecimento is not None else 0,
        estado_classificacao=linha["estado_classificacao"],
        emocoes=list(linha["emocoes"] or []),
    )


def _efeito_criado(momento: t.Momento) -> t.Efeito:
    return t.Efeito(
        acao_id=momento.id,
        tipo="momento_criado",
        recurso_id=momento.id,
        resumo=momento.resumo,
        data_do_acontecimento=momento.data_do_acontecimento,
        data_do_registro=momento.data_do_registro,
        classificacao=momento.estado_classificacao,
        desfazivel=True,
    )


def _filtro_sql(
    diario_id: str,
    inicio: date | None = None,
    fim: date | None = None,
    categoria: str | None = None,
) -> tuple[str, list[Any]]:
    clausulas = ["diario_id = %s"]
    params: list[Any] = [diario_id]
    if inicio is not None:
        clausulas.append("data_do_acontecimento >= %s")
        params.append(inicio)
    if fim is not None:
        clausulas.append("data_do_acontecimento <= %s")
        params.append(fim)
    if categoria is not None:
        clausulas.append("categoria = %s")
        params.append(categoria)
    return " AND ".join(clausulas), params


class MomentoRepoPostgres:
    """`MomentoRepo` sobre PostgreSQL + pgvector; sem conexão injetada abre uma por operação."""

    def __init__(
        self,
        conexao: psycopg.Connection | None = None,
        embed: Embed | None = None,
    ) -> None:
        self._conexao = conexao
        self._embed = embed or armazenamento.embed

    @contextmanager
    def _conexao_aberta(self) -> Iterator[psycopg.Connection]:
        if self._conexao is not None:
            yield self._conexao
        else:
            with conectar() as conexao:
                yield conexao

    def _obter_por_id(self, conn: psycopg.Connection, momento_id: str) -> t.Momento | None:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f"SELECT {_COLUNAS} FROM momentos WHERE id = %s",
                (momento_id,),
            )
            linha = cur.fetchone()
        return _momento(linha) if linha else None

    def criar(
        self,
        momento: t.Momento,
        *,
        embedding: Sequence[float] | None = None,
        preservar_revisao: bool = False,
    ) -> t.Efeito:
        """Grava o Momento. Idempotente pelo ID; conflito se o ID pertencer a outro diário."""
        if embedding is None and self._conexao is None:
            with self._conexao_aberta() as conn:
                existente = self._obter_por_id(conn, momento.id)
            if existente is not None:
                if existente.diario_id != momento.diario_id:
                    raise Conflito("ID de Momento já usado")
                return _efeito_criado(existente)
            vetor = self._embed([momento.resumo])[0]
        elif embedding is None:
            vetor = self._embed([momento.resumo])[0]
        else:
            vetor = list(embedding)

        vetor_json = _serializar_vetor(vetor)
        emocoes_json = json.dumps(momento.emocoes, ensure_ascii=False)
        revisao = momento.revisao if preservar_revisao else 1

        with self._conexao_aberta() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    f"""
                    INSERT INTO momentos (
                        id, diario_id, revisao, resumo, trecho_original, categoria,
                        envolve_conflito, data_do_acontecimento, data_do_registro,
                        estado_classificacao, emocoes, embedding
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::vector)
                    ON CONFLICT (id) DO NOTHING
                    RETURNING {_COLUNAS}
                    """,
                    (
                        momento.id,
                        momento.diario_id,
                        revisao,
                        momento.resumo,
                        momento.trecho_original,
                        momento.categoria,
                        momento.envolve_conflito,
                        momento.data_do_acontecimento,
                        momento.data_do_registro,
                        momento.estado_classificacao,
                        emocoes_json,
                        vetor_json,
                    ),
                )
                linha = cur.fetchone()
            if linha is not None:
                return _efeito_criado(_momento(linha))

            existente = self._obter_por_id(conn, momento.id)
            if existente is None:
                raise Conflito("ID de Momento já usado")
            if existente.diario_id != momento.diario_id:
                raise Conflito("ID de Momento já usado")
            return _efeito_criado(existente)

    def obter(self, diario_id: str, momento_id: str) -> t.Momento | None:
        """Momento do diário ou None se ausente ou de outro diário."""
        with self._conexao_aberta() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    f"SELECT {_COLUNAS} FROM momentos WHERE diario_id = %s AND id = %s",
                    (diario_id, momento_id),
                )
                linha = cur.fetchone()
        return _momento(linha) if linha else None

    def listar(
        self,
        diario_id: str,
        inicio: date | None = None,
        fim: date | None = None,
        categoria: str | None = None,
        cursor: str | None = None,
        limite: int = 100,
    ) -> t.Pagina[t.Momento]:
        """Momentos do diário, ordenados pela data de registro e ID."""
        where, params = _filtro_sql(diario_id, inicio, fim, categoria)
        with self._conexao_aberta() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    f"""
                    SELECT {_COLUNAS}
                    FROM momentos
                    WHERE {where}
                    ORDER BY data_do_registro ASC, id ASC
                    LIMIT %s
                    """,
                    [*params, limite],
                )
                linhas = cur.fetchall()
        return t.Pagina(itens=[_momento(linha) for linha in linhas], proximo_cursor=None)

    def editar(
        self,
        diario_id: str,
        momento_id: str,
        revisao: int,
        campos: dict,
        *,
        embedding: Sequence[float] | None = None,
    ) -> t.Momento:
        """Aplica os campos permitidos e incrementa a revisão via CAS atômico (404/409)."""
        desconhecidos = set(campos) - _CAMPOS_EDITAVEIS
        if desconhecidos:
            raise ValueError(f"campos não editáveis: {sorted(desconhecidos)}")

        vetor_json: str | None = None
        if embedding is not None:
            vetor_json = _serializar_vetor(embedding)
        elif "resumo" in campos:
            if self._conexao is None:
                atual = self.obter(diario_id, momento_id)
                if atual is None:
                    raise NaoEncontrado("momento não encontrado")
                if atual.revisao != revisao:
                    raise Conflito("revisão divergente")
                if campos["resumo"] != atual.resumo:
                    vetor_json = _serializar_vetor(self._embed([campos["resumo"]])[0])
            else:
                vetor_json = _serializar_vetor(self._embed([campos["resumo"]])[0])

        atribuicoes: list[str] = []
        params: list[Any] = []
        for campo, valor in campos.items():
            if campo == "emocoes":
                atribuicoes.append("emocoes = %s::jsonb")
                params.append(json.dumps(valor, ensure_ascii=False))
            else:
                atribuicoes.append(f"{campo} = %s")
                params.append(valor)

        if vetor_json is not None:
            atribuicoes.append("embedding = %s::vector")
            params.append(vetor_json)

        atribuicoes.append("revisao = revisao + 1")
        params.extend([momento_id, diario_id, revisao])

        with self._conexao_aberta() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    f"""
                    UPDATE momentos
                    SET {", ".join(atribuicoes)}
                    WHERE id = %s AND diario_id = %s AND revisao = %s
                    RETURNING {_COLUNAS}
                    """,
                    params,
                )
                linha = cur.fetchone()
                if linha is not None:
                    return _momento(linha)
                cur.execute(
                    "SELECT revisao FROM momentos WHERE id = %s AND diario_id = %s",
                    (momento_id, diario_id),
                )
                existente = cur.fetchone()
        if existente is None:
            raise NaoEncontrado("momento não encontrado")
        raise Conflito("revisão divergente")

    def excluir(self, diario_id: str, momento_id: str, revisao: int) -> None:
        """Remove o Momento do diário via CAS atômico (404/409)."""
        with self._conexao_aberta() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM momentos WHERE id = %s AND diario_id = %s AND revisao = %s RETURNING id",
                    (momento_id, diario_id, revisao),
                )
                if cur.fetchone() is not None:
                    return
                cur.execute(
                    "SELECT 1 FROM momentos WHERE id = %s AND diario_id = %s",
                    (momento_id, diario_id),
                )
                existente = cur.fetchone()
        if existente is None:
            raise NaoEncontrado("momento não encontrado")
        raise Conflito("revisão divergente")

    def buscar_semantico(
        self,
        diario_id: str,
        consulta: str,
        inicio: date | None = None,
        fim: date | None = None,
        categoria: str | None = None,
    ) -> list[t.Momento]:
        """Momentos do diário ordenados por similaridade cosseno (top 50, sem limiar)."""
        vetor_json = _serializar_vetor(self._embed([consulta])[0])
        where, params = _filtro_sql(diario_id, inicio, fim, categoria)
        with self._conexao_aberta() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    f"""
                    SELECT {_COLUNAS}
                    FROM momentos
                    WHERE {where}
                    ORDER BY (embedding <=> %s::vector) ASC, id ASC
                    LIMIT %s
                    """,
                    [*params, vetor_json, _MAX_BUSCA_SEMANTICA],
                )
                linhas = cur.fetchall()
        return [_momento(linha) for linha in linhas]

    def projecao_worker(
        self,
        diario_id: str,
        inicio: date,
        fim: date,
        cursor: str | None = None,
    ) -> t.Pagina[dict]:
        """Projeção do período para o worker: sem resumo, trecho nem embedding."""
        with self._conexao_aberta() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT id, data_do_acontecimento, data_do_registro, categoria,
                           envolve_conflito, emocoes, estado_classificacao,
                           resumo, trecho_original
                    FROM momentos
                    WHERE diario_id = %s
                      AND data_do_acontecimento >= %s
                      AND data_do_acontecimento <= %s
                    ORDER BY data_do_acontecimento ASC, id ASC
                    """,
                    (diario_id, inicio, fim),
                )
                linhas = cur.fetchall()
        itens = [
            {
                "id": str(linha["id"]),
                "data_do_acontecimento": linha["data_do_acontecimento"],
                "data_do_registro": linha["data_do_registro"],
                "categoria": linha["categoria"],
                "envolve_conflito": bool(linha["envolve_conflito"]),
                "emocoes": list(linha["emocoes"] or []),
                "estado_classificacao": linha["estado_classificacao"],
                "resumo": linha["resumo"],
                "trecho_original": linha["trecho_original"],
            }
            for linha in linhas
        ]
        return t.Pagina(itens=itens, proximo_cursor=None)
