"""Testes dos logs estruturados e da habilitação de provedores (§6, §7)."""

from __future__ import annotations

import io
import json
import logging
import os
import unittest
from unittest.mock import patch

from equilibrium.bordas.logs import (
    JSONFormatter,
    correlacao_atual,
    definir_correlacao,
    evento,
)
from equilibrium.bordas.provedores import provedor_habilitado


class TestJSONFormatter(unittest.TestCase):
    def _registrar(self, **campos: object) -> dict:
        """Emite um evento num logger de teste e devolve o JSON decodificado."""
        logger = logging.getLogger("teste.logs")
        logger.handlers.clear()
        logger.setLevel(logging.INFO)
        logger.propagate = False
        fluxo = io.StringIO()
        handler = logging.StreamHandler(fluxo)
        handler.setFormatter(JSONFormatter())
        logger.addHandler(handler)
        definir_correlacao("req-1", "trace-1")
        evento(logger, "teste.evento", **campos)
        return json.loads(fluxo.getvalue().strip())

    def test_campos_fixos_e_correlacao(self):
        dados = self._registrar()
        self.assertEqual(dados["level"], "INFO")
        self.assertEqual(dados["event"], "teste.evento")
        self.assertEqual(dados["service"], "api")
        self.assertEqual(dados["environment"], "dev")
        self.assertEqual(dados["version"], "0.1.0")
        self.assertEqual(dados["request_id"], "req-1")
        self.assertEqual(dados["trace_id"], "trace-1")
        self.assertTrue(dados["timestamp"].endswith("Z"))

    def test_extras_aparecem_e_sensiveis_somem(self):
        dados = self._registrar(
            status="ok",
            duration_ms=12,
            body="conteúdo pessoal",
            token="segredo",
            coordenadas=[-23.5, -46.6],
        )
        self.assertEqual(dados["status"], "ok")
        self.assertEqual(dados["duration_ms"], 12)
        for chave in ("body", "token", "coordenadas"):
            self.assertNotIn(chave, dados)

    def test_correlacao_atual(self):
        definir_correlacao("r-2", "t-2")
        self.assertEqual(correlacao_atual(), ("r-2", "t-2"))


class TestProvedorHabilitado(unittest.TestCase):
    def test_flag_verdadeiro(self):
        with patch.dict(os.environ, {"HABILITAR_GROQ": "1"}, clear=False):
            self.assertTrue(provedor_habilitado("groq"))

    def test_flag_case_insensitive(self):
        with patch.dict(os.environ, {"HABILITAR_GROQ": "SIM"}, clear=False):
            self.assertTrue(provedor_habilitado("Groq"))

    def test_flag_falso_desabilita_mesmo_com_chave(self):
        with patch.dict(
            os.environ,
            {"GROQ_API_KEY": "chave-presente", "HABILITAR_GROQ": "false"},
            clear=True,
        ):
            self.assertFalse(provedor_habilitado("groq"))

    def test_ausencia_do_flag_desabilita(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(provedor_habilitado("destino-sem-configuracao"))


if __name__ == "__main__":
    unittest.main()
