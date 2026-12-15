"""Avaliação do RAG de referências (E4 e REQ-10): o índice Markdown novo contra a linha de base.

Usa as mesmas perguntas e as mesmas métricas do modo `conhecimento` de
`backend/scripts/avaliacao_diario.py` (hit@1, hit@4, MRR e tabela de limiar), para que os
números sejam comparáveis. O índice antigo (PDFs, `conhecimento.py`) entra na comparação
quando a coleção dele tiver conteúdo; hoje ela fica vazia porque os PDFs saíram do repositório.

A evidência vai para `backend/dados/avaliacoes/`, fora das pastas versionadas do QA (§8).

Uso (a partir da raiz, com o índice já construído e ativo):
    python -m equilibrium.integracoes.avaliacao_referencias
    python -m equilibrium.integracoes.avaliacao_referencias --hyde   # chama o LLM a cada pergunta
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path

from equilibrium.config import BACKEND_DIR, DADOS_DIR

LIMIARES = (0.30, 0.35, 0.40, 0.45, 0.50)
TOP_K = 10

# Busca: pergunta -> [(fonte_id, score)] em ordem decrescente, sem limiar.
Busca = Callable[[str], list[tuple[str, float]]]


def avaliar(buscar: Busca, no_escopo: Iterable[tuple[str, set[str], str]], fora: Iterable[str]) -> dict:
    """Métricas no formato do modo `conhecimento`: por tipo de pergunta e por limiar."""
    posicoes: dict[str, list[int | None]] = {"tecnica": [], "coloquial": []}
    topo: list[float] = []
    erros: list[dict] = []
    for pergunta, esperadas, tipo in no_escopo:
        achados = buscar(pergunta)
        pos = next((i + 1 for i, (fonte, _) in enumerate(achados) if fonte in esperadas), None)
        posicoes[tipo].append(pos)
        topo.append(achados[0][1] if achados else 0.0)
        if pos != 1:
            erros.append({"pergunta": pergunta, "posicao": pos, "esperadas": sorted(esperadas),
                          "primeira": achados[0][0] if achados else None})
    fora_scores = [((ach := buscar(p)) and ach[0][1]) or 0.0 for p in fora]

    def resumo(pos: list[int | None]) -> dict:
        n = len(pos) or 1
        return {"n": len(pos), "hit@1": round(sum(p == 1 for p in pos) / n, 3),
                "hit@4": round(sum(p is not None and p <= 4 for p in pos) / n, 3),
                "mrr": round(sum(1 / p for p in pos if p) / n, 3)}

    return {
        "todas": resumo(posicoes["tecnica"] + posicoes["coloquial"]),
        "tecnicas": resumo(posicoes["tecnica"]),
        "coloquiais": resumo(posicoes["coloquial"]),
        "limiares": [{"limiar": lim, "no_escopo_mantidas": sum(s >= lim for s in topo),
                      "fora_rejeitadas": sum(s < lim for s in fora_scores)} for lim in LIMIARES],
        "total_no_escopo": len(topo),
        "total_fora": len(fora_scores),
        "nao_ficaram_em_primeiro": erros,
    }


def busca_indice_novo(indice, gerador: Callable[[str], str] | None = None) -> Busca:
    """Busca no índice ativo sem limiar (o limiar é avaliado na tabela)."""
    def buscar(pergunta: str) -> list[tuple[str, float]]:
        consulta = gerador(pergunta) if gerador else pergunta
        _status, trechos = indice.buscar(consulta, TOP_K)
        return [(tr.fonte_id, tr.score) for tr in trechos]
    return buscar


def busca_indice_antigo(gerador: Callable[[str], str] | None = None) -> Busca | None:
    from equilibrium.integracoes import conhecimento

    colecao = conhecimento.abrir_colecao()
    if colecao.count() == 0:
        return None

    def buscar(pergunta: str) -> list[tuple[str, float]]:
        achados = conhecimento.buscar(colecao, pergunta, top_k=TOP_K, min_score=-1, gerador=gerador)
        return [(meta["fonte_id"], score) for _, meta, score in achados]
    return buscar


def _perguntas():
    """Dataset do modo `conhecimento` (mesmas perguntas, mesmos rótulos de fonte)."""
    caminho = BACKEND_DIR.parent / "qa" / "rag" / "casos_referencias.json"
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    no_escopo = [
        (c["pergunta"], set(c["fontes_aceitas"]), c["categoria"])
        for c in dados["no_escopo"]
    ]
    return no_escopo, list(dados["fora_escopo"])


def _linha(nome: str, r: dict) -> str:
    return f"| {nome} | {r['n']} | {r['hit@1']:.2f} | {r['hit@4']:.2f} | {r['mrr']:.2f} |"


def _markdown(resultados: dict[str, dict | None], versao: str | None, hyde: bool) -> str:
    linhas = [f"# Avaliação do RAG de referências — {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC", "",
              f"Índice ativo: `{versao}` · HyDE: {'sim' if hyde else 'não'}", ""]
    for nome, r in resultados.items():
        linhas.append(f"## {nome}")
        if r is None:
            linhas += ["", "Indisponível (coleção vazia).", ""]
            continue
        linhas += ["", "| Perguntas | n | hit@1 | hit@4 | MRR |", "|---|---|---|---|---|",
                   _linha("todas", r["todas"]), _linha("técnicas", r["tecnicas"]),
                   _linha("coloquiais", r["coloquiais"]), "",
                   "| Limiar | No escopo mantidas | Fora rejeitadas |", "|---|---|---|"]
        linhas += [f"| {x['limiar']:.2f} | {x['no_escopo_mantidas']}/{r['total_no_escopo']} | "
                   f"{x['fora_rejeitadas']}/{r['total_fora']} |" for x in r["limiares"]]
        linhas.append("")
    return "\n".join(linhas)


def main(argv: list[str]) -> int:
    from equilibrium.integracoes import armazenamento, hyde
    from equilibrium.integracoes.referencias import IndiceReferencias, Ponteiro, cliente_padrao

    usar_hyde = "--hyde" in argv
    gerador = hyde.gerar_hipotese if usar_hyde else None
    ponteiro = Ponteiro()
    if not ponteiro.ativa():
        print("Nenhum índice ativo: rode `python -m equilibrium.integracoes.referencias construir` antes.")
        return 1
    no_escopo, fora = _perguntas()
    indice = IndiceReferencias(cliente_padrao(), armazenamento.embed, ponteiro, min_score=-1.0)
    resultados: dict[str, dict | None] = {"Índice Markdown (novo)": avaliar(busca_indice_novo(indice, gerador), no_escopo, fora)}
    antigo = busca_indice_antigo(gerador)
    resultados["Índice PDF (linha de base)"] = avaliar(antigo, no_escopo, fora) if antigo else None

    destino = DADOS_DIR / "avaliacoes"
    destino.mkdir(parents=True, exist_ok=True)
    carimbo = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    base = destino / f"referencias_{carimbo}{'_hyde' if usar_hyde else ''}"
    Path(f"{base}.json").write_text(json.dumps(
        {"versao_indice": ponteiro.ativa(), "hyde": usar_hyde, "resultados": resultados},
        ensure_ascii=False, indent=2), encoding="utf-8")
    texto = _markdown(resultados, ponteiro.ativa(), usar_hyde)
    Path(f"{base}.md").write_text(texto, encoding="utf-8")
    print(texto)
    print(f"\nEvidência: {base}.json / .md")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
