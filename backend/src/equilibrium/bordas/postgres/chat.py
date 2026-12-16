"""Implementação PostgreSQL do port `ChatRepo` (§2 "PostgreSQL", §3).

Trabalha com as tabelas de `migrations/0001_chat.sql`; IDs UUID são expostos
como `str` e os tipos de domínio ficam em `equilibrium.dominio.tipos`.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, datetime, timezone
from typing import Iterator
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

from equilibrium.bordas import logs
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.bordas.postgres import manifestos
from equilibrium.dominio import tipos as t

# Tamanho do lote de mensagens; o cursor é a `ordem` da última mensagem devolvida.
_TAMANHO_PAGINA = 100

# Um turno sem recibo há mais tempo que isto é tratado como abandonado e deixa de
# bloquear novos turnos da conversa (queda do processo no meio da execução).
_TURNO_ABANDONADO = "5 minutes"


def _conflito(mensagem: str, codigo: str) -> Conflito:
    erro = Conflito(mensagem)
    erro.codigo = codigo
    return erro


def _bloqueio_de_turno(cur: psycopg.Cursor, conversa_id: str) -> str | None:
    """Por que a conversa não pode ser apagada agora (turno em andamento ou escrita incerta), ou None.

    Um turno sem recibo além da janela foi abandonado e não bloqueia; as ações incertas dele, sim.
    """
    if cur.execute(
        "SELECT 1 FROM turnos WHERE conversa_id = %s AND estado IS NULL AND codigo IS NULL"
        f" AND criado_em > now() - interval '{_TURNO_ABANDONADO}'", (conversa_id,),
    ).fetchone():
        return "turno_em_processamento"
    if cur.execute(
        "SELECT 1 FROM turnos WHERE conversa_id = %s AND codigo = 'turno_em_reconciliacao'", (conversa_id,),
    ).fetchone() or cur.execute(
        "SELECT 1 FROM acoes_dominio a JOIN turnos t ON t.id = a.turno_id"
        " WHERE t.conversa_id = %s AND a.estado IN ('pendente', 'incerto')", (conversa_id,),
    ).fetchone():
        return "turno_em_reconciliacao"
    return None


def _purgar_conversa(cur: psycopg.Cursor, conversa_id: str) -> int:
    """Apaga o conteúdo da conversa e devolve quantas mensagens foram apagadas. Idempotente.

    Fica o mínimo sem conteúdo: turnos (id, estado, código, chave e hash) e as ações de domínio (referência ao
    turno), sem o payload de reconciliação. O que o Desfazer usa (`texto_anterior`...) permanece até a janela
    vencer. Momentos, Memórias, relatórios e jobs não são tocados.
    """
    apagadas = cur.execute("DELETE FROM mensagens WHERE conversa_id = %s", (conversa_id,)).rowcount
    cur.execute("UPDATE turnos SET recibo = '{}'::jsonb WHERE conversa_id = %s AND recibo IS DISTINCT FROM '{}'::jsonb",
                (conversa_id,))
    cur.execute("UPDATE acoes_dominio SET payload = payload - 'efeito' WHERE payload ? 'efeito' AND turno_id IN"
                " (SELECT id FROM turnos WHERE conversa_id = %s)", (conversa_id,))
    return apagadas


def data_local(fuso_iana: str | None, agora: datetime | None = None) -> date:
    """Data de calendário do aceite no fuso da conta; sem fuso válido, UTC (§1)."""
    agora = agora or datetime.now(timezone.utc)
    try:
        return agora.astimezone(ZoneInfo(fuso_iana)).date() if fuso_iana else agora.date()
    except Exception:  # noqa: BLE001 - fuso inválido cai para UTC
        return agora.astimezone(timezone.utc).date()


def fuso_valido(fuso_iana: str | None) -> bool:
    """A conta tem um fuso IANA reconhecido (sem ele, "ontem" não pode ser resolvido, §1)."""
    if not fuso_iana:
        return False
    try:
        ZoneInfo(fuso_iana)
        return True
    except Exception:  # noqa: BLE001
        return False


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
        fuso_resolvido=linha.get("fuso_resolvido", True),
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
                previa = cur.execute(
                    "SELECT id FROM conversas WHERE usuario_id = %s AND estado = 'ativa'", (usuario_id,)
                ).fetchone()
                if previa is not None:
                    # Mesma ordem de travas da conclusão: turnos da conversa primeiro, depois a linha.
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"turno:{previa['id']}",))
                cur.execute(
                    "SELECT id FROM conversas WHERE usuario_id = %s AND estado = 'ativa'"
                    " FOR UPDATE",
                    (usuario_id,),
                )
                ativa = cur.fetchone()
                if ativa is not None:
                    if not confirmar_exclusao or str(ativa["id"]) != conversa_esperada:
                        raise Conflito("substituição exige a conversa esperada e confirmação")
                    # Decisão 5c: apaga como concluir. Diferente da conclusão, não espera turno em andamento: a §3
                    # manda o turno que termina depois da troca não gravar nada no histórico (guarda em `concluir_turno`).
                    apagadas = _purgar_conversa(cur, ativa["id"])
                    cur.execute(
                        "UPDATE conversas SET estado = 'encerrada', encerramento = now()"
                        " WHERE id = %s",
                        (ativa["id"],),
                    )
                    cur.execute(
                        "INSERT INTO exclusoes_conversa (conversa_id, usuario_id, motivo, mensagens_apagadas)"
                        " VALUES (%s, %s, 'substituida', %s) ON CONFLICT (conversa_id) DO NOTHING",
                        (ativa["id"], usuario_id, apagadas),
                    )
                cur.execute(
                    "INSERT INTO conversas (usuario_id, estado) VALUES (%s, 'ativa')"
                    " RETURNING id, usuario_id, estado, inicio, encerramento",
                    (usuario_id,),
                )
                return _conversa(cur.fetchone())

    def concluir(self, usuario_id: str, conversa_id: str, chave_idempotencia: str) -> t.ResultadoConclusao:
        """Conclui o check-in e apaga a conversa numa única transação (Adendo A)."""
        try:
            with self._conexao_aberta() as conexao:
                with conexao.cursor(row_factory=dict_row) as cur:
                    # Mesma coordenação por conversa dos turnos (§3), válida entre instâncias.
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"turno:{conversa_id}",))
                    anterior = cur.execute(
                        "SELECT mensagens_apagadas FROM exclusoes_conversa WHERE conversa_id = %s AND usuario_id = %s"
                        " AND motivo = 'concluida' AND chave_idempotencia = %s",
                        (conversa_id, usuario_id, chave_idempotencia),
                    ).fetchone()
                    if anterior is not None:
                        return t.ResultadoConclusao(mensagens_apagadas=anterior["mensagens_apagadas"])
                    ativa = cur.execute(
                        "SELECT id FROM conversas WHERE id = %s AND usuario_id = %s AND estado = 'ativa' FOR UPDATE",
                        (conversa_id, usuario_id),
                    ).fetchone()
                    if ativa is None:
                        raise NaoEncontrado("conversa não encontrada")
                    bloqueio = _bloqueio_de_turno(cur, conversa_id)
                    if bloqueio:
                        raise _conflito("há um turno em andamento ou uma escrita incerta", bloqueio)
                    apagadas = _purgar_conversa(cur, conversa_id)
                    cur.execute("UPDATE conversas SET estado = 'concluida', encerramento = now() WHERE id = %s",
                                (conversa_id,))
                    cur.execute(
                        "INSERT INTO exclusoes_conversa (conversa_id, usuario_id, motivo, chave_idempotencia,"
                        " mensagens_apagadas) VALUES (%s, %s, 'concluida', %s, %s)",
                        (conversa_id, usuario_id, chave_idempotencia, apagadas),
                    )
                    return t.ResultadoConclusao(mensagens_apagadas=apagadas)
        except psycopg.errors.InvalidTextRepresentation:
            raise NaoEncontrado("conversa não encontrada") from None

    def reaplicar_exclusoes(self) -> int:
        """Reaplica o apagamento de toda conversa registrada (restauração de backup, antes de reabrir o tráfego).

        Devolve quantas conversas ainda tinham conteúdo. Conversas que voltaram a `ativa` num backup antigo
        passam a `concluida`/`encerrada` conforme o motivo registrado.
        """
        refeitas = 0
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                for linha in cur.execute("SELECT conversa_id, motivo FROM exclusoes_conversa").fetchall():
                    cid = linha["conversa_id"]
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"turno:{cid}",))
                    if _purgar_conversa(cur, cid) or cur.execute(
                        "SELECT 1 FROM conversas WHERE id = %s AND estado = 'ativa'", (cid,)
                    ).fetchone():
                        refeitas += 1
                    cur.execute(
                        "UPDATE conversas SET estado = %s, encerramento = COALESCE(encerramento, now())"
                        " WHERE id = %s AND estado = 'ativa'",
                        ("concluida" if linha["motivo"] == "concluida" else "encerrada", cid),
                    )
        return refeitas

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

    def ultimas_mensagens(self, conversa_id: str, limite: int) -> list[t.Mensagem]:
        """Até `limite` mensagens mais recentes, em ordem crescente (uma consulta limitada)."""
        if limite <= 0:
            return []
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                linhas = cur.execute(
                    "SELECT id, conversa_id, turno_id, ordem, papel, texto FROM mensagens"
                    " WHERE conversa_id = %s ORDER BY ordem DESC LIMIT %s",
                    (conversa_id, limite),
                ).fetchall()
        return [_mensagem(linha) for linha in reversed(linhas)]

    @staticmethod
    def _decidir_existente(
        cur: psycopg.Cursor, turno: t.Turno, hash_requisicao: str
    ) -> t.Turno | t.CodigoTurno:
        """Decide o que devolver para um turno já existente com a mesma chave.

        Um turno sem recibo além da janela foi abandonado (queda do processo no meio): passa para
        `turno_em_reconciliacao`, e o reenvio com a mesma chave o conclui pela reconciliação, em vez de
        ficar em 409 para sempre (§3).
        """
        if turno.hash_requisicao != hash_requisicao:
            return "chave_idempotencia_em_conflito"
        if turno.estado is None and turno.codigo is None:
            linha = cur.execute(
                "UPDATE turnos SET codigo = 'turno_em_reconciliacao'"
                " WHERE id = %s AND estado IS NULL AND codigo IS NULL"
                f" AND criado_em < now() - interval '{_TURNO_ABANDONADO}'"
                " RETURNING id, conversa_id, chave_idempotencia, hash_requisicao, data_local, estado, codigo,"
                " recibo, criado_em, fuso_resolvido",
                (turno.id,),
            ).fetchone()
            return _turno(linha) if linha else "turno_em_processamento"
        return turno

    @staticmethod
    def _buscar_turno(
        cur: psycopg.Cursor, conversa_id: str, chave_idempotencia: str
    ) -> t.Turno | None:
        """Busca um turno pela unicidade (conversa, chave)."""
        linha = cur.execute(
            "SELECT id, conversa_id, chave_idempotencia, hash_requisicao, data_local,"
            " estado, codigo, recibo, criado_em, fuso_resolvido FROM turnos"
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
                    return self._decidir_existente(cur, existente, hash_requisicao)

                # Turnos da mesma conversa são serializados, também entre instâncias (§3).
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"turno:{conversa_id}",))
                existente = self._buscar_turno(cur, conversa_id, chave_idempotencia)
                if existente is not None:
                    return self._decidir_existente(cur, existente, hash_requisicao)
                ocupado = cur.execute(
                    "SELECT 1 FROM turnos WHERE conversa_id = %s AND estado IS NULL"
                    f" AND codigo IS NULL AND criado_em > now() - interval '{_TURNO_ABANDONADO}'",
                    (conversa_id,),
                ).fetchone()
                if ocupado is not None:
                    return "turno_em_processamento"
                fuso = cur.execute(
                    "SELECT u.fuso_iana FROM conversas c JOIN usuarios u ON u.id = c.usuario_id"
                    " WHERE c.id = %s",
                    (conversa_id,),
                ).fetchone()

                manifest_hash = manifestos.registrar(cur)
                cur.execute("SAVEPOINT reservar_turno")
                try:
                    linha = cur.execute(
                        "INSERT INTO turnos"
                        " (conversa_id, chave_idempotencia, hash_requisicao, data_local, manifest_hash,"
                        " fuso_resolvido, request_id)"
                        " VALUES (%s, %s, %s, %s, %s, %s, %s)"
                        " RETURNING id, conversa_id, chave_idempotencia, hash_requisicao,"
                        " data_local, estado, codigo, recibo, criado_em, fuso_resolvido",
                        (conversa_id, chave_idempotencia, hash_requisicao,
                         data_local(fuso["fuso_iana"] if fuso else None), manifest_hash,
                         fuso_valido(fuso["fuso_iana"] if fuso else None), logs.correlacao_atual()[0]),
                    ).fetchone()
                    return _turno(linha)
                except psycopg.errors.UniqueViolation:
                    # Outra instância reservou a mesma chave: relê e decide.
                    cur.execute("ROLLBACK TO SAVEPOINT reservar_turno")
                    existente = self._buscar_turno(cur, conversa_id, chave_idempotencia)
                    if existente is None:
                        raise
                    return self._decidir_existente(cur, existente, hash_requisicao)

    def concluir_turno(
        self,
        turno_id: str,
        estado: t.EstadoTurno | None,
        resposta: str,
        efeitos: tuple[t.Efeito, ...],
        codigo: t.CodigoTurno | None = None,
        mensagem_usuario: str | None = None,
    ) -> None:
        """Grava estado, código e recibo; num desfecho funcional, também o histórico visível.

        A fala e a resposta entregue entram em `mensagens` na mesma transação, só se a
        conversa ainda estiver ativa (§3: verificar antes de gravar a resposta do turno).
        """
        recibo = json.dumps(
            {"resposta": resposta, "efeitos": [asdict(efeito) for efeito in efeitos]},
            default=str,
        )
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                linha = cur.execute(
                    "UPDATE turnos SET estado = %s, codigo = %s,"
                    " recibo = CASE WHEN EXISTS (SELECT 1 FROM conversas c WHERE c.id = turnos.conversa_id"
                    "                            AND c.estado <> 'ativa') THEN '{}'::jsonb ELSE %s::jsonb END"
                    " WHERE id = %s RETURNING conversa_id",
                    (estado, codigo, recibo, turno_id),
                ).fetchone()
                if linha is None:
                    raise NaoEncontrado("turno não encontrado")
                if mensagem_usuario is None or estado is None or codigo is not None:
                    return
                conversa_id = linha["conversa_id"]
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"turno:{conversa_id}",))
                ativa = cur.execute(
                    "SELECT 1 FROM conversas WHERE id = %s AND estado = 'ativa'", (conversa_id,)
                ).fetchone()
                if ativa is None:
                    return
                ordem = cur.execute(
                    "SELECT COALESCE(MAX(ordem), 0) AS ordem FROM mensagens WHERE conversa_id = %s",
                    (conversa_id,),
                ).fetchone()["ordem"]
                cur.executemany(
                    "INSERT INTO mensagens (conversa_id, turno_id, ordem, papel, texto)"
                    " VALUES (%s, %s, %s, %s, %s)",
                    [(conversa_id, turno_id, ordem + 1, "usuario", mensagem_usuario),
                     (conversa_id, turno_id, ordem + 2, "assistente", resposta)],
                )

    def obter_turno(self, turno_id: str) -> t.Turno | None:
        """Turno pelo ID (ou None, inclusive para um ID que nem é UUID)."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                try:
                    linha = cur.execute(
                        "SELECT id, conversa_id, chave_idempotencia, hash_requisicao, data_local,"
                        " estado, codigo, recibo, criado_em, fuso_resolvido FROM turnos WHERE id = %s",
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
