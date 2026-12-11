"""Testes do worker e da agregação de relatórios (§5), com fakes em memória."""

from __future__ import annotations

import unittest
from datetime import date

from equilibrium.bordas.broker.worker import (
    _agregar,
    processar_job,
    publicar_pendentes,
)
from equilibrium.bordas.erros import Conflito
from equilibrium.dominio import tipos as t


class FakeJobRepo:
    """JobRepo em memória com as operações usadas pelo worker."""

    def __init__(self, jobs=None, outbox=None, falhar_com_conflito=False):
        self.jobs = jobs or {}
        self.outbox = list(outbox or [])
        self.falhar_com_conflito = falhar_com_conflito
        self.tentativas = 0
        self.reivindicados: list[str] = []
        self.resultados: dict[str, t.Relatorio] = {}
        self.falhas: list[tuple[str, str, str]] = []
        self.enviadas: list[str] = []

    def obter_job(self, job_id):
        return self.jobs.get(job_id)

    def reivindicar(self, job_id):
        self.tentativas += 1
        if self.tentativas > 1:
            return None
        self.reivindicados.append(job_id)
        return "token-1"

    def concluir(self, job_id, token, relatorio):
        self.resultados[job_id] = relatorio
        self.jobs[job_id]["estado"] = "concluido"

    def falhar(self, job_id, token, codigo_erro):
        self.falhas.append((job_id, token, codigo_erro))
        if self.falhar_com_conflito:
            raise Conflito("tentativa expirada")

    def obter_outbox_pendente(self):
        return list(self.outbox)

    def marcar_enviada(self, job_id):
        self.outbox.remove(job_id)
        self.enviadas.append(job_id)


class FakeMomentoRepo:
    """Devolve páginas pré-definidas e registra os cursores pedidos."""

    def __init__(self, paginas):
        self.paginas = list(paginas)
        self.chamadas: list[tuple[str, date, date, str | None]] = []

    def projecao_worker(self, diario_id, inicio, fim, cursor=None):
        self.chamadas.append((diario_id, inicio, fim, cursor))
        return self.paginas.pop(0)


class FakeBroker:
    def __init__(self, falhar=False):
        self.falhar = falhar
        self.publicados: list[str] = []

    def publicar(self, job_id):
        if self.falhar:
            raise RuntimeError("broker fora do ar")
        self.publicados.append(job_id)


def _momento(**campos) -> dict:
    dados = {
        "id": "mom_1",
        "data_do_acontecimento": date(2026, 1, 1),
        "categoria": "trabalho_estudos",
        "envolve_conflito": False,
        "emocoes": [],
        "estado_classificacao": "sem_rotulo",
    }
    dados.update(campos)
    return dados


class TestAgregar(unittest.TestCase):
    def test_contagens_e_cobertura(self):
        momentos = [
            _momento(
                id="m1",
                categoria="trabalho_estudos",
                envolve_conflito=True,
                emocoes=[{"rotulo": "ansiedade", "score": 0.8}],
                estado_classificacao="classificada",
            ),
            _momento(
                id="m2",
                categoria="relacionamentos",
                emocoes=[
                    {"rotulo": "ansiedade", "score": 0.7},
                    {"rotulo": "tristeza", "score": 0.4},
                ],
                estado_classificacao="classificada",
            ),
            _momento(
                id="m3",
                categoria="trabalho_estudos",
                estado_classificacao="indisponivel",
            ),
            _momento(id="m4", estado_classificacao="sem_rotulo"),
        ]

        contagens, cobertura = _agregar(momentos)

        self.assertEqual(contagens["total"], 4)
        self.assertEqual(
            contagens["categorias"], {"trabalho_estudos": 3, "relacionamentos": 1}
        )
        self.assertEqual(contagens["conflitos"], 1)
        self.assertEqual(contagens["rotulos"], {"ansiedade": 2, "tristeza": 1})
        self.assertEqual(
            cobertura,
            {"total": 4, "classificada": 2, "sem_rotulo": 1, "indisponivel": 1},
        )

    def test_ignora_momento_sem_dia(self):
        contagens, cobertura = _agregar([_momento(data_do_acontecimento=None)])

        self.assertEqual(contagens["total"], 0)
        self.assertEqual(contagens["categorias"], {})
        self.assertEqual(cobertura["total"], 0)
        self.assertEqual(cobertura["sem_rotulo"], 0)


class TestProcessarJob(unittest.TestCase):
    def _job(self, **campos) -> dict:
        job = {
            "diario_id": "d1",
            "inicio": date(2026, 1, 1),
            "fim": date(2026, 1, 31),
            "sintese": False,
            "estado": "pendente",
        }
        job.update(campos)
        return job

    def test_conclui_e_grava_resultado(self):
        job_repo = FakeJobRepo({"job_1": self._job()})
        momento_repo = FakeMomentoRepo(
            [
                t.Pagina(
                    itens=[_momento(id="m1", estado_classificacao="classificada")],
                    proximo_cursor="c2",
                ),
                t.Pagina(itens=[_momento(id="m2")], proximo_cursor=None),
            ]
        )

        processar_job(job_repo, momento_repo, "job_1")

        relatorio = job_repo.resultados["job_1"]
        self.assertEqual(relatorio.estado, "concluido")
        self.assertEqual(relatorio.id, "job_1")
        self.assertEqual(relatorio.job_id, "job_1")
        self.assertEqual(relatorio.diario_id, "d1")
        self.assertEqual(relatorio.periodo_inicio, date(2026, 1, 1))
        self.assertEqual(relatorio.periodo_fim, date(2026, 1, 31))
        self.assertEqual(relatorio.contagens["total"], 2)
        self.assertEqual(relatorio.cobertura["total"], 2)
        self.assertIsNotNone(relatorio.gerado_em)
        self.assertEqual(job_repo.jobs["job_1"]["estado"], "concluido")
        self.assertEqual(
            momento_repo.chamadas,
            [
                ("d1", date(2026, 1, 1), date(2026, 1, 31), None),
                ("d1", date(2026, 1, 1), date(2026, 1, 31), "c2"),
            ],
        )

    def test_job_ja_reivindicado_nao_reprocessa(self):
        job_repo = FakeJobRepo({"job_1": self._job()})
        momento_repo = FakeMomentoRepo([t.Pagina(itens=[_momento()])])

        processar_job(job_repo, momento_repo, "job_1")
        processar_job(job_repo, momento_repo, "job_1")

        self.assertEqual(job_repo.tentativas, 2)
        self.assertEqual(len(job_repo.resultados), 1)
        self.assertEqual(len(momento_repo.chamadas), 1)

    def test_erro_inesperado_registra_falha(self):
        job_repo = FakeJobRepo({"job_1": self._job()})
        momento_repo = FakeMomentoRepo([])

        processar_job(job_repo, momento_repo, "job_1")

        self.assertEqual(
            job_repo.falhas, [("job_1", "token-1", "erro_interno")]
        )

    def test_conflito_ao_falhar_nao_propaga(self):
        job_repo = FakeJobRepo(
            {"job_1": self._job()}, falhar_com_conflito=True
        )
        momento_repo = FakeMomentoRepo([])

        processar_job(job_repo, momento_repo, "job_1")

        self.assertEqual(
            job_repo.falhas, [("job_1", "token-1", "erro_interno")]
        )


class TestPublicarPendentes(unittest.TestCase):
    def test_publica_e_marca_enviada(self):
        job_repo = FakeJobRepo(outbox=["job_1", "job_2"])
        broker = FakeBroker()

        total = publicar_pendentes(job_repo, broker)

        self.assertEqual(total, 2)
        self.assertEqual(broker.publicados, ["job_1", "job_2"])
        self.assertEqual(job_repo.enviadas, ["job_1", "job_2"])
        self.assertEqual(job_repo.outbox, [])

    def test_falha_de_publicacao_mantem_pendente(self):
        job_repo = FakeJobRepo(outbox=["job_1"])
        broker = FakeBroker(falhar=True)

        total = publicar_pendentes(job_repo, broker)

        self.assertEqual(total, 0)
        self.assertEqual(job_repo.enviadas, [])
        self.assertEqual(job_repo.outbox, ["job_1"])


if __name__ == "__main__":
    unittest.main()
