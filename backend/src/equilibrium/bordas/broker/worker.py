"""Worker de relatórios: publica a outbox e processa os jobs (§5).

O worker lê a projeção autorizada de Momentos, agrega contagens e cobertura e
grava o resultado condicionado ao token da tentativa.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date, datetime, timezone
from typing import Any

import psycopg
from psycopg_pool import PoolTimeout

from equilibrium.bordas.erros import Conflito
from equilibrium.bordas.logs import configurar_logger, evento
from equilibrium.dominio import tipos as t

_logger = configurar_logger(__name__)


def _publicar_lote(job_repo, broker, job_ids) -> int:
    """Publica um lote de jobs e marca cada um como enviado; fecha o broker se falhar."""
    publicados = 0
    for job_id in job_ids:
        try:
            broker.publicar(job_id)
        except Exception:
            broker.fechar()
            continue
        job_repo.marcar_enviada(job_id)
        publicados += 1
    return publicados


def publicar_pendentes(job_repo, broker) -> int:
    """Publica as mensagens pendentes da outbox e as marca como enviadas.

    Falha de publicação mantém a mensagem pendente para nova tentativa.
    """
    return _publicar_lote(job_repo, broker, job_repo.obter_outbox_pendente())


# Quantas vezes o worker relê o período quando o diário muda durante a leitura.
TENTATIVAS_LEITURA = 3


class LeituraInconsistente(Exception):
    """O diário mudou durante todas as tentativas de leitura: nada é publicado."""


def processar_job(
    job_repo,
    momento_repo,
    job_id: str,
    gerar_observacoes: Callable[[dict, dict], str | None] | None = None,
    acoes=None,
    perfil_repo=None,
    telemetria: Any = None,
) -> None:
    """Processa um job de relatório já entregue pelo broker.

    Com `acoes` (AcaoRepo), aplica o protocolo de leitura consistente da §5: lê a revisão
    do diário e as pendências antes e depois da listagem; se mudarem, descarta e relê.
    Momentos com ação pendente ou incerta ficam fora das contagens.
    """
    token = job_repo.reivindicar(job_id)
    if token is None:
        return

    job = job_repo.obter_job(job_id)
    if job is None:
        return

    try:
        inicio_worker = time.perf_counter()
        momentos, revisao = _ler(momento_repo, acoes, job)
        contagens, cobertura = _agregar(momentos)
        perfil_textos: list[str] = []
        if perfil_repo is not None and job.get("usuario_id"):
            ativos = perfil_repo.listar(job["usuario_id"], "ativo")
            ativos.sort(
                key=lambda m: (
                    not m.prioritario,
                    m.origem != "onboarding",
                    -(m.atualizado_em or date.min).toordinal(),
                )
            )
            perfil_textos = [m.texto for m in ativos[:10]]
        job_sintese = {
            **job,
            "momentos": [m for m in momentos if m.get("data_do_acontecimento") is not None],
            "perfil": perfil_textos,
        }
        cache = None
        if (
            job["sintese"]
            and contagens["total"] > 0
            and revisao is not None
            and hasattr(job_repo, "buscar_sintese_cache")
        ):
            cache = job_repo.buscar_sintese_cache(
                job["diario_id"], job["inicio"], job["fim"], revisao
            )
        t_sintese = time.perf_counter()
        observacoes, estado_sintese = (
            (cache, "concluida")
            if cache
            else _sintese(job_sintese, contagens, gerar_observacoes)
        )
        latencia_sintese_ms = (time.perf_counter() - t_sintese) * 1000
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
        job_repo.concluir(job_id, token, relatorio)
        if telemetria is not None:
            try:
                telemetria.registrar(
                    servico="worker",
                    tipo="relatorio",
                    duracao_ms=(time.perf_counter() - inicio_worker) * 1000,
                    sucesso=True,
                    dados={
                        "total_momentos": contagens["total"],
                        "dias_com_registro": contagens.get("dias_com_registro", 0),
                        "estado_sintese": estado_sintese,
                        "cache_sintese_hit": bool(cache),
                        "latencia_sintese_ms": latencia_sintese_ms,
                        "tamanho_observacoes_chars": len(observacoes or ""),
                        "revisao_diario": revisao,
                    },
                )
            except Exception:  # noqa: BLE001 - best-effort
                pass
    except Conflito:
        # Perdeu a concessão: o token vigente é de outra tentativa.
        return
    except (psycopg.OperationalError, PoolTimeout, LeituraInconsistente):
        raise
    except Exception:
        if telemetria is not None:
            try:
                telemetria.registrar(
                    servico="worker",
                    tipo="relatorio",
                    duracao_ms=(time.perf_counter() - inicio_worker) * 1000,
                    sucesso=False,
                    codigo_erro="erro_interno",
                )
            except Exception:  # noqa: BLE001 - best-effort
                pass
        try:
            job_repo.falhar(job_id, token, "erro_interno")
        except Conflito:
            # O lease também já foi perdido ao registrar a falha.
            return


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
    gerar_observacoes: Callable[[dict, dict], str | None] | None,
) -> tuple[str | None, str | None]:
    """Gera a síntese opcional; qualquer ausência ou falha é sinalizada."""
    if not job["sintese"]:
        return None, None
    if contagens["total"] == 0:
        return "O relatório não encontrou Momentos com data do acontecimento no período.", "concluida"
    if gerar_observacoes is None:
        return None, "indisponivel"
    try:
        texto = (gerar_observacoes(contagens, job) or "").strip()
        if texto:
            return texto, "concluida"
    except Exception as erro:
        evento(_logger, "worker.sintese_falhou", tipo_erro=type(erro).__name__)
    return None, "indisponivel"


def _agregar(momentos: list[dict]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Conta Momentos por categoria/rótulo e a cobertura da classificação.

    Momentos sem dia do acontecimento ficam fora das contagens do intervalo e
    um mesmo Momento pode somar em mais de um rótulo.
    """
    dias_semana = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")
    contagens: dict[str, Any] = {
        "total": 0,
        "dias_com_registro": 0,
        "categorias": {},
        "conflitos": 0,
        "rotulos": {},
        "por_semana": {},
        "por_dia_semana": {},
        "emocoes_por_categoria": {},
        "conflitos_por_categoria": {},
    }
    cobertura: dict[str, int] = {
        "total": 0,
        "classificada": 0,
        "sem_rotulo": 0,
        "indisponivel": 0,
    }
    datas_distintas: set[date] = set()
    por_semana_raw: dict[str, dict[str, Any]] = {}
    por_dia_semana_raw: dict[str, int] = {dia: 0 for dia in dias_semana}

    for momento in momentos:
        raw_data = momento.get("data_do_acontecimento")
        if raw_data is None:
            continue
        data_acont = (
            raw_data if isinstance(raw_data, date) else date.fromisoformat(str(raw_data))
        )
        datas_distintas.add(data_acont)
        contagens["total"] += 1
        cobertura["total"] += 1

        iso_ano, iso_semana, iso_dia = data_acont.isocalendar()
        chave_semana = f"{iso_ano}-W{iso_semana:02d}"
        semana = por_semana_raw.setdefault(
            chave_semana, {"total": 0, "conflitos": 0, "rotulos": {}}
        )
        semana["total"] += 1
        chave_dia = dias_semana[iso_dia - 1]
        por_dia_semana_raw[chave_dia] += 1

        categoria = momento.get("categoria")
        if categoria is not None:
            contagens["categorias"][categoria] = contagens["categorias"].get(categoria, 0) + 1
        if momento.get("envolve_conflito"):
            contagens["conflitos"] += 1
            semana["conflitos"] += 1
            if categoria is not None:
                contagens["conflitos_por_categoria"][categoria] = (
                    contagens["conflitos_por_categoria"].get(categoria, 0) + 1
                )
        for emocao in momento.get("emocoes") or []:
            rotulo = emocao.get("rotulo")
            if rotulo is not None:
                contagens["rotulos"][rotulo] = contagens["rotulos"].get(rotulo, 0) + 1
                semana["rotulos"][rotulo] = semana["rotulos"].get(rotulo, 0) + 1
                if categoria is not None:
                    emocoes_cat = contagens["emocoes_por_categoria"].setdefault(categoria, {})
                    emocoes_cat[rotulo] = emocoes_cat.get(rotulo, 0) + 1

        estado = momento.get("estado_classificacao")
        if estado in cobertura:
            cobertura[estado] += 1

    contagens["dias_com_registro"] = len(datas_distintas)
    contagens["por_semana"] = {k: por_semana_raw[k] for k in sorted(por_semana_raw)}
    contagens["por_dia_semana"] = {
        dia: total for dia, total in por_dia_semana_raw.items() if total > 0
    }
    return contagens, cobertura
