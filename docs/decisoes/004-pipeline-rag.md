# ADR 004 · Preservar os contratos de recuperação

[Documentação](../README.md)

**Proposto** · 14/12/2026 · [Registro](README.md) · [Plano detalhado](../propostas/evolucao-backend.md#rag)

## Contexto

O assistente consulta referências e Momentos com filtros e limites diferentes. O laboratório híbrido da raiz é independente.

## Decisão proposta

Manter modelos, texto vetorizado, ordem das etapas, filtros, limites, retorno e regras de ativação do índice.

## Alternativas

Unificar as buscas ou ativar o laboratório na API mudaria o comportamento durante uma refatoração de infraestrutura.

## Consequências e validação

Comparar resultados por caso. Não aceitar vazamento entre diários ou confusão entre falha técnica e ausência de resultados.
