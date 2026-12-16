"""Implementação PostgreSQL do port `ConsentimentoRepo` (migração 0016). Sem conteúdo pessoal."""

from __future__ import annotations

from equilibrium.bordas.db import conectar
from equilibrium.dominio.consentimentos import Consentimento


class ConsentimentoRepoPostgres:
    def __init__(self, conectar_fn=None) -> None:
        self._conectar = conectar_fn or conectar

    def listar(self, usuario_id: str) -> list[Consentimento]:
        with self._conectar() as c:
            linhas = c.execute(
                "SELECT finalidade, versao_termo, aceito_em FROM consentimentos"
                " WHERE usuario_id = %s AND revogado_em IS NULL ORDER BY aceito_em, finalidade",
                (usuario_id,)).fetchall()
        return [Consentimento(finalidade=f, versao=v, aceito_em=quando) for f, v, quando in linhas]

    def aceitar(self, usuario_id: str, versao: str, finalidades: list[str], request_id: str | None) -> None:
        with self._conectar() as c:
            for finalidade in finalidades:
                # Aceite ativo repetido não muda nada; só um aceite revogado é reativado (nova data).
                c.execute(
                    "INSERT INTO consentimentos (usuario_id, finalidade, versao_termo, request_id)"
                    " VALUES (%s, %s, %s, %s)"
                    " ON CONFLICT (usuario_id, finalidade, versao_termo) DO UPDATE"
                    " SET aceito_em = now(), revogado_em = NULL, request_id = EXCLUDED.request_id"
                    " WHERE consentimentos.revogado_em IS NOT NULL",
                    (usuario_id, finalidade, versao, request_id))

    def revogar(self, usuario_id: str, finalidade: str, versao: str) -> bool:
        with self._conectar() as c:
            linha = c.execute(
                "UPDATE consentimentos SET revogado_em = now()"
                " WHERE usuario_id = %s AND finalidade = %s AND versao_termo = %s AND revogado_em IS NULL"
                " RETURNING 1", (usuario_id, finalidade, versao)).fetchone()
        return linha is not None
