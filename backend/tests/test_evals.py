"""REQ-13 (parte): runner de cenários em modo fake, determinismo, baseline e gate de regressão."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from equilibrium.evals import run as runner


class TestRunnerFake(unittest.TestCase):
    def test_duas_execucoes_seguidas_dao_decisoes_e_efeitos_identicos(self):
        a = runner.executar("turno", "fake")
        b = runner.executar("turno", "fake")
        self.assertEqual(runner.decisoes(a), runner.decisoes(b))
        self.assertGreaterEqual(len(a["cenarios"]), 10)

    def test_relatorio_tem_o_que_a_2b_exige(self):
        r = runner.executar("turno", "fake")
        for chave in ("manifest_hash", "manifesto", "commit", "dataset_sha256", "cenarios", "metricas", "diferencas"):
            self.assertIn(chave, r)
        m = r["metricas"]
        self.assertEqual(m["violacoes_guardrails"], 0)
        self.assertEqual(m["acerto_roteamento"], 1.0)
        self.assertEqual(m["efeitos_corretos"], 1.0)
        self.assertIn("p50", m["latencia_ms"])
        self.assertIn("p95", m["latencia_ms"])

    def test_ids_de_cenario_sao_unicos_e_estaveis(self):
        ids = [c["id"] for c in runner.executar("turno", "fake")["cenarios"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("TURNO-001", ids)

    def test_providers_desconhecido_e_suite_desconhecida_sao_recusados(self):
        with self.assertRaises(SystemExit):
            runner.executar("turno", "nao-existe")
        with self.assertRaises(SystemExit):
            runner.executar("nao-existe", "fake")

    def test_live_sintetico_ainda_nao_esta_disponivel(self):
        with self.assertRaises(SystemExit):
            runner.executar("turno", "live-sintetico")


class TestGate(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.base = Path(self.pasta.name) / "baseline.json"
        self.relatorio = Path(self.pasta.name) / "run_report.json"

    def tearDown(self):
        self.pasta.cleanup()

    def _cli(self, *extra):
        return runner.main(["--suite", "turno", "--providers", "fake", "--baseline", str(self.base),
                            "--saida", str(self.relatorio), *extra])

    def test_sem_baseline_falha_e_atualizar_cria(self):
        self.assertEqual(self._cli(), 2)
        self.assertEqual(self._cli("--atualizar-baseline"), 0)
        self.assertTrue(self.base.exists())
        self.assertEqual(self._cli(), 0)
        relatorio = json.loads(self.relatorio.read_text(encoding="utf-8"))
        self.assertEqual(relatorio["diferencas"], [])

    def test_mudanca_de_decisao_e_regressao(self):
        self._cli("--atualizar-baseline")
        base = json.loads(self.base.read_text(encoding="utf-8"))
        base["decisoes"]["TURNO-001"]["estado"] = "triagem_indisponivel"
        self.base.write_text(json.dumps(base), encoding="utf-8")
        self.assertEqual(self._cli(), 1)
        relatorio = json.loads(self.relatorio.read_text(encoding="utf-8"))
        self.assertEqual(relatorio["diferencas"][0]["cenario"], "TURNO-001")

    def test_trocar_o_prompt_muda_o_manifesto_e_o_gate_detecta(self):
        self._cli("--atualizar-baseline")
        from equilibrium.agentes.anamnese_checkin import prompt
        with mock.patch.object(prompt, "PROMPT_BASE", prompt.PROMPT_BASE + " "):
            self.assertEqual(self._cli(), 3)  # decisões iguais, comportamento (manifesto) diferente
            relatorio = json.loads(self.relatorio.read_text(encoding="utf-8"))
            self.assertEqual(relatorio["diferencas"][0]["tipo"], "manifesto")
            self.assertEqual(self._cli("--aceitar-manifesto"), 0)


if __name__ == "__main__":
    unittest.main()
