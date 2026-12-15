"""RAG de referências (E4): índice versionado dos Markdown de `rag/docs/`.

- Cada `.md` precisa de uma entrada em `rag/fontes.json` (id, título, função, limitação).
- O texto é fatiado por seção (cabeçalhos #, ##, ###), sem marcadores de página e sem a
  lista de referências bibliográficas. Cada trecho leva fonte, seção e limitação.
- A coleção se chama `referencias_<versao>`, em que a versão é o hash do manifesto e do
  conteúdo. Construir não ativa: o ponteiro só troca depois que `validar` passa, e o
  ponteiro guarda o índice anterior para reversão.
- Leitura (`IndiceReferencias.buscar`) implementa a porta `Referencias` com os status
  `ok`, `sem_resultados` e `indisponivel`.

Esta coleção é separada da de Momentos e nunca recebe dados pessoais.
O módulo legado `conhecimento.py` (PDFs) continua como está para o CLI e o test_hyde.

Uso (a partir da raiz):
    python -m equilibrium.integracoes.referencias construir   # constrói, valida e ativa
    python -m equilibrium.integracoes.referencias status
    python -m equilibrium.integracoes.referencias reverter
    python -m equilibrium.integracoes.referencias buscar "o que é estresse?"
"""

from __future__ import annotations

import json
import sys

from equilibrium.rag.corpus import (
    CHUNK_SIZE,
    CORPUS_DIR,
    MANIFESTO,
    MIN_CHUNK,
    Trecho,
    carregar_manifesto,
    fatiar_markdown,
    ler_corpus,
)
from equilibrium.rag.indexador import (
    PONTEIRO,
    PREFIXO,
    TOP_K_VALIDACAO,
    Embedder,
    Indexador,
    Ponteiro,
)
from equilibrium.rag.referencias import MIN_SCORE, IndiceReferencias
from equilibrium.rag.repositorio import CHROMA_DIR, cliente_padrao

__all__ = [
    "CHROMA_DIR",
    "CHUNK_SIZE",
    "CORPUS_DIR",
    "Embedder",
    "Indexador",
    "IndiceReferencias",
    "MANIFESTO",
    "MIN_CHUNK",
    "MIN_SCORE",
    "PONTEIRO",
    "PREFIXO",
    "Ponteiro",
    "TOP_K_VALIDACAO",
    "Trecho",
    "carregar_manifesto",
    "cliente_padrao",
    "fatiar_markdown",
    "ler_corpus",
]


def _main(argv: list[str]) -> int:
    comando = argv[0] if argv else "status"
    ponteiro = Ponteiro()
    if comando == "status":
        print(json.dumps(ponteiro.ler() or {"ativa": None}, ensure_ascii=False, indent=2))
        return 0
    if comando == "reverter":
        print(f"Índice ativo agora: {ponteiro.reverter()}")
        return 0

    from equilibrium.integracoes.armazenamento import embed

    cliente = cliente_padrao()
    if comando == "construir":
        nome, problemas = Indexador(cliente, embed, ponteiro).construir_validar_ativar()
        if problemas:
            print(f"{nome} construído, mas NÃO ativado:")
            for p in problemas:
                print(f"- {p}")
            return 1
        print(f"{nome} validado e ativo (anterior: {ponteiro.ler().get('anterior')}).")
        return 0
    if comando == "buscar" and len(argv) > 1:
        status, trechos = IndiceReferencias(cliente, embed, ponteiro).buscar(" ".join(argv[1:]))
        print(f"status: {status}")
        for t in trechos:
            print(f"\n[{t.score:.2f}] {t.titulo} · {t.secao}\n{t.texto}\nLimitação: {t.limitacao}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
