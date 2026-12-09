**TICKET-240 — Curadoria do corpus RAG (em andamento)**

Na avaliação do corpus recebido, identifiquei problemas nos contextos e trechos que ultrapassavam o limite de 512 tokens do E5-base. Após a resegmentação, os 217 chunks iniciais passaram a 341 por versão (A/B/C), sem excedentes nas 1.023 entradas verificadas. Preservei seis documentos e registrei um mapa dos IDs.

Nos testes iniciais, a busca BM25 e a recuperação vetorial real com E5 localizaram trechos do guia OPAS/OMS sobre estresse em todas as versões; no E5, as três apresentaram o mesmo Top-5 para a pergunta testada. Ainda há contextos pendentes de revisão semântica e não foi possível indicar a melhor versão com apenas uma consulta. A busca híbrida e a integração ao A1 ainda não foram testadas nesta rodada.

Os scripts, resultados, rankings e evidências estão nesta branch. Próxima etapa: concluir avaliação dos trechos e retomar os testes do A1 (TICKET-208).
