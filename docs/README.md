# Documentação do Equilibrium

O Equilibrium é um diário emocional conversacional. Esta referência descreve a API de `integration/backend-v2` (autenticação local `/v1/auth/*`, pool de conexões, MLOps, robustez do worker e `pgvector`), com dependências de desenvolvimento em `backend/requirements-dev.txt`. Exemplos de requisição usam dados sintéticos. Os planos de evolução estão identificados separadamente.

## Por onde começar

| Quero… | Comece por | Continue em |
|---|---|---|
| Entender a proposta do produto | [Visão do produto](produto/visao-geral.md) | [Regras e glossário](produto/regras-de-negocio.md) |
| Executar localmente | [Ambiente e provedores](desenvolvimento/ambiente-local.md) | [Tutorial de integração](api/integracao.md) |
| Integrar um cliente | [Contrato HTTP](api/contrato.md) | [Erros](api/contrato.md#33-contrato-de-erros) e [idempotência](api/contrato.md#34-idempotência-e-revisões) |
| Entender a persistência | [Arquitetura atual](arquitetura/visao-geral.md) | [Módulos](arquitetura/backend.md) e [modelo de dados](arquitetura/banco-de-dados.md) |
| Acompanhar um turno | [Assistente e ferramentas](ia/assistente.md) | [RAG](ia/rag.md) e [segurança e privacidade](ia/seguranca.md) |
| Acompanhar um relatório | [Mensageria e worker](arquitetura/mensageria.md) | [Consulta de relatórios](api/contrato.md#313-relatórios) |
| Validar uma instalação | [Implantação e persistência](operacao/deploy.md) | [Testes e evidências](desenvolvimento/testes.md) |

## Próximas mudanças

A [proposta consolidada](propostas/evolucao-backend.md) descreve o monólito modular, cadastro e sessão, validação do pgvector e manutenção do RabbitMQ. O [piloto de MLOps](ia/mlops.md) define como comparar versões. Consulte o [registro de decisões](decisoes/README.md) antes de tratar uma proposta como aprovada.

## Como contribuir

Use nomes em português e `kebab-case`, exemplos sintéticos, links relativos e diagramas Mermaid. Mantenha os campos da API no OpenAPI e explique fluxos e exceções aqui. Atualize o guia afetado no mesmo PR que alterar o comportamento. A [tabela de correspondência](arquitetura-backend.md) resolve as referências numéricas antigas dos comentários no código.
