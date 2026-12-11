"""Testes do protocolo de publicação no canal do RabbitMQ."""

import json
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
