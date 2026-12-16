"""Worker de relatórios: publica a outbox e processa os jobs (§5).

O worker lê a projeção autorizada de Momentos, agrega contagens e cobertura e
grava o resultado condicionado ao token da tentativa.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from equilibrium.bordas import logs
from equilibrium.bordas.erros import Conflito
from equilibrium.bordas.logs import configurar_logger, evento
from equilibrium.dominio import tipos as t
from equilibrium.rastreabilidade import manifesto, telemetria


_log = configurar_logger(__name__)


def publicar_pendentes(job_repo, broker) -> int:
    """Publica as mensagens pendentes da outbox e as marca como enviadas.

    Falha de publicação mantém a mensagem pendente para nova tentativa.
    """
    publicados = 0
    for job_id in job_repo.obter_outbox_pendente():
        try:
            broker.publicar(job_id)
        except Exception:
            continue
        job_repo.marcar_enviada(job_id)
        publicados += 1
    return publicados


# Quantas vezes o worker relê o período quando o diário muda durante a leitura.
TENTATIVAS_LEITURA = 3


class LeituraInconsistente(Exception):
    """O diário mudou durante todas as tentativas de leitura: nada é publicado."""


def _transitoria(erro: BaseException) -> bool:
    """Falha que pode passar sozinha (rede, banco ou Chroma fora, leitura instável). O resto é permanente."""
    if isinstance(erro, (LeituraInconsistente, OSError, TimeoutError)):
        return True
    return type(erro).__module__.split(".")[0] in {"psycopg", "chromadb", "pika", "httpx", "httpcore"}


class _Renovador:
    """Renova o prazo da tentativa enquanto o job roda (heartbeat, B5.3)."""

    def __init__(self, job_repo, job_id: str, token: str, intervalo: float) -> None:
        self._parar = threading.Event()
        self.perdeu = False
        self._fio = threading.Thread(target=self._rodar, args=(job_repo, job_id, token, intervalo), daemon=True)

    def _rodar(self, job_repo, job_id, token, intervalo) -> None:
        while not self._parar.wait(intervalo):
            try:
                if not job_repo.renovar(job_id, token):
                    self.perdeu = True
                    return
            except Exception:  # noqa: BLE001 - uma renovação perdida é tentada de novo no próximo intervalo
                continue

    def __enter__(self) -> "_Renovador":
        self._fio.start()
        return self

    def __exit__(self, *_exc) -> None:
        self._parar.set()
        self._fio.join(timeout=5)


def processar_job(
    job_repo,
    momento_repo,
    job_id: str,
    gerar_observacoes: Callable[[dict, dict], str] | None = None,
    acoes=None,
    heartbeat_s: float | None = None,
) -> str:
    """Processa um job de relatório já entregue pelo broker e devolve o desfecho para o consumidor.

    Desfechos: `concluido`, `falhou`, `adiado` (falha transitória, volta com backoff), `perdido` (a concessão
    mudou de dono no meio: a outra tentativa responde), `vigente` (há outra tentativa em curso: o consumidor deve
    devolver a mensagem com atraso) e `terminal` (job inexistente ou já encerrado: só confirmar).

    Com `acoes` (AcaoRepo), aplica o protocolo de leitura consistente da §5. Com `heartbeat_s`, renova o prazo
    da tentativa enquanto o job roda. O `request_id`/`trace_id` do pedido original voltam aos logs.
    """
    token = job_repo.reivindicar(job_id)
    if token is None:
        atual = job_repo.obter_job(job_id)
        return "terminal" if atual is None or atual.get("estado") in ("concluido", "falhou") else "vigente"

    job = job_repo.obter_job(job_id)
    if job is None:
        return "terminal"

    correlacao = job.get("correlacao") or {}
    antes = logs.correlacao_atual()
    logs.definir_correlacao(correlacao.get("request_id"), correlacao.get("trace_id"))
    attempt_id = f"{job_id}:{job.get('tentativas') or token[:8]}"
    try:
        evento(_log, "worker.job_iniciado", job_id=job_id, attempt_id=attempt_id)
        # O span do job é filho do trace do POST (traceparent guardado na outbox). Só ids, enums e números.
        with telemetria.continuar(correlacao.get("traceparent")), \
                telemetria.fase("job", job_id=job_id, attempt_id=attempt_id, tentativa=job.get("tentativas"),
                                manifest_hash=manifesto.do_processo()["manifest_hash"],
                                request_id=correlacao.get("request_id")) as span:
            with _Renovador(job_repo, job_id, token, heartbeat_s) if heartbeat_s else contextlib.nullcontext():
                desfecho = _executar(job_repo, momento_repo, job, job_id, token, gerar_observacoes, acoes)
            span.set("desfecho", desfecho)
        evento(_log, "worker.job_encerrado", job_id=job_id, attempt_id=attempt_id, desfecho=desfecho)
        return desfecho
    finally:
        logs.definir_correlacao(*antes)


def _executar(job_repo, momento_repo, job, job_id, token, gerar_observacoes, acoes) -> str:
    try:
        with telemetria.fase("leitura"):
            momentos, revisao = _ler(momento_repo, acoes, job)
        with telemetria.fase("agregacao") as sp:
            contagens, cobertura = _agregar(momentos)
            sp.set("efeitos", contagens["total"])
        with telemetria.fase("sintese") as sp:
            observacoes, estado_sintese = _sintese(job, contagens, gerar_observacoes)
            sp.set("estado", estado_sintese or "nao_pedida")
        relatorio = t.Relatorio(
            id=job.get("relatorio_id") or job_id,
            job_id=job_id,
            diario_id=job["diario_id"],
            periodo_inicio=job["inicio"],
            periodo_fim=job["fim"],
            estado="concluido",
            revisao_diario=revisao,
            contagens=contagens,
            cobertura=cobertura,
            estado_sintese=estado_sintese,
            observacoes=observacoes,
            gerado_em=datetime.now(timezone.utc).isoformat(),
        )
        with telemetria.fase("conclusao"):
            job_repo.concluir(job_id, token, relatorio)
        return "concluido"
    except Conflito:
        return "perdido"  # perdeu a concessão: o token vigente é de outra tentativa
    except Exception as erro:  # noqa: BLE001
        transitoria = _transitoria(erro)
        codigo = "leitura_inconsistente" if isinstance(erro, LeituraInconsistente) else (
            "indisponibilidade_temporaria" if transitoria else "erro_interno")
        try:
            if transitoria and hasattr(job_repo, "adiar"):
                return job_repo.adiar(job_id, token, codigo)
            job_repo.falhar(job_id, token, codigo)
            return "falhou"
        except Conflito:
            return "perdido"  # o lease também já foi perdido ao registrar a falha


def _ler(momento_repo, acoes, job: dict) -> tuple[list[dict], int | None]:
    """Momentos do período numa revisão estável do diário (ou sem protocolo, se `acoes` ausente)."""
    if acoes is None:
        return _coletar_momentos(momento_repo, job), None
    for _ in range(TENTATIVAS_LEITURA):
        antes = acoes.estado_diario(job["diario_id"])
        momentos = _coletar_momentos(momento_repo, job)
        depois = acoes.estado_diario(job["diario_id"])
        if antes == depois:
            visiveis = [m for m in momentos if m.get("id") not in antes.pendentes]
            return visiveis, antes.revisao
    raise LeituraInconsistente(job["diario_id"])


def _coletar_momentos(momento_repo, job: dict) -> list[dict]:
    """Pagina a projeção do período até esgotar o cursor."""
    momentos: list[dict] = []
    cursor: str | None = None
    while True:
        pagina = momento_repo.projecao_worker(
            job["diario_id"], job["inicio"], job["fim"], cursor
        )
        momentos.extend(pagina.itens)
        cursor = pagina.proximo_cursor
        if not cursor:
            return momentos


def _sintese(
    job: dict,
    contagens: dict,
    gerar_observacoes: Callable[[dict, dict], str] | None,
) -> tuple[str | None, str | None]:
    """Gera a síntese opcional; qualquer ausência ou falha é sinalizada."""
    if not job["sintese"]:
        return None, None
    if gerar_observacoes is None:
        return None, "indisponivel"
    try:
        return gerar_observacoes(contagens, job), "concluida"
    except Exception:
        return None, "indisponivel"


def _agregar(momentos: list[dict]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Conta Momentos por categoria/rótulo e a cobertura da classificação.

    Momentos sem dia do acontecimento ficam fora das contagens do intervalo e
    um mesmo Momento pode somar em mais de um rótulo.
    """
    contagens: dict[str, Any] = {
        "total": 0,
        "categorias": {},
        "conflitos": 0,
        "rotulos": {},
    }
    cobertura: dict[str, int] = {
        "total": 0,
        "classificada": 0,
        "sem_rotulo": 0,
        "indisponivel": 0,
    }

    for momento in momentos:
        if momento.get("data_do_acontecimento") is None:
            continue
        contagens["total"] += 1
        cobertura["total"] += 1

        categoria = momento.get("categoria")
        if categoria is not None:
            contagens["categorias"][categoria] = contagens["categorias"].get(categoria, 0) + 1
        if momento.get("envolve_conflito"):
            contagens["conflitos"] += 1
        for emocao in momento.get("emocoes") or []:
            rotulo = emocao.get("rotulo")
            if rotulo is not None:
                contagens["rotulos"][rotulo] = contagens["rotulos"].get(rotulo, 0) + 1

        estado = momento.get("estado_classificacao")
        if estado in cobertura:
            cobertura[estado] += 1

    return contagens, cobertura
