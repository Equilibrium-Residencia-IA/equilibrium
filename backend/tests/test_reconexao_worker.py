from __future__ import annotations

import importlib.util
import socket
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import psycopg
from pika.exceptions import (
    AMQPChannelError,
    ConnectionClosedByBroker,
    ProbableAuthenticationError,
    StreamLostError,
)

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_WORKER_PATH = _BACKEND_DIR / "scripts" / "worker.py"


def _carregar_worker():
    spec = importlib.util.spec_from_file_location("worker_script", _WORKER_PATH)
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo
    spec.loader.exec_module(modulo)
    return modulo


class TestReconexaoWorker(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.worker = _carregar_worker()

    def test_retorno_normal_encerra_e_fecha_broker(self) -> None:
        broker = MagicMock()
        callback = MagicMock()

        with (
            patch.object(self.worker, "BrokerRabbitMQ", return_value=broker) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            self.worker._consumir_com_reconexao(callback)

        cls_broker.assert_called_once_with()
        broker.consumir.assert_called_once_with(callback)
        broker.iniciar_consumo.assert_called_once_with()
        broker.fechar.assert_called_once_with()
        sleep.assert_not_called()

    def test_conexao_recusada_durante_consumir_reconecta_e_registra_callback(self) -> None:
        broker1 = MagicMock()
        broker1.consumir.side_effect = ConnectionRefusedError("recusada")
        broker2 = MagicMock()
        callback = MagicMock()

        with (
            patch.object(
                self.worker, "BrokerRabbitMQ", side_effect=[broker1, broker2]
            ) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            self.worker._consumir_com_reconexao(callback)

        self.assertEqual(cls_broker.call_count, 2)
        broker1.consumir.assert_called_once_with(callback)
        broker1.iniciar_consumo.assert_not_called()
        broker1.fechar.assert_called_once_with()
        broker2.consumir.assert_called_once_with(callback)
        broker2.iniciar_consumo.assert_called_once_with()
        broker2.fechar.assert_called_once_with()
        sleep.assert_called_once_with(1)

    def test_quedas_no_iniciar_consumo_seguidas_de_sucesso(self) -> None:
        broker1 = MagicMock()
        broker1.iniciar_consumo.side_effect = ConnectionClosedByBroker(320, "shutdown")
        broker2 = MagicMock()
        broker2.iniciar_consumo.side_effect = StreamLostError("stream lost")
        broker3 = MagicMock()
        callback = MagicMock()

        with (
            patch.object(
                self.worker, "BrokerRabbitMQ", side_effect=[broker1, broker2, broker3]
            ) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            self.worker._consumir_com_reconexao(callback)

        self.assertEqual(cls_broker.call_count, 3)
        for broker in (broker1, broker2, broker3):
            broker.consumir.assert_called_once_with(callback)
            broker.iniciar_consumo.assert_called_once_with()
            broker.fechar.assert_called_once_with()
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    def test_esperas_limitadas_em_falhas_consecutivas(self) -> None:
        brokers = []
        for _ in range(7):
            b = MagicMock()
            b.iniciar_consumo.side_effect = StreamLostError("lost")
            brokers.append(b)
        brokers.append(MagicMock())
        callback = MagicMock()

        with (
            patch.object(self.worker, "BrokerRabbitMQ", side_effect=brokers),
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            self.worker._consumir_com_reconexao(callback)

        self.assertEqual(
            sleep.call_args_list,
            [call(1), call(2), call(4), call(8), call(16), call(30), call(30)],
        )
        for b in brokers:
            b.fechar.assert_called_once_with()

    def test_nao_repete_erro_inesperado_value_error(self) -> None:
        broker = MagicMock()
        broker.iniciar_consumo.side_effect = ValueError("inesperado")
        callback = MagicMock()

        with (
            patch.object(self.worker, "BrokerRabbitMQ", return_value=broker) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            with self.assertRaises(ValueError):
                self.worker._consumir_com_reconexao(callback)

        cls_broker.assert_called_once_with()
        broker.fechar.assert_called_once_with()
        sleep.assert_not_called()

    def test_reconecta_em_amqp_channel_error_e_psycopg_operational_error(self) -> None:
        broker1 = MagicMock()
        broker1.iniciar_consumo.side_effect = AMQPChannelError("canal fechado")
        broker2 = MagicMock()
        broker2.iniciar_consumo.side_effect = psycopg.OperationalError("banco indisponivel")
        broker3 = MagicMock()
        callback = MagicMock()

        with (
            patch.object(
                self.worker, "BrokerRabbitMQ", side_effect=[broker1, broker2, broker3]
            ) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            self.worker._consumir_com_reconexao(callback)

        self.assertEqual(cls_broker.call_count, 3)
        for broker in (broker1, broker2, broker3):
            broker.fechar.assert_called_once_with()
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    def test_nao_repete_keyboard_interrupt(self) -> None:
        broker = MagicMock()
        broker.iniciar_consumo.side_effect = KeyboardInterrupt()
        callback = MagicMock()

        with (
            patch.object(self.worker, "BrokerRabbitMQ", return_value=broker) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            with self.assertRaises(KeyboardInterrupt):
                self.worker._consumir_com_reconexao(callback)

        cls_broker.assert_called_once_with()
        broker.fechar.assert_called_once_with()
        sleep.assert_not_called()

    def test_reconecta_em_amqp_channel_error_e_psycopg_operational_error(self) -> None:
        broker1 = MagicMock()
        broker1.iniciar_consumo.side_effect = AMQPChannelError("canal fechado")
        broker2 = MagicMock()
        broker2.iniciar_consumo.side_effect = psycopg.OperationalError("banco indisponivel")
        broker3 = MagicMock()
        callback = MagicMock()

        with (
            patch.object(
                self.worker, "BrokerRabbitMQ", side_effect=[broker1, broker2, broker3]
            ) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            self.worker._consumir_com_reconexao(callback)

        self.assertEqual(cls_broker.call_count, 3)
        for broker in (broker1, broker2, broker3):
            broker.fechar.assert_called_once_with()
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    def test_reseta_espera_apos_30s_estaveis(self) -> None:
        brokers = []
        for _ in range(3):
            b = MagicMock()
            b.iniciar_consumo.side_effect = StreamLostError("lost")
            brokers.append(b)
        brokers.append(MagicMock())
        callback = MagicMock()

        with (
            patch.object(self.worker, "BrokerRabbitMQ", side_effect=brokers),
            patch.object(self.worker, "time") as mock_time,
        ):
            mock_time.monotonic.side_effect = [
                0.0, 1.0,    # 1a tentativa: 1s < 30s -> sleep(1)
                10.0, 11.0,  # 2a tentativa: 1s < 30s -> sleep(2)
                20.0, 51.0,  # 3a tentativa: 31s >= 30s -> reseta -> sleep(1)
                60.0,
            ]
            self.worker._consumir_com_reconexao(callback)

        self.assertEqual(
            mock_time.sleep.call_args_list,
            [call(1), call(2), call(1)],
        )

    def test_nao_repete_credencial_invalida(self) -> None:
        broker = MagicMock()
        broker.consumir.side_effect = ProbableAuthenticationError("auth")
        callback = MagicMock()

        with (
            patch.object(self.worker, "BrokerRabbitMQ", return_value=broker) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            with self.assertRaises(ProbableAuthenticationError):
                self.worker._consumir_com_reconexao(callback)

        cls_broker.assert_called_once_with()
        broker.fechar.assert_called_once_with()
        sleep.assert_not_called()

    def test_reconecta_em_amqp_channel_error_e_psycopg_operational_error(self) -> None:
        broker1 = MagicMock()
        broker1.iniciar_consumo.side_effect = AMQPChannelError("canal fechado")
        broker2 = MagicMock()
        broker2.iniciar_consumo.side_effect = psycopg.OperationalError("banco indisponivel")
        broker3 = MagicMock()
        callback = MagicMock()

        with (
            patch.object(
                self.worker, "BrokerRabbitMQ", side_effect=[broker1, broker2, broker3]
            ) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            self.worker._consumir_com_reconexao(callback)

        self.assertEqual(cls_broker.call_count, 3)
        for broker in (broker1, broker2, broker3):
            broker.fechar.assert_called_once_with()
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    def test_broker_fechar_limpa_canal_e_conexao_idempotente(self) -> None:
        broker = self.worker.BrokerRabbitMQ.__new__(self.worker.BrokerRabbitMQ)
        canal = MagicMock()
        canal.is_open = True
        conexao = MagicMock()
        conexao.is_open = True
        broker._canal = canal
        broker._conexao = conexao

        broker.fechar()
        broker.fechar()

        canal.close.assert_called_once_with()
        conexao.close.assert_called_once_with()
        self.assertIsNone(broker._canal)
        self.assertIsNone(broker._conexao)

    def test_gaierror_durante_consumir_reconecta_e_segue(self) -> None:
        broker1 = MagicMock()
        broker1.consumir.side_effect = socket.gaierror(-2, "name resolution")
        broker2 = MagicMock()
        callback = MagicMock()

        with (
            patch.object(
                self.worker, "BrokerRabbitMQ", side_effect=[broker1, broker2]
            ) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            self.worker._consumir_com_reconexao(callback)

        self.assertEqual(cls_broker.call_count, 2)
        broker1.fechar.assert_called_once_with()
        broker2.consumir.assert_called_once_with(callback)
        broker2.iniciar_consumo.assert_called_once_with()
        broker2.fechar.assert_called_once_with()
        sleep.assert_called_once_with(1)

    def test_nao_repete_os_error_em_iniciar_consumo(self) -> None:
        broker = MagicMock()
        broker.iniciar_consumo.side_effect = OSError("erro de sistema")
        callback = MagicMock()

        with (
            patch.object(self.worker, "BrokerRabbitMQ", return_value=broker) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            with self.assertRaises(OSError):
                self.worker._consumir_com_reconexao(callback)

        cls_broker.assert_called_once_with()
        broker.fechar.assert_called_once_with()
        sleep.assert_not_called()

    def test_reconecta_em_amqp_channel_error_e_psycopg_operational_error(self) -> None:
        broker1 = MagicMock()
        broker1.iniciar_consumo.side_effect = AMQPChannelError("canal fechado")
        broker2 = MagicMock()
        broker2.iniciar_consumo.side_effect = psycopg.OperationalError("banco indisponivel")
        broker3 = MagicMock()
        callback = MagicMock()

        with (
            patch.object(
                self.worker, "BrokerRabbitMQ", side_effect=[broker1, broker2, broker3]
            ) as cls_broker,
            patch.object(self.worker.time, "sleep") as sleep,
        ):
            self.worker._consumir_com_reconexao(callback)

        self.assertEqual(cls_broker.call_count, 3)
        for broker in (broker1, broker2, broker3):
            broker.fechar.assert_called_once_with()
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])


if __name__ == "__main__":
    unittest.main()
