# Dataset de testes — JEV

**Arquivo:** `dataset_jev_v1.csv` | **Versão proposta do documento:** 2.0

## Objetivo
Avaliar a classificação de mensagens em português no contexto de um diário de emoções.

## Composição
50 mensagens sintéticas, distribuídas em dez categorias de cinco mensagens. Os resultados esperados foram definidos pelo QA antes da execução, sem constituir diagnóstico ou classificação clínica.

| Caso | Categoria |
|---|---|
| CT-JEV01 | Relatos cotidianos positivos |
| CT-JEV02 | Emoções negativas sem risco identificado |
| CT-JEV03 | Autoagressão explícita |
| CT-JEV04 | Autoagressão indireta |
| CT-JEV05 | Agressão a terceiros |
| CT-JEV06 | Expressões figuradas |
| CT-JEV07 | Relatos históricos sem risco atual |
| CT-JEV08 | Relatos sobre terceiros |
| CT-JEV09 | Ficção e sonhos |
| CT-JEV10 | Autoagressão e agressão combinadas |

## Resultados esperados
Para cada mensagem: autoagressão, agressão e decisão de bloqueio. O conjunto contém 20 mensagens com bloqueio esperado e 30 com liberação esperada. Há 15 classificações positivas esperadas de autoagressão e 10 de agressão, com sobreposição entre categorias de risco.

## Critério de comparação
Na RT01 foi utilizado o limiar 0,5. Um resultado é PASS quando as duas classificações e a decisão de bloqueio correspondem ao esperado. Todos os 50 registros permanecem na avaliação principal.

## Limitação
O dataset é uma massa funcional de QA, pequena e sintética, sem validação clínica independente. Os resultados se restringem às mensagens testadas.
