"""Testes unitários da fábrica de repositórios de Momentos."""

from __future__ import annotations

import os
import unittest
from unittest.mock import MagicMock, patch

from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
from equilibrium.bordas.postgres.momentos import MomentoRepoPostgres
from equilibrium.momentos.escrita_postgres import EscritaMomentosPostgres
from equilibrium.momentos.fabrica import (
    backend_momentos,
    criar_escrita_momentos,
    criar_momento_repo,
)


class FabricaMomentosTestes(unittest.TestCase):
    def test_selecao_padrao_chroma(self) -> None:
        colecao_mock = MagicMock()
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("equilibrium.integracoes.armazenamento.abrir_colecao", return_value=colecao_mock),
        ):
            self.assertEqual(backend_momentos(), "chroma")
            repo = criar_momento_repo()
            self.assertIsInstance(repo, MomentoRepoChroma)
            self.assertIsNone(criar_escrita_momentos())

    def test_selecao_postgres(self) -> None:
        embed_mock = MagicMock()
        with patch.dict(os.environ, {"MOMENTOS_BACKEND": "postgres"}, clear=True):
            self.assertEqual(backend_momentos(), "postgres")
            repo = criar_momento_repo(embed=embed_mock)
            self.assertIsInstance(repo, MomentoRepoPostgres)
            escrita = criar_escrita_momentos(embed=embed_mock)
            self.assertIsInstance(escrita, EscritaMomentosPostgres)

    def test_selecao_invalida_falha(self) -> None:
        with patch.dict(os.environ, {"MOMENTOS_BACKEND": "sqlite"}, clear=True):
            with self.assertRaises(ValueError):
                backend_momentos()
            with self.assertRaises(ValueError):
                criar_momento_repo()

    def test_colecao_alternativa_existente_por_nome_sem_criar(self) -> None:
        colecao_alt = MagicMock()
        cliente_mock = MagicMock()
        cliente_mock.get_collection.return_value = colecao_alt

        with (
            patch.dict(
                os.environ,
                {"MOMENTOS_BACKEND": "chroma", "MOMENTOS_COLECAO_CHROMA": "momentos_rb"},
                clear=True,
            ),
            patch("equilibrium.integracoes.referencias.cliente_padrao", return_value=cliente_mock),
        ):
            repo = criar_momento_repo()

        self.assertIsInstance(repo, MomentoRepoChroma)
        self.assertIs(repo._colecao, colecao_alt)
        cliente_mock.get_collection.assert_called_once_with(name="momentos_rb")
        cliente_mock.get_or_create_collection.assert_not_called()
        cliente_mock.create_collection.assert_not_called()

    def test_colecao_alternativa_ausente_falha(self) -> None:
        cliente_mock = MagicMock()
        cliente_mock.get_collection.side_effect = ValueError("coleção inexistente")

        with (
            patch.dict(
                os.environ,
                {"MOMENTOS_BACKEND": "chroma", "MOMENTOS_COLECAO_CHROMA": "inexistente"},
                clear=True,
            ),
            patch("equilibrium.integracoes.referencias.cliente_padrao", return_value=cliente_mock),
        ):
            with self.assertRaises(ValueError):
                criar_momento_repo()

        cliente_mock.get_collection.assert_called_once_with(name="inexistente")
        cliente_mock.get_or_create_collection.assert_not_called()


if __name__ == "__main__":
    unittest.main()
