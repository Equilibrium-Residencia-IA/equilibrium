"""Teste de integração opt-in do `BrokerRabbitMQ` contra RabbitMQ real."""

from __future__ import annotations

import os
import time
import unittest
from datetime import date
from unittest.mock import Mock, patch
from uuid import uuid4

import pika

from equilibrium.bordas.broker.rabbitmq import BrokerRabbitMQ
from equilibrium.bordas.broker.worker import processar_job
from equilibrium.dominio import tipos as t

if __package__:
    from .test_worker import FakeJobRepo, FakeMomentoRepo, _momento
else:  # pragma: no cover - execução direta dentro de backend/tests
    from test_worker import FakeJobRepo, FakeMomentoRepo, _momento


@unittest.skipUnless(
    os.getenv("TESTAR_RABBITMQ") == "1",
    "TESTAR_RABBITMQ=1 requerido para testes RabbitMQ",
)
class TestRabbitMQIntegracao(unittest.TestCase):
    """Valida publicação, queda sem ack, redelivered e fila vazia em broker real."""

    def setUp(self):
        self.url = os.getenv("RABBITMQ_URL", "").strip()
        if not self.url:
            self.fail("RABBITMQ_URL deve estar definida quando TESTAR_RABBITMQ=1")
        self.fila_temp = f"teste_reentrega_{uuid4().hex}"
        self.addCleanup(self._limpar_fila_temporaria)

    def _limpar_fila_temporaria(self):
        try:
            conn = pika.BlockingConnection(pika.URLParameters(self.url))
            try:
                canal = conn.channel()
                canal.queue_delete(queue=self.fila_temp)
            finally:
                conn.close()
        except Exception:
            pass

    def test_reentrega_real_apos_queda_sem_ack_gera_unico_resultado(self):
        job_id = f"job_it_{uuid4().hex[:8]}"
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

        with patch("equilibrium.bordas.broker.rabbitmq.FILA", self.fila_temp):
            conn_pub = pika.BlockingConnection(pika.URLParameters(self.url))
            try:
                canal_pub = conn_pub.channel()
                canal_pub.queue_declare(queue=self.fila_temp, durable=True)
                BrokerRabbitMQ(canal=canal_pub).publicar(job_id)

                metodo1, _props1, corpo1 = canal_pub.basic_get(
                    queue=self.fila_temp, auto_ack=False
                )
                self.assertIsNotNone(metodo1)
                self.assertFalse(metodo1.redelivered)
                processar_job(job_repo, momento_repo, job_id)
                self.assertEqual(len(job_repo.resultados), 1)
            finally:
                # Fecha sem ack para forçar reentrega pelo broker
                conn_pub.close()

            conn_re = pika.BlockingConnection(pika.URLParameters(self.url))
            try:
                canal_re = conn_re.channel()
                broker_re = BrokerRabbitMQ(canal=Mock())
                broker_re.consumir(
                    lambda jid: processar_job(job_repo, momento_repo, jid)
                )

                metodo2 = props2 = corpo2 = None
                limite = time.monotonic() + 5.0
                while time.monotonic() < limite:
                    metodo2, props2, corpo2 = canal_re.basic_get(
                        queue=self.fila_temp, auto_ack=False
                    )
                    if metodo2 is not None:
                        break
                    time.sleep(0.05)

                self.assertIsNotNone(metodo2)
                self.assertTrue(metodo2.redelivered)
                self.assertEqual(corpo2, corpo1)
                broker_re._receber(canal_re, metodo2, props2, corpo2)

                self.assertEqual(len(job_repo.resultados), 1)
                self.assertEqual(job_repo.reivindicados, [job_id])

                vazio_metodo, _vazio_props, _vazio_corpo = canal_re.basic_get(
                    queue=self.fila_temp, auto_ack=False
                )
                self.assertIsNone(vazio_metodo)
            finally:
                conn_re.close()
