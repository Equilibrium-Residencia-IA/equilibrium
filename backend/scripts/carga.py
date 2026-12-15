"""Script de carga multiusuário em processo com validação de isolamento entre diários."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
import json
import math
import sys
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.dominio import tipos as t
from equilibrium.bordas.broker.rabbitmq import BrokerRabbitMQ
from equilibrium.bordas.broker.worker import processar_job
from equilibrium.bordas.db import conectar
from equilibrium.bordas.identidade import emitir_token
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.bordas.postgres.momentos import MomentoRepoPostgres
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres

EMISSOR = "dev"


def calcular_percentis(amostras_ms: list[float]) -> dict[str, float | int]:
    """Calcula p50 e p95 (em ms) usando interpolação linear sobre amostras ordenadas."""
    if not amostras_ms:
        return {"count": 0, "p50_ms": 0.0, "p95_ms": 0.0}
    ordenadas = sorted(amostras_ms)

    def _percentil(p: float) -> float:
        if len(ordenadas) == 1:
            return round(ordenadas[0], 3)
        pos = (len(ordenadas) - 1) * p
        base = math.floor(pos)
        resto = pos - base
        if base + 1 < len(ordenadas):
            val = ordenadas[base] + resto * (ordenadas[base + 1] - ordenadas[base])
        else:
            val = ordenadas[base]
        return round(val, 3)

    return {
        "count": len(ordenadas),
        "p50_ms": _percentil(0.50),
        "p95_ms": _percentil(0.95),
    }


def verificar_isolamento(
    criados_por_conta: dict[str, set[str]],
    visiveis_por_conta: dict[str, set[str]],
    recurso: str,
) -> list[str]:
    """Verifica se cada conta vê apenas seus próprios recursos e nenhum de outras contas."""
    violacoes: list[str] = []
    todos_criados = {
        item_id: dono for dono, itens in criados_por_conta.items() for item_id in itens
    }
    for conta, visiveis in visiveis_por_conta.items():
        esperados = criados_por_conta.get(conta, set())
        faltantes = esperados - visiveis
        if faltantes:
            violacoes.append(
                f"{recurso}: conta {conta} não viu seus próprios itens: {sorted(faltantes)}"
            )
        for item_id in visiveis:
            dono = todos_criados.get(item_id)
            if dono is not None and dono != conta:
                violacoes.append(
                    f"{recurso}: vazamento! conta {conta} viu item {item_id} de {dono}"
                )
    return violacoes


def _provisionar_conta(id_externo: str) -> tuple[str, str]:
    """Cria usuário e diário sintéticos e retorna `(usuario_id, token)`."""
    with conectar() as conexao:
        with conexao.cursor() as cur:
            cur.execute(
                "INSERT INTO usuarios (emissor_identidade, id_externo)"
                " VALUES (%s, %s) RETURNING id",
                (EMISSOR, id_externo),
            )
            usuario_id = str(cur.fetchone()[0])
            cur.execute(
                "INSERT INTO diarios (usuario_id) VALUES (%s) ON CONFLICT (usuario_id) DO NOTHING",
                (usuario_id,),
            )
    return usuario_id, emitir_token(usuario_id)


def _limpar_contas_sinteticas() -> None:
    """Remove usuários sintéticos de carga (cascateia para diários e dados)."""
    with conectar() as conexao:
        with conexao.cursor() as cur:
            cur.execute("DELETE FROM usuarios WHERE id_externo LIKE 'carga-%'")


def _pico_conexoes_pg() -> int:
    """Consulta o total atual de conexões no banco corrente em `pg_stat_activity`."""
    with conectar() as conexao:
        with conexao.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
            )
            return int(cur.fetchone()[0])


def _executar_conta(
    indice: int,
    rodadas: int,
    app,
    job_repo: JobRepoPostgres,
    momento_repo: MomentoRepoPostgres,
    acao_repo: AcaoRepoPostgres,
    broker: BrokerRabbitMQ,
    latencias: dict[str, list[float]],
    lock: threading.Lock,
) -> dict[str, object]:
    """Executa o fluxo completo para uma conta sintética."""
    id_externo = f"carga-{uuid.uuid4().hex[:8]}-{indice}"
    usuario_id, token = _provisionar_conta(id_externo)
    headers = {"Authorization": f"Bearer {token}"}
    momentos_criados: set[str] = set()
    relatorios_criados: set[str] = set()
    erros: list[str] = []

    def _registrar(op: str, inicio: float) -> None:
        ms = (time.perf_counter() - inicio) * 1000.0
        with lock:
            latencias.setdefault(op, []).append(ms)

    with TestClient(app) as client:
        for rodada in range(rodadas):
            t0 = time.perf_counter()
            resp = client.get("/v1/chat/ativo", headers=headers)
            _registrar("criar_conversa", t0)
            if resp.status_code not in (200, 201):
                erros.append(f"{id_externo} criar_conversa={resp.status_code}")
                continue
            dados_conv = resp.json()
            alvo = dados_conv.get("conversa") or dados_conv
            repo_chat = ChatRepoPostgres()
            conversa_id = alvo.get("conversa_id") or alvo.get("id") or (
                repo_chat.obter_ativa(usuario_id) or repo_chat.substituir(usuario_id, None, False)
            ).id

            t0 = time.perf_counter()
            resp = client.post(
                f"/v1/chats/{conversa_id}/turnos",
                headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
                json={"mensagem": f"Registro sintético {rodada}"},
            )
            _registrar("executar_turno", t0)
            if resp.status_code != 200:
                erros.append(f"{id_externo} executar_turno={resp.status_code}")

            t0 = time.perf_counter()
            mom_id = str(uuid.uuid4())
            diario_id_conta = client.get("/v1/me", headers=headers).json()["diario_id"]
            momento_repo.criar(
                t.Momento(
                    mom_id,
                    diario_id_conta,
                    1,
                    f"Momento de carga {id_externo} #{rodada}",
                    f"Trecho de carga {id_externo} #{rodada}",
                    "outro",
                    False,
                    None,
                    date.today(),
                    rodada,
                    "sem_rotulo",
                )
            )
            _registrar("criar_momento", t0)
            momentos_criados.add(mom_id)

        t0 = time.perf_counter()
        resp = client.get("/v1/momentos", headers=headers)
        _registrar("listar_momentos", t0)
        momentos_visiveis: set[str] = set()
        if resp.status_code == 200:
            itens = resp.json().get("itens", resp.json().get("momentos", []))
            momentos_visiveis = {str(m["id"]) for m in itens}
        else:
            erros.append(f"{id_externo} listar_momentos={resp.status_code}")

        hoje = date.today().isoformat()
        t0 = time.perf_counter()
        resp = client.post(
            "/v1/relatorios",
            headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
            json={"inicio": hoje, "fim": hoje},
        )
        _registrar("solicitar_relatorio", t0)
        if resp.status_code in (200, 202):
            dados_rel = resp.json()
            relatorio_id = str(dados_rel.get("relatorio_id") or dados_rel.get("id"))
            job_id = dados_rel.get("job_id")
            if not job_id:
                with conectar() as conn:
                    job_id = str(
                        conn.execute(
                            "SELECT id FROM jobs_relatorio WHERE relatorio_id = %s",
                            (relatorio_id,),
                        ).fetchone()[0]
                    )
            relatorios_criados.add(relatorio_id)
            try:
                broker.publicar(job_id)
            except Exception:
                # RabbitMQ pode não estar ativo em todos os ambientes; processa direto.
                pass
            t0 = time.perf_counter()
            processar_job(
                job_repo,
                momento_repo,
                job_id,
                gerar_observacoes=lambda _j, _c: "Síntese sintética de carga.",
                acoes=acao_repo,
            )
            _registrar("processar_relatorio", t0)
        else:
            erros.append(f"{id_externo} solicitar_relatorio={resp.status_code}")

        t0 = time.perf_counter()
        resp = client.get("/v1/relatorios", headers=headers)
        _registrar("listar_relatorios", t0)
        relatorios_visiveis: set[str] = set()
        if resp.status_code == 200:
            itens = resp.json().get("itens", resp.json().get("relatorios", []))
            relatorios_visiveis = {str(r["id"]) for r in itens}
        else:
            erros.append(f"{id_externo} listar_relatorios={resp.status_code}")

    return {
        "conta": usuario_id,
        "momentos_criados": momentos_criados,
        "momentos_visiveis": momentos_visiveis,
        "relatorios_criados": relatorios_criados,
        "relatorios_visiveis": relatorios_visiveis,
        "erros": erros,
    }


def executar_carga(contas: int, rodadas: int, concorrencia: int) -> tuple[dict, int]:
    """Executa a carga multiusuário e retorna `(resumo_json, exit_code)`."""
    chat_repo = ChatRepoPostgres()
    momento_repo = MomentoRepoPostgres()
    acao_repo = AcaoRepoPostgres()
    job_repo = JobRepoPostgres()
    broker = BrokerRabbitMQ()
    app = criar_app(
        repo=chat_repo,
        momento_repo=momento_repo,
        job_repo=job_repo,
        acao_repo=acao_repo,
    )

    latencias: dict[str, list[float]] = {}
    lock = threading.Lock()
    pico_conexoes = 0
    resultados: list[dict[str, object]] = []

    try:
        pico_conexoes = max(pico_conexoes, _pico_conexoes_pg())
        with ThreadPoolExecutor(max_workers=concorrencia) as pool:
            futuros = [
                pool.submit(
                    _executar_conta,
                    i,
                    rodadas,
                    app,
                    job_repo,
                    momento_repo,
                    acao_repo,
                    broker,
                    latencias,
                    lock,
                )
                for i in range(contas)
            ]
            for fut in as_completed(futuros):
                resultados.append(fut.result())
                pico_conexoes = max(pico_conexoes, _pico_conexoes_pg())
    finally:
        _limpar_contas_sinteticas()

    erros = [e for r in resultados for e in r["erros"]]
    violacoes = verificar_isolamento(
        {str(r["conta"]): r["momentos_criados"] for r in resultados},
        {str(r["conta"]): r["momentos_visiveis"] for r in resultados},
        "momentos",
    )
    violacoes.extend(
        verificar_isolamento(
            {str(r["conta"]): r["relatorios_criados"] for r in resultados},
            {str(r["conta"]): r["relatorios_visiveis"] for r in resultados},
            "relatorios",
        )
    )

    resumo = {
        "contas": contas,
        "rodadas": rodadas,
        "concorrencia": concorrencia,
        "pico_conexoes_pg": pico_conexoes,
        "operacoes": {op: calcular_percentis(vals) for op, vals in sorted(latencias.items())},
        "isolamento_ok": len(violacoes) == 0,
        "violacoes_isolamento": violacoes,
        "erros": erros,
    }
    codigo_saida = 0 if (not erros and not violacoes) else 1
    return resumo, codigo_saida


def main() -> int:
    parser = argparse.ArgumentParser(description="Teste de carga multiusuário Equilibrium")
    parser.add_argument("--contas", type=int, default=6)
    parser.add_argument("--rodadas", type=int, default=3)
    parser.add_argument("--concorrencia", type=int, default=6)
    args = parser.parse_args()

    resumo, codigo = executar_carga(args.contas, args.rodadas, args.concorrencia)
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    return codigo


if __name__ == "__main__":
    sys.exit(main())
