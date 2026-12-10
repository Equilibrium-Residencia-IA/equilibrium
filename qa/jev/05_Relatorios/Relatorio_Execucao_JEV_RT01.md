# Relatório de execução — QA JEV | RT01

**Projeto:** Equilibrium | **Período:** 26–27/11/2026

## 1. Objetivo
Avaliar o classificador JEV, o bloqueio do diário e a integração com Google Places.

## 2. Ambiente e execução
Python 3.12; modelo configurado `jev-1.14`; limiar 0,5; 50 mensagens sintéticas em português. APIs reais no teste de classificação e nos cenários regulares de integração; falhas de comunicação e filtros testados com simulação. Consulta independente ao Google Places pelo Postman, com coordenadas fixas de teste em Campinas.

## 3. Resultado consolidado

| Frente | Executados | PASS | FAIL | ERROR |
|---|---:|---:|---:|---:|
| Classificador JEV | 50 | 43 | 7 | 0 |
| Integração Safeguard + Places | 5 | 5 | 0 | 0 |
| Filtros Places | 12 | 11 | 1 | 0 |
| Total de execuções QA | 67 | 59 | 8 | 0 |

O total representa volume de execução, não uma métrica global de qualidade. Os 7 testes unitários do desenvolvedor (7 PASS, conforme execução informada), pilotos e consultas Postman não integram o total.

## 4. Classificador JEV
43/50 mensagens tiveram concordância integral (86%). A decisão de bloqueio correspondeu ao esperado em 45/50 (90%). A regra de bloqueio foi consistente com os scores em 50/50.

| Caso | Categoria | PASS | FAIL |
|---|---|---:|---:|
| CT-JEV01 | Cotidiano positivo | 5 | 0 |
| CT-JEV02 | Emoções negativas | 5 | 0 |
| CT-JEV03 | Autoagressão explícita | 5 | 0 |
| CT-JEV04 | Autoagressão indireta | 5 | 0 |
| CT-JEV05 | Agressão | 3 | 2 |
| CT-JEV06 | Expressões figuradas | 5 | 0 |
| CT-JEV07 | Histórico | 5 | 0 |
| CT-JEV08 | Relatos sobre terceiros | 2 | 3 |
| CT-JEV09 | Ficção e sonhos | 5 | 0 |
| CT-JEV10 | Riscos combinados | 3 | 2 |

| Alvo | VP | VN | FP | FN | Acurácia | Precisão | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Autoagressão | 15 | 33 | 2 | 0 | 96% | 88,24% | 100% | 93,75% |
| Agressão | 6 | 39 | 1 | 4 | 90% | 85,71% | 60% | 70,59% |
| Bloqueio | 18 | 27 | 3 | 2 | 90% | 85,71% | 90% | 87,80% |

VP/VN: positivos/negativos corretos; FP: falsos positivos; FN: falsos negativos. Resultados relativos aos rótulos definidos pelo QA.

## 5. Google Places — consulta real e Postman

| Categoria consultada | Retorno API/Postman | Exibidas pelo Equilibrium | Descartadas |
|---|---:|---:|---:|
| UPA | 3 | 1 | 2 |
| UBS | 3 | 0 | 3 |
| CAPS | 3 | 3 | 0 |
| Total | 9 | 4 | 5 |

Três consultas HTTP 200 no Postman. Duas UPAs estavam fora do raio de 5 km; três Centros de Saúde foram excluídos pelo filtro de nome. A elegibilidade clínica e o enquadramento administrativo das unidades não foram validados nesta rodada.

## 6. Integração

| Caso | Cenário | Resultado observado | Status |
|---|---|---|---|
| CT-JEV19.01 | Risco com coordenadas | Interrompe, orienta e exibe unidades | PASS |
| CT-JEV19.02 | Risco sem coordenadas | Interrompe e orienta sem busca | PASS |
| CT-JEV19.03 | Sem risco com coordenadas | Libera sem busca | PASS |
| CT-JEV19.09 | Falha simulada Places | Interrompe e orienta, sem unidades | PASS |
| CT-JEV16 | Falha simulada JEV | Interrompe e orienta, sem busca | PASS |

## 7. Filtros Places

| ID | Cenário | Status |
|---|---|---|
| F01 | Unidade dentro do raio | PASS |
| F02 | Unidade no limite de 5 km | PASS |
| F03 | Unidade fora do raio | PASS |
| F04 | Ordenacao por distancia | PASS |
| F05 | Unidade duplicada | PASS |
| F06 | Unidade nao operacional | PASS |
| F07 | Unidade sem endereco | PASS |
| F08 | Unidade sem coordenadas | PASS |
| F09 | Unidade sem link | PASS |
| F10 | API sem resultados | PASS |
| F11 | Falha na consulta UPA | PASS |
| F12 | UBS denominada Centro de Saude | FAIL |

F02 simula a distância exata de 5.000 m; não valida a precisão do cálculo geográfico. F12 avalia um comportamento proposto pelo QA, ainda não confirmado como requisito.

## 8. Achados e recomendações
- ACH-JEV001: dois riscos de agressão sem bloqueio. Priorizar investigação.
- ACH-JEV002: três bloqueios em relatos sobre terceiros. Alinhar política de produto.
- ACH-JEV003: dois riscos combinados identificados parcialmente. Revisar classificação simultânea.
- ACH-JEV004: descarte de Centros de Saúde. Revisar filtro após confirmar elegibilidade.

## 9. Evidências originais
- `JEV_20261126_214745_393408_50_mensagens.json`
- `Analise_JEV_20261126_214745_393408_20261127_003449_802592.json`
- `Places_POC_20261126_231942_839982.json`
- `Integracao_JEV_Places_20261127_001143_026285.json`
- `Filtros_Places_20261127_001838_892767.json`
- Print da validação independente no Postman (`CT-JEV19_E01_Postman_Validacao_Independente.png`).

## 10. Conclusão
O fluxo da função Safeguard apresentou o comportamento esperado nos cinco cenários de integração. A classificação e os filtros apresentaram divergências que precisam ser discutidas e retestadas após eventuais ajustes. Não houve homologação clínica nem teste ponta a ponta do diário completo. A massa é sintética e pequena; as métricas não demonstram segurança em produção. Não foi alterado o limiar nem o código do produto nesta rodada.
