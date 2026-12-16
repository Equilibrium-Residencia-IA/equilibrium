"""Implementação PostgreSQL do port `AcaoRepo` (§2 "acoes_dominio").

A ação nasce `pendente` com ID estável antes da escrita no ChromaDB ou no Perfil, vira
`confirmado` (ou `incerto`, quando a confirmação se perde) e pode ser `desfeita` pela
rota própria dentro da janela de desfazer.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

from equilibrium import limites
from equilibrium.bordas.db import conectar
from equilibrium.dominio import tipos as t

_COLUNAS = (
    "id, usuario_id, diario_id, turno_id, dominio, operacao, alvo_id, estado,"
    " revisao_esperada, revisao_efetivada, payload, vence_em"
)


def janela_desfazer() -> timedelta:
    """Prazo para desfazer uma ação automática (DESFAZER_JANELA_HORAS, padrão 24 h).

    Decisão pendente de produto (§9, "Janela de desfazer"): o valor é configuração.
    """
    return timedelta(hours=limites.atuais().desfazer_horas)


def _acao(linha: dict) -> t.Acao:
    return t.Acao(
        id=str(linha["id"]),
        usuario_id=str(linha["usuario_id"]),
        diario_id=str(linha["diario_id"]),
        turno_id=str(linha["turno_id"]) if linha["turno_id"] else None,
        dominio=linha["dominio"],
        operacao=linha["operacao"],
        alvo_id=linha["alvo_id"],
        estado=linha["estado"],
        revisao_esperada=linha["revisao_esperada"],
        revisao_efetivada=linha["revisao_efetivada"],
        payload=linha["payload"] or {},
        vence_em=linha["vence_em"].isoformat() if linha["vence_em"] else None,
    )


@contextmanager
def _travar(chave: str) -> Iterator[None]:
    """Trava consultiva por chave, mantida numa transação própria até o fim do bloco, inclusive entre instâncias."""
    with conectar() as conexao:
        conexao.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (chave,))
        yield


class AcaoRepoPostgres:
    """`AcaoRepo` sobre PostgreSQL; sem conexão injetada abre uma por operação."""

    def travar(self, chave: str):
        """Serializa escritas sobre o mesmo recurso (ex.: `momento:<diario>:<id>`), §3."""
        return _travar(chave)

    def __init__(self, conexao: psycopg.Connection | None = None) -> None:
        self._conexao = conexao

    @contextmanager
    def _conexao_aberta(self) -> Iterator[psycopg.Connection]:
        if self._conexao is not None:
            yield self._conexao
        else:
            with conectar() as conexao:
                yield conexao

    def registrar(self, acao: t.Acao) -> t.Acao:
        with self._conexao_aberta() as conexao, conexao.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "INSERT INTO acoes_dominio (id, usuario_id, diario_id, turno_id, dominio, operacao,"
                " alvo_id, estado, revisao_esperada, payload)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)"
                " ON CONFLICT (id) DO NOTHING",
                (acao.id, acao.usuario_id, acao.diario_id, acao.turno_id, acao.dominio, acao.operacao,
                 acao.alvo_id, acao.estado, acao.revisao_esperada, json.dumps(acao.payload, default=str)),
            )
            linha = cur.execute(f"SELECT {_COLUNAS} FROM acoes_dominio WHERE id = %s", (acao.id,)).fetchone()
        return _acao(linha)

    def marcar(
        self, acao_id: str, estado: t.EstadoAcao, revisao_efetivada: int | None = None,
        payload: dict | None = None,
    ) -> t.Acao:
        vence = datetime.now(timezone.utc) + janela_desfazer() if estado == "confirmado" else None
        with self._conexao_aberta() as conexao, conexao.cursor(row_factory=dict_row) as cur:
            antes = cur.execute(
                "SELECT estado, dominio, diario_id FROM acoes_dominio WHERE id = %s FOR UPDATE", (acao_id,)
            ).fetchone()
            if antes is None:
                raise KeyError(acao_id)
            # Toda mutação confirmada (ou desfeita) de Momentos sobe a revisão do diário na
            # mesma transação: é o que o worker compara antes e depois de ler (§5).
            if antes["dominio"] == "momentos" and estado in ("confirmado", "desfeita") and antes["estado"] != estado:
                cur.execute("UPDATE diarios SET revisao = revisao + 1 WHERE id = %s", (antes["diario_id"],))
            linha = cur.execute(
                "UPDATE acoes_dominio SET estado = %s,"
                " revisao_efetivada = COALESCE(%s, revisao_efetivada),"
                " payload = payload || %s::jsonb,"
                " vence_em = COALESCE(%s, vence_em), atualizado_em = now()"
                f" WHERE id = %s RETURNING {_COLUNAS}",
                (estado, revisao_efetivada, json.dumps(payload or {}, default=str), vence, acao_id),
            ).fetchone()
        if linha is None:
            raise KeyError(acao_id)
        return _acao(linha)

    def obter(self, usuario_id: str, acao_id: str) -> t.Acao | None:
        with self._conexao_aberta() as conexao, conexao.cursor(row_factory=dict_row) as cur:
            try:
                linha = cur.execute(
                    f"SELECT {_COLUNAS} FROM acoes_dominio WHERE id = %s AND usuario_id = %s",
                    (acao_id, usuario_id),
                ).fetchone()
            except psycopg.errors.InvalidTextRepresentation:
                return None  # ID que nem é UUID: mesmo tratamento de ausente
        return _acao(linha) if linha else None

    def estado_diario(self, diario_id: str) -> t.EstadoDiario:
        with self._conexao_aberta() as conexao, conexao.cursor(row_factory=dict_row) as cur:
            if self._conexao is None:
                # Transação própria em REPEATABLE READ: um retrato único das duas leituras.
                cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            linha = cur.execute("SELECT revisao FROM diarios WHERE id = %s", (diario_id,)).fetchone()
            pendentes = cur.execute(
                "SELECT alvo_id FROM acoes_dominio WHERE diario_id = %s AND dominio = 'momentos'"
                " AND estado IN ('pendente', 'incerto')",
                (diario_id,),
            ).fetchall()
        if linha is None:
            raise KeyError(diario_id)
        return t.EstadoDiario(revisao=linha["revisao"], pendentes=frozenset(p["alvo_id"] for p in pendentes))

    def limpar_payloads_vencidos(self) -> int:
        """Apaga o payload das ações cuja janela de desfazer venceu (decisão 5b). Idempotente."""
        with self._conexao_aberta() as conexao:
            return conexao.execute(
                "UPDATE acoes_dominio SET payload = '{}'::jsonb"
                " WHERE vence_em IS NOT NULL AND vence_em < now() AND payload <> '{}'::jsonb"
            ).rowcount

    def incertas(self, ha_segundos: int, limite: int) -> list[t.Acao]:
        with self._conexao_aberta() as conexao, conexao.cursor(row_factory=dict_row) as cur:
            linhas = cur.execute(
                f"SELECT {_COLUNAS} FROM acoes_dominio WHERE dominio = 'momentos' AND estado = 'incerto'"
                " AND turno_id IS NULL AND atualizado_em < now() - make_interval(secs => %s)"
                " ORDER BY atualizado_em, id LIMIT %s",
                (ha_segundos, limite),
            ).fetchall()
        return [_acao(l) for l in linhas]

    def do_turno(self, turno_id: str) -> list[t.Acao]:
        with self._conexao_aberta() as conexao, conexao.cursor(row_factory=dict_row) as cur:
            linhas = cur.execute(
                f"SELECT {_COLUNAS} FROM acoes_dominio WHERE turno_id = %s ORDER BY criado_em, id",
                (turno_id,),
            ).fetchall()
        return [_acao(linha) for linha in linhas]
