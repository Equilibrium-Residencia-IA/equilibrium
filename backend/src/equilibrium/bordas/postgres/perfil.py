"""Implementação PostgreSQL do port `PerfilRepo` (§1, §2 "PostgreSQL").

Trabalha com a tabela `memorias_perfil` de `migrations/0002_perfil.sql`; IDs
UUID são expostos como `str`. Toda leitura e escrita é escopada pelo usuário.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from typing import Any, Iterator
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.dominio import tipos as t

_COLUNAS = (
    "id, usuario_id, tipo, texto, origem, estado, prioritario, declarado_em,"
    " atualizado_em, revisao, chave_semantica, versao_formulario, revisao_sincronizacao"
)

# Campos de coluna que uma edição pode alterar (o resto é derivado pelo repositório).
_CAMPOS_EDITAVEIS = {
    "tipo",
    "texto",
    "origem",
    "estado",
    "prioritario",
    "declarado_em",
    "chave_semantica",
    "versao_formulario",
    "revisao_sincronizacao",
}


@contextmanager
def transacao_perfil() -> Iterator[tuple[PerfilRepoPostgres, AcaoRepoPostgres]]:
    """Agrupa uma mutação do Perfil e sua ação no mesmo commit."""
    with conectar() as conexao:
        yield PerfilRepoPostgres(conexao), AcaoRepoPostgres(conexao)


def _memoria(linha: dict) -> t.MemoriaPerfil:
    """Converte uma linha de `memorias_perfil` em `MemoriaPerfil`."""
    return t.MemoriaPerfil(
        id=str(linha["id"]),
        usuario_id=str(linha["usuario_id"]),
        tipo=linha["tipo"],
        texto=linha["texto"],
        origem=linha["origem"],
        estado=linha["estado"],
        prioritario=linha["prioritario"],
        declarado_em=linha["declarado_em"],
        atualizado_em=linha["atualizado_em"],
        revisao=linha["revisao"],
        chave_semantica=linha["chave_semantica"],
        versao_formulario=linha["versao_formulario"],
        revisao_sincronizacao=linha["revisao_sincronizacao"],
    )


class PerfilRepoPostgres:
    """`PerfilRepo` sobre PostgreSQL; sem conexão injetada abre uma por operação."""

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
    def _linha_atual(cur: psycopg.Cursor[dict[str, Any]], usuario_id: str, memoria_id: str, revisao: int) -> dict[str, Any]:
        """Trava a memória do usuário e valida a revisão esperada (senão 404/409)."""
        try:
            UUID(memoria_id)
        except ValueError as exc:
            raise NaoEncontrado("memória não encontrada") from exc
        linha = cur.execute(
            f"SELECT {_COLUNAS} FROM memorias_perfil"
            " WHERE id = %s AND usuario_id = %s FOR UPDATE",
            (memoria_id, usuario_id),
        ).fetchone()
        if linha is None:
            raise NaoEncontrado("memória não encontrada")
        if linha["revisao"] != revisao:
            raise Conflito("revisão divergente")
        return linha

    def listar(
        self,
        usuario_id: str,
        estado: t.EstadoMemoria | None = None,
        limite: int = 100,
    ) -> list[t.MemoriaPerfil]:
        """Memórias do usuário, opcionalmente filtradas por estado."""
        sql = f"SELECT {_COLUNAS} FROM memorias_perfil WHERE usuario_id = %s"
        parametros: list = [usuario_id]
        if estado is not None:
            sql += " AND estado = %s"
            parametros.append(estado)
        sql += " ORDER BY atualizado_em DESC NULLS LAST LIMIT %s"
        parametros.append(limite)
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                linhas = cur.execute(sql, parametros).fetchall()
        return [_memoria(linha) for linha in linhas]

    def criar(self, memoria: t.MemoriaPerfil) -> t.MemoriaPerfil:
        """Insere um item novo com ID, revisão inicial e data de atualização."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                try:
                    linha = cur.execute(
                        "INSERT INTO memorias_perfil"
                        " (id, usuario_id, tipo, texto, origem, estado, prioritario,"
                        " declarado_em, atualizado_em, revisao, chave_semantica, versao_formulario,"
                        " revisao_sincronizacao)"
                        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1, %s, %s, %s)"
                        f" RETURNING {_COLUNAS}",
                        (
                            uuid4(),
                            memoria.usuario_id,
                            memoria.tipo,
                            memoria.texto,
                            memoria.origem,
                            memoria.estado,
                            memoria.prioritario,
                            memoria.declarado_em,
                            date.today(),
                            memoria.chave_semantica,
                            memoria.versao_formulario,
                            memoria.revisao_sincronizacao,
                        ),
                    ).fetchone()
                except psycopg.errors.UniqueViolation:
                    raise Conflito("chave semântica já ativa") from None
        assert linha is not None
        return _memoria(linha)

    def editar(
        self, usuario_id: str, memoria_id: str, revisao: int, campos: dict
    ) -> t.MemoriaPerfil:
        """Atualiza os campos permitidos, incrementando a revisão."""
        desconhecidos = set(campos) - _CAMPOS_EDITAVEIS
        if desconhecidos:
            raise ValueError(f"campos não editáveis: {sorted(desconhecidos)}")
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                atual = self._linha_atual(cur, usuario_id, memoria_id, revisao)
                valores = dict(campos)
                if "revisao_sincronizacao" not in valores and "texto" in valores and valores["texto"] != atual["texto"]:
                    valores["revisao_sincronizacao"] = None
                atribuicoes = ["revisao = revisao + 1", "atualizado_em = %s"]
                atribuicoes += [f"{campo} = %s" for campo in valores]
                try:
                    linha = cur.execute(
                        f"UPDATE memorias_perfil SET {', '.join(atribuicoes)}"
                        " WHERE id = %s"
                        f" RETURNING {_COLUNAS}",
                        [date.today(), *valores.values(), memoria_id],
                    ).fetchone()
                except psycopg.errors.UniqueViolation:
                    raise Conflito("chave semântica já ativa") from None
        assert linha is not None
        return _memoria(linha)

    def arquivar(self, usuario_id: str, memoria_id: str, revisao: int) -> None:
        """Marca o item como arquivado, mantendo-o disponível para restauração."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                self._linha_atual(cur, usuario_id, memoria_id, revisao)
                cur.execute(
                    "UPDATE memorias_perfil"
                    " SET estado = 'arquivado', revisao = revisao + 1, atualizado_em = %s"
                    " WHERE id = %s",
                    (date.today(), memoria_id),
                )

    def excluir(self, usuario_id: str, memoria_id: str, revisao: int) -> None:
        """Remove definitivamente o item do usuário."""
        with self._conexao_aberta() as conexao:
            with conexao.cursor(row_factory=dict_row) as cur:
                self._linha_atual(cur, usuario_id, memoria_id, revisao)
                cur.execute("DELETE FROM memorias_perfil WHERE id = %s", (memoria_id,))
