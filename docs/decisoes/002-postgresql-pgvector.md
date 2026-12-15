# ADR 002 · Avaliar PostgreSQL com pgvector

[Documentação](../README.md)

**Proposto** · 14/12/2026 · [Registro](README.md) · [Plano detalhado](../propostas/evolucao-backend.md#migracao)

## Contexto

A ação e a revisão do diário ficam no PostgreSQL, mas o Momento é persistido no Chroma. Uma falha pode separar esses efeitos.

## Decisão proposta

Comparar os adaptadores com vetores idênticos. Migrar referências e depois Momentos apenas após validar equivalência e restauração.

## Alternativas

Conservar o Chroma mantém a separação da carga vetorial e exige reconciliação entre bancos.

## Consequências e validação

Verificar filtros, qualidade, latência e uso de recursos sob carga. Bloquear a troca sem ensaio de retorno após novas gravações.
