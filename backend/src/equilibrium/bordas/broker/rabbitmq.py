"""Broker RabbitMQ para os jobs de relatório (§5).

A fila é durável e as mensagens persistentes. O corpo segue o contrato
`{"versao":1,"tipo":"gerar_relatorio","job_id":...}`; o ID público nunca
circula na fila.
"""

from __future__ import annotations

import json
import time
import os
from typing import Callable

import pika

DELAY_REENTREGA_S = float(os.environ.get("WORKER_DELAY_REENTREGA_S", "5"))
FILA = "relatorios"
URL_PADRAO = "amqp://guest:guest@localhost:5672/%2f"


class BrokerRabbitMQ:
    """Implementação de `Broker` sobre uma fila durável do RabbitMQ.

    `conexao`/`canal` podem ser injetados nos testes; quando ausentes, a
    conexão é criada a partir de `RABBITMQ_URL`.
    """

    def __init__(
        self,
        url: str | None = None,
        conexao: object | None = None,
        canal: object | None = None,
    ) -> None:
        self._url = url or os.environ.get("RABBITMQ_URL", URL_PADRAO)
        self._conexao = conexao
        self._canal = canal
        self._callback: Callable[[str], None] | None = None

    def _obter_canal(self):
        """Abre (uma vez) o canal e declara a fila durável."""
        if self._canal is None:
            if self._conexao is None:
                self._conexao = pika.BlockingConnection(pika.URLParameters(self._url))
            self._canal = self._conexao.channel()
            self._canal.queue_declare(queue=FILA, durable=True)
        return self._canal

    def publicar(self, job_id: str) -> None:
        """Publica o pedido de geração do relatório do job."""
        corpo = json.dumps({"versao": 1, "tipo": "gerar_relatorio", "job_id": job_id}).encode(
            "utf-8"
        )
        self._obter_canal().basic_publish(
            exchange="",
            routing_key=FILA,
            body=corpo,
            properties=pika.BasicProperties(delivery_mode=2),
        )

    def consumir(self, callback: Callable[[str], None]) -> None:
        """Registra o consumidor da fila com prefetch de uma mensagem."""
        self._callback = callback
        canal = self._obter_canal()
        canal.basic_qos(prefetch_count=1)
        canal.basic_consume(queue=FILA, on_message_callback=self._receber)

    def iniciar_consumo(self) -> None:
        """Inicia o laço bloqueante de consumo."""
        if self._callback is None:
            raise RuntimeError("registre um consumidor com consumir() antes de iniciar_consumo()")
        self._obter_canal().start_consuming()

    def _receber(self, canal, metodo, propriedades, corpo: bytes) -> None:
        """Extrai o `job_id` da mensagem e confirma após o callback."""
        assert self._callback is not None
        job_id = json.loads(corpo)["job_id"]
        try:
            desfecho = self._callback(job_id)
        except Exception:  # noqa: BLE001
            # O commit é incerto: não confirma. A mensagem volta e a reivindicação por token segura a duplicata.
            self._esperar(DELAY_REENTREGA_S)
            canal.basic_nack(delivery_tag=metodo.delivery_tag, requeue=True)
            return
        if desfecho == "vigente":
            # Há outra tentativa em curso: devolve com atraso (sem laço quente). Se ela morrer, o prazo vence.
            self._esperar(DELAY_REENTREGA_S)
            canal.basic_nack(delivery_tag=metodo.delivery_tag, requeue=True)
            return
        canal.basic_ack(delivery_tag=metodo.delivery_tag)  # só depois do commit (ou de um desfecho final)

    def _esperar(self, segundos: float) -> None:
        """Espera mantendo os heartbeats da conexão, quando ela os suporta."""
        dormir = getattr(self._conexao, "sleep", None)
        if callable(dormir):
            dormir(segundos)
        else:
            time.sleep(segundos)
