# RAG-002 — ensaio lexical exploratório A/B/C

Consulta originada do piloto real de 01/12/2026. Três corpora de 341 chunks cada; índice BM25 independente por variante, mesmos parâmetros. **Não se trata de piloto híbrido E5 + reranker** e não permite declarar melhora da recuperação sem golden set. A comparação de Top-4/Top-10 registra somente ranking lexical.

Reproduzir: `python piloto_bm25.py` na pasta contendo os arquivos corpus-A/B/C e o JSON de consulta RAG-002, ou adaptar caminhos indicados no script.

Pendências: golden set anotado, E5-base, busca híbrida RRF, reranker e integração A1.
