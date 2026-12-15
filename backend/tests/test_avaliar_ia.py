from contextlib import redirect_stdout
from dataclasses import dataclass
import hashlib
import importlib.util
import io
import json
import os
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
        self.assertEqual(dados["backend"], "chroma")
        self.assertEqual(dados["modelo"], "modelo-fake")
        self.assertEqual(dados["metricas"]["total_perguntas"], 48)
        self.assertEqual(len({c["id"] for c in dados["casos"]}), 48)
        self.assertEqual(dados["metricas"]["hit@1"], 1.0)
        self.assertEqual(dados["metricas"]["rejeicoes_fora_escopo"], len(fora))

    def test_selecao_pgvector_via_env_e_versao_fixa(self):
        from equilibrium.integracoes import avaliacao_referencias

        no_escopo, fora = avaliacao_referencias._perguntas()
        respostas = {
            p: ("ok", [_TrechoFalso(f"t_{i}", sorted(esperadas)[0])])
            for i, (p, esperadas, _) in enumerate(no_escopo, start=1)
        }
        respostas.update({p: ("sem_resultados", []) for p in fora})
        indice_falso = _IndiceFalso(respostas)
        chamadas_ativa = 0
        versoes_recebidas: list[str | None] = []

        class _RepoFake:
            def ativa(self):
                nonlocal chamadas_ativa
                chamadas_ativa += 1
                return "pg_v3"

        def _fabricar_indice(_repo, _embed, versao=None):
            versoes_recebidas.append(versao)
            return indice_falso

        saida = io.StringIO()
        with (
            patch.dict(os.environ, {"REFERENCIAS_BACKEND": "pgvector"}, clear=False),
            patch("equilibrium.rag.repositorio_pgvector.RepositorioPgvector", _RepoFake),
            patch("equilibrium.rag.referencias_pgvector.IndiceReferenciasPgvector", _fabricar_indice),
            patch("equilibrium.integracoes.armazenamento.embed", return_value=[]),
            patch("equilibrium.integracoes.armazenamento.MODELO_EMBEDDING", "modelo-fake"),
            redirect_stdout(saida),
        ):
            codigo = avaliar_ia.main([])

        self.assertEqual(codigo, 0)
        self.assertEqual(chamadas_ativa, 1)
        self.assertEqual(versoes_recebidas, ["pg_v3"])
        dados = json.loads(saida.getvalue())
        self.assertEqual(dados["backend"], "pgvector")
        self.assertEqual(dados["versao_indice"], "pg_v3")
        self.assertTrue(dados["conclusiva"])

    def test_cli_sobrescreve_env_backend(self):
        from equilibrium.integracoes import avaliacao_referencias

        no_escopo, fora = avaliacao_referencias._perguntas()
        respostas = {
            p: ("ok", [_TrechoFalso(f"t_{i}", sorted(esperadas)[0])])
            for i, (p, esperadas, _) in enumerate(no_escopo, start=1)
        }
        respostas.update({p: ("sem_resultados", []) for p in fora})
        indice_falso = _IndiceFalso(respostas)

        class _PonteiroFake:
            def ativa(self):
                return "refs_v9"

        saida = io.StringIO()
        with (
            patch.dict(os.environ, {"REFERENCIAS_BACKEND": "pgvector"}, clear=False),
            patch("equilibrium.integracoes.referencias.Ponteiro", _PonteiroFake),
            patch("equilibrium.integracoes.referencias.cliente_padrao", return_value=object()),
            patch("equilibrium.integracoes.referencias.IndiceReferencias", return_value=indice_falso),
            patch("equilibrium.integracoes.armazenamento.embed", return_value=[]),
            patch("equilibrium.integracoes.armazenamento.MODELO_EMBEDDING", "modelo-fake"),
            redirect_stdout(saida),
        ):
            codigo = avaliar_ia.main(["--backend", "chroma"])

        self.assertEqual(codigo, 0)
        dados = json.loads(saida.getvalue())
        self.assertEqual(dados["backend"], "chroma")
        self.assertEqual(dados["versao_indice"], "refs_v9")

    def test_versao_ausente_pgvector_inconclusiva_sem_fallback(self):
        class _RepoSemAtiva:
            def ativa(self):
                return None

        saida = io.StringIO()
        with (
            patch("equilibrium.rag.repositorio_pgvector.RepositorioPgvector", _RepoSemAtiva),
            patch(
                "equilibrium.rag.referencias_pgvector.IndiceReferenciasPgvector",
                side_effect=AssertionError("não deve instanciar índice sem versão ativa"),
            ),
            patch("equilibrium.integracoes.armazenamento.MODELO_EMBEDDING", "modelo-fake"),
            redirect_stdout(saida),
        ):
            codigo = avaliar_ia.main(["--backend", "pgvector"])

        self.assertEqual(codigo, 1)
        dados = json.loads(saida.getvalue())
        self.assertFalse(dados["conclusiva"])
        self.assertEqual(dados["status"], "inconclusivo")
        self.assertEqual(dados["backend"], "pgvector")
        self.assertIsNone(dados["versao_indice"])
        self.assertEqual(dados["metricas"]["indisponiveis"], dados["metricas"]["total_perguntas"])

    def test_backend_invalido(self):
        with self.assertRaises(SystemExit):
            avaliar_ia.main(["--backend", "invalido"])

        with patch.dict(os.environ, {"REFERENCIAS_BACKEND": "invalido"}, clear=False):
            with self.assertRaises(ValueError):
                avaliar_ia.main([])

    def test_leitura_json_casos_referencias(self):
        from equilibrium.integracoes import avaliacao_referencias

        no_escopo, fora = avaliacao_referencias._perguntas()
        self.assertEqual(len(no_escopo), 40)
        self.assertEqual(len(fora), 8)
        pergunta, esperadas, categoria = no_escopo[0]
        self.assertIsInstance(pergunta, str)
        self.assertIsInstance(esperadas, set)
        self.assertIn(categoria, {"tecnica", "coloquial"})

    def test_metricas_dividem_por_validos_quando_ha_indisponiveis_e_manifesto_completo(self):
        no_escopo = [
            ("p1", {"fonte_a"}, "tecnica"),
            ("p2", {"fonte_b"}, "coloquial"),
        ]
        indice = _IndiceFalso({
            "p1": ("ok", [_TrechoFalso("t1", "fonte_a")]),
            "p2": ("indisponivel", []),
        })
        relatorio, codigo = avaliar_ia.avaliar_rodada(
            indice,
            no_escopo,
            [],
            versao_indice="refs_v1",
            modelo="modelo-teste",
        )
        self.assertEqual(codigo, 1)
        self.assertFalse(relatorio["conclusiva"])
        self.assertEqual(relatorio["metricas"]["indisponiveis"], 1)
        self.assertEqual(relatorio["metricas"]["hit@1"], 1.0)
        self.assertEqual(relatorio["metricas"]["hit@4"], 1.0)
        self.assertEqual(relatorio["metricas"]["mrr@4"], 1.0)
        self.assertIn("limiar", relatorio)
        self.assertEqual(relatorio["top_k"], 4)
        self.assertIn("chunk_size", relatorio)
        self.assertIn("min_chunk", relatorio)

    def test_comparar_identico_e_regressao(self):
        import tempfile

        base = {
            "metricas": {"hit@1": 1.0, "hit@4": 1.0, "mrr@4": 1.0},
            "casos": [
                {"id": "escopo_1", "escopo": "no_escopo", "status": "ok", "ids_trechos": ["t1", "t2"], "fontes": ["f1", "f2"]},
            ],
        }
        regressao = {
            "metricas": {"hit@1": 0.0, "hit@4": 0.0, "mrr@4": 0.0},
            "casos": [
                {"id": "escopo_1", "escopo": "no_escopo", "status": "sem_resultados", "ids_trechos": [], "fontes": []},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            p_a = Path(tmp) / "a.json"
            p_b = Path(tmp) / "b.json"
            p_c = Path(tmp) / "c.json"
            p_a.write_text(json.dumps(base), encoding="utf-8")
            p_b.write_text(json.dumps(base), encoding="utf-8")
            p_c.write_text(json.dumps(regressao), encoding="utf-8")

            out_ok = io.StringIO()
            with redirect_stdout(out_ok):
                cod_ok = avaliar_ia.main(["--comparar", str(p_a), str(p_b)])
            self.assertEqual(cod_ok, 0)
            self.assertTrue(json.loads(out_ok.getvalue())["equivalente"])

            out_reg = io.StringIO()
            with redirect_stdout(out_reg):
                cod_reg = avaliar_ia.main(["--comparar", str(p_a), str(p_c)])
            self.assertEqual(cod_reg, 1)
            dados_reg = json.loads(out_reg.getvalue())
            self.assertFalse(dados_reg["equivalente"])
            self.assertEqual(dados_reg["total_divergencias"], 1)
            self.assertEqual(dados_reg["divergencias"][0]["perda_fonte_aceita"], ["f1", "f2"])


if __name__ == "__main__":
    unittest.main()
