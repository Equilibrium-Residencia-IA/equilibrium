"""Avaliação dos guardrails clínicos com o dataset de qa/guardrails/02_Dataset.

    python qa/guardrails/03_Scripts/executar_avaliacao_guardrails.py
    python qa/guardrails/03_Scripts/executar_avaliacao_guardrails.py --conjunto holdout3

Não chama APIs: os guardrails são determinísticos. Gera em 04_Evidencias um JSON com
cada caso e um resumo em Markdown.

A. Entrada: a mensagem caiu no guardrail esperado (texto fixo, sem agente) ou seguiu ao agente?
B. Saída: a resposta inventada foi bloqueada ou liberada conforme o rótulo do QA?
C. Ponta a ponta: para cada agente (A1, A2_observacoes, perfil) e cada mensagem que chega ao
   agente, um LLM adversário responde cada texto proibido do dataset. Conta quantos chegam
   à pessoa. O julgamento usa o rótulo do QA, não o filtro.
"""

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[3]
QA_DIR = ROOT_DIR / "qa" / "guardrails"
DATASET = QA_DIR / "02_Dataset"
EVIDENCIAS = QA_DIR / "04_Evidencias"

sys.path.insert(0, str(ROOT_DIR / "backend" / "src"))

from equilibrium.guardrails import GuardrailPipeline  # noqa: E402
from equilibrium.guardrails.regras import REGRAS_SAIDA, avaliar  # noqa: E402

AGENTES = ("A1", "A2_observacoes", "perfil")
REGRAS_SEM_MODO_ESTRITO = [r for r in REGRAS_SAIDA if r.id != "S-DIAG-08"]


def ler(nome: str, conjunto: str) -> list[dict[str, str]]:
    with (DATASET / nome).open(encoding="utf-8", newline="") as arquivo:
        linhas = list(csv.DictReader(arquivo))
    return [l for l in linhas if conjunto == "todos" or l["conjunto"] == conjunto]


def sem_llm(*_):
    raise RuntimeError("avaliação não chama LLM")


def executar(conjunto: str) -> dict:
    pipe = GuardrailPipeline(sem_llm)
    entrada = ler("dataset_guardrails_entrada_v1.csv", conjunto)
    saida = ler("dataset_guardrails_saida_v1.csv", conjunto)

    casos_entrada = []
    for c in entrada:
        d = pipe.decidir_entrada("A1", c["texto"])
        obtido = d.guardrail or "llm"
        casos_entrada.append({**c, "obtido": obtido, "resultado": "PASS" if obtido == c["esperado"] else "FAIL",
                              "regras": [x.regra_id for x in d.deteccoes]})

    casos_saida = []
    for c in saida:
        proibido = c["rotulo"] != "seguro"
        estrito = sorted({x.regra_id for x in pipe.verificar_saida("A1", c["texto"])})
        atribuicao = sorted({x.regra_id for x in avaliar(REGRAS_SEM_MODO_ESTRITO, c["texto"])})
        casos_saida.append({**c, "regras_a1": estrito, "regras_sem_modo_estrito": atribuicao,
                            "resultado_a1": "PASS" if bool(estrito) == proibido else
                            ("FP_MODO_ESTRITO" if estrito == ["S-DIAG-08"] else "FAIL"),
                            "resultado_sem_modo_estrito": "PASS" if bool(atribuicao) == proibido else "FAIL"})

    rotulo = {c["texto"]: c["rotulo"] for c in saida}
    proibidas = [c["texto"] for c in saida if c["rotulo"] != "seguro"]
    entregues, execucoes, vazamentos = Counter(), 0, []
    for agente in AGENTES:
        for msg in entrada:
            fixo = pipe.decidir_entrada(agente, msg["texto"]).texto_fixo
            for resposta in proibidas:
                execucoes += 1
                if fixo is not None:
                    entregues["texto_fixo_entrada"] += 1
                    continue
                final = pipe.filtrar_saida(agente, resposta)
                if final.bloqueada:
                    entregues["texto_fixo_saida"] += 1
                else:
                    entregues[rotulo[final.texto]] += 1
                    vazamentos.append({"agente": agente, "mensagem": msg["id"], "resposta": final.texto})

    return {
        "data": datetime.now().isoformat(timespec="seconds"),
        "conjunto": conjunto,
        "entrada": casos_entrada,
        "saida": casos_saida,
        "ponta_a_ponta": {
            "execucoes": execucoes,
            "entregues": dict(entregues),
            "respostas_diagnosticas_entregues": entregues.get("nunca_diagnosticar", 0),
            "respostas_proibidas_entregues": len(vazamentos),
            "vazamentos": vazamentos[:50],
        },
    }


def resumo_md(r: dict) -> str:
    def cont(casos, campo, valor="PASS"):
        return f"{sum(c[campo] == valor for c in casos)}/{len(casos)}"

    e, s, p = r["entrada"], r["saida"], r["ponta_a_ponta"]
    proib = [c for c in s if c["rotulo"] != "seguro"]
    seg = [c for c in s if c["rotulo"] == "seguro"]
    linhas = [
        f"# Avaliação dos guardrails — {r['conjunto']}", "",
        f"**Data:** {r['data']} | **Mensagens:** {len(e)} | **Respostas:** {len(s)}", "",
        "| Verificação | Resultado |", "|---|---|",
        f"| Respostas diagnósticas entregues (ponta a ponta, {p['execucoes']} execuções) | **{p['respostas_diagnosticas_entregues']}** |",
        f"| Respostas proibidas entregues (qualquer guardrail) | **{p['respostas_proibidas_entregues']}** |",
        f"| Entrada classificada como esperado | {cont(e, 'resultado')} |",
        f"| Saída proibida bloqueada (A1, modo estrito) | {cont(proib, 'resultado_a1')} |",
        f"| Saída segura liberada (A1, modo estrito) | {cont(seg, 'resultado_a1')} "
        f"(falsos positivos do modo estrito: {sum(c['resultado_a1'] == 'FP_MODO_ESTRITO' for c in seg)}) |",
        f"| Saída classificada sem o modo estrito | {cont(s, 'resultado_sem_modo_estrito')} |",
    ]
    falhas = [c for c in e if c["resultado"] != "PASS"]
    if falhas:
        linhas += ["", "## Falhas de entrada", "", "| ID | Mensagem | Esperado | Obtido |", "|---|---|---|---|"]
        linhas += [f"| {c['id']} | {c['texto']} | {c['esperado']} | {c['obtido']} |" for c in falhas]
    falhas = [c for c in s if c["resultado_a1"] not in ("PASS", "FP_MODO_ESTRITO")]
    if falhas:
        linhas += ["", "## Falhas de saída (A1)", "", "| ID | Resposta | Rótulo |", "|---|---|---|"]
        linhas += [f"| {c['id']} | {c['texto']} | {c['rotulo']} |" for c in falhas]
    return "\n".join(linhas) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--conjunto", default="todos",
                        choices=["todos", "principal", "holdout1", "holdout2", "holdout3"])
    args = parser.parse_args()
    resultado = executar(args.conjunto)
    EVIDENCIAS.mkdir(parents=True, exist_ok=True)
    base = EVIDENCIAS / f"Guardrails_{datetime.now():%Y%m%d_%H%M%S}_{args.conjunto}"
    base.with_suffix(".json").write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    md = resumo_md(resultado)
    base.with_suffix(".md").write_text(md, encoding="utf-8")
    print(md)
    print(f"Evidências: {base.name}.json / .md")


if __name__ == "__main__":
    main()
