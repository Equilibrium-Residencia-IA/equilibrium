"""Implementação PostgreSQL do port `JobRepo` (§5 "Broker e relatórios").

Trabalha com `jobs_relatorio`, `mensagens_outbox` e `relatorios` de
`migrations/0003_relatorios.sql`; o pedido e a publicação nascem na mesma
transação (padrão outbox) e o resultado só é gravado com a tentativa vigente.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any, Iterator
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from equilibrium.bordas.broker.rabbitmq import TIPO_JOB, VERSAO
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito
from equilibrium.dominio import tipos as t

# Prazo de uma tentativa do worker; vencido, outro worker pode reivindicar.
LEASE = timedelta(seconds=60)
JANELA_REENTREGA = timedelta(minutes=1)

_SELECT = (
    "SELECT j.id AS job_id, j.relatorio_id, j.diario_id, j.inicio, j.fim, j.estado,"
    " j.chave_idempotencia, j.hash_pedido, r.revisao_diario, r.contagens, r.cobertura,"
    " r.estado_sintese, r.observacoes, r.gerado_em"
    " FROM jobs_relatorio j LEFT JOIN relatorios r ON r.job_id = j.id"
)


def _relatorio(linha: dict) -> t.Relatorio:
    """Converte uma linha do SELECT com join em `Relatorio`."""
    return t.Relatorio(
        id=linha["relatorio_id"],
        job_id=str(linha["job_id"]),
        diario_id=str(linha["diario_id"]),
        periodo_inicio=linha["inicio"],
        periodo_fim=linha["fim"],
        estado=linha["estado"],
        revisao_diario=linha["revisao_diario"],
        contagens=linha["contagens"] or {},
        cobertura=linha["cobertura"] or {},
        estado_sintese=linha["estado_sintese"],
        observacoes=linha["observacoes"],
        gerado_em=linha["gerado_em"].isoformat() if linha["gerado_em"] else None,
    )


class JobRepoPostgres:
    """`JobRepo` sobre PostgreSQL; sem conexão injetada abre uma por operação."""

    def __init__(self, conexao: psycopg.Connection | None = None) -> None:
        self._conexao = conexao

    @contextmanager
    def _conexao_aberta(self) -> Iterator[psycopg.Connection]:
        """Usa a conexão injetada ou abre/fecha (com commit) uma própria."""
        if self._conexao is not None:
            yield self._conexao
        else:
            with conectar() as conexao:
                yield conexao

    @staticmethod
    def _decidir_existente(linha: dict, hash_pedido: str | None) -> t.Relatorio:
        """Reuso da chave com outro corpo é conflito; com o mesmo, devolve o pedido."""
        if (
            hash_pedido is not None
            and linha["hash_pedido"] is not None
            and linha["hash_pedido"] != hash_pedido
        ):
            raise Conflito("chave de idempotência já usada com outro pedido")
        return _relatorio(linha)

    @staticmethod
    def _por_chave(
        cur: psycopg.Cursor[dict[str, Any]], diario_id: str, chave_idempotencia: str
    ) -> dict | None:
        """Busca o job da chave de idempotência no diário."""
        return cur.execute(
            f"{_SELECT} WHERE j.diario_id = %s AND j.chave_idempotencia = %s",
            (diario_id, chave_idempotencia),
        ).fetchone()

    def criar(
        self,
        diario_id: str,
        inicio: date,
        fim: date,
        sintese: bool,
        chave_idempotencia: str | None = None,
        hash_pedido: str | None = None,
    ) -> t.Relatorio:
        """Registra o job e a mensagem de outbox na mesma transação."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                if chave_idempotencia is not None:
                    existente = self._por_chave(cur, diario_id, chave_idempotencia)
                    if existente is not None:
                        return self._decidir_existente(existente, hash_pedido)

                job_id = uuid4()
                relatorio_id = f"rel_{uuid4().hex}"
                cur.execute("SAVEPOINT criar_relatorio")
                try:
                    cur.execute(
                        "INSERT INTO jobs_relatorio"
                        " (id, relatorio_id, diario_id, inicio, fim, sintese,"
                        " chave_idempotencia, hash_pedido)"
                        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                        (
                            job_id, relatorio_id, diario_id, inicio, fim, sintese,
                            chave_idempotencia, hash_pedido,
                        ),
                    )
                    cur.execute(
                        "INSERT INTO mensagens_outbox (job_id, tipo, versao)"
                        " VALUES (%s, %s, %s)",
                        (job_id, TIPO_JOB, VERSAO),
                    )
                except psycopg.errors.UniqueViolation:
                    # Outra instância registrou a mesma chave: relê e devolve a dela.
                    cur.execute("ROLLBACK TO SAVEPOINT criar_relatorio")
                    if chave_idempotencia is None:
                        raise
                    existente = self._por_chave(cur, diario_id, chave_idempotencia)
                    if existente is None:
                        raise
                    return self._decidir_existente(existente, hash_pedido)

        return t.Relatorio(
            id=relatorio_id,
            job_id=str(job_id),
            diario_id=diario_id,
            periodo_inicio=inicio,
            periodo_fim=fim,
            estado="pendente",
        )

    def obter_job(self, job_id: str) -> dict | None:
        """Dados do job que o worker resolve no banco, ou None."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                linha = cur.execute(
                    "SELECT j.relatorio_id, j.diario_id, j.inicio, j.fim, j.sintese, j.estado,"
                    " d.usuario_id"
                    " FROM jobs_relatorio j"
                    " LEFT JOIN diarios d ON d.id = j.diario_id"
                    " WHERE j.id = %s",
                    (job_id,),
                ).fetchone()
        if linha is None:
            return None
        return {
            "relatorio_id": linha["relatorio_id"],
            "diario_id": str(linha["diario_id"]),
            "usuario_id": str(linha["usuario_id"]) if linha["usuario_id"] else None,
            "inicio": linha["inicio"],
            "fim": linha["fim"],
            "sintese": linha["sintese"],
            "estado": linha["estado"],
        }

    def obter_outbox_pendente(self) -> list[str]:
        """IDs internos dos jobs com publicação pendente, do mais antigo ao novo."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor() as cur:
                linhas = cur.execute(
                    "SELECT job_id FROM mensagens_outbox"
                    " WHERE estado_publicacao = 'pendente' ORDER BY criado_em"
                ).fetchall()
        return [str(linha[0]) for linha in linhas]

    def marcar_enviada(self, job_id: str) -> None:
        """Registra quando a publicação do job foi confirmada pela fila."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor() as cur:
                cur.execute(
                    "UPDATE mensagens_outbox SET estado_publicacao = 'enviada',"
                    " ultima_publicacao_em = now() WHERE job_id = %s",
                    (job_id,),
                )

    def obter_reentregar(self) -> list[str]:
        """IDs dos jobs sem reivindicação após a janela ou com tentativa vencida."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor() as cur:
                linhas = cur.execute(
                    "SELECT j.id FROM jobs_relatorio j"
                    " WHERE (j.estado = 'processando' AND j.token_valido_ate <= now()"
                    " AND EXISTS ("
                    " SELECT 1 FROM mensagens_outbox o"
                    " WHERE o.job_id = j.id"
                    " AND (o.ultima_publicacao_em IS NULL"
                    " OR o.ultima_publicacao_em <= now() - %s::interval)))"
                    " OR (j.estado = 'pendente' AND EXISTS ("
                    " SELECT 1 FROM mensagens_outbox o"
                    " WHERE o.job_id = j.id AND o.estado_publicacao = 'enviada'"
                    " AND (o.ultima_publicacao_em IS NULL"
                    " OR o.ultima_publicacao_em <= now() - %s::interval)))"
                    " ORDER BY j.criado_em ASC"
                    " LIMIT 100",
                    (JANELA_REENTREGA, JANELA_REENTREGA),
                ).fetchall()
        return [str(linha[0]) for linha in linhas]

    def reivindicar(self, job_id: str) -> str | None:
        """Assume a tentativa com token novo, se o job não for terminal nem vigente."""
        token = uuid4().hex
        with self._conexao_aberta() as conexao:
            with conexao.cursor() as cur:
                linha = cur.execute(
                    "UPDATE jobs_relatorio"
                    " SET estado = 'processando', tentativas = tentativas + 1,"
                    " token_tentativa = %s, token_valido_ate = now() + %s"
                    " WHERE id = %s AND estado NOT IN ('concluido', 'falhou')"
                    " AND (estado <> 'processando' OR token_valido_ate IS NULL"
                    " OR token_valido_ate <= now())"
                    " RETURNING token_tentativa",
                    (token, LEASE, job_id),
                ).fetchone()
        return linha[0] if linha else None

    @staticmethod
    def _exigir_token(cur: psycopg.Cursor[dict[str, Any]], job_id: str, token: str) -> None:
        """Trava o job e garante que o token ainda é o vigente."""
        linha = cur.execute(
            "SELECT token_tentativa, token_valido_ate >= now() AS valido"
            " FROM jobs_relatorio WHERE id = %s FOR UPDATE",
            (job_id,),
        ).fetchone()
        if (
            linha is None
            or linha["token_tentativa"] != token
            or not linha["valido"]
        ):
            raise Conflito("tentativa inválida ou expirada")

    def concluir(self, job_id: str, token: str, relatorio: t.Relatorio) -> None:
        """Grava o resultado e conclui o job na mesma transação, sob token vigente."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                self._exigir_token(cur, job_id, token)
                cur.execute(
                    "INSERT INTO relatorios"
                    " (id, job_id, revisao_diario, contagens, cobertura,"
                    " estado_sintese, observacoes, gerado_em)"
                    " VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, now())"
                    " ON CONFLICT (job_id) DO UPDATE SET"
                    " revisao_diario = EXCLUDED.revisao_diario,"
                    " contagens = EXCLUDED.contagens, cobertura = EXCLUDED.cobertura,"
                    " estado_sintese = EXCLUDED.estado_sintese,"
                    " observacoes = EXCLUDED.observacoes, gerado_em = EXCLUDED.gerado_em",
                    (
                        relatorio.id, job_id, relatorio.revisao_diario,
                        json.dumps(relatorio.contagens), json.dumps(relatorio.cobertura),
                        relatorio.estado_sintese, relatorio.observacoes,
                    ),
                )
                cur.execute(
                    "UPDATE jobs_relatorio SET estado = 'concluido', codigo_erro = NULL"
                    " WHERE id = %s",
                    (job_id,),
                )

    def falhar(self, job_id: str, token: str, codigo_erro: str) -> None:
        """Marca a falha definitiva do job, somente com o token vigente."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                self._exigir_token(cur, job_id, token)
                cur.execute(
                    "UPDATE jobs_relatorio SET estado = 'falhou', codigo_erro = %s"
                    " WHERE id = %s",
                    (codigo_erro, job_id),
                )

    def consultar(self, diario_id: str, relatorio_id: str) -> t.Relatorio | None:
        """Relatório do diário pelo ID público, ou None."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                linha = cur.execute(
                    f"{_SELECT} WHERE j.diario_id = %s AND j.relatorio_id = %s",
                    (diario_id, relatorio_id),
                ).fetchone()
        return _relatorio(linha) if linha else None

    def listar(self, diario_id: str, limite: int = 100) -> list[t.Relatorio]:
        """Relatórios do diário, dos mais recentes para os mais antigos."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                linhas = cur.execute(
                    f"{_SELECT} WHERE j.diario_id = %s"
                    " ORDER BY j.criado_em DESC, j.id DESC"
                    " LIMIT %s",
                    (diario_id, limite),
                ).fetchall()
        return [_relatorio(linha) for linha in linhas]

    def buscar_sintese_cache(
        self, diario_id: str, inicio: date, fim: date, revisao_diario: int
    ) -> str | None:
        """Retorna observações já geradas para o mesmo diário, período e revisão."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                linha = cur.execute(
                    "SELECT r.observacoes"
                    " FROM relatorios r"
                    " JOIN jobs_relatorio j ON j.id = r.job_id"
                    " WHERE j.diario_id = %s AND j.inicio = %s AND j.fim = %s"
                    " AND r.revisao_diario = %s AND r.estado_sintese = 'concluida'"
                    " AND r.observacoes IS NOT NULL"
                    " ORDER BY r.gerado_em DESC LIMIT 1",
                    (diario_id, inicio, fim, revisao_diario),
                ).fetchone()
        return linha["observacoes"] if linha else None
