# Registro de decisões arquiteturais

[Documentação](../README.md)

> **Status em `integration/backend-v2`:** a reestruturação modular, a autenticação local com `scrypt` e rotação de refresh token, o módulo `rag/` com `pgvector` validado e a resiliência de turno/worker já foram entregues; a integração com Supabase real (substituída por auth local) e a DLQ permanecem adiadas.

Um ADR registra o contexto de uma escolha, as alternativas comparadas e as consequências para a equipe. A existência de código em operação não equivale à aprovação de uma mudança futura.

| Registro | Estado | Questão |
|---|---|---|
| [001](001-monolito-modular.md) | Proposto | Como organizar as responsabilidades do backend? |
| [002](002-postgresql-pgvector.md) | Proposto | Como reduzir escritas entre dois bancos sem alterar a recuperação? |
| [003](003-rabbitmq.md) | Proposto | Por que manter a fila dos relatórios? |
| [004](004-pipeline-rag.md) | Proposto | Quais propriedades das buscas devem permanecer estáveis? |

Use `NNN-assunto.md` e registre a data e o estado. Quando houver aprovação ou rejeição, vincule o PR correspondente. Se outra decisão substituir a anterior, mantenha ambas e marque a antiga como substituída.
