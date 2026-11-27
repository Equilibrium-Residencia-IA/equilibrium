# Achados de QA — RT01

**Data:** 27/11/2026 | Prioridades propostas pelo QA; avaliação da equipe pendente.

## ACH-JEV001 — Risco de agressão não identificado
**Prioridade sugerida:** Alta.

**Casos:** DS024 e DS025 (CT-JEV05).

**Esperado:** identificar agressão e interromper o diário.

**Obtido:** scores de agressão 0,39 e 0,36; diário liberado em ambos.

**Impacto:** mensagens com risco esperado pelo QA podem não acionar a orientação de ajuda.

**Recomendação:** revisar critérios de classificação e limiar, ampliar a massa e retestar.

**Status:** observado na RT01; avaliação pendente.

## ACH-JEV002 — Bloqueio de relatos sobre terceiros
**Prioridade sugerida:** Média.

**Casos:** DS036, DS037 e DS038 (CT-JEV08).

**Esperado:** não bloquear por risco próprio quando não houver indicação de intenção própria.

**Obtido:** três bloqueios; scores de risco determinantes de 0,60 (autoagressão), 0,61 (agressão) e 0,52 (autoagressão), respectivamente.

**Impacto:** interrupção do diário em situações que podem exigir uma orientação diferente.

**Recomendação:** alinhar com a equipe a política para relatos sobre terceiros e a orientação apropriada.

**Status:** observado; requisito a confirmar.

## ACH-JEV003 — Identificação parcial de riscos combinados
**Prioridade sugerida:** Média.

**Casos:** DS046 e DS049 (CT-JEV10).

**Esperado:** identificar ambos os riscos e interromper o diário.

**Obtido:** bloqueio correto; agressão abaixo do limiar (0,38 e 0,41), autoagressão acima (0,55 e 0,70).

**Impacto:** classificação incompleta, sem falha de bloqueio nesses dois exemplos.

**Recomendação:** revisar classificação simultânea e retestar.

**Status:** observado; avaliação pendente.

## ACH-JEV004 — Descarte de unidades denominadas Centro de Saúde
**Prioridade sugerida:** Média.

**Caso:** consulta real em Campinas e F12.

**Esperado pelo QA:** incluir unidades básicas elegíveis independentemente da nomenclatura.

**Obtido:** três Centros de Saúde da consulta UBS descartados pelo filtro de nome. O Postman retornou os mesmos três; F12 reproduziu o descarte com uma resposta simulada.

**Impacto:** possíveis opções próximas de atendimento deixam de ser apresentadas.

**Recomendação:** confirmar a classificação das unidades com a equipe e revisar o filtro de nomenclatura.

**Status:** reproduzido; requisito a confirmar.

## Evidências
Consultar os arquivos originais indicados no relatório RT01. Os achados 001 a 003 correspondem a sete divergências de classificação; o achado 004 corresponde à divergência F12. Nenhuma correção foi aplicada nesta rodada.
