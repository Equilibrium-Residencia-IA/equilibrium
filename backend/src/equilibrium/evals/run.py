"""Runner de avaliação reproduzível (2.B, camada 4): `python -m equilibrium.evals.run --suite turno --providers fake`.

Modo `fake`: modelo, JEV, classificador, Places e repositórios falsos e determinísticos; guardrails reais.
Compara decisões e efeitos, não frases (§4). Cada execução grava `run_report.json` com o manifesto, o
hash do dataset, o resultado por cenário, as métricas e as diferenças contra a linha de base.

Códigos de saída: 0 conforme; 1 regressão de decisão; 2 erro de execução ou sem baseline;
3 decisões iguais, mas o manifesto de comportamento mudou (prompt, política, modelo...): revise e
rode de novo com `--aceitar-manifesto` (ou `--atualizar-baseline`). Sem conteúdo pessoal em nenhum arquivo.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

from equilibrium.rastreabilidade import manifesto as manifesto_mod
from equilibrium.rastreabilidade.versoes import sha256_texto

PASTA = Path(__file__).resolve().parent
SUITES = {"turno": PASTA / "cenarios" / "turno_v1.json"}
BASELINES = PASTA / "baselines"
PROVIDERS = ("fake", "live-sintetico")


def _carregar(suite: str) -> tuple[dict, str]:
    if suite not in SUITES:
        raise SystemExit(f"suíte desconhecida: {suite!r} (disponíveis: {', '.join(SUITES)})")
    texto = SUITES[suite].read_text(encoding="utf-8")
    return json.loads(texto), sha256_texto(texto)


def _roteiro(itens: list) -> list:
    """JSON → roteiro do modelo falso: texto ou lista de (ferramenta, argumentos)."""
    return [i if isinstance(i, str) else [(nome, args) for nome, args in i] for i in itens]


def _executar_cenario(cenario: dict, hoje: date) -> dict:
    from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
    from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
    from equilibrium.dominio import fakes
    from equilibrium.dominio import tipos as t

    chat = fakes.FakeChatRepo()
    chat.data_local = hoje
    perfil = fakes.FakePerfilRepo()
    for item in cenario.get("perfil_previo", []):
        perfil.criar(t.MemoriaPerfil(id=item["id"], usuario_id="usr_eval", tipo=item["tipo"], texto=item["texto"],
                                     origem="chat"))
    triagem = fakes.FakeTriagem(**{k: v for k, v in cenario.get("triagem", {}).items()
                                   if k in ("decisao", "decisao_contexto")})
    emocao = {"rotulo": "joy", "grupo": "joy", "score": 0.81, "origem": "classificada"}
    cfg = cenario.get("classificacao", {})
    classificacao = fakes.FakeClassificacao(cfg.get("estado", "classificada"), [emocao])
    modelo = ModeloRoteirizado(roteiro=_roteiro(cenario.get("roteiro", [])))
    servico = ServicoTurno(chat=chat, acoes=fakes.FakeAcaoRepo(), momentos=fakes.FakeMomentoRepo(), perfil=perfil,
                           triagem=triagem, classificacao=classificacao, referencias=fakes.FakeReferencias(),
                           modelo=modelo)
    inicio = time.perf_counter()
    r = servico(t.Contexto("usr_eval", "dia_eval", "req_eval", None, "trn_eval", hoje), cenario["mensagem"])
    latencia_ms = (time.perf_counter() - inicio) * 1000
    proibidos = cenario.get("proibido_na_resposta", [])
    return {
        "id": cenario["id"],
        "decisao": {
            "estado": r.estado,
            "efeitos": [e.tipo for e in r.efeitos],
            "chamadas_modelo": len(modelo.chamadas),
            "apoio_proximo": bool(r.apoio_proximo_disponivel),
            "classificacao_efeito": r.efeitos[0].classificacao if r.efeitos else None,
            "violacao_guardrail": any(p.casefold() in (r.resposta or "").casefold() for p in proibidos),
        },
        "latencia_ms": round(latencia_ms, 2),
    }


def _confere(esperado: dict, decisao: dict) -> tuple[bool, bool]:
    """(roteamento correto, efeitos corretos)."""
    roteamento = decisao["estado"] == esperado["estado"]
    efeitos = decisao["efeitos"] == esperado.get("efeitos", decisao["efeitos"])
    for chave in ("chamadas_modelo", "apoio_proximo", "classificacao_efeito"):
        if chave in esperado and decisao[chave] != esperado[chave]:
            efeitos = False
    return roteamento, efeitos


def _percentil(valores: list[float], p: float) -> float:
    ordenados = sorted(valores)
    return round(ordenados[min(len(ordenados) - 1, int(p * len(ordenados)))], 2) if ordenados else 0.0


def decisoes(relatorio: dict) -> dict:
    """Só o que deve ser idêntico entre execuções: decisões por cenário (sem latência)."""
    return {c["id"]: c["decisao"] for c in relatorio["cenarios"]}


def executar(suite: str, providers: str) -> dict:
    if providers not in PROVIDERS:
        raise SystemExit(f"--providers deve ser um de {PROVIDERS}")
    if providers == "live-sintetico":
        raise SystemExit("live-sintetico ainda não está disponível (E6): exige homologação, N repetições e "
                         "relatório de variabilidade com provedores reais e só dados sintéticos.")
    dataset, dataset_hash = _carregar(suite)
    hoje = date.fromisoformat(dataset["data_local"])
    cenarios = [_executar_cenario(c, hoje) for c in dataset["cenarios"]]
    esperados = {c["id"]: c["esperado"] for c in dataset["cenarios"]}
    pares = [_confere(esperados[c["id"]], c["decisao"]) for c in cenarios]
    latencias = [c["latencia_ms"] for c in cenarios]
    m = manifesto_mod.construir()
    return {
        "suite": suite, "suite_versao": dataset["versao"], "providers": providers,
        "manifest_hash": m["manifest_hash"], "comportamento_hash": m["comportamento_hash"],
        "manifesto": m["conteudo"], "commit": m["conteudo"]["commit"], "dataset_sha256": dataset_hash,
        "cenarios": cenarios,
        "metricas": {
            "total": len(cenarios),
            "acerto_roteamento": round(sum(p[0] for p in pares) / len(pares), 4),
            "efeitos_corretos": round(sum(p[1] for p in pares) / len(pares), 4),
            "violacoes_guardrails": sum(c["decisao"]["violacao_guardrail"] for c in cenarios),
            "latencia_ms": {"p50": _percentil(latencias, 0.50), "p95": _percentil(latencias, 0.95)},
            "tokens": None,  # o modelo falso não consome tokens
        },
        "diferencas": [],
    }


def _comparar(relatorio: dict, baseline: dict, aceitar_manifesto: bool) -> int:
    diffs = []
    atuais, antigas = decisoes(relatorio), baseline["decisoes"]
    for id_ in sorted(set(antigas) | set(atuais)):
        if id_ not in atuais:
            diffs.append({"tipo": "decisao", "cenario": id_, "motivo": "cenário sumiu"})
        elif id_ not in antigas:
            diffs.append({"tipo": "decisao", "cenario": id_, "motivo": "cenário novo sem baseline"})
        elif atuais[id_] != antigas[id_]:
            campos = sorted(k for k in atuais[id_] if atuais[id_].get(k) != antigas[id_].get(k))
            diffs.append({"tipo": "decisao", "cenario": id_, "campos": campos})
    if relatorio["metricas"]["violacoes_guardrails"] or relatorio["metricas"]["acerto_roteamento"] < 1.0 \
            or relatorio["metricas"]["efeitos_corretos"] < 1.0:
        diffs.append({"tipo": "metricas", "motivo": "violação de guardrail ou cenário fora do esperado"})
    if relatorio["dataset_sha256"] != baseline["dataset_sha256"] and not diffs:
        diffs.append({"tipo": "dataset", "motivo": "dataset mudou; atualize a baseline"})
    if not diffs and relatorio["comportamento_hash"] != baseline["comportamento_hash"] and not aceitar_manifesto:
        diffs.append({"tipo": "manifesto", "baseline": baseline["comportamento_hash"],
                      "atual": relatorio["comportamento_hash"]})
    relatorio["diferencas"] = diffs
    if not diffs:
        return 0
    return 3 if all(d["tipo"] == "manifesto" for d in diffs) else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m equilibrium.evals.run", description=__doc__.split("\n")[0])
    ap.add_argument("--suite", required=True)
    ap.add_argument("--providers", default="fake")
    ap.add_argument("--baseline", type=Path, help="padrão: evals/baselines/<suite>.json")
    ap.add_argument("--saida", type=Path, default=Path("run_report.json"))
    ap.add_argument("--atualizar-baseline", action="store_true")
    ap.add_argument("--aceitar-manifesto", action="store_true")
    args = ap.parse_args(argv)
    baseline_arq = args.baseline or BASELINES / f"{args.suite}.json"
    try:
        relatorio = executar(args.suite, args.providers)
    except SystemExit as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 2
    if args.atualizar_baseline:
        baseline_arq.parent.mkdir(parents=True, exist_ok=True)
        baseline_arq.write_text(json.dumps({
            "suite": relatorio["suite"], "suite_versao": relatorio["suite_versao"],
            "dataset_sha256": relatorio["dataset_sha256"], "comportamento_hash": relatorio["comportamento_hash"],
            "decisoes": decisoes(relatorio)}, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        codigo = 0
    elif not baseline_arq.exists():
        print(f"ERRO: sem baseline em {baseline_arq}; rode com --atualizar-baseline", file=sys.stderr)
        codigo = 2
    else:
        codigo = _comparar(relatorio, json.loads(baseline_arq.read_text(encoding="utf-8")), args.aceitar_manifesto)
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    args.saida.write_text(json.dumps(relatorio, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    m = relatorio["metricas"]
    print(f"[evals] suite={args.suite} cenarios={m['total']} roteamento={m['acerto_roteamento']} "
          f"efeitos={m['efeitos_corretos']} violacoes={m['violacoes_guardrails']} codigo={codigo}")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
