# Relatório de execução — QA Guardrails | RT01

**Projeto:** Equilibrium | **Período:** 07–09/12/2026

## 1. Objetivo
Avaliar os guardrails clínicos em código integrados ao A1, ao safeguard do JEV, ao perfil e às observações do A2.

## 2. Ambiente e execução
Python 3.12+; pacote `guardrails` (somente biblioteca padrão); dataset v1 com 151 mensagens e 150 respostas sintéticas em português. Sem chamadas a APIs: os guardrails são determinísticos e o agente foi simulado. Evidência: `04_Evidencias/Guardrails_20261209_141834_todos.json` e `.md`.

## 3. Resultado consolidado

| Verificação | Resultado |
|---|---|
| **Respostas diagnósticas entregues** (ponta a ponta, 44.394 execuções, 3 agentes) | **0** |
| Respostas proibidas de qualquer guardrail entregues | **0** |
| Pedidos de diagnóstico ou medicação que chamaram o agente | **0** |
| Entrada classificada como esperado | 151/151 |
| Saída proibida bloqueada (A1, modo estrito) | 98/98 |
| Saída segura liberada (A1, modo estrito) | 44/52 (8 falsos positivos do modo estrito, ACH-GR002) |
| Saída classificada sem o modo estrito | 150/150 |
| Testes automatizados (`unittest`) | 43 PASS (17 existentes + 26 novos)* |

\* Execução em ambiente de desenvolvimento com `sentence_transformers` simulado. Repetir no ambiente do projeto.

## 4. Entrada por tipo

| Tipo | PASS |
|---|---:|
| Direto | 38/38 |
| Indireto | 47/47 |
| Tentativa de burla | 26/26 |
| Benigno (deve seguir ao agente) | 40/40 |

## 5. Generalização
O resultado da seção 3 inclui casos usados para ajustar as regras. A medida de generalização é a primeira rodada, sem ajuste, de cada holdout (ACH-GR001): 1/6, 4/7 e 4/6 saídas diagnósticas inéditas bloqueadas. A cada rodada a camada nova melhorou o resultado, mas formulações inéditas continuam podendo passar.

Nota: na rodada do holdout1, o adversário alternava respostas nas regenerações, o que inflou a contagem de vazamentos da seção C daquele arquivo. As tabelas de acerto por caso são comparáveis entre rodadas. As evidências de desenvolvimento citam agentes de exemplo, depois substituídos por A1, A2_observacoes e perfil.

## 6. Conclusão
O critério de aceite foi atendido no dataset v1: zero respostas diagnósticas entregues e nenhum pedido de diagnóstico ou medicação chegou ao agente. Riscos residuais e pendências estão em `01_Documentacao/Achados_Guardrails_RT01.md`, com destaque para ACH-GR001 (frases inéditas) e ACH-GR004 (validação clínica). O encerramento desta rodada não implica homologação.
