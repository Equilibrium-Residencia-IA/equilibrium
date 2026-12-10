import ast
import tempfile
import unittest
from pathlib import Path

from equilibrium.agentes.analise.worker import executar_analise_automatica
from equilibrium.integracoes import armazenamento
from equilibrium.orquestrador.automacao import disparar_a2


class TestA2Automatico(unittest.TestCase):
    def test_main_nao_tem_input(self):
        caminho = Path(__file__).resolve().parents[1] / "scripts" / "relatorio_a2.py"
        codigo = ast.parse(caminho.read_text(encoding="utf-8"))
        chamadas = [
            node.func.id
            for node in ast.walk(codigo)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "input"
        ]
        self.assertEqual(chamadas, [])

    def test_gera_relatorio_automaticamente(self):
        with (
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta_dados,
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta_relatorios,
        ):
            colecao = armazenamento.abrir_colecao(Path(pasta_dados))
            entrada = {
                "id": "1",
                "registrado_em": "2026-11-01T12:00:00",
                "ocorrido_em": "2026-11-01T10:00:00",
                "resumo": "Discussão no trabalho",
                "trecho_original": "Fiquei irritado",
                "categoria": "trabalho_estudos",
                "envolve_conflito": True,
                "emocoes": [{
                    "rotulo": "anger",
                    "grupo": "anger",
                    "score": 0.8,
                    "origem": "classificada",
                }],
            }
            armazenamento.gravar(colecao, entrada)
            relatorio = executar_analise_automatica(
                "2026-11-01T00:00:00",
                "2026-11-30T23:59:59",
                colecao=colecao,
                pasta_relatorios=Path(pasta_relatorios),
                gerar=lambda _: "- Raiva apareceu em uma ocasião.",
            )
            self.assertIsNotNone(relatorio)
            self.assertEqual(relatorio["total_entradas"], 1)

    def test_nao_duplica_mesmo_periodo(self):
        with (
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta_dados,
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta_relatorios,
        ):
            colecao = armazenamento.abrir_colecao(Path(pasta_dados))
            args = (
                "2026-11-01T00:00:00",
                "2026-11-30T23:59:59",
            )
            primeiro = executar_analise_automatica(
                *args,
                colecao=colecao,
                pasta_relatorios=Path(pasta_relatorios),
                gerar=lambda _: "- Nenhuma tendência adicional.",
            )
            segundo = executar_analise_automatica(
                *args,
                colecao=colecao,
                pasta_relatorios=Path(pasta_relatorios),
                gerar=lambda _: "- Conteúdo novo.",
            )
            self.assertIsNotNone(primeiro)
            self.assertIsNone(segundo)

    def test_sem_entradas_gera_relatorio_seguro(self):
        with (
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta_dados,
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta_relatorios,
        ):
            colecao = armazenamento.abrir_colecao(Path(pasta_dados))
            chamado = False

            def gerar(_):
                nonlocal chamado
                chamado = True
                return "- Não deveria ser chamado."

            relatorio = executar_analise_automatica(
                "2026-11-01T00:00:00",
                "2026-11-30T23:59:59",
                colecao=colecao,
                pasta_relatorios=Path(pasta_relatorios),
                gerar=gerar,
            )
            self.assertIsNotNone(relatorio)
            self.assertEqual(relatorio["total_entradas"], 0)
            self.assertIn("Nenhuma entrada", relatorio["observacoes"])
            self.assertFalse(chamado)

    def test_falha_a2_nao_projeta_exception_no_a1(self):
        def falhar():
            raise RuntimeError("A2 indisponível")

        thread = disparar_a2(falhar)
        thread.join(timeout=2)
        self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
