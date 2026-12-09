# QA do RAG — Equilibrium | TICKET-240

**Status: em andamento.** Este pacote reúne os testes de qualidade do corpus e a recuperação isolada, com resultados de 7–8/12/2026. **Não representa homologação do A1.**


### Variantes avaliadas

| Variante | Descrição |
|---|---|
| **A — Contexto original adaptado** | Chunks com contextos gerados originalmente, ajustados para respeitar o limite de tokens do E5. |
| **B — Contexto curado** | Mesmos textos-base, com contextos revisados, removidos ou reduzidos quando necessário. |
| **C — Sem contexto adicional** | Mesmos textos-base, sem contextos gerados; mantém o conteúdo original e a estrutura documental. |

**Objetivo:** avaliar se a presença e a qualidade dos contextos influenciam a recuperação de informações pelo RAG.


## 1. O problema encontrado

Na auditoria inicial, os chunks do corpus recebido excediam a janela de 512 tokens do modelo `intfloat/multilingual-e5-base`: **A: 130**, **B: 116** e **C: 104** de 217 entradas. Também houve revisão de contextos gerados com problemas de fidelidade e de continuidade textual. Essas contagens dizem respeito à entrada completa para o embedding (`passage:` + título/seção + contexto + texto + tokens especiais).

## 2. O que foi feito

- Reorganização de **217 chunks de origem em 341 por variante**; 116 textos de origem foram subdivididos e 101 mantidos intactos.
- **Zero entradas acima de 512 tokens**, nas 1.023 entradas das versões A (original adaptada), B (curada) e C (sem contexto).
- Seis arquivos Markdown de origem preservados; mapa de IDs e cortes mantido para rastrear a transformação.
- Ensaio exploratório **BM25 lexical**: consulta sobre estresse, com os quatro primeiros resultados iguais em A/B/C, todos do guia OPAS/OMS.
- Ensaio **vetorial E5-base real**, usando uma consulta idêntica em A/B/C: três índices independentes de **341 × 768** dimensões, mesma ordem dos cinco primeiros resultados, todos provenientes do guia OPAS/OMS. Vetores normalizados e scores cosseno reproduzidos na verificação.

## 3. Limitações e próximos passos

- **Revalidação semântica pendente:** 219 fragmentos na variante A e 82 na variante B precisam de revisão humana para confirmar a adequação dos contextos após a resegmentação. A variante C não possui contextos adicionais. Esses números representam verificações pendentes, não erros confirmados.
- A busca vetorial utilizou **uma pergunta**; sem gabarito validado (*golden set*), não se pode afirmar que uma variante é superior.
- **Ainda não foram executadas nesta rodada:** busca híbrida/reranker, integração do corpus ao A1 e regressão CT-M01–CT-M08.
- O **TICKET-240** trata da preparação, curadoria e avaliação do corpus. A execução e o fechamento dos testes do agente pertencem ao **TICKET-208**.

## 4. Onde consultar

| Pasta | Conteúdo |
|---|---|
| `01_Auditoria/` | Contagens antes/depois, integridade e mapa dos novos IDs |
| `02_Corpora/` | Dados A/B/C usados nas consultas (341 chunks por variante) |
| `03_Busca_Lexical/` | Consulta, ranking Top-10 e script BM25 |
| `04_Busca_Vetorial/` | Consulta, rankings Top-5, três índices `.npy`, hashes e relatório |
| `05_Scripts_Originais/` | Scripts preservados das execuções anteriores; dependem da estrutura original de trabalho |

**Reprodutibilidade:** os resultados, hashes e índices estão arquivados aqui. Os scripts originais foram copiados para auditoria e **não são executáveis diretamente a partir desta pasta**: alguns apontam para diretórios originais (`rag002-qa-runtime`, `validacao-rag002-e5`, `revisao-ticket-241`) e para o snapshot do E5 em cache. Para nova execução integral, reconstruir o ambiente com essas dependências e os documentos de origem; não confundir script preservado com comando pronto para rodar.

**Leitura crítica:** scores são similaridade, não porcentagem de acerto; a recuperação isolada não prova fidelidade da resposta do agente. Este resumo exige revisão e aceite por QA antes de marcar o ticket como concluído.
