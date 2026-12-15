"""Broker RabbitMQ para os jobs de relatório (§5).

A fila é durável e as mensagens persistentes. O corpo segue o contrato
`{"versao":1,"tipo":"gerar_relatorio","job_id":...}`; o ID público nunca
circula na fila.
"""

from __future__ import annotations

import json
import os
import threading
from typing import Callable

import pika

from equilibrium.bordas.logs import configurar_logger, evento

_logger = configurar_logger(__name__)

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

    def _executar_callback(self, job_id: str) -> None:
        """Executa o callback mantendo heartbeats do pika quando disponível."""
        assert self._callback is not None
        processar_eventos = getattr(self._conexao, "process_data_events", None)
        if not callable(processar_eventos):
            self._callback(job_id)
            return

        erro: list[BaseException] = []

        def _rodar() -> None:
            try:
                assert self._callback is not None
                self._callback(job_id)
            except BaseException as exc:
                erro.append(exc)

        thread = threading.Thread(target=_rodar, daemon=True)
        thread.start()
        while thread.is_alive():
            processar_eventos(time_limit=1)
            thread.join(timeout=0.1)
        if erro:
            raise erro[0]

    def _receber(self, canal, metodo, propriedades, corpo: bytes) -> None:
        """Extrai o `job_id` da mensagem e confirma após o callback."""
        assert self._callback is not None
        try:
            dados = json.loads(corpo)
            if not isinstance(dados, dict):
                raise TypeError("mensagem deve ser um objeto JSON")
            job_id = dados["job_id"]
            if not isinstance(job_id, str) or not job_id.strip():
                raise ValueError("job_id inválido")
        except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
            evento(_logger, "broker.mensagem_invalida", erro=type(exc).__name__)
            canal.basic_nack(delivery_tag=metodo.delivery_tag, requeue=False)
            return

        try:
            self._executar_callback(job_id)
        except Exception:
            if getattr(canal, "is_open", True):
                canal.basic_nack(delivery_tag=metodo.delivery_tag, requeue=True)
            raise
        canal.basic_ack(delivery_tag=metodo.delivery_tag)

    def fechar(self) -> None:
        """Fecha canal e conexão de forma idempotente."""
        for recurso in (self._canal, self._conexao):
            if recurso is not None and getattr(recurso, "is_open", False):
                try:
                    getattr(recurso, "close")()
                except pika.exceptions.AMQPError:
                    pass
        self._canal = None
        self._conexao = None
        self._confirmacoes_habilitadas = False
