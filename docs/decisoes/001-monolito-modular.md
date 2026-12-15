# ADR 001 · Modularizar o backend por funcionalidade

[Documentação](../README.md)

**Proposto** · 14/12/2026 · [Registro](README.md) · [Plano detalhado](../propostas/evolucao-backend.md#estrutura)

## Contexto

A rota, o agente e o repositório decidem partes do mesmo turno. Isso dificulta reproduzir uma falha de gravação.

## Decisão proposta

Manter FastAPI e worker no mesmo projeto, com serviços de aplicação por operação. Preservar entradas antigas durante a extração.

## Alternativas

Manter a divisão atual perpetua a dispersão. Microsserviços acrescentariam fronteiras de rede às operações que já precisam de consistência.

## Consequências e validação

Testar envio, replay e falha parcial sem servidor ou modelo. A migração exige manter os imports dos consumidores existentes.
