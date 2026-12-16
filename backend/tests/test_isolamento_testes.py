"""E0/B0.1: a suíte roda num banco efêmero, nunca na base de desenvolvimento."""

import importlib.util
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "testar", Path(__file__).resolve().parents[1] / "scripts" / "testar.py"
)
testar = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(testar)


class TestIsolamento(unittest.TestCase):
    def test_url_do_banco_efemero_troca_so_o_nome_do_banco(self):
        url = testar.url_para_banco("postgresql://u:s@localhost:5432/equilibrium", "eq_teste_ab12")
        self.assertEqual(url, "postgresql://u:s@localhost:5432/eq_teste_ab12")

    def test_nome_efemero_tem_prefixo_de_teste(self):
        nome = testar.nome_banco_efemero()
        self.assertTrue(nome.startswith("eq_teste_"))
        self.assertNotEqual(nome, testar.nome_banco_efemero())

    def test_recusa_apagar_banco_sem_prefixo_de_teste(self):
        with self.assertRaises(ValueError):
            testar.exigir_banco_de_teste("equilibrium")
        testar.exigir_banco_de_teste("eq_teste_ab12")

    def test_banco_efemero_isola_a_suite(self):
        """O `conectar()` desta execução aponta para o banco efêmero quando rodada por testar.py."""
        import os

        from equilibrium.bordas import db

        if os.getenv("EQ_SUITE_ISOLADA") != "1":
            self.skipTest("rodando fora de scripts/testar.py")
        self.assertIn("/eq_teste_", db.DATABASE_URL)


if __name__ == "__main__":
    unittest.main()
