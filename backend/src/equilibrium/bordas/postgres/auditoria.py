"""Auditoria de dados (item 37, §7): quem fez o quê, em qual recurso, com qual resultado. Nunca conteúdo."""

from __future__ import annotations

from equilibrium.bordas.db import conectar

RESULTADOS = frozenset({"ok", "conflito", "nao_encontrado", "invalido", "indisponivel", "erro"})


class AuditoriaPostgres:
    def registrar(self, usuario_id: str, acao: str, recurso_tipo: str, recurso_id: str | None, resultado: str,
                  request_id: str | None) -> None:
        if resultado not in RESULTADOS:
            resultado = "erro"
        with conectar() as c:
            c.execute(
                "INSERT INTO auditoria_dados (usuario_id, acao, recurso_tipo, recurso_id, resultado, request_id)"
                " VALUES (%s, %s, %s, %s, %s, %s)",
                (usuario_id, acao, recurso_tipo, recurso_id, resultado, request_id),
            )
