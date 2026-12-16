"""Mede recall e precisão da desidentificação por tipo no corpus sintético (Adendo C).

- **Recall de mascaramento** por tipo: o valor rotulado não aparece mais na saída (é o que importa para privacidade).
- **Precisão** por marcador: o que foi mascarado era mesmo uma entidade rotulada do mesmo rótulo.
- **Negativos**: trechos que devem permanecer; cada um mascarado indevidamente é um falso positivo.
- Lista os erros um a um (vazamentos e falsos positivos) para análise.

    python qa/desidentificacao/medir.py             # imprime e confere a linha de base
    python qa/desidentificacao/medir.py --gravar    # grava `linha_de_base.json` (revisar antes de commitar)

Sai com 1 se o recall de qualquer tipo cair em relação à linha de base. Tudo local e sintético.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ.parents[1] / "backend" / "src"))

from equilibrium.privacidade import politica  # noqa: E402
from equilibrium.privacidade.identificadores import Minimizador  # noqa: E402

ROTULO = {"ENDERECO": "LOCAL"}
ESTRUTURADOS = politica.categorias("estruturados")


def _n(texto: str) -> str:
    return unicodedata.normalize("NFC", texto).casefold().strip()


def carregar() -> list[dict]:
    return [json.loads(linha) for linha in (RAIZ / "corpus.jsonl").read_text(encoding="utf-8").splitlines() if linha]


def medir(dificeis: bool = False) -> dict:
    """`dificeis=False` mede o conjunto calibrado; `True`, só os casos difíceis (nunca usados para ajustar)."""
    gold_total, gold_ok = defaultdict(int), defaultdict(int)
    pred_total, pred_ok = defaultdict(int), defaultdict(int)
    vazamentos, falsos_positivos = [], []
    negativos_total = negativos_ok = 0
    for caso in (c for c in carregar() if bool(c.get("dificil")) == dificeis):
        m = Minimizador()
        saida = m.tratar(caso["texto"])
        previstos = [(re.match(r"\[([A-Z_]+)_\d+\]", marcador)[1], valor) for marcador, valor in m._marcar.originais.items()]
        for entidade in caso["entidades"]:
            tipo, valor = entidade["tipo"], entidade["valor"]
            gold_total[tipo] += 1
            if _n(valor) not in _n(saida):
                gold_ok[tipo] += 1
            else:
                vazamentos.append({"tipo": tipo, "valor": valor, "texto": caso["texto"], "saida": saida})
        ouro = [(ROTULO.get(e["tipo"], e["tipo"]), _n(e["valor"])) for e in caso["entidades"]]
        for rotulo, valor in previstos:
            pred_total[rotulo] += 1
            if any(r == rotulo and (g in _n(valor) or _n(valor) in g) for r, g in ouro):
                pred_ok[rotulo] += 1
            else:
                falsos_positivos.append({"rotulo": rotulo, "valor": valor, "texto": caso["texto"]})
        for negativo in caso["negativos"]:
            negativos_total += 1
            if _n(negativo) in _n(saida):
                negativos_ok += 1
            else:
                falsos_positivos.append({"rotulo": "NEGATIVO", "valor": negativo, "texto": caso["texto"], "saida": saida})
    tipos = sorted(gold_total)
    return {
        "politica": politica.carregar().versao,
        "casos": sum(1 for c in carregar() if bool(c.get("dificil")) == dificeis),
        "recall": {t: round(gold_ok[t] / gold_total[t], 3) for t in tipos},
        "entidades": {t: gold_total[t] for t in tipos},
        "precisao": {r: round(pred_ok[r] / pred_total[r], 3) for r in sorted(pred_total)},
        "negativos_preservados": round(negativos_ok / negativos_total, 3) if negativos_total else 1.0,
        "recall_estruturados": round(
            sum(gold_ok[t] for t in tipos if t in ESTRUTURADOS) / max(1, sum(gold_total[t] for t in tipos if t in ESTRUTURADOS)), 3),
        "vazamentos": vazamentos,
        "falsos_positivos": falsos_positivos,
    }


def main(argv: list[str]) -> int:
    r = medir(dificeis="--dificeis" in argv)
    resumo = {k: v for k, v in r.items() if k not in ("vazamentos", "falsos_positivos")}
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    print(f"\nvazamentos: {len(r['vazamentos'])} · falsos positivos: {len(r['falsos_positivos'])}")
    for v in r["vazamentos"]:
        print(f"  VAZOU {v['tipo']}: {v['valor']!r} em {v['texto']!r}")
    for f in r["falsos_positivos"]:
        print(f"  FALSO+ {f['rotulo']}: {f['valor']!r} em {f['texto']!r}")
    base_arquivo = RAIZ / ("linha_de_base_dificeis.json" if "--dificeis" in argv else "linha_de_base.json")
    if "--gravar" in argv:
        base_arquivo.write_text(json.dumps(resumo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\nlinha de base gravada em {base_arquivo.name}")
        return 0
    if base_arquivo.exists():
        base = json.loads(base_arquivo.read_text(encoding="utf-8"))
        caiu = {t: (base["recall"][t], r["recall"].get(t, 0)) for t in base["recall"] if r["recall"].get(t, 0) < base["recall"][t]}
        if caiu:
            print(f"\nRECALL CAIU em relação à linha de base: {caiu}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
