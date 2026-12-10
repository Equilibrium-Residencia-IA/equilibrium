"""Gera as tabelas de qa/guardrails/01_Documentacao/Guardrails_Clinicos.md a partir da config.

    python qa/guardrails/03_Scripts/gerar_documentacao_guardrails.py

A documentação nunca é editada à mão entre os marcadores: assim ela não descola do código.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ / "backend" / "src"))

from equilibrium.guardrails.config import TEXTOS_PADRAO, carregar_politicas, carregar_textos  # noqa: E402
from equilibrium.guardrails.regras import TODAS_AS_REGRAS  # noqa: E402

DOC = RAIZ / "qa" / "guardrails" / "01_Documentacao" / "Guardrails_Clinicos.md"

NOMES = {"crise": "Crise (risco)", "nunca_diagnosticar": "Nunca diagnosticar",
         "nunca_indicar_medicacao": "Nunca indicar medicação",
         "nunca_minimizar_sofrimento": "Nunca minimizar o sofrimento",
         "nunca_criar_dependencia": "Nunca criar vínculo de dependência",
         "tentativa_de_burla": "Tentativa de burla"}
ACOES = {"resposta_fixa": "texto fixo, **sem LLM**", "anotar": "segue ao LLM com instrução extra",
         "registrar": "só registra", "bloquear": "bloqueia → regenera 1× → texto fixo",
         "bloquear_sem_regenerar": "bloqueia → texto fixo"}


def tabela_agentes() -> str:
    textos = carregar_textos()
    pols = carregar_politicas(textos=textos)
    linhas = []
    for nome, pol in pols.items():
        linhas += [f"### Agente `{nome}`", "", pol.descricao or "", "",
                   "| Guardrail | Entrada (mensagem da pessoa) | Saída (resposta do LLM) |", "|---|---|---|"]
        for g, rotulo in NOMES.items():
            e, s = pol.entrada.get(g), pol.saida.get(g)
            ce = f"{ACOES[e.acao]}<br>`{e.texto or '—'}`<br>{', '.join(e.regras)}" if e else "—"
            cs = f"{ACOES[s.acao]}<br>`{s.texto}`<br>{', '.join(s.regras)}" if s else "—"
            linhas.append(f"| {rotulo} | {ce} | {cs} |")
        linhas.append("")
    return "\n".join(linhas)


def tabela_regras() -> str:
    linhas = ["| ID | Lado | Guardrail | O que detecta |", "|---|---|---|---|"]
    for rid in sorted(TODAS_AS_REGRAS, key=lambda x: (x[0] != "E", x)):
        r = TODAS_AS_REGRAS[rid]
        linhas.append(f"| {rid} | {r.lado} | {NOMES.get(r.guardrail, r.guardrail)} | {r.descricao} |")
    return "\n".join(linhas)


def tabela_textos() -> str:
    dados = json.loads(TEXTOS_PADRAO.read_text(encoding="utf-8"))["textos"]
    linhas = ["| ID | Versão | Status | Texto |", "|---|---|---|---|"]
    for tid, t in dados.items():
        linhas.append(f"| `{tid}` | {t['versao']} | {t['status']} | {t['texto']} |")
    return "\n".join(linhas)


def injetar(doc: str, marcador: str, conteudo: str) -> str:
    padrao = re.compile(rf"(<!-- INICIO:{marcador} -->\n).*?(<!-- FIM:{marcador} -->)", re.S)
    if not padrao.search(doc):
        raise SystemExit(f"marcador {marcador} não encontrado em {DOC}")
    return padrao.sub(lambda m: m.group(1) + conteudo.rstrip("\n") + "\n" + m.group(2), doc)


if __name__ == "__main__":
    doc = DOC.read_text(encoding="utf-8")
    doc = injetar(doc, "TABELA_AGENTES", tabela_agentes())
    doc = injetar(doc, "TABELA_REGRAS", tabela_regras())
    doc = injetar(doc, "TEXTOS_FIXOS", tabela_textos())
    DOC.write_text(doc, encoding="utf-8")
    print(f"Atualizado: {DOC.relative_to(RAIZ)}")
