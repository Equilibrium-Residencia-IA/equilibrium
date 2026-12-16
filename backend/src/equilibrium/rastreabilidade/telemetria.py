"""Telemetria OpenTelemetry sem conteúdo (Adendo B, camada 3).

Um span por fase do turno e por etapa do job. Só entram atributos de uma **lista permitida**, com valores escalares
curtos e sem espaços (IDs opacos, enums, números). Texto livre, argumentos e resultados de ferramentas, prompts,
coordenadas, scores de triagem, e-mails e tokens nunca são atributos: o que não está na lista é descartado em
silêncio. Exceções não registram mensagem (poderia conter conteúdo); o span só leva o nome da classe.

Sem provedor configurado a API do OpenTelemetry é um no-op, então o custo é desprezível. `configurar()` liga o SDK
com exportação OTLP só se `OTEL_EXPORTER_OTLP_ENDPOINT` estiver definido.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

PREFIXO = "eq."
ATRIBUTOS_PERMITIDOS = frozenset({
    "request_id", "turno_id", "job_id", "conversa_id", "fase", "ferramenta", "decisao", "status", "tentativa",
    "latencia_ms", "tokens_entrada", "tokens_saida", "manifest_hash", "politica_versao", "codigo", "estado",
    "efeitos", "desfecho", "attempt_id",
})
# Valores textuais: sem espaço, acento nem pontuação de frase; cabe um id, um enum ou um hash.
_SEGURO = re.compile(r"^[A-Za-z0-9_.:/\-]{1,80}$")
_PROPAGADOR = TraceContextTextMapPropagator()
_provedor = None  # só para testes: provedor injetado; None usa o global do OpenTelemetry


def _tracer() -> trace.Tracer:
    return (_provedor or trace.get_tracer_provider()).get_tracer("equilibrium")


def usar_provedor(provedor) -> None:
    """Injeta um `TracerProvider` (testes). `None` volta ao global."""
    global _provedor
    _provedor = provedor


def limpar(atributos: dict) -> dict:
    """Mantém só chaves permitidas com valor escalar seguro; devolve as chaves já com o prefixo `eq.`."""
    saida = {}
    for chave, valor in atributos.items():
        if chave not in ATRIBUTOS_PERMITIDOS or valor is None:
            continue
        if isinstance(valor, bool) or isinstance(valor, (int, float)):
            saida[PREFIXO + chave] = valor
        elif isinstance(valor, str) and _SEGURO.match(valor):
            saida[PREFIXO + chave] = valor
    return saida


class _Fase:
    def __init__(self, span: trace.Span):
        self._span = span

    def set(self, chave: str, valor) -> None:
        for k, v in limpar({chave: valor}).items():
            self._span.set_attribute(k, v)


@contextmanager
def fase(nome: str, **atributos) -> Iterator[_Fase]:
    """Abre um span `eq.<nome>` com atributos filtrados e latência. Exceção vira `status=erro` sem mensagem."""
    inicio = time.perf_counter()
    with _tracer().start_as_current_span(PREFIXO + nome, attributes=limpar({"fase": nome, **atributos}),
                                         record_exception=False, set_status_on_exception=False) as span:
        sp = _Fase(span)
        try:
            yield sp
        except BaseException as erro:
            sp.set("status", "erro")
            sp.set("codigo", type(erro).__name__)
            raise
        else:
            if "eq.status" not in (getattr(span, "attributes", None) or {}):
                sp.set("status", "ok")
        finally:
            sp.set("latencia_ms", round((time.perf_counter() - inicio) * 1000, 3))


def traceparent_atual() -> str | None:
    """Cabeçalho W3C `traceparent` do span corrente, para viajar pela outbox até o worker (sem conteúdo)."""
    portador: dict[str, str] = {}
    _PROPAGADOR.inject(portador)
    return portador.get("traceparent")


@contextmanager
def continuar(traceparent: str | None) -> Iterator[None]:
    """Faz os spans seguintes serem filhos do trace do pedido original, quando o `traceparent` é válido."""
    if not traceparent or not re.fullmatch(r"[0-9a-f]{2}-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}", traceparent):
        yield
        return
    contexto = _PROPAGADOR.extract({"traceparent": traceparent})
    token = otel_context.attach(contexto)
    try:
        yield
    finally:
        otel_context.detach(token)


def configurar() -> bool:
    """Liga o SDK com exportação OTLP quando `OTEL_EXPORTER_OTLP_ENDPOINT` existe. Devolve se ligou."""
    if not os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return False
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provedor = TracerProvider(resource=Resource.create({"service.name": os.getenv("SERVICO", "equilibrium")}))
    provedor.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provedor)
    return True
