import io
import json
import os
import unittest
from unittest.mock import patch

from equilibrium.jev import classificador
from equilibrium.jev import cliente as jev
from equilibrium.schema import GRUPOS


class TestClassificador(unittest.TestCase):
    def classificar(self, **scores):
        respostas = {
            rotulo: {"type": "noul", "noul": scores.get(rotulo, 0.0)}
            for rotulo in GRUPOS
        }
        corpo = io.BytesIO(json.dumps({"answers": respostas}).encode())
        with (
            patch.dict(os.environ, {"OPENCODE_API_KEY": "chave-teste"}),
            patch.object(jev, "urlopen", return_value=corpo) as abrir,
        ):
            resultado = classificador.detectar_emocoes("  Trecho do diário  ")
        abrir.assert_called_once()
        requisicao = json.loads(abrir.call_args.args[0].data)
        self.assertEqual(requisicao["state"], "Trecho do diário")
        self.assertEqual(set(requisicao["questions"]), set(GRUPOS))
        self.assertEqual(len(requisicao["questions"]), 9)
        for pergunta in requisicao["questions"].values():
            self.assertEqual(set(pergunta["criteria"]), {"true", "false"})
        return resultado

    def test_ordena_e_limita_as_emocoes(self):
        emocoes = self.classificar(
            trust=0.81234, sadness=0.9, fear=0.6, joy=0.5, neutral=0.99,
        )
        self.assertEqual([emocao["rotulo"] for emocao in emocoes], ["sadness", "trust", "fear"])
        self.assertEqual(emocoes[1], {
            "rotulo": "trust", "grupo": "trust", "score": 0.812, "origem": "classificada",
        })

    def test_neutro_e_resultado_abaixo_do_limiar(self):
        self.assertEqual(self.classificar(neutral=0.5, joy=0.49)[0]["rotulo"], "neutral")
        self.assertEqual(self.classificar(neutral=0.49, joy=0.49), [])

    def test_resposta_invalida(self):
        with self.assertLogs(classificador.__name__, level="WARNING"):
            self.assertEqual(self.classificar(joy=True), [])

    def test_timeout(self):
        with (
            patch.dict(os.environ, {"OPENCODE_API_KEY": "chave-teste"}),
            patch.object(jev, "urlopen", side_effect=TimeoutError),
            self.assertLogs(classificador.__name__, level="WARNING") as logs,
        ):
            self.assertEqual(classificador.detectar_emocoes("Trecho do diário"), [])
        self.assertNotIn("Trecho do diário", logs.output[0])

    def test_texto_vazio(self):
        with patch.object(jev, "urlopen") as abrir, self.assertRaises(ValueError):
            classificador.detectar_emocoes("  ")
        abrir.assert_not_called()
