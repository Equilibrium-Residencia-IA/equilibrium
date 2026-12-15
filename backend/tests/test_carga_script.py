"""Testes unitários puros para os utilitários de `backend/scripts/carga.py`."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from carga import calcular_percentis, verificar_isolamento  # noqa: E402


class TestCalcularPercentis(unittest.TestCase):
    def test_lista_vazia(self) -> None:
        self.assertEqual(
            calcular_percentis([]),
            {"count": 0, "p50_ms": 0.0, "p95_ms": 0.0},
        )

    def test_amostra_unica(self) -> None:
        self.assertEqual(
            calcular_percentis([42.5]),
            {"count": 1, "p50_ms": 42.5, "p95_ms": 42.5},
        )

    def test_varias_amostras_calcula_p50_e_p95(self) -> None:
        amostras = [float(x) for x in range(1, 101)]
        resultado = calcular_percentis(amostras)
        self.assertEqual(resultado["count"], 100)
        self.assertEqual(resultado["p50_ms"], 50.5)
        self.assertEqual(resultado["p95_ms"], 95.05)


class TestVerificarIsolamento(unittest.TestCase):
    def test_isolamento_integro_retorna_lista_vazia(self) -> None:
        criados = {"c1": {"m1", "m2"}, "c2": {"m3"}}
        visiveis = {"c1": {"m1", "m2"}, "c2": {"m3"}}
        self.assertEqual(verificar_isolamento(criados, visiveis, "momentos"), [])

    def test_detecta_vazamento_entre_diarios(self) -> None:
        criados = {"c1": {"m1"}, "c2": {"m2"}}
        visiveis = {"c1": {"m1", "m2"}, "c2": {"m2"}}
        violacoes = verificar_isolamento(criados, visiveis, "momentos")
        self.assertEqual(len(violacoes), 1)
        self.assertIn("vazamento", violacoes[0])
        self.assertIn("m2", violacoes[0])

    def test_detecta_item_proprio_ausente(self) -> None:
        criados = {"c1": {"m1", "m2"}, "c2": {"m3"}}
        visiveis = {"c1": {"m1"}, "c2": {"m3"}}
        violacoes = verificar_isolamento(criados, visiveis, "relatorios")
        self.assertEqual(len(violacoes), 1)
        self.assertIn("m2", violacoes[0])


if __name__ == "__main__":
    unittest.main()
