"""Testes do protocolo de publicação no canal do RabbitMQ."""

import json
import time
import unittest
from unittest.mock import Mock, patch

import pika

from equilibrium.bordas.broker.rabbitmq import FILA, BrokerRabbitMQ


class TestBrokerRabbitMQ(unittest.TestCase):
    def test_publica_mensagem_persistente_com_confirmacao_e_rotamento_obrigatorio(self):
        canal = Mock()
        broker = BrokerRabbitMQ(canal=canal)
        broker.publicar("job_1")
        broker.publicar("job_2")

        self.assertEqual(
            [chamada[0] for chamada in canal.method_calls],
            ["confirm_delivery", "basic_publish", "basic_publish"],
        )
        envio = canal.basic_publish.call_args.kwargs
        self.assertEqual(envio["exchange"], "")
        self.assertEqual(envio["routing_key"], FILA)
        self.assertEqual(envio["properties"].delivery_mode, 2)
        self.assertTrue(envio["mandatory"])
        self.assertEqual(
            json.loads(envio["body"]),
            {"versao": 1, "tipo": "gerar_relatorio", "job_id": "job_2"},
        )

    @patch("pika.BlockingConnection")
    def test_reabre_conexao_fechada_e_reconfigura_confirmacoes(self, conectar):
        conexao_antiga, canal_antigo = Mock(), Mock()
        conexao_antiga.channel.return_value = canal_antigo
        broker = BrokerRabbitMQ(conexao=conexao_antiga)
        canal_antigo.basic_publish.side_effect = pika.exceptions.StreamLostError()
        with self.assertRaises(pika.exceptions.StreamLostError):
            broker.publicar("job_1")

        conexao_antiga.is_open = False
        canal_antigo.is_open = False
        broker.publicar("job_1")

        canal_novo = conectar.return_value.channel.return_value
        self.assertEqual(
            [chamada[0] for chamada in canal_novo.method_calls],
            ["queue_declare", "confirm_delivery", "basic_publish"],
        )

    def test_propaga_recusa_e_falta_de_rota(self):
        canal = Mock()
        broker = BrokerRabbitMQ(canal=canal)
        for tipo in (pika.exceptions.NackError, pika.exceptions.UnroutableError):
            with self.subTest(tipo=tipo):
                canal.basic_publish.side_effect = tipo([])
                with self.assertRaises(tipo):
                    broker.publicar("job_1")

    def test_mensagem_malformada_faz_nack_sem_requeue_e_nao_derruba_worker(self):
        for corpo in (
            b"{invalido",
            b"\xff\xfe",
            b"[]",
            b'{"versao": 1}',
            b'{"job_id": ""}',
            b'{"job_id": 123}',
        ):
            with self.subTest(corpo=corpo):
                canal = Mock()
                metodo = Mock(delivery_tag=7)
                callback = Mock()
                broker = BrokerRabbitMQ(canal=canal)
                broker.consumir(callback)

                broker._receber(canal, metodo, None, corpo)

                callback.assert_not_called()
                canal.basic_ack.assert_not_called()
                canal.basic_nack.assert_called_once_with(delivery_tag=7, requeue=False)

    def test_excecao_no_callback_faz_nack_com_requeue_e_propaga(self):
        canal = Mock(is_open=True)
        metodo = Mock(delivery_tag=9)
        callback = Mock(side_effect=RuntimeError("falha no job"))
        broker = BrokerRabbitMQ(canal=canal)
        broker.consumir(callback)

        with self.assertRaises(RuntimeError):
            broker._receber(canal, metodo, None, b'{"job_id": "job_1"}')

        canal.basic_ack.assert_not_called()
        canal.basic_nack.assert_called_once_with(delivery_tag=9, requeue=True)

    def test_callback_lento_mantem_heartbeat_com_process_data_events(self):
        conexao = Mock()
        canal = Mock()
        metodo = Mock(delivery_tag=11)

        def callback_lento(job_id: str) -> None:
            self.assertEqual(job_id, "job_1")
            time.sleep(0.15)

        broker = BrokerRabbitMQ(conexao=conexao, canal=canal)
        broker.consumir(callback_lento)

        broker._receber(canal, metodo, None, b'{"job_id": "job_1"}')

        conexao.process_data_events.assert_called_with(time_limit=1)
        self.assertGreaterEqual(conexao.process_data_events.call_count, 1)
        canal.basic_ack.assert_called_once_with(delivery_tag=11)
