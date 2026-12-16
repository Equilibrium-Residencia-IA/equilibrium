"""Exporta e sumariza eventos técnicos de `telemetria_eventos` (sem PII)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas.db import conectar  # noqa: E402


def _percentil(valores: list[float], p: float) -> float:
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    idx = min(len(ordenados) - 1, max(0, int(round((p / 100.0) * (len(ordenados) - 1)))))
    return ordenados[idx]


def carregar_eventos(ultimas_horas: float | None = None, tipo: str | None = None) -> list[dict[str, Any]]:
    condicoes: list[str] = []
    params: list[Any] = []
    if ultimas_horas is not None:
        condicoes.append("criado_em >= now() - (%s * interval '1 hour')")
        params.append(ultimas_horas)
    if tipo:
        condicoes.append("tipo = %s")
        params.append(tipo)
    where = f"WHERE {' AND '.join(condicoes)}" if condicoes else ""
    sql = (
        "SELECT id, criado_em, servico, tipo, request_id, duracao_ms, sucesso, codigo_erro, dados"
        f" FROM telemetria_eventos {where} ORDER BY criado_em DESC"
    )
    with conectar() as conexao, conexao.cursor(row_factory=dict_row) as cur:
        return list(cur.execute(sql, params).fetchall())


def resumir_eventos(eventos: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(eventos)
    sucessos = sum(1 for e in eventos if e.get("sucesso"))
    latencias = [float(e["duracao_ms"]) for e in eventos if e.get("duracao_ms") is not None]
    modelos: Counter[str] = Counter()
    fallbacks = 0
    tokens_in = tokens_out = tokens_tot = 0
    travas = 0
    registrar_momento_qtd = 0
    cache_hits = 0
    relatorios = 0

    for e in eventos:
        dados = e.get("dados") or {}
        if dados.get("modelo_usado"):
            modelos[str(dados["modelo_usado"])] += 1
        if dados.get("usou_fallback"):
            fallbacks += 1
        tokens_in += int(dados.get("tokens_entrada") or 0)
        tokens_out += int(dados.get("tokens_saida") or 0)
        tokens_tot += int(dados.get("tokens_total") or 0)
        if dados.get("trava_checkin_acionada"):
            travas += 1
        if "registrar_momento" in (dados.get("ferramentas_chamadas") or []):
            registrar_momento_qtd += 1
        if e.get("tipo") == "relatorio":
            relatorios += 1
            if dados.get("cache_sintese_hit"):
                cache_hits += 1

    return {
        "total": total,
        "taxa_sucesso": (sucessos / total) if total else 0.0,
        "latencia_p50_ms": round(_percentil(latencias, 50), 2),
        "latencia_p95_ms": round(_percentil(latencias, 95), 2),
        "modelos": dict(modelos),
        "taxa_fallback": (fallbacks / total) if total else 0.0,
        "tokens": {"entrada": tokens_in, "saida": tokens_out, "total": tokens_tot},
        "trava_checkin_acionada": travas,
        "registrar_momento_chamado": registrar_momento_qtd,
        "cache_sintese_hit": cache_hits,
        "relatorios_total": relatorios,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Exporta e resume eventos de telemetria")
    parser.add_argument("--ultimas-horas", type=float, default=None)
    parser.add_argument("--tipo", type=str, default=None)
    parser.add_argument("--csv", dest="csv_path", type=str, default=None)
    parser.add_argument("--json", dest="json_path", type=str, default=None)
    args = parser.parse_args()

    eventos = carregar_eventos(ultimas_horas=args.ultimas_horas, tipo=args.tipo)
    if args.csv_path:
        with open(args.csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["id", "criado_em", "servico", "tipo", "request_id", "duracao_ms", "sucesso", "codigo_erro", "dados"],
            )
            writer.writeheader()
            for e in eventos:
                linha = dict(e)
                linha["criado_em"] = str(linha.get("criado_em") or "")
                linha["dados"] = json.dumps(linha.get("dados") or {}, ensure_ascii=False, default=str)
                writer.writerow(linha)
    if args.json_path:
        with open(args.json_path, "w", encoding="utf-8") as f:
            json.dump(eventos, f, ensure_ascii=False, indent=2, default=str)

    print(json.dumps(resumir_eventos(eventos), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
