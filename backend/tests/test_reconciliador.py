"""Testes do reconciliador de tentativas vencidas (§5)."""

from __future__ import annotations

import unittest
from datetime import date

from equilibrium.bordas.broker.reconciliador import reconciliar
from equilibrium.bordas.broker.worker import processar_job
from equilibrium.dominio import tipos as t
from equilibrium.dominio.fakes import FakeJobRepo


class JobRepoFake:
    """JobRepo mínimo: devolve os IDs que devem ser reentregues."""

    def __init__(self, ids):
        self.ids = list(ids)
        self.enviadas = []

    def obter_reentregar(self):
        return list(self.ids)

    def marcar_enviada(self, job_id):
        self.enviadas.append(job_id)


class BrokerFake:
    """Broker que grava as publicações e pode falhar em IDs específicos."""

    def __init__(self, falhar_para=()):
        self.falhar_para = set(falhar_para)
        self.publicados: list[str] = []

    def publicar(self, job_id):
        if job_id in self.falhar_para:
            raise RuntimeError("broker fora do ar")
        self.publicados.append(job_id)

    def fechar(self) -> None:
        pass


class MomentoRepoFake:
    def projecao_worker(self, diario_id, inicio, fim, cursor=None):
        return t.Pagina(itens=[], proximo_cursor=None)


class TestReconciliar(unittest.TestCase):
    def test_republica_jobs_vencidos(self):
        job_repo = JobRepoFake(["job_1", "job_2"])
        broker = BrokerFake()

        total = reconciliar(job_repo, broker)

        self.assertEqual(total, 2)
        self.assertEqual(broker.publicados, ["job_1", "job_2"])
        self.assertEqual(job_repo.enviadas, ["job_1", "job_2"])

    def test_falha_de_um_job_nao_impede_os_demais(self):
        job_repo = JobRepoFake(["job_1", "job_2"])
        broker = BrokerFake(falhar_para=["job_1"])

        total = reconciliar(job_repo, broker)

        self.assertEqual(total, 1)
        self.assertEqual(broker.publicados, ["job_2"])
        self.assertEqual(job_repo.enviadas, ["job_2"])

    def test_job_republicado_e_processado(self):
        job_repo = FakeJobRepo()
        job_repo.jobs["job_1"] = {
            "diario_id": "d1",
            "inicio": date(2026, 1, 1),
            "fim": date(2026, 1, 31),
            "sintese": False,
            "estado": "processando",
            "token_expirado": True,
        }
        broker = BrokerFake()

        self.assertEqual(reconciliar(job_repo, broker), 1)
        processar_job(job_repo, MomentoRepoFake(), "job_1")

        self.assertEqual(broker.publicados, ["job_1"])
        self.assertEqual(job_repo.jobs["job_1"]["estado"], "concluido")
        self.assertEqual(job_repo.relatorios["job_1"].estado, "concluido")


class TestFakeJobRepoObterReentregar(unittest.TestCase):
    def test_devolve_so_processando_com_token_expirado(self):
        job_repo = FakeJobRepo()
        job_repo.jobs = {
            "job_vencido": {"estado": "processando", "token_expirado": True},
            "job_vigente": {"estado": "processando", "token_expirado": False},
            "job_pendente": {"estado": "pendente", "token_expirado": True},
            "job_concluido": {"estado": "concluido"},
        }

        self.assertEqual(job_repo.obter_reentregar(), ["job_vencido"])


if __name__ == "__main__":
    unittest.main()
