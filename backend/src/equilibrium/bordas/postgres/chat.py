"""Implementação PostgreSQL do port `ChatRepo` (§2 "PostgreSQL", §3).

Trabalha com as tabelas de `migrations/0001_chat.sql`; IDs UUID são expostos
como `str` e os tipos de domínio ficam em `equilibrium.dominio.tipos`.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t

# Tamanho do lote de mensagens; o cursor é a `ordem` da última mensagem devolvida.
_TAMANHO_PAGINA = 100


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
        self, usuario_id: str, conversa_esperada: str, confirmar_exclusao: bool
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
                return _conversa(cur.fetchone())

    def listar_mensagens(self, conversa_id: str, cursor: str | None) -> t.Pagina[t.Mensagem]:
        """Mensagens da conversa por `ordem`, com cursor da última devolvida."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                sql = (
                    "SELECT id, conversa_id, turno_id, ordem, papel, texto"
                    " FROM mensagens WHERE conversa_id = %s"
                )
                parametros: list = [conversa_id]
                if cursor is not None:
                    sql += " AND ordem > %s"
                    parametros.append(int(cursor))
                sql += " ORDER BY ordem LIMIT %s"
                parametros.append(_TAMANHO_PAGINA + 1)
                linhas = cur.execute(sql, parametros).fetchall()
        tem_mais = len(linhas) > _TAMANHO_PAGINA
        linhas = linhas[:_TAMANHO_PAGINA]
        return t.Pagina(
            itens=[_mensagem(linha) for linha in linhas],
            proximo_cursor=str(linhas[-1]["ordem"]) if tem_mais else None,
        )

    @staticmethod
    def _decidir_existente(turno: t.Turno, hash_requisicao: str) -> t.Turno | t.CodigoTurno:
        """Decide o que devolver para um turno já existente com a mesma chave."""
        if turno.hash_requisicao != hash_requisicao:
            return "chave_idempotencia_em_conflito"
        if turno.estado is None:
            return "turno_em_processamento"
        return turno

    @staticmethod
    def _buscar_turno(
        cur: psycopg.Cursor, conversa_id: str, chave_idempotencia: str
    ) -> t.Turno | None:
        """Busca um turno pela unicidade (conversa, chave)."""
        linha = cur.execute(
            "SELECT id, conversa_id, chave_idempotencia, hash_requisicao, data_local,"
            " estado, codigo, recibo FROM turnos"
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
                existente = self._buscar_turno(cur, conversa_id, chave_idempotencia)
                if existente is not None:
                    return self._decidir_existente(existente, hash_requisicao)

                cur.execute("SAVEPOINT reservar_turno")
                try:
                    linha = cur.execute(
                        "INSERT INTO turnos"
                        " (conversa_id, chave_idempotencia, hash_requisicao, data_local)"
                        " VALUES (%s, %s, %s, %s)"
                        " RETURNING id, conversa_id, chave_idempotencia, hash_requisicao,"
                        " data_local, estado, codigo, recibo",
                        (conversa_id, chave_idempotencia, hash_requisicao, date.today()),
                    ).fetchone()
                    return _turno(linha)
                except psycopg.errors.UniqueViolation:
                    # Outra instância reservou a mesma chave: relê e decide.
                    cur.execute("ROLLBACK TO SAVEPOINT reservar_turno")
                    existente = self._buscar_turno(cur, conversa_id, chave_idempotencia)
                    if existente is None:
                        raise
                    return self._decidir_existente(existente, hash_requisicao)

    def concluir_turno(
        self, turno_id: str, estado: t.EstadoTurno, resposta: str, efeitos: tuple[t.Efeito, ...]
    ) -> None:
        """Grava o estado funcional e o recibo (resposta e efeitos) do turno."""
        recibo = json.dumps(
            {"resposta": resposta, "efeitos": [asdict(efeito) for efeito in efeitos]},
            default=str,
        )
        with self._conexao_aberta() as conexao:
            with conexao.cursor() as cur:
                cur.execute(
                    "UPDATE turnos SET estado = %s, recibo = %s::jsonb WHERE id = %s",
                    (estado, recibo, turno_id),
                )
                if cur.rowcount == 0:
                    raise NaoEncontrado("turno não encontrado")

    def turno_por_chave(self, conversa_id: str, chave_idempotencia: str) -> t.Turno | None:
        """Turno registrado para a chave na conversa, ou None."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                return self._buscar_turno(cur, conversa_id, chave_idempotencia)
