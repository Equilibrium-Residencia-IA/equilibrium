"""Implementação PostgreSQL do port `JobRepo` (§5 "Broker e relatórios").

Trabalha com `jobs_relatorio`, `mensagens_outbox` e `relatorios` de
`migrations/0003_relatorios.sql`; o pedido e a publicação nascem na mesma
transação (padrão outbox) e o resultado só é gravado com a tentativa vigente.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Iterator
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from equilibrium.bordas import logs
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito
from equilibrium.bordas.postgres import manifestos
from equilibrium.dominio import paginacao
from equilibrium.dominio import tipos as t
from equilibrium.modo_local import simulacao

# Prazo de uma tentativa do worker; vencido, outro worker pode reivindicar.
LEASE = timedelta(seconds=60)

# Backoff (B5.2): espera = BASE * 2^tentativas, até o teto. Valem para a publicação e para o job.
BACKOFF_BASE_S = 5.0
BACKOFF_TETO_S = 600.0
MAX_PUBLICACOES = 20  # depois disso a mensagem é abandonada e o job falha
MAX_TENTATIVAS_JOB = 5  # execuções com falha transitória antes de `falhou`
MAX_REPUBLICACOES = 5  # republicações do reconciliador antes de `falhou`
JANELA_FILA_S = 120.0  # tempo sem ser reivindicado para considerar a mensagem perdida

_ESPERA = "make_interval(secs => LEAST(%s * power(2, {n}), %s))"

_SELECT = (
    "SELECT j.id AS job_id, j.relatorio_id, j.diario_id, j.inicio, j.fim, j.estado,"
    " j.chave_idempotencia, j.hash_pedido, r.revisao_diario, r.contagens, r.cobertura,"
    " r.estado_sintese, r.observacoes, r.gerado_em, j.codigo_erro"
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
        codigo_erro=linha["codigo_erro"] if linha["estado"] == "falhou" else None,
    )


def _correlacao_atual() -> str | None:
    """`request_id` e `trace_id` do pedido, para o worker restaurá-los nos logs (B5.8). Nada de conteúdo."""
    from equilibrium.rastreabilidade import telemetria

    request_id, trace_id = logs.correlacao_atual()
    traceparent = telemetria.traceparent_atual()  # liga o span do job ao do POST (sem conteúdo)
    if request_id is None and trace_id is None and traceparent is None:
        return None
    return json.dumps({"request_id": request_id, "trace_id": trace_id, "traceparent": traceparent})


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
            erro = Conflito("chave de idempotência já usada com outro pedido")
            erro.codigo = "chave_idempotencia_em_conflito"
            raise erro
        return _relatorio(linha)

    @staticmethod
    def _por_chave(
        cur: psycopg.Cursor, diario_id: str, chave_idempotencia: str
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
                manifest_hash = manifestos.registrar(cur)
                cur.execute("SAVEPOINT criar_relatorio")
                try:
                    cur.execute(
                        "INSERT INTO jobs_relatorio"
                        " (id, relatorio_id, diario_id, inicio, fim, sintese,"
                        " chave_idempotencia, hash_pedido, manifest_hash, correlacao)"
                        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                        (
                            job_id, relatorio_id, diario_id, inicio, fim, sintese,
                            chave_idempotencia, hash_pedido, manifest_hash, _correlacao_atual(),
                        ),
                    )
                    cur.execute(
                        "INSERT INTO mensagens_outbox (job_id, tipo, versao, proxima_tentativa)"
                        " VALUES (%s, 'gerar_relatorio', 1,"
                        " CASE WHEN %s THEN now() + interval '30 seconds' END)",
                        (job_id, simulacao.ativa("broker_lento")),
                    )
                except psycopg.errors.UniqueViolation:
                    # Outra instância registrou a mesma chave: relê e devolve a dela.
                    cur.execute("ROLLBACK TO SAVEPOINT criar_relatorio")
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
                    "SELECT relatorio_id, diario_id, inicio, fim, sintese, estado, tentativas, correlacao"
                    " FROM jobs_relatorio WHERE id = %s",
                    (job_id,),
                ).fetchone()
        if linha is None:
            return None
        return {
            "relatorio_id": linha["relatorio_id"],
            "diario_id": str(linha["diario_id"]),
            "inicio": linha["inicio"],
            "fim": linha["fim"],
            "sintese": linha["sintese"],
            "estado": linha["estado"],
            "tentativas": linha["tentativas"],
            "correlacao": json.loads(linha["correlacao"]) if linha["correlacao"] else None,
        }

    def obter_outbox_pendente(self) -> list[str]:
        """Reivindica as publicações vencidas da outbox (mais antigas primeiro) e devolve os jobs.

        A reivindicação já agenda a próxima tentativa com backoff crescente: se a publicação falhar, o job só
        volta depois do prazo; `marcar_enviada` encerra o ciclo. Esgotado o teto, a mensagem é abandonada e o
        job falha (`publicacao_indisponivel`).
        """
        with self._conexao_aberta() as conexao:
            with conexao.cursor() as cur:
                cur.execute(
                    "UPDATE jobs_relatorio SET estado = 'falhou', codigo_erro = 'publicacao_indisponivel'"
                    " WHERE estado = 'pendente' AND id IN (SELECT job_id FROM mensagens_outbox"
                    " WHERE estado_publicacao = 'pendente' AND tentativas >= %s)", (MAX_PUBLICACOES,))
                cur.execute("UPDATE mensagens_outbox SET estado_publicacao = 'abandonada'"
                            " WHERE estado_publicacao = 'pendente' AND tentativas >= %s", (MAX_PUBLICACOES,))
                linhas = cur.execute(
                    "UPDATE mensagens_outbox SET tentativas = tentativas + 1,"
                    f" proxima_tentativa = now() + {_ESPERA.format(n='tentativas')}"
                    " WHERE id IN (SELECT id FROM mensagens_outbox WHERE estado_publicacao = 'pendente'"
                    " AND (proxima_tentativa IS NULL OR proxima_tentativa <= now())"
                    " ORDER BY criado_em FOR UPDATE SKIP LOCKED) RETURNING job_id, criado_em",
                    (BACKOFF_BASE_S, BACKOFF_TETO_S),
                ).fetchall()
        return [str(job) for job, _ in sorted(linhas, key=lambda linha: linha[1])]

    def marcar_enviada(self, job_id: str) -> None:
        """Confirma a publicação da mensagem do job e guarda quando foi (detecta fila perdida)."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor() as cur:
                cur.execute(
                    "UPDATE mensagens_outbox SET estado_publicacao = 'enviada', proxima_tentativa = NULL"
                    " WHERE job_id = %s AND estado_publicacao = 'pendente'",
                    (job_id,),
                )
                cur.execute("UPDATE jobs_relatorio SET ultima_publicacao = now() WHERE id = %s", (job_id,))

    def obter_reentregar(self) -> list[str]:
        """Reivindica os jobs que precisam voltar à fila e devolve seus IDs (B5.1, #27).

        Voltam: tentativa com prazo vencido; job adiado cujo backoff passou; job `pendente` cuja mensagem foi
        publicada há mais que a janela e ninguém reivindicou (fila perdida). Cada republicação é contada na
        mesma instrução, então dois reconciliadores não republicam o mesmo job; passado o teto, o job falha.
        """
        precisa = (
            "((estado = 'processando' AND token_valido_ate < now())"
            " OR (estado = 'pendente' AND proxima_tentativa IS NOT NULL AND proxima_tentativa <= now())"
            " OR (estado = 'pendente' AND proxima_tentativa IS NULL AND ultima_publicacao IS NOT NULL"
            "     AND ultima_publicacao < now() - make_interval(secs => %s)"
            "     AND NOT EXISTS (SELECT 1 FROM mensagens_outbox o WHERE o.job_id = jobs_relatorio.id"
            "                     AND o.estado_publicacao = 'pendente')))"
        )
        with self._conexao_aberta() as conexao:
            with conexao.cursor() as cur:
                cur.execute(
                    "UPDATE jobs_relatorio SET estado = 'falhou', codigo_erro = 'tentativas_esgotadas',"
                    f" token_tentativa = NULL, token_valido_ate = NULL WHERE republicacoes >= %s AND {precisa}",
                    (MAX_REPUBLICACOES, JANELA_FILA_S),
                )
                linhas = cur.execute(
                    "UPDATE jobs_relatorio SET republicacoes = republicacoes + 1, ultima_publicacao = now(),"
                    f" proxima_tentativa = NULL WHERE id IN (SELECT id FROM jobs_relatorio WHERE {precisa}"
                    " AND republicacoes < %s FOR UPDATE SKIP LOCKED) RETURNING id",
                    (JANELA_FILA_S, MAX_REPUBLICACOES),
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
                    " token_tentativa = %s, token_valido_ate = now() + %s, proxima_tentativa = NULL"
                    " WHERE id = %s AND estado NOT IN ('concluido', 'falhou')"
                    " AND (estado <> 'processando' OR token_valido_ate IS NULL"
                    " OR token_valido_ate <= now())"
                    " AND (proxima_tentativa IS NULL OR proxima_tentativa <= now())"
                    " RETURNING token_tentativa",
                    (token, LEASE, job_id),
                ).fetchone()
        return linha[0] if linha else None

    def renovar(self, job_id: str, token: str) -> bool:
        """Estende o prazo da tentativa vigente (heartbeat, B5.3). Falso se a concessão já se perdeu."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor() as cur:
                linha = cur.execute(
                    "UPDATE jobs_relatorio SET token_valido_ate = now() + %s WHERE id = %s AND token_tentativa = %s"
                    " AND estado = 'processando' AND token_valido_ate >= now() RETURNING 1",
                    (LEASE, job_id, token),
                ).fetchone()
        return linha is not None

    def adiar(self, job_id: str, token: str, codigo_erro: str) -> str:
        """Falha transitória: devolve o job à fila com backoff. Esgotadas as tentativas, `falhou`.

        Devolve `adiado` ou `falhou`. Só a tentativa vigente pode adiar.
        """
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                self._exigir_token(cur, job_id, token)
                tentativas = cur.execute("SELECT tentativas FROM jobs_relatorio WHERE id = %s", (job_id,)).fetchone()["tentativas"]
                if tentativas >= MAX_TENTATIVAS_JOB:
                    cur.execute(
                        "UPDATE jobs_relatorio SET estado = 'falhou', codigo_erro = %s, token_tentativa = NULL,"
                        " token_valido_ate = NULL WHERE id = %s", (codigo_erro, job_id))
                    return "falhou"
                cur.execute(
                    "UPDATE jobs_relatorio SET estado = 'pendente', codigo_erro = %s, token_tentativa = NULL,"
                    " token_valido_ate = NULL,"
                    f" proxima_tentativa = now() + {_ESPERA.format(n='tentativas')} WHERE id = %s",
                    (codigo_erro, BACKOFF_BASE_S, BACKOFF_TETO_S, job_id),
                )
                return "adiado"

    @staticmethod
    def _exigir_token(cur: psycopg.Cursor, job_id: str, token: str) -> None:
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
                try:
                    cur.execute(
                        "INSERT INTO relatorios"
                        " (id, job_id, revisao_diario, contagens, cobertura,"
                        " estado_sintese, observacoes, gerado_em)"
                        " VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, now())",
                        (
                            relatorio.id, job_id, relatorio.revisao_diario,
                            json.dumps(relatorio.contagens), json.dumps(relatorio.cobertura),
                            relatorio.estado_sintese, relatorio.observacoes,
                        ),
                    )
                except psycopg.errors.UniqueViolation:
                    raise Conflito("o job já tem resultado") from None  # resultado único por job (B5.4)
                cur.execute(
                    "UPDATE jobs_relatorio SET estado = 'concluido', codigo_erro = NULL, token_tentativa = NULL,"
                    " token_valido_ate = NULL, proxima_tentativa = NULL WHERE id = %s",
                    (job_id,),
                )

    def falhar(self, job_id: str, token: str, codigo_erro: str) -> None:
        """Marca a falha definitiva do job, somente com o token vigente."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                self._exigir_token(cur, job_id, token)
                cur.execute(
                    "UPDATE jobs_relatorio SET estado = 'falhou', codigo_erro = %s, token_tentativa = NULL,"
                    " token_valido_ate = NULL, proxima_tentativa = NULL WHERE id = %s",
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

    def listar_pagina(self, diario_id: str, cursor: str | None, limite: int | None) -> t.Pagina[t.Relatorio]:
        """Página por chave (criado_em, id), dos mais recentes aos mais antigos."""
        n = paginacao.normalizar_limite(limite)
        sql = f"{_SELECT} WHERE j.diario_id = %s"
        parametros: list = [diario_id]
        if cursor:
            criado, job_id = paginacao.decodificar(cursor, 2)
            sql += " AND (j.criado_em, j.id) < (%s::timestamptz, %s::uuid)"
            parametros += [criado, job_id]
        sql += " ORDER BY j.criado_em DESC, j.id DESC LIMIT %s"
        parametros.append(n + 1)
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                linhas = cur.execute(sql, parametros).fetchall()
                proximo = None
                if len(linhas) > n:
                    ultima = linhas[n - 1]
                    criado = cur.execute("SELECT criado_em FROM jobs_relatorio WHERE id = %s",
                                         (ultima["job_id"],)).fetchone()["criado_em"]
                    proximo = paginacao.codificar(criado.isoformat(), str(ultima["job_id"]))
        return t.Pagina(itens=[_relatorio(linha) for linha in linhas[:n]], proximo_cursor=proximo)

    def listar(self, diario_id: str) -> list[t.Relatorio]:
        """Relatórios do diário, dos mais recentes para os mais antigos."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                linhas = cur.execute(
                    f"{_SELECT} WHERE j.diario_id = %s"
                    " ORDER BY j.criado_em DESC, j.id DESC",
                    (diario_id,),
                ).fetchall()
        return [_relatorio(linha) for linha in linhas]
