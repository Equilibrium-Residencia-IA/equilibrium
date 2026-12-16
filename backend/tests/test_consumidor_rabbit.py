"""B5.3: o consumidor só confirma depois do desfecho; 'vigente' volta com atraso."""

import json
import unittest

from equilibrium.bordas.broker import rabbitmq as M


class Canal:
    def __init__(self):
        self.acks, self.nacks = [], []

    def basic_ack(self, delivery_tag):
        self.acks.append(delivery_tag)

    def basic_nack(self, delivery_tag, requeue):
        self.nacks.append((delivery_tag, requeue))


class Metodo:
    delivery_tag = 7


class Conexao:
    def __init__(self):
        self.esperas = []

    def sleep(self, s):
        self.esperas.append(s)


class TestConsumidor(unittest.TestCase):
    def entregar(self, retorno):
        conexao, canal = Conexao(), Canal()
        broker = M.BrokerRabbitMQ(conexao=conexao, canal=canal)

        def callback(_job):
            if isinstance(retorno, Exception):
                raise retorno
            return retorno

        broker._callback = callback
        broker._receber(canal, Metodo, None, json.dumps({"job_id": "j"}).encode())
        return canal, conexao

    def test_desfechos_finais_confirmam(self):
        for desfecho in ("concluido", "falhou", "adiado", "perdido", "terminal", None):
            canal, conexao = self.entregar(desfecho)
            self.assertEqual((canal.acks, canal.nacks, conexao.esperas), ([7], [], []), desfecho)

    def test_tentativa_vigente_volta_com_atraso_sem_confirmar(self):
        canal, conexao = self.entregar("vigente")
        self.assertEqual((canal.acks, canal.nacks), ([], [(7, True)]))
        self.assertEqual(conexao.esperas, [M.DELAY_REENTREGA_S])

    def test_excecao_no_callback_nao_confirma(self):
        canal, conexao = self.entregar(RuntimeError("commit incerto"))
        self.assertEqual((canal.acks, canal.nacks), ([], [(7, True)]))
        self.assertEqual(len(conexao.esperas), 1)


if __name__ == "__main__":
    unittest.main()
