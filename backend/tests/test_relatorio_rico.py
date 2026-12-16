"""Testes do relatório rico: agregados temporais/cruzados, perfil e momentos completos."""

from __future__ import annotations

import json
import os
import unittest
from datetime import date
from unittest.mock import patch

from equilibrium.bordas.broker.worker import _agregar, processar_job
from equilibrium.dominio import tipos as t
from equilibrium.dominio.fakes import FakePerfilRepo
from equilibrium.relatorios.sintese import gerar_observacoes_do_job


class _FakeJobRepo:
    def __init__(self, job: dict):
        self.job = job
        self.relatorio: t.Relatorio | None = None

    def reivindicar(self, job_id: str) -> str:
        return "tok-1"

    def obter_job(self, job_id: str) -> dict | None:
        return self.job

    def concluir(self, job_id: str, token: str, relatorio: t.Relatorio) -> None:
        self.relatorio = relatorio

    def falhar(self, job_id: str, token: str, motivo: str) -> None:
        raise AssertionError(f"não deveria falhar: {motivo}")


class _FakeMomentoRepo:
    def __init__(self, itens: list[dict]):
        self._itens = itens

    def projecao_worker(self, diario_id: str, inicio: date, fim: date, cursor: str | None = None):
        return t.Pagina(itens=self._itens, proximo_cursor=None)


class TestRelatorioRico(unittest.TestCase):
    def test_agregar_gera_campos_temporais_e_cruzamentos(self):
        momentos = [
            {
                "id": "m1",
                "data_do_acontecimento": date(2026, 12, 1),  # terca, W49
                "categoria": "trabalho_estudos",
                "envolve_conflito": True,
                "estado_classificacao": "classificada",
                "emocoes": [{"rotulo": "ansiedade"}],
            },
            {
                "id": "m2",
                "data_do_acontecimento": "2026-12-08",  # terca, W50
                "categoria": "trabalho_estudos",
                "envolve_conflito": False,
                "estado_classificacao": "classificada",
                "emocoes": [{"rotulo": "calma"}],
            },
            {
                "id": "m3",
                "data_do_acontecimento": None,
                "categoria": "outro",
                "envolve_conflito": False,
                "estado_classificacao": "sem_rotulo",
                "emocoes": [],
            },
        ]

        contagens, cobertura = _agregar(momentos)
        self.assertEqual(contagens["total"], 2)
        self.assertEqual(contagens["dias_com_registro"], 2)
        self.assertEqual(contagens["por_dia_semana"], {"ter": 2})
        self.assertEqual(list(contagens["por_semana"].keys()), ["2026-W49", "2026-W50"])
        self.assertEqual(contagens["por_semana"]["2026-W49"]["conflitos"], 1)
        self.assertEqual(
            contagens["emocoes_por_categoria"],
            {"trabalho_estudos": {"ansiedade": 1, "calma": 1}},
        )
        self.assertEqual(contagens["conflitos_por_categoria"], {"trabalho_estudos": 1})
        self.assertEqual(cobertura["classificada"], 2)

    def test_processar_job_envia_momentos_e_perfil_priorizado(self):
        perfil = FakePerfilRepo()
        perfil.criar(t.MemoriaPerfil(
            id="p1", usuario_id="u1", tipo="contexto", texto="Chat casual",
            origem="chat", prioritario=False, atualizado_em=date(2026, 12, 15),
        ))
        perfil.criar(t.MemoriaPerfil(
            id="p2", usuario_id="u1", tipo="ocupacao", texto="Ocupação: Trabalho.",
            origem="onboarding", prioritario=True, atualizado_em=date(2026, 12, 1),
        ))

        momentos = [
            {
                "id": "m1",
                "data_do_acontecimento": date(2026, 12, 10),
                "data_do_registro": date(2026, 12, 10),
                "categoria": "trabalho_estudos",
                "envolve_conflito": True,
                "estado_classificacao": "classificada",
                "emocoes": [{"rotulo": "ansiedade"}],
                "resumo": "Prazo apertado no projeto",
                "trecho_original": "Tive um prazo muito apertado hoje no projeto.",
            }
        ]
        job = {
            "relatorio_id": "rel-1",
            "diario_id": "d1",
            "usuario_id": "u1",
            "inicio": date(2026, 12, 1),
            "fim": date(2026, 12, 15),
            "sintese": True,
        }
        job_repo = _FakeJobRepo(job)
        recebido: dict = {}

        def _fake_sintese(contagens: dict, job_sintese: dict) -> str:
            recebido["contagens"] = contagens
            recebido["job"] = job_sintese
            return "- Tendência observada."

        processar_job(
            job_repo,
            _FakeMomentoRepo(momentos),
            "job-1",
            gerar_observacoes=_fake_sintese,
            perfil_repo=perfil,
        )

        self.assertIsNotNone(job_repo.relatorio)
        assert job_repo.relatorio is not None
        self.assertEqual(job_repo.relatorio.estado_sintese, "concluida")
        self.assertEqual(recebido["job"]["perfil"], ["Ocupação: Trabalho.", "Chat casual"])
        self.assertEqual(len(recebido["job"]["momentos"]), 1)
        self.assertEqual(recebido["job"]["momentos"][0]["resumo"], "Prazo apertado no projeto")

    def test_gerar_observacoes_do_job_limita_40_momentos_e_serializa_datas(self):
        momentos = [
            {
                "id": f"m{i}",
                "data_do_acontecimento": date(2026, 12, 1),
                "data_do_registro": date(2026, 12, 1),
                "categoria": "rotina_lazer",
                "envolve_conflito": False,
                "estado_classificacao": "classificada",
                "emocoes": [{"rotulo": "calma"}],
                "resumo": f"Resumo {i}",
                "trecho_original": f"Trecho {i}",
            }
            for i in range(45)
        ]
        contagens, _ = _agregar(momentos)
        job = {
            "inicio": date(2026, 12, 1),
            "fim": date(2026, 12, 31),
            "momentos": momentos,
            "perfil": ["Ocupação: Trabalho."],
        }
        prompts: list[str] = []

        def _fake_llm(prompt: str, timeout: float = 20.0, max_retries: int = 0) -> str:
            prompts.append(prompt)
            return "- Observação gerada."

        with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_teste"}), patch(
            "equilibrium.agentes.analise.agente.gerar_observacoes", side_effect=_fake_llm
        ):
            texto = gerar_observacoes_do_job(contagens, job)

        self.assertEqual(texto, "- Observação gerada.")
        payload = json.loads(prompts[0].split("Dados agregados:\n", 1)[1])
        self.assertEqual(len(payload["momentos"]), 40)
        self.assertEqual(payload["momentos"][0]["resumo"], "Resumo 5")
        self.assertEqual(payload["momentos"][0]["data_do_acontecimento"], "2026-12-01")
        self.assertEqual(payload["perfil"], ["Ocupação: Trabalho."])

    def test_gerar_observacoes_faz_fallback_em_rate_limit(self):
        from equilibrium.agentes.analise.agente import gerar_observacoes

        class RateLimitError(Exception):
            pass

        chamados: list[str] = []

        class _FakeChatGroq:
            def __init__(self, model: str, **_kwargs):
                self._model = model

            def invoke(self, _prompt: str):
                chamados.append(self._model)
                if len(chamados) == 1:
                    raise RateLimitError("429")
                return type("Resp", (), {"content": "- Síntese via fallback."})()

        with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_teste"}), patch(
            "equilibrium.agentes.analise.agente.modelos_groq",
            return_value=("modelo-1", "modelo-2"),
        ), patch("equilibrium.agentes.analise.agente.ChatGroq", side_effect=_FakeChatGroq):
            out = gerar_observacoes("prompt teste")

        self.assertEqual(out, "- Síntese via fallback.")
        self.assertEqual(chamados, ["modelo-1", "modelo-2"])

    def test_processar_job_reutiliza_sintese_em_cache_sem_chamar_llm(self):
        class _JobRepoComCache(_FakeJobRepo):
            def buscar_sintese_cache(self, diario_id: str, inicio: date, fim: date, revisao_diario: int):
                return "- Síntese em cache."

        class _AcoesStub:
            def estado_diario(self, _diario_id: str):
                return t.EstadoDiario(revisao=7, pendentes=frozenset())

        momentos = [
            {
                "id": "m1",
                "data_do_acontecimento": date(2026, 12, 10),
                "categoria": "trabalho_estudos",
                "envolve_conflito": False,
                "estado_classificacao": "classificada",
                "emocoes": [],
            }
        ]
        job = {"relatorio_id": "rel-2", "diario_id": "d1", "inicio": date(2026, 12, 1), "fim": date(2026, 12, 15), "sintese": True}
        repo = _JobRepoComCache(job)
        chamou_llm = False

        def _nao_deve_chamar(_c, _j):
            nonlocal chamou_llm
            chamou_llm = True
            return "x"

        processar_job(repo, _FakeMomentoRepo(momentos), "job-2", gerar_observacoes=_nao_deve_chamar, acoes=_AcoesStub())
        self.assertFalse(chamou_llm)
        assert repo.relatorio is not None
        self.assertEqual(repo.relatorio.estado_sintese, "concluida")
        self.assertEqual(repo.relatorio.observacoes, "- Síntese em cache.")
