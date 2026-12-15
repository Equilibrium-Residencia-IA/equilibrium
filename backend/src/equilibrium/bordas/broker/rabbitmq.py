"""Broker RabbitMQ para os jobs de relatório (§5).

A fila é durável e as mensagens persistentes. O corpo segue o contrato
`{"versao":1,"tipo":"gerar_relatorio","job_id":...}`; o ID público nunca
circula na fila.
"""

from __future__ import annotations

import json
import os
from typing import Callable

import pika

FILA = "relatorios"
URL_PADRAO = "amqp://guest:guest@localhost:5672/%2f"

# Contrato da mensagem do job de relatório; relatorios.py reusa no INSERT da outbox.
TIPO_JOB = "gerar_relatorio"
VERSAO = 1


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
        self._confirmacoes_habilitadas = False
        self._callback: Callable[[str], None] | None = None

    def _obter_canal(self):
        """Abre ou repõe o canal e declara a fila durável."""
        if self._canal is None or not self._canal.is_open:
            if self._conexao is None or not self._conexao.is_open:
                self._conexao = pika.BlockingConnection(pika.URLParameters(self._url))
            canal = self._conexao.channel()
            canal.queue_declare(queue=FILA, durable=True)
            self._canal = canal
            self._confirmacoes_habilitadas = False
        return self._canal

    def publicar(self, job_id: str) -> None:
        """Publica o pedido e espera a confirmação do broker."""
        corpo = json.dumps({"versao": VERSAO, "tipo": TIPO_JOB, "job_id": job_id}).encode(
            "utf-8"
        )
        canal = self._obter_canal()
        if not self._confirmacoes_habilitadas:
            canal.confirm_delivery()
            self._confirmacoes_habilitadas = True
        canal.basic_publish(
            exchange="",
            routing_key=FILA,
            body=corpo,
            properties=pika.BasicProperties(delivery_mode=2),
            mandatory=True,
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
        self._callback(job_id)
        canal.basic_ack(delivery_tag=metodo.delivery_tag)

    def fechar(self) -> None:
        """Fecha canal e conexão de forma idempotente."""
        for recurso in (self._canal, self._conexao):
            if recurso is not None and getattr(recurso, "is_open", False):
                try:
                    recurso.close()
                except pika.exceptions.AMQPError:
                    pass
        self._canal = None
        self._conexao = None
        self._confirmacoes_habilitadas = False
