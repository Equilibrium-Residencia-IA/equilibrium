"""Implementação PostgreSQL do port `ChatRepo` (§2 "PostgreSQL", §3).

Trabalha com as tabelas de `migrations/0001_chat.sql`; IDs UUID são expostos
como `str` e os tipos de domínio ficam em `equilibrium.dominio.tipos`.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, datetime, timezone
from typing import Any, Iterator
from uuid import UUID
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito, ErroDominio, NaoEncontrado
from equilibrium.dominio import tipos as t

# Tamanho do lote de mensagens; o cursor é a `ordem` da última mensagem devolvida.
_TAMANHO_PAGINA = 100

# Um turno sem recibo há mais tempo que isto é tratado como abandonado e deixa de
# bloquear novos turnos da conversa (queda do processo no meio da execução).
_TURNO_ABANDONADO = "5 minutes"


def data_local(fuso_iana: str | None, agora: datetime | None = None) -> date:
    """Data de calendário do aceite no fuso da conta; sem fuso válido, UTC (§1)."""
    agora = agora or datetime.now(timezone.utc)
    try:
        return agora.astimezone(ZoneInfo(fuso_iana)).date() if fuso_iana else agora.date()
    except Exception:  # noqa: BLE001 - fuso inválido cai para UTC
        return agora.astimezone(timezone.utc).date()


def _conversa(linha: dict) -> t.Conversa:
    """Converte uma linha de `conversas` em `Conversa`."""
    return t.Conversa(
        id=str(linha["id"]),
        usuario_id=str(linha["usuario_id"]),
        estado=linha["estado"],
        inicio=linha["inicio"].isoformat() if linha["inicio"] else None,
        encerramento=linha["encerramento"].isoformat() if linha["encerramento"] else None,
    )


def _mensagem(linha: dict) -> t.Mensagem:
    """Converte uma linha de `mensagens` em `Mensagem`."""
    return t.Mensagem(
        id=str(linha["id"]),
        conversa_id=str(linha["conversa_id"]),
        ordem=linha["ordem"],
        papel=linha["papel"],
        texto=linha["texto"],
        turno_id=str(linha["turno_id"]) if linha["turno_id"] else None,
    )


def _turno(linha: dict) -> t.Turno:
    """Converte uma linha de `turnos` em `Turno` (recibo jsonb vira dict)."""
    return t.Turno(
        id=str(linha["id"]),
        conversa_id=str(linha["conversa_id"]),
        chave_idempotencia=linha["chave_idempotencia"],
        hash_requisicao=linha["hash_requisicao"],
        data_local=linha["data_local"],
        estado=linha["estado"],
        codigo=linha["codigo"],
        recibo=linha["recibo"] or {},
        criado_em=linha["criado_em"].isoformat() if linha.get("criado_em") else None,
    )


class ChatRepoPostgres:
    """`ChatRepo` sobre PostgreSQL; sem conexão injetada abre uma por operação."""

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

    def obter_ativa(self, usuario_id: str) -> t.Conversa | None:
        """Conversa com estado 'ativa' do usuário, ou None."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id, usuario_id, estado, inicio, encerramento"
                    " FROM conversas WHERE usuario_id = %s AND estado = 'ativa'",
                    (usuario_id,),
                )
                linha = cur.fetchone()
        return _conversa(linha) if linha else None

    def substituir(
        self,
        usuario_id: str,
        conversa_esperada: str,
        confirmar_exclusao: bool,
        saudacao_inicial: str | None = None,
    ) -> t.Conversa:
        """Encerra a conversa ativa (exigindo confirmação) e cria uma nova."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                # Serializa a troca de Chat por usuário, inclusive quando não há ativa.
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (usuario_id,))
                cur.execute(
                    "SELECT id FROM conversas WHERE usuario_id = %s AND estado = 'ativa'"
                    " FOR UPDATE",
                    (usuario_id,),
                )
                ativa = cur.fetchone()
                if ativa is not None:
                    if not confirmar_exclusao or str(ativa["id"]) != conversa_esperada:
                        raise Conflito("substituição exige a conversa esperada e confirmação")
                    cur.execute(
                        "UPDATE conversas SET estado = 'encerrada', encerramento = now()"
                        " WHERE id = %s",
                        (ativa["id"],),
                    )
                cur.execute(
                    "INSERT INTO conversas (usuario_id, estado) VALUES (%s, 'ativa')"
                    " RETURNING id, usuario_id, estado, inicio, encerramento",
                    (usuario_id,),
                )
                linha = cur.fetchone()
                assert linha is not None
                conversa = _conversa(linha)
                if saudacao_inicial and saudacao_inicial.strip():
                    cur.execute(
                        "INSERT INTO mensagens (conversa_id, turno_id, ordem, papel, texto)"
                        " VALUES (%s, NULL, 1, 'assistente', %s)",
                        (conversa.id, saudacao_inicial.strip()),
                    )
                return conversa

    def listar_mensagens(self, conversa_id: str, cursor: str | None) -> t.Pagina[t.Mensagem]:
        """Mensagens da conversa por `ordem`, com cursor da última devolvida."""
        try:
            UUID(conversa_id)
        except ValueError as exc:
            raise NaoEncontrado("conversa não encontrada") from exc
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                sql = (
                    "SELECT id, conversa_id, turno_id, ordem, papel, texto"
                    " FROM mensagens WHERE conversa_id = %s"
                )
                parametros: list = [conversa_id]
                if cursor is not None:
                    try:
                        ordem_cursor = int(cursor)
                    except ValueError as exc:
                        raise ErroDominio("cursor inválido") from exc
                    sql += " AND ordem > %s"
                    parametros.append(ordem_cursor)
                sql += " ORDER BY ordem LIMIT %s"
                parametros.append(_TAMANHO_PAGINA + 1)
                linhas = cur.execute(sql, parametros).fetchall()
        tem_mais = len(linhas) > _TAMANHO_PAGINA
        linhas = linhas[:_TAMANHO_PAGINA]
        return t.Pagina(
            itens=[_mensagem(linha) for linha in linhas],
            proximo_cursor=str(linhas[-1]["ordem"]) if tem_mais else None,
        )

    def ultimas_mensagens(self, conversa_id: str, limite: int) -> list[t.Mensagem]:
        with self._conexao_aberta() as conexao, conexao.cursor(row_factory=dict_row) as cur:
            linhas = cur.execute(
                "SELECT id, conversa_id, turno_id, ordem, papel, texto"
                " FROM mensagens WHERE conversa_id = %s ORDER BY ordem DESC LIMIT %s",
                (conversa_id, limite),
            ).fetchall()
        return [_mensagem(linha) for linha in reversed(linhas)]

    @staticmethod
    def _decidir_existente(turno: t.Turno, hash_requisicao: str) -> t.Turno | t.CodigoTurno:
        """Decide o que devolver para um turno já existente com a mesma chave."""
        if turno.hash_requisicao != hash_requisicao:
            return "chave_idempotencia_em_conflito"
        if turno.estado is None and turno.codigo is None:
            return "turno_em_processamento"
        return turno

    @staticmethod
    def _buscar_turno(
        cur: psycopg.Cursor[dict[str, Any]], conversa_id: str, chave_idempotencia: str
    ) -> t.Turno | None:
        """Busca um turno pela unicidade (conversa, chave)."""
        linha = cur.execute(
            "SELECT id, conversa_id, chave_idempotencia, hash_requisicao, data_local,"
            " estado, codigo, recibo, criado_em FROM turnos"
            " WHERE conversa_id = %s AND chave_idempotencia = %s",
            (conversa_id, chave_idempotencia),
        ).fetchone()
        return _turno(linha) if linha else None

    def reservar_turno(
        self, conversa_id: str, chave_idempotencia: str, hash_requisicao: str
    ) -> t.Turno | t.CodigoTurno:
        """Reserva um turno novo ou devolve a decisão do turno já registrado."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                conversa = cur.execute(
                    "SELECT usuario_id FROM conversas WHERE id = %s",
                    (conversa_id,),
                ).fetchone()
                if conversa is None:
                    raise NaoEncontrado("Conversa não encontrada")

                # Serializa com substituir() por usuario_id antes de qualquer lock de turno.
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtext(%s))",
                    (str(conversa["usuario_id"]),),
                )
                atual = cur.execute(
                    "SELECT c.estado, u.fuso_iana FROM conversas c"
                    " JOIN usuarios u ON u.id = c.usuario_id WHERE c.id = %s",
                    (conversa_id,),
                ).fetchone()
                if atual is None or atual["estado"] != "ativa":
                    raise Conflito("conversa não está ativa")

                existente = self._buscar_turno(cur, conversa_id, chave_idempotencia)
                if existente is not None:
                    return self._decidir_existente(existente, hash_requisicao)

                # Turnos da mesma conversa são serializados, também entre instâncias (§3).
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"turno:{conversa_id}",))
                existente = self._buscar_turno(cur, conversa_id, chave_idempotencia)
                if existente is not None:
                    return self._decidir_existente(existente, hash_requisicao)
                ocupado = cur.execute(
                    "SELECT 1 FROM turnos WHERE conversa_id = %s AND estado IS NULL"
                    f" AND codigo IS NULL AND criado_em > now() - interval '{_TURNO_ABANDONADO}'",
                    (conversa_id,),
                ).fetchone()
                if ocupado is not None:
                    return "turno_em_processamento"

                cur.execute("SAVEPOINT reservar_turno")
                try:
                    linha = cur.execute(
                        "INSERT INTO turnos"
                        " (conversa_id, chave_idempotencia, hash_requisicao, data_local)"
                        " VALUES (%s, %s, %s, %s)"
                        " RETURNING id, conversa_id, chave_idempotencia, hash_requisicao,"
                        " data_local, estado, codigo, recibo, criado_em",
                        (conversa_id, chave_idempotencia, hash_requisicao,
                         data_local(atual["fuso_iana"])),
                    ).fetchone()
                    assert linha is not None
                    return _turno(linha)
                except psycopg.errors.UniqueViolation:
                    # Outra instância reservou a mesma chave: relê e decide.
                    cur.execute("ROLLBACK TO SAVEPOINT reservar_turno")
                    existente = self._buscar_turno(cur, conversa_id, chave_idempotencia)
                    if existente is None:
                        raise
                    return self._decidir_existente(existente, hash_requisicao)

    def concluir_turno(
        self,
        turno_id: str,
        estado: t.EstadoTurno | None,
        resposta: str,
        efeitos: tuple[t.Efeito, ...],
        codigo: t.CodigoTurno | None = None,
        mensagem_usuario: str | None = None,
        encerrar_conversa: bool = False,
    ) -> bool:
        """Grava estado, código e recibo; num desfecho funcional, também o histórico visível.

        A fala e a resposta entregue entram em `mensagens` na mesma transação, só se a
        conversa ainda estiver ativa (§3: verificar antes de gravar a resposta do turno).
        """
        recibo = json.dumps(
            {
                "resposta": resposta,
                "efeitos": [asdict(efeito) for efeito in efeitos],
                "conversa_encerrada": encerrar_conversa,
            },
            default=str,
        )
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                linha = cur.execute(
                    "UPDATE turnos SET estado = %s, codigo = %s, recibo = %s::jsonb"
                    " WHERE id = %s AND estado IS NULL"
                    " AND (codigo IS NULL OR codigo = 'turno_em_reconciliacao')"
                    " RETURNING conversa_id",
                    (estado, codigo, recibo, turno_id),
                ).fetchone()
                if linha is None:
                    if cur.execute("SELECT 1 FROM turnos WHERE id = %s", (turno_id,)).fetchone() is None:
                        raise NaoEncontrado("turno não encontrado")
                    return False
                if mensagem_usuario is None or estado is None or codigo is not None:
                    return True
                conversa_id = linha["conversa_id"]
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"turno:{conversa_id}",))
                ativa = cur.execute(
                    "SELECT 1 FROM conversas WHERE id = %s AND estado = 'ativa'", (conversa_id,)
                ).fetchone()
                if ativa is None:
                    return True
                linha_ordem = cur.execute(
                    "SELECT COALESCE(MAX(ordem), 0) AS ordem FROM mensagens WHERE conversa_id = %s",
                    (conversa_id,),
                ).fetchone()
                assert linha_ordem is not None
                ordem = linha_ordem["ordem"]
                cur.executemany(
                    "INSERT INTO mensagens (conversa_id, turno_id, ordem, papel, texto)"
                    " VALUES (%s, %s, %s, %s, %s)",
                    [(conversa_id, turno_id, ordem + 1, "usuario", mensagem_usuario),
                     (conversa_id, turno_id, ordem + 2, "assistente", resposta)],
                )
                if encerrar_conversa:
                    cur.execute(
                        "UPDATE conversas SET estado = 'encerrada', encerramento = now()"
                        " WHERE id = %s AND estado = 'ativa'",
                        (conversa_id,),
                    )
        return True

    def encerrar_turno_abandonado(self, turno_id: str) -> t.Turno | None:
        with self._conexao_aberta() as conexao, conexao.cursor(row_factory=dict_row) as cur:
            linha = cur.execute(
                """
                UPDATE turnos
                SET codigo = CASE
                        WHEN EXISTS (
                            SELECT 1 FROM acoes_dominio
                            WHERE turno_id = turnos.id AND estado = 'incerto'
                        ) THEN 'turno_em_reconciliacao'
                        ELSE 'turno_falhou'
                    END,
                    recibo = jsonb_build_object('resposta', '', 'abandonado', true, 'efeitos', COALESCE((
                        SELECT jsonb_agg(payload->'efeito' ORDER BY criado_em, id)
                        FROM acoes_dominio
                        WHERE turno_id = turnos.id AND estado = 'confirmado' AND payload ? 'efeito'
                    ), '[]'::jsonb))
                WHERE id = %s AND estado IS NULL AND codigo IS NULL
                    AND criado_em <= now() - %s::interval
                RETURNING id, conversa_id, chave_idempotencia, hash_requisicao, data_local,
                          estado, codigo, recibo, criado_em
                """,
                (turno_id, _TURNO_ABANDONADO),
            ).fetchone()
        return _turno(linha) if linha else None

    def obter_turno(self, turno_id: str) -> t.Turno | None:
        """Turno pelo ID (ou None, inclusive para um ID que nem é UUID)."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                try:
                    linha = cur.execute(
                        "SELECT id, conversa_id, chave_idempotencia, hash_requisicao, data_local,"
                        " estado, codigo, recibo, criado_em FROM turnos WHERE id = %s",
                        (turno_id,),
                    ).fetchone()
                except psycopg.errors.InvalidTextRepresentation:
                    return None
        return _turno(linha) if linha else None

    def turno_por_chave(self, conversa_id: str, chave_idempotencia: str) -> t.Turno | None:
        """Turno registrado para a chave na conversa, ou None."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                return self._buscar_turno(cur, conversa_id, chave_idempotencia)
