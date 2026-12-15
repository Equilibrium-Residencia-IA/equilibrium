# ADR 003 · Manter RabbitMQ nos relatórios

[Documentação](../README.md)

**Proposto** · 14/12/2026 · [Registro](README.md) · [Plano detalhado](../propostas/evolucao-backend.md#fila)

## Contexto

A API aceita pedidos assíncronos, com outbox no PostgreSQL e entrega de IDs ao worker.

## Decisão proposta

Preservar o broker para distribuir relatórios. Manter autorização e controle de tentativa no backend e no banco.

## Alternativas

Uma fila em PostgreSQL simplificaria a operação de serviços, mas exigiria implementar e validar a distribuição de pedidos durante a migração vetorial.

## Consequências e validação

Monitorar atrasos e reentregas. Testar perda de confirmação e expiração da tentativa. A conversa continua fora da fila.
