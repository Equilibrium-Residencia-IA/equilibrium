"""Testes determinísticos de reentrega e ack no `BrokerRabbitMQ._receber`."""

from __future__ import annotations

import json
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

import pika

from equilibrium.bordas.broker.rabbitmq import BrokerRabbitMQ
from equilibrium.bordas.broker.worker import processar_job
from equilibrium.dominio import tipos as t

if __package__:
    from .test_worker import FakeJobRepo, FakeMomentoRepo, _momento
else:  # pragma: no cover - execução direta dentro de backend/tests
    from test_worker import FakeJobRepo, FakeMomentoRepo, _momento


class TestReentregaRabbitMQ(unittest.TestCase):
    """Cobre falha de ack após conclusão com reentrega e exceção no callback."""

    def test_falha_ack_apos_conclusao_seguida_de_reentrega_gera_unico_resultado(self):
        job_id = "job_reentrega_1"
        job_repo = FakeJobRepo(
            jobs={
                job_id: {
                    "id": job_id,
                    "diario_id": "d1",
                    "inicio": date(2026, 1, 1),
                    "fim": date(2026, 1, 31),
                    "sintese": False,
                    "estado": "pendente",
                }
            }
        )
        momento_repo = FakeMomentoRepo(
            paginas=[t.Pagina(itens=[_momento(id="mom_1")], proximo_cursor=None)]
        )

        canal = Mock()
        canal.basic_ack.side_effect = [pika.exceptions.StreamLostError(), None]
        broker = BrokerRabbitMQ(canal=canal)
        broker.consumir(lambda jid: processar_job(job_repo, momento_repo, jid))

        corpo = json.dumps(
            {"versao": 1, "tipo": "gerar_relatorio", "job_id": job_id}
        ).encode("utf-8")

        with self.assertRaises(pika.exceptions.StreamLostError):
            broker._receber(canal, SimpleNamespace(delivery_tag=1), None, corpo)

        self.assertEqual(len(job_repo.resultados), 1)
        self.assertEqual(job_repo.reivindicados, [job_id])

        # Reentrega da mesma mensagem após queda antes do ack
        broker._receber(canal, SimpleNamespace(delivery_tag=2), None, corpo)

        self.assertEqual(len(job_repo.resultados), 1)
        self.assertEqual(job_repo.reivindicados, [job_id])
        self.assertEqual(job_repo.tentativas, 2)
        self.assertEqual(
            [c.kwargs["delivery_tag"] for c in canal.basic_ack.call_args_list],
            [1, 2],
        )

    def test_excecao_no_callback_nao_envia_ack(self):
        canal = Mock()
        broker = BrokerRabbitMQ(canal=canal)

        def _falhar(_job_id: str) -> None:
            raise RuntimeError("erro transitório no callback")

        broker.consumir(_falhar)
        corpo = json.dumps(
            {"versao": 1, "tipo": "gerar_relatorio", "job_id": "job_erro"}
        ).encode("utf-8")

        with self.assertRaises(RuntimeError):
            broker._receber(canal, SimpleNamespace(delivery_tag=7), None, corpo)

        canal.basic_ack.assert_not_called()
