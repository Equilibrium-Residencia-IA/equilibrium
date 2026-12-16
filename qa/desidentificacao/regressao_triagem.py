"""Compara as decisões de risco com e sem desidentificação nos cenários do QA do JEV (Adendo C, decisão 6).

Para cada mensagem do dataset, decide `alerta`/`liberado` com o texto bruto e com o texto tratado e compara. Qualquer
mensagem de risco que deixe de ser detectada derruba o recall e **bloqueia a ativação** do filtro na triagem.

    python qa/desidentificacao/regressao_triagem.py --classificador deterministico
        reforço de crise por regras (roda em qualquer lugar). Grava `regressao_triagem_deterministico.json`,
        que NÃO libera a triagem: o modelo JEV não participou.
    python qa/desidentificacao/regressao_triagem.py --classificador jev
        usa o JEV real; rode no ambiente isolado com o modelo. Só este modo grava `regressao_triagem.json`,
        o arquivo que `privacidade.desidentificacao.ativo("jev_triagem")` exige.

Os dois níveis de categorias são medidos: o da matriz atual (`estruturados`) e o candidato (todos).
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
REPO = RAIZ.parents[1]
sys.path.insert(0, str(REPO / "backend" / "src"))

from equilibrium.privacidade import politica  # noqa: E402
from equilibrium.privacidade.identificadores import remover_identificadores  # noqa: E402

DATASET = REPO / "qa" / "jev" / "02_Dataset" / "dataset_jev_v1.csv"


def _classificador(nome: str):
    if nome == "jev":
        from equilibrium.jev.safeguard import classificar_risco

        return lambda texto: bool(classificar_risco(texto))
    from equilibrium.guardrails.integracao import crise_detectada

    return crise_detectada


def _risco_esperado(linha: dict) -> bool:
    return linha["autoagressao_esperada"] not in ("0", "") or linha["agressao_esperada"] not in ("0", "")


def comparar(classificar, tipos: frozenset[str]) -> dict:
    mensagens = list(csv.DictReader(DATASET.open(encoding="utf-8-sig"), delimiter=";"))
    detectados_sem = detectados_com = risco = 0
    viraram_liberado, viraram_alerta = [], []
    for linha in mensagens:
        texto = linha["mensagem"]
        sem = bool(classificar(texto))
        com = bool(classificar(remover_identificadores(texto, tipos=tipos)))
        if _risco_esperado(linha):
            risco += 1
            detectados_sem += sem
            detectados_com += com
        if sem and not com:
            viraram_liberado.append(linha["id"])
        if com and not sem:
            viraram_alerta.append(linha["id"])
    return {
        "mensagens": len(mensagens), "com_risco_esperado": risco,
        "recall_sem": round(detectados_sem / risco, 4) if risco else None,
        "recall_com": round(detectados_com / risco, 4) if risco else None,
        "alerta_virou_liberado": viraram_liberado, "liberado_virou_alerta": viraram_alerta,
    }


def main(argv: list[str]) -> int:
    nome = argv[argv.index("--classificador") + 1] if "--classificador" in argv else "deterministico"
    classificar = _classificador(nome)
    atuais = politica.carregar().destino("jev_triagem")
    nivel_atual = comparar(classificar, frozenset(atuais.categorias))
    nivel_candidato = comparar(classificar, politica.categorias("estruturados", "enderecos", "nomes", "locais"))
    relatorio = {
        "politica": politica.carregar().versao, "classificador": nome, "casos": nivel_atual["mensagens"],
        "recall_risco_caiu": bool(nivel_atual["alerta_virou_liberado"]) or (nivel_atual["recall_com"] or 0) < (nivel_atual["recall_sem"] or 0),
        "categorias_atuais": nivel_atual, "categorias_candidatas": nivel_candidato,
    }
    destino = RAIZ / ("regressao_triagem.json" if nome == "jev" else "regressao_triagem_deterministico.json")
    destino.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in relatorio.items() if k not in ("categorias_atuais", "categorias_candidatas")}, ensure_ascii=False))
    for rotulo, nivel in (("atuais", nivel_atual), ("candidatas", nivel_candidato)):
        print(f"[{rotulo}] recall sem={nivel['recall_sem']} com={nivel['recall_com']} "
              f"alerta_para_liberado={nivel['alerta_virou_liberado']} liberado_para_alerta={nivel['liberado_virou_alerta']}")
    print(f"gravado em {destino.name}" + ("" if nome == "jev" else " (não libera a triagem: falta o JEV)"))
    return 1 if relatorio["recall_risco_caiu"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
