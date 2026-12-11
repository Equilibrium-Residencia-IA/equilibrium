"""Testes das correções de auditoria (dedup de Perfil)."""

import unittest

from equilibrium.agentes.anamnese_checkin.turno import _mesmo_assunto


class TestMesmoAssunto(unittest.TestCase):
    def test_ignora_ordem(self):
        self.assertTrue(_mesmo_assunto("Clara é minha irmã", "minha irmã é Clara"))

    def test_assuntos_diferentes(self):
        self.assertFalse(_mesmo_assunto("Clara é minha irmã", "minha irmã é a Beatriz"))


if __name__ == "__main__":
    unittest.main()
