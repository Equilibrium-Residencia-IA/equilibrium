"""Testes unitários do bootstrap automático de referências."""

import os
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bootstrap  # noqa: E402


class TestBootstrap(unittest.TestCase):
    def test_pular_bootstrap_quando_env_ativa(self):
        with patch.dict(os.environ, {"PULAR_BOOTSTRAP": "1"}):
            self.assertEqual(bootstrap.main(), 0)

    def test_pgvector_nao_reconstroi_se_ja_ativa(self):
        repo = MagicMock()
        repo.ativa.return_value = "versao-existente"
        with patch.dict(os.environ, {"REFERENCIAS_BACKEND": "pgvector"}, clear=False), \
             patch.object(bootstrap, "RepositorioPgvector", return_value=repo), \
             patch.object(bootstrap, "conectar") as mock_conn:
            self.assertEqual(bootstrap.main(), 0)
            mock_conn.assert_not_called()

    def test_pgvector_constroi_e_ativa_quando_ausente(self):
        repo = MagicMock()
        repo.ativa.side_effect = [None, None]
        trecho = MagicMock(
            id="T1:0001", fonte_id="T1", titulo="Título", secao="Seção",
            limitacao="Lim", arquivo="t1.md", texto="Texto de referência",
        )
        conn = MagicMock()

        @contextmanager
        def _fake_conectar():
            yield conn

        with patch.dict(os.environ, {"REFERENCIAS_BACKEND": "pgvector"}, clear=False), \
             patch.object(bootstrap, "RepositorioPgvector", return_value=repo), \
             patch.object(bootstrap, "conectar", _fake_conectar), \
             patch.object(bootstrap, "ler_corpus", return_value=("v1", [trecho])), \
             patch.object(bootstrap, "embed", return_value=[[0.1, 0.2]]):
            self.assertEqual(bootstrap.main(), 0)
            repo.gravar_versao.assert_called_once()
            repo.marcar_validada.assert_called_once()
            repo.ativar.assert_called_once()
