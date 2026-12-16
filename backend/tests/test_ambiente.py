"""Decisão 15: ENVIRONMENT novo, AMBIENTE como alias, dev ≡ local; fail-closed para tudo que é só de dev."""

import importlib
import os
import unittest
from unittest import mock

from equilibrium.bordas import ambiente


def com_env(**variaveis):
    """Ambiente limpo das duas variáveis + as informadas."""
    base = {k: v for k, v in os.environ.items() if k not in ("ENVIRONMENT", "AMBIENTE")}
    base.update(variaveis)
    return mock.patch.dict(os.environ, base, clear=True)


class TestResolucao(unittest.TestCase):
    def test_tabela_de_valores(self):
        casos = [
            ({}, "desconhecido"),
            ({"ENVIRONMENT": "local"}, "local"),
            ({"ENVIRONMENT": "dev"}, "local"),
            ({"AMBIENTE": "dev"}, "local"),
            ({"AMBIENTE": "local"}, "local"),
            ({"AMBIENTE": "homologacao"}, "homologacao"),
            ({"ENVIRONMENT": "producao"}, "producao"),
            ({"ENVIRONMENT": "  LOCAL "}, "local"),
            ({"ENVIRONMENT": "qualquer-coisa"}, "desconhecido"),
            ({"ENVIRONMENT": ""}, "desconhecido"),
        ]
        for variaveis, esperado in casos:
            with self.subTest(variaveis=variaveis), com_env(**variaveis):
                self.assertEqual(ambiente.resolvido(), esperado)

    def test_environment_vence_quando_diverge(self):
        with com_env(ENVIRONMENT="producao", AMBIENTE="dev"):
            self.assertEqual(ambiente.resolvido(), "producao")
            self.assertFalse(ambiente.e_local())
        with com_env(ENVIRONMENT="local", AMBIENTE="producao"):
            self.assertTrue(ambiente.e_local())

    def test_so_e_local_com_valor_explicito(self):
        for variaveis in ({}, {"ENVIRONMENT": "x"}, {"AMBIENTE": "producao"}, {"ENVIRONMENT": "homologacao"}):
            with self.subTest(variaveis=variaveis), com_env(**variaveis):
                self.assertFalse(ambiente.e_local())
        for variaveis in ({"ENVIRONMENT": "local"}, {"AMBIENTE": "dev"}):
            with self.subTest(variaveis=variaveis), com_env(**variaveis):
                self.assertTrue(ambiente.e_local())

    def test_exigir_local_falha_fechado(self):
        with com_env():
            with self.assertRaises(RuntimeError):
                ambiente.exigir_local("token de DEV")
        with com_env(ENVIRONMENT="local"):
            ambiente.exigir_local("token de DEV")


class TestSegredoJwtFailClosed(unittest.TestCase):
    def _recarregar(self, **variaveis):
        import equilibrium.bordas.identidade as identidade

        base = {k: v for k, v in os.environ.items() if k not in ("ENVIRONMENT", "AMBIENTE", "JWT_SECRET")}
        base.update(variaveis)
        with mock.patch.dict(os.environ, base, clear=True):
            importlib.reload(identidade)

    def tearDown(self):
        import equilibrium.bordas.identidade as identidade

        importlib.reload(identidade)

    def test_sem_segredo_so_sobe_em_local_explicito(self):
        for variaveis in ({}, {"ENVIRONMENT": "x"}, {"AMBIENTE": "producao"}, {"ENVIRONMENT": "homologacao"}):
            with self.subTest(variaveis=variaveis), self.assertRaises(RuntimeError):
                self._recarregar(**variaveis)
        self._recarregar(ENVIRONMENT="local")
        self._recarregar(AMBIENTE="dev")


if __name__ == "__main__":
    unittest.main()
