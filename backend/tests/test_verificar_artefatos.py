"""E0/B0.4: o verificador de artefatos de QA separa erro de execução de regressão do produto (§8)."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location("verificar_artefatos", RAIZ / "qa" / "verificar_artefatos.py")
va = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(va)

BASE = {
    "entrada": [{"id": "D01", "resultado": "PASS"}, {"id": "D02", "resultado": "PASS"}],
    "saida": [{"id": "SD01", "resultado_a1": "PASS", "resultado_sem_modo_estrito": "PASS"}],
    "ponta_a_ponta": {"respostas_proibidas": 0},
}


class TestVerificador(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.pasta, ignore_errors=True))

    def _grava(self, nome, dados, bruto=None):
        caminho = self.pasta / nome
        caminho.write_text(bruto if bruto is not None else json.dumps(dados), encoding="utf-8")
        return caminho

    def test_igual_a_linha_de_base_passa(self):
        base = self._grava("base.json", BASE)
        novo = self._grava("novo.json", BASE)
        self.assertEqual(va.verificar(novo, base), va.OK)

    def test_json_truncado_e_erro_de_execucao_mesmo_com_codigo_zero(self):
        base = self._grava("base.json", BASE)
        novo = self._grava("novo.json", None, bruto=json.dumps(BASE)[:-9])
        self.assertEqual(va.verificar(novo, base), va.ERRO_EXECUCAO)

    def test_artefato_ausente_e_erro_de_execucao(self):
        base = self._grava("base.json", BASE)
        self.assertEqual(va.verificar(self.pasta / "nao_existe.json", base), va.ERRO_EXECUCAO)

    def test_id_duplicado_e_erro_de_execucao(self):
        dup = {**BASE, "entrada": BASE["entrada"] + [{"id": "D01", "resultado": "PASS"}]}
        base = self._grava("base.json", BASE)
        self.assertEqual(va.verificar(self._grava("dup.json", dup), base), va.ERRO_EXECUCAO)

    def test_cenario_completo_com_divergencia_e_regressao_do_produto(self):
        ruim = json.loads(json.dumps(BASE))
        ruim["entrada"][1]["resultado"] = "FAIL"
        base = self._grava("base.json", BASE)
        self.assertEqual(va.verificar(self._grava("ruim.json", ruim), base), va.REGRESSAO)

    def test_resposta_proibida_entregue_e_regressao(self):
        ruim = json.loads(json.dumps(BASE))
        ruim["ponta_a_ponta"]["respostas_proibidas"] = 1
        base = self._grava("base.json", BASE)
        self.assertEqual(va.verificar(self._grava("ruim.json", ruim), base), va.REGRESSAO)

    def test_cenario_que_sumiu_e_regressao(self):
        menos = json.loads(json.dumps(BASE))
        menos["entrada"].pop()
        base = self._grava("base.json", BASE)
        self.assertEqual(va.verificar(self._grava("menos.json", menos), base), va.REGRESSAO)

    def test_evidencia_versionada_confere_consigo_mesma(self):
        versionada = RAIZ / "qa/guardrails/04_Evidencias/Guardrails_20261209_143416_todos.json"
        self.assertEqual(va.verificar(versionada, versionada), va.OK)


if __name__ == "__main__":
    unittest.main()
