from contextlib import redirect_stdout
from dataclasses import dataclass
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


def _carregar_modulo():
    caminho = Path(__file__).resolve().parent.parent / "scripts" / "avaliar_ia.py"
    spec = importlib.util.spec_from_file_location("avaliar_ia", caminho)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo
    spec.loader.exec_module(modulo)
    return modulo


avaliar_ia = _carregar_modulo()


@dataclass
class _TrechoFalso:
    id: str
    fonte_id: str


class _IndiceFalso:
    def __init__(self, respostas: dict[str, tuple[str, list[_TrechoFalso]]]):
        self._respostas = respostas
        self.limites: list[int] = []

    def buscar(self, pergunta: str, limite: int = 4):
        self.limites.append(limite)
        return self._respostas[pergunta]


class TestAvaliarIA(unittest.TestCase):
    def test_metricas_e_campos_json_sem_perguntas(self):
        no_escopo = [
            ("pergunta secreta 1", {"fonte_b", "fonte_a"}, "tecnica"),
            ("pergunta secreta 2", {"fonte_b"}, "coloquial"),
            ("pergunta secreta 3", {"fonte_c"}, "tecnica"),
        ]
        fora = ["fora secreta 1", "fora secreta 2"]
        indice = _IndiceFalso({
            "pergunta secreta 1": ("ok", [_TrechoFalso("t1", "fonte_a"), _TrechoFalso("t2", "fonte_x")]),
            "pergunta secreta 2": ("ok", [_TrechoFalso("t3", "fonte_x"), _TrechoFalso("t4", "fonte_b")]),
            "pergunta secreta 3": ("sem_resultados", []),
            "fora secreta 1": ("sem_resultados", []),
            "fora secreta 2": ("ok", [_TrechoFalso("t5", "fonte_x")]),
        })

        relatorio, codigo = avaliar_ia.avaliar_rodada(
            indice,
            no_escopo,
            fora,
            versao_indice="refs_v1",
            modelo="modelo-teste",
            git_sha="abc1234",
        )

        self.assertEqual(codigo, 0)
        self.assertTrue(relatorio["conclusiva"])
        self.assertEqual(relatorio["status"], "ok")
        self.assertEqual(relatorio["versao_indice"], "refs_v1")
        self.assertEqual(relatorio["modelo"], "modelo-teste")
        self.assertEqual(relatorio["git_sha"], "abc1234")
        self.assertEqual(len(relatorio["hash_dataset"]), 64)
        self.assertTrue(all(lim == 4 for lim in indice.limites))

        m = relatorio["metricas"]
        self.assertEqual(m["total_perguntas"], 5)
        self.assertAlmostEqual(m["hit@1"], round(1 / 3, 4))
        self.assertAlmostEqual(m["hit@4"], round(2 / 3, 4))
        self.assertAlmostEqual(m["mrr@4"], round((1.0 + 0.5 + 0.0) / 3, 4))
        self.assertEqual(m["rejeicoes_fora_escopo"], 1)
        self.assertAlmostEqual(m["taxa_rejeicao_fora_escopo"], 0.5)
        self.assertEqual(m["indisponiveis"], 0)

        ids_esperados = {
            f"escopo_{hashlib.sha256(p.encode('utf-8')).hexdigest()[:16]}" for p, _, _ in no_escopo
        } | {
            f"fora_{hashlib.sha256(p.encode('utf-8')).hexdigest()[:16]}" for p in fora
        }
        ids_rodada_1 = {c["id"] for c in relatorio["casos"]}
        self.assertEqual(ids_rodada_1, ids_esperados)

        relatorio_invertido, codigo_invertido = avaliar_ia.avaliar_rodada(
            indice,
            list(reversed(no_escopo)),
            list(reversed(fora)),
            versao_indice="refs_v1",
            modelo="modelo-teste",
            git_sha="abc1234",
        )
        self.assertEqual(codigo_invertido, 0)
        self.assertEqual({c["id"] for c in relatorio_invertido["casos"]}, ids_rodada_1)
        self.assertEqual(relatorio["casos"][0]["ids_trechos"], ["t1", "t2"])
        self.assertEqual(relatorio["casos"][0]["fontes"], ["fonte_a", "fonte_x"])
        bruto = json.dumps(relatorio, ensure_ascii=False)
        self.assertNotIn("pergunta secreta", bruto)
        self.assertNotIn("fora secreta", bruto)

    def test_indisponivel_torna_rodada_inconclusiva_e_nao_conta_rejeicao(self):
        no_escopo = [("p1", {"fonte_a"}, "tecnica")]
        fora = ["f1"]
        indice = _IndiceFalso({
            "p1": ("indisponivel", []),
            "f1": ("indisponivel", []),
        })

        relatorio, codigo = avaliar_ia.avaliar_rodada(
            indice,
            no_escopo,
            fora,
            versao_indice=None,
            modelo="modelo-teste",
        )

        self.assertEqual(codigo, 1)
        self.assertFalse(relatorio["conclusiva"])
        self.assertEqual(relatorio["status"], "inconclusivo")
        self.assertEqual(relatorio["metricas"]["indisponiveis"], 2)
        self.assertEqual(relatorio["metricas"]["rejeicoes_fora_escopo"], 0)

    def test_cli_com_perguntas_reais_e_indice_simulado(self):
        from equilibrium.integracoes import avaliacao_referencias

        no_escopo, fora = avaliacao_referencias._perguntas()
        self.assertEqual(len(no_escopo) + len(fora), 48)

        respostas = {
            p: ("ok", [_TrechoFalso(f"t_{i}", sorted(esperadas)[0])])
            for i, (p, esperadas, _) in enumerate(no_escopo, start=1)
        }
        respostas.update({p: ("sem_resultados", []) for p in fora})
        indice_falso = _IndiceFalso(respostas)

        class _PonteiroFake:
            def ativa(self):
                return "refs_v2"

        saida = io.StringIO()
        with (
            patch("equilibrium.integracoes.referencias.Ponteiro", _PonteiroFake),
            patch("equilibrium.integracoes.referencias.cliente_padrao", return_value=object()),
            patch("equilibrium.integracoes.referencias.IndiceReferencias", return_value=indice_falso),
            patch("equilibrium.integracoes.armazenamento.embed", return_value=[]),
            patch("equilibrium.integracoes.armazenamento.MODELO_EMBEDDING", "modelo-fake"),
            redirect_stdout(saida),
        ):
            codigo = avaliar_ia.main([])

        self.assertEqual(codigo, 0)
        dados = json.loads(saida.getvalue())
        self.assertEqual(dados["versao_indice"], "refs_v2")
        self.assertEqual(dados["modelo"], "modelo-fake")
        self.assertEqual(dados["metricas"]["total_perguntas"], 48)
        self.assertEqual(len({c["id"] for c in dados["casos"]}), 48)
        self.assertEqual(dados["metricas"]["hit@1"], 1.0)
        self.assertEqual(dados["metricas"]["rejeicoes_fora_escopo"], len(fora))


if __name__ == "__main__":
    unittest.main()
