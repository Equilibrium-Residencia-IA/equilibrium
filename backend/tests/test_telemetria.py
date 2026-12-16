"""Testes da telemetria best-effort no turno e no worker."""

from __future__ import annotations

import unittest
from datetime import date
from unittest.mock import patch

from langchain_core.messages import AIMessage

from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
from equilibrium.bordas.broker.worker import processar_job
from equilibrium.dominio import tipos as t


class _ChatFake:
    def ultimas_mensagens(self, conversa_id: str, limite: int):
        return []


class _AcoesFake:
    def do_turno(self, turno_id: str):
        return []


class _MomentosFake:
    def listar(self, diario_id: str, *args, **kwargs):
        return []


class _PerfilFake:
    def listar(self, usuario_id: str, estado: str):
        return []


class _TriagemFake:
    def avaliar(self, texto: str):
        return "liberado"

    def avaliar_contexto(self, falas, texto: str):
        return "liberado"


class _ClassificacaoFake:
    def classificar(self, texto: str):
        return "classificado", []


class _ReferenciasFake:
    def buscar(self, consulta: str, k: int = 3):
        return []


class _AssistenteFake:
    def invoke(self, entrada, context=None):
        msg = AIMessage(content="Como você está se sentindo hoje?")
        msg.usage_metadata = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
        return {"messages": [msg]}


class _TelemetriaFake:
    def __init__(self, falhar: bool = False):
        self.eventos: list[dict] = []
        self._falhar = falhar

    def registrar(self, **kwargs):
        if self._falhar:
            raise RuntimeError("falha simulada no banco")
        self.eventos.append(kwargs)


class _JobRepoFake:
    def __init__(self, cache: str | None = None):
        self._cache = cache
        self.concluidos: list[t.Relatorio] = []

    def reivindicar(self, job_id: str):
        return "tok-1"

    def obter_job(self, job_id: str):
        return {
            "id": job_id,
            "diario_id": "d-1",
            "inicio": date(2026, 1, 1),
            "fim": date(2026, 1, 7),
            "sintese": True,
        }

    def buscar_sintese_cache(self, diario_id, inicio, fim, revisao):
        return self._cache

    def concluir(self, job_id: str, token: str, relatorio: t.Relatorio):
        self.concluidos.append(relatorio)

    def falhar(self, job_id: str, token: str, codigo: str):
        raise RuntimeError(f"job falhou inesperadamente: {codigo}")


class _PaginaFake:
    def __init__(self, itens):
        self.itens = itens
        self.proximo_cursor = None


class _MomentoRepoWorkerFake:
    def projecao_worker(self, diario_id, inicio, fim, cursor):
        return _PaginaFake([
            {
                "id": "m-1",
                "categoria": "trabalho",
                "emocoes": [{"rotulo": "alegria"}],
                "data_do_acontecimento": date(2026, 1, 2),
                "resumo": "Dia produtivo",
            }
        ])


class _AcoesWorkerFake:
    class _Estado:
        revisao = 3
        pendentes: set[str] = set()

        def __eq__(self, other):
            return isinstance(other, type(self)) and self.revisao == other.revisao

    def estado_diario(self, diario_id: str):
        return self._Estado()


class TestTelemetria(unittest.TestCase):
    def _ctx(self) -> t.Contexto:
        return t.Contexto(
            usuario_id="u-1",
            diario_id="d-1",
            conversa_id="c-1",
            turno_id="t-1",
            request_id="req-1",
        )

    def test_turno_registra_metadados_e_tolera_erro(self):
        telemetria_ok = _TelemetriaFake()
        servico_ok = ServicoTurno(
            chat=_ChatFake(),
            acoes=_AcoesFake(),
            momentos=_MomentosFake(),
            perfil=_PerfilFake(),
            triagem=_TriagemFake(),
            classificacao=_ClassificacaoFake(),
            referencias=_ReferenciasFake(),
            modelo=lambda: object(),
            telemetria=telemetria_ok,
            nomes_modelos=["modelo-teste"],
        )
        with patch("equilibrium.agentes.anamnese_checkin.turno.criar_assistente", return_value=_AssistenteFake()):
            res = servico_ok(self._ctx(), "Oi, tive um dia tranquilo.")
        self.assertEqual(res.estado, "respondido")
        self.assertEqual(len(telemetria_ok.eventos), 1)
        ev = telemetria_ok.eventos[0]
        self.assertEqual(ev["servico"], "api")
        self.assertEqual(ev["tipo"], "turno")
        self.assertTrue(ev["sucesso"])
        self.assertEqual(ev["dados"]["modelo_usado"], "modelo-teste")
        self.assertEqual(ev["dados"]["tokens_total"], 15)
        self.assertFalse(ev["dados"]["usou_fallback"])

        telemetria_erro = _TelemetriaFake(falhar=True)
        servico_erro = ServicoTurno(
            chat=_ChatFake(),
            acoes=_AcoesFake(),
            momentos=_MomentosFake(),
            perfil=_PerfilFake(),
            triagem=_TriagemFake(),
            classificacao=_ClassificacaoFake(),
            referencias=_ReferenciasFake(),
            modelo=lambda: object(),
            telemetria=telemetria_erro,
        )
        with patch("equilibrium.agentes.anamnese_checkin.turno.criar_assistente", return_value=_AssistenteFake()):
            res_erro = servico_erro(self._ctx(), "Oi novamente.")
        self.assertEqual(res_erro.estado, "respondido")

    def test_worker_registra_telemetria_cache_hit_e_miss(self):
        tel_miss = _TelemetriaFake()
        processar_job(
            _JobRepoFake(cache=None),
            _MomentoRepoWorkerFake(),
            "job-1",
            gerar_observacoes=lambda _job, _cont: "Observação gerada",
            acoes=_AcoesWorkerFake(),
            telemetria=tel_miss,
        )
        self.assertEqual(len(tel_miss.eventos), 1)
        self.assertFalse(tel_miss.eventos[0]["dados"]["cache_sintese_hit"])
        self.assertEqual(tel_miss.eventos[0]["dados"]["total_momentos"], 1)

        tel_hit = _TelemetriaFake()
        processar_job(
            _JobRepoFake(cache="Observação em cache"),
            _MomentoRepoWorkerFake(),
            "job-2",
            gerar_observacoes=lambda _job, _cont: "Não deveria rodar",
            acoes=_AcoesWorkerFake(),
            telemetria=tel_hit,
        )
        self.assertEqual(len(tel_hit.eventos), 1)
        self.assertTrue(tel_hit.eventos[0]["dados"]["cache_sintese_hit"])
        self.assertEqual(tel_hit.eventos[0]["dados"]["tamanho_observacoes_chars"], len("Observação em cache"))


if __name__ == "__main__":
    unittest.main()
