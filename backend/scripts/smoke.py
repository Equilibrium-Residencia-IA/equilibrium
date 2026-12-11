"""Smoke test de integração da trilha B: Postgres + Chroma + RabbitMQ + worker.

Fluxo: cria usuário/diário, grava Momentos (embeddings reais), pede um relatório,
publica a mensagem no broker e processa o job, conferindo contagens/cobertura.

Rode a partir da raiz:
    PYTHONPATH=backend/src .venv/bin/python backend/scripts/smoke.py
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas.broker.rabbitmq import BrokerRabbitMQ  # noqa: E402
from equilibrium.bordas.broker.worker import processar_job, publicar_pendentes  # noqa: E402
from equilibrium.bordas.chroma.momentos import MomentoRepoChroma  # noqa: E402
from equilibrium.bordas.db import conectar  # noqa: E402
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres  # noqa: E402
from equilibrium.dominio import tipos as t  # noqa: E402

INICIO = date(2026, 12, 1)
FIM = date(2026, 12, 31)


def _emocao(rotulo: str, score: float = 0.9) -> dict:
    return {"rotulo": rotulo, "grupo": rotulo, "score": score, "origem": "classificada"}


def main() -> None:
    # 1. usuário + diário (limpos no fim)
    usuario_id: str
    diario_id: str
    with conectar() as c:
        usuario_id = str(
            c.execute(
                "INSERT INTO usuarios (emissor_identidade, id_externo)"
                " VALUES ('dev', %s) RETURNING id",
                (f"smoke-{uuid4().hex}",),
            ).fetchone()[0]
        )
        diario_id = str(
            c.execute(
                "INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id",
                (usuario_id,),
            ).fetchone()[0]
        )

    momento_repo = MomentoRepoChroma()
    job_repo = JobRepoPostgres()
    broker = BrokerRabbitMQ()
    momento_ids: list[str] = []

    try:
        # 2. Momentos (um com conflito, um de lazer)
        dados = [
            ("Discutiu com o chefe sobre um prazo", "trabalho_estudos", True, "anger"),
            ("Jantou com amigos e se sentiu acolhido", "relacoes", False, "joy"),
        ]
        for resumo, categoria, conflito, rotulo in dados:
            momento_id = f"smoke-mom-{uuid4().hex}"
            momento_ids.append(momento_id)
            momento_repo.criar(
                t.Momento(
                    id=momento_id,
                    diario_id=diario_id,
                    revisao=1,
                    resumo=resumo,
                    trecho_original=resumo,
                    categoria=categoria,
                    envolve_conflito=conflito,
                    data_do_acontecimento=date(2026, 12, 9),
                    data_do_registro=date(2026, 12, 10),
                    dia_ordinal=date(2026, 12, 9).toordinal(),
                    estado_classificacao="classificada",
                    emocoes=[_emocao(rotulo)],
                )
            )

        # 3. pedido de relatório + publicação + processamento
        relatorio = job_repo.criar(diario_id, INICIO, FIM, sintese=False)
        publicar_pendentes(job_repo, broker)
        processar_job(job_repo, momento_repo, relatorio.job_id)

        # 4. conferência
        resultado = job_repo.consultar(diario_id, relatorio.id)
        assert resultado is not None, "relatório não encontrado"
        assert resultado.estado == "concluido", f"estado inesperado: {resultado.estado}"
        assert resultado.contagens["total"] == 2, resultado.contagens
        assert resultado.contagens["conflitos"] == 1, resultado.contagens
        assert resultado.contagens["categorias"] == {
            "trabalho_estudos": 1,
            "relacoes": 1,
        }, resultado.contagens
        assert resultado.contagens["rotulos"] == {"anger": 1, "joy": 1}, resultado.contagens
        assert resultado.cobertura["classificada"] == 2, resultado.cobertura

        print("contagens:", resultado.contagens)
        print("cobertura:", resultado.cobertura)
        print("SMOKE OK — relatorio_id =", relatorio.id)
    finally:
        # limpeza (best effort): Chroma não tem cascade; remove os Momentos antes do usuário.
        for momento_id in momento_ids:
            try:
                momento_repo.excluir(diario_id, momento_id, 1)
            except Exception:
                pass
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id = %s", (usuario_id,))


if __name__ == "__main__":
    main()
