"""Repositório PostgreSQL best-effort para eventos de telemetria sem PII."""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg

from equilibrium.bordas.db import conectar

_logger = logging.getLogger(__name__)


class TelemetriaRepoPostgres:
    """Grava eventos técnicos em `telemetria_eventos` sem propagar falhas."""

    def __init__(self, conexao: psycopg.Connection | None = None) -> None:
        self._conexao = conexao

    @contextmanager
    def _conexao_aberta(self) -> Iterator[psycopg.Connection]:
        if self._conexao is not None:
            yield self._conexao
        else:
            with conectar() as conexao:
                yield conexao

    def registrar(
        self,
        *,
        servico: str,
        tipo: str,
        duracao_ms: float,
        sucesso: bool,
        request_id: str | None = None,
        codigo_erro: str | None = None,
        dados: dict[str, Any] | None = None,
    ) -> None:
        try:
            payload = json.dumps(dados or {}, default=str)
            with self._conexao_aberta() as conexao, conexao.cursor() as cur:
                cur.execute(
                    "INSERT INTO telemetria_eventos"
                    " (servico, tipo, request_id, duracao_ms, sucesso, codigo_erro, dados)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)",
                    (servico, tipo, request_id, duracao_ms, sucesso, codigo_erro, payload),
                )
        except Exception as exc:
            _logger.warning("Falha ao registrar telemetria (%s/%s): %s", servico, tipo, type(exc).__name__)
