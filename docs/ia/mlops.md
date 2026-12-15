# MLOps aplicado ao desenvolvimento

[Documentação](../README.md)

**Proposta de piloto.** As etapas abaixo ainda não fazem parte do CI. Consulte [testes e evidências](../desenvolvimento/testes.md) para ver o que já foi executado e o [plano de migração](../propostas/evolucao-backend.md#migracao) para a comparação entre bancos.


A pergunta que cada PR de IA precisa responder é simples. **Com os mesmos casos, o que mudou em relação à `dev`, quais respostas pioraram e qual versão podemos restaurar?** Uma alteração de prompt, modelo externo, corpus ou coleção pode mudar o resultado mesmo com todos os testes HTTP passando.

A [referência de MLOps do Google Cloud](https://docs.cloud.google.com/architecture/mlops-continuous-delivery-and-automation-pipelines-in-machine-learning) distingue integração, entrega e treinamento contínuos. No Equilibrium, começar pela avaliação contínua do assistente, do RAG e dos classificadores. O backend consome modelos prontos. Não há motivo para criar agora uma esteira de treinamento ou usar diários como dados de treino.

## Primeiro experimento — ChromaDB versus pgvector

1. Executar `PYTHONPATH=backend/src python backend/scripts/avaliar_ia.py --backend chroma` ou `pgvector` para avaliar os 48 casos versionados em `qa/rag/casos_referencias.json` (sem importação dinâmica). O parâmetro `--backend` tem precedência sobre `REFERENCIAS_BACKEND` (padrão `chroma`). O script usa a versão ativa fixa, registra no manifesto `limiar`, `top_k`, `chunk_size` e `min_chunk`, corrige as métricas agregadas quando há casos `indisponiveis` e encerra com saída inconclusiva se a versão estiver ausente. Para comparar duas execuções salvas, execute `python backend/scripts/avaliar_ia.py --comparar A.json B.json` (a comparação Chroma vs `pgvector` registrou `0` perda de fonte aceita, métricas idênticas e latência `p50=22,54ms / p95=32,55ms`, com `1` divergência de ranking HNSW vs busca exata em `escopo_e5c442f716064c18`). Manter `qa/` e o backend sem alterações estruturais e usar apenas perguntas e diários sintéticos ou casos revisados. A automação no CI e o uso de MLflow ou Ragas permanecem como etapas futuras.
2. Executar uma rodada de referência no SHA exato da `dev` e outra no candidato. Para isolar o banco, congelar os vetores de documentos e consultas, o manifesto, o conjunto de perguntas, o modelo, os filtros e o código de pontuação. Alterar uma variável por experimento.
3. Produzir um manifesto da execução e uma comparação por ID de caso. Registrar o SHA, indicação de alterações locais, dependências, hashes dos dados, versão do prompt e dos guardrails, modelo e revisão disponível, parâmetros, versão do índice, adaptador, ambiente, latência e falhas. Para provedores sem revisão fixa, registrar identificador e data e declarar a limitação de reprodução.
4. No PR, anexar um resumo com contagens absolutas, métricas antes/depois e casos divergentes. Separar mudanças de ordem, perda da fonte esperada, resultado abaixo do limiar e indisponibilidade. Uma pergunta entre as 40 no escopo corresponde a 2,5 pontos percentuais. Mostrar quais casos mudaram mesmo se a média ficar igual.
5. Se aparecer uma regressão, transformar o caso em teste sintético e repetir a comparação. Não promover automaticamente o candidato com a melhor média.

## O que medir e quando bloquear

| Área | Evidência por execução | Critério inicial proposto |
|---|---|---|
| Corpus e embeddings | Versão, total por fonte, IDs, conteúdo vetorizado, dimensão e distribuição de tokens | Bloquear alterações inesperadas no mesmo corpus e configuração. |
| RAG documental | Hit@1, hit@4, MRR, fonte entregue após limiar, rejeições fora de escopo e erros técnicos | Exigir 48 casos executados, sem falha técnica. Investigar toda diferença e bloquear regressões sem resolução. |
| Momentos | IDs por contexto, filtros, datas nulas, ordem, cinco exibidos e latência por tamanho do diário | Zero acesso entre diários. Mesmas regras e resultados esperados, inclusive com textos iguais em contas distintas. |
| Assistente | Ferramentas chamadas, argumentos, trechos autorizados, fontes citadas, efeitos e replay | Bloquear escritas indevidas, duplicadas ou produzidas em cenários de interrupção. Avaliar o comportamento sem exigir texto gerado idêntico. |
| JEV e guardrails | Matriz de confusão por classe, falsos negativos e positivos, indisponibilidade, resultados em conjunto reservado | Revisão humana de qualquer regressão de segurança. Preservar os desfechos esperados nos casos críticos. Manter exemplos reservados separados dos usados para ajuste. |
| Relatórios | Totais, cobertura, datas, revisão, síntese e duplicidade sob reentrega | Mesmas contagens e cobertura. Uma tentativa expirada não sobrescreve o resultado válido. |
| Operação | Latência p50/p95 por etapa, tokens, custo estimado quando disponível, erros, fila e idade dos jobs | Medir a referência e acordar limites antes do lançamento. Não há metas numéricas de latência validadas hoje. |

**Distinguir refatoração de mudança de motor.** Com o mesmo motor e entradas congeladas, exigir os mesmos IDs ordenados, estados e campos. Ao trocar o motor, medir também empates e precisão numérica. Mudanças de ranking precisam de evidência por pergunta e aprovação explícita. Nunca flexibilizar filtros, autorização, integridade dos dados ou a regra do limiar para obter uma comparação favorável.

## Rotina da equipe

| Momento | Execução | Saída para decisão |
|---|---|---|
| Desenvolvimento local | Testes rápidos com fakes, vetores fixos e provedores desabilitados | Falhas reproduzíveis sem credenciais ou cobrança |
| PR de backend | Verificar contratos, idempotência, isolamento e casos dos módulos afetados. Para mudanças de IA, comparar com a referência congelada | Tabela com referência, candidato, diferença e IDs dos casos alterados |
| Antes de publicar | Avaliação completa em ambiente isolado com o modelo de embeddings real. Usar provedores externos só em rodada autorizada, com casos sintéticos, repetições e limite de custo | Aprovação humana, versões associadas e procedimento de reversão |
| Após publicação | Métricas agregadas e verificações sintéticas periódicas | Detectar desvios de disponibilidade, distribuição de scores e custo. Investigar antes de atribuir a causa ao modelo. |

Inicialmente executar pelo backend e registrar o resultado no PR. Automatizar os mesmos comandos no CI em uma etapa posterior, quando o escopo permitir. Uma falha de infraestrutura deve marcar a rodada como inconclusiva. Um cenário de risco que falhou requer revisão mesmo que o restante da suíte tenha melhorado.

## Ferramentas e privacidade

- **Começar com Git e JSON.** Os hashes, métricas e relatórios sanitizados já permitem comparar duas execuções. Manter artefatos de execução fora da árvore versionada e com acesso controlado. Não é necessário outro serviço permanente no Compose.
- **Piloto opcional com MLflow Tracking.** O [Tracking](https://mlflow.org/docs/latest/ml/tracking/) organiza parâmetros, versões de código, métricas e artefatos por execução. Usar inicialmente como dependência de desenvolvimento para comparar as duas execuções do RAG. O resultado em JSON deve continuar disponível sem MLflow. Avaliar o [registro de prompts](https://mlflow.org/docs/latest/genai/prompt-registry/evaluate-prompts) apenas se a revisão no Git se tornar insuficiente.
- **Qualidade da resposta.** Depois de estabilizar a busca, revisar se as afirmações são sustentadas pelos trechos recuperados. Uma métrica de [fidelidade ao contexto do Ragas](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/) pode complementar uma amostra revisada por pessoas. Um avaliador automático não valida políticas clínicas nem substitui revisão humana.
- **Por ora, adiar DVC, orquestradores de treino e registro de modelos próprios.** Reavaliar versionamento externo se os conjuntos ou artefatos crescerem além do que Git e um manifesto conseguem descrever de forma prática.
- **Sem captura automática de conversas reais.** Registrar apenas campos permitidos. Excluir falas, Perfil, coordenadas, textos recuperados de diários, embeddings pessoais, tokens de acesso, respostas completas e parâmetros sensíveis de ferramentas. Usar rastreamento detalhado apenas em testes sintéticos. O [mascaramento de traces do MLflow](https://mlflow.org/docs/latest/genai/tracing/observe-with-traces/masking) oferece proteção adicional. Testar os artefatos com marcadores sintéticos antes de compartilhá-los e definir acesso, retenção e descarte.
