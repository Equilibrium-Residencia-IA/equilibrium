# Equilibrium — estado atual do projeto

Revisão de 11 de dezembro de 2026 sobre a branch `dev`, commit `9a2f1c8`, merge do PR #20. A seção do assistente inclui a revisão local posterior do roteiro e das gravações automáticas, identificada pela versão de prompt.

[Visão geral](#1-visão-geral) · [API HTTP](#3-api-http-e-identidade) · [Persistência](#4-persistência-e-limites-entre-chat-momento-e-perfil) · [Assistente e tools](#5-assistente-do-diário-segurança-do-turno-e-tools) · [RAG](#6-rag-e-recuperação-de-contexto) · [Relatórios](#7-relatórios-e-processamento-assíncrono) · [Execução local](#9-execução-local-serviços-e-variáveis) · [QA](#11-qa-e-evidências-de-execução)

## 1. Visão geral

O Equilibrium é um diário emocional com um assistente conversacional. A pessoa conversa com o assistente, que pode propor registros de experiências e atualizações de contexto pessoal. O backend faz triagem de risco antes do agente, valida a resposta, registra efeitos elegíveis e devolve ao cliente o que mudou. Relatórios consultam os Momentos do diário e agregam ocorrências e emoções por período. [Composição da API](../backend/src/equilibrium/api/app.py#L74) · [Serviço de turno](../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Worker](../backend/src/equilibrium/bordas/broker/worker.py)

| Área | Estado na `dev` |
|---|---|
| Cliente móvel | `app/` contém o README da proposta em Expo Router. |
| API multiusuário | FastAPI com autenticação JWT, Chat, Perfil, Momentos, onboarding, apoio próximo, desfazer e relatórios. |
| Conversa | Assistente via LangChain no serviço de turno. As rotas e os repositórios são integrados no entry point real. |
| Memória | Histórico da conversa ativa no PostgreSQL, Perfil no PostgreSQL e Momentos no ChromaDB. |
| Conteúdo de referência | Corpus Markdown e manifesto versionados. O índice Chroma precisa ser construído, validado e ativado no ambiente. |
| Relatórios | Processamento assíncrono com PostgreSQL, RabbitMQ e worker. O resultado inclui contagens, cobertura da classificação emocional e síntese textual opcional. |
| Terminal | O chat e o relatório legados continuam com scripts e armazenamento próprios. |
| Infraestrutura | Compose de desenvolvimento sobe PostgreSQL e RabbitMQ. API e worker têm entry points Python separados. |

[Cliente móvel](../app/README.md) · [Infraestrutura local](../docker-compose.yml) · [Contrato do domínio](../backend/src/equilibrium/dominio/CONTRATO.md)

```mermaid
flowchart LR
    Cliente["Cliente HTTP com JWT"] --> API["FastAPI"]
    API --> Turno["Serviço de turno"]
    API --> PG[("PostgreSQL")]
    API --> Chroma[("ChromaDB")]
    Turno --> PG
    Turno --> Chroma
    Turno --> JEV["OpenCode / JEV"]
    Turno --> Groq["Groq / modelo conversacional"]
    API --> Places["Google Places em apoio próximo"]
    PG --> Outbox["Outbox de relatórios"]
    Outbox --> Broker["RabbitMQ"]
    Broker --> Worker["Worker de relatórios"]
    Worker --> Chroma
    Worker --> PG
```

### Organização do repositório

| Caminho | Responsabilidade |
|---|---|
| `backend/src/equilibrium/api/` | Fábricas FastAPI, rotas, dependências, erros e middleware de correlação. |
| `backend/src/equilibrium/dominio/` | Tipos, portas e fakes usados pelos serviços e testes. |
| `backend/src/equilibrium/agentes/anamnese_checkin/` | Assistente, orquestração do turno, prompt, tools e código legado do terminal. |
| `backend/src/equilibrium/agentes/analise/` | Lógica de análise do fluxo legado. O worker da API está em `bordas/broker/`. |
| `backend/src/equilibrium/bordas/` | Adaptadores PostgreSQL, Chroma e RabbitMQ, identidade, configuração de provedores e logs. |
| `backend/src/equilibrium/{jev,guardrails,privacidade,integracoes}/` | Triagem, emoções, políticas clínicas, tratamento de identificadores, busca e provedores. |
| `backend/migrations/` | Evolução do esquema PostgreSQL, aplicada em ordem de nome. |
| `backend/tests/` | Suíte automatizada do backend com fakes, PostgreSQL, Chroma e testes de integração. |
| `rag/` | Corpus e manifesto das referências, junto ao pipeline de corpus legado. |
| `qa/` | Planos, datasets, scripts e evidências de JEV, Places e guardrails. |
| `app/` | Direção do cliente móvel. |

### Glossário

| Termo | Significado no projeto |
|---|---|
| **Conta** | Usuário autenticado, resolvido pelo backend. Cada conta tem um diário. |
| **Diário** | Agrupador privado dos Momentos da conta. Sua revisão ajuda a validar leituras de relatórios. |
| **Chat** | Conversa ativa da conta. O histórico de mensagens está ligado à conversa. |
| **Turno** | Uma mensagem enviada ao assistente e a execução correspondente, identificada por chave de idempotência dentro do Chat. |
| **Recibo de turno** | Resultado persistido para responder a reenvios e informar estado, texto e efeitos conforme o desfecho. |
| **Momento** | Experiência ou situação vivida, sustentada por um trecho da fala da pessoa. A data em que aconteceu pode ficar desconhecida. |
| **Perfil** | Memórias pessoais consultadas entre conversas. Inclui preferências, contexto recorrente e itens do onboarding. |
| **Onboarding ou anamnese** | Formulário versionado. Campos e regras determinísticas transformam respostas em memórias do Perfil. |
| **Ação** | Registro interno de uma mutação. Identifica o alvo, o estado da escrita e, quando disponível, a informação necessária para desfazer. |
| **Efeito** | Representação pública de uma alteração confirmada, com identificadores e resumo. |
| **Triagem** | Avaliação de risco que controla se o turno pode seguir para o agente. |
| **Classificação emocional** | Avaliação do trecho de um Momento. Cada score representa confiança do classificador. |
| **Guardrail** | Regra de entrada ou saída que pode limitar a instrução do assistente ou substituir o texto entregue. |
| **RAG** | Busca de material para contextualizar uma resposta. Aqui há buscas separadas para Momentos privados e para referências documentais. |
| **Embedding** | Vetor usado para ordenar textos por similaridade. O Chroma indexa o resumo do Momento e os trechos de referência. |
| **Outbox** | Registro PostgreSQL de uma mensagem a publicar no broker. Nasce na mesma transação que o job. |
| **Lease** | Prazo da tentativa de um job. O token da tentativa autoriza a gravação final enquanto vigente. |
| **Identificadores de correlação** | IDs de requisição e rastreamento usados para relacionar logs e erros de uma operação. |

## 2. Stack e pontos de entrada

| Componente | Tecnologia e uso |
|---|---|
| Backend | Python 3.12 ou superior, FastAPI, Pydantic, Uvicorn. |
| Agente | LangChain `create_agent` e provedor `langchain-groq`. LangGraph é dependência do projeto e também aparece no checkpointer do terminal legado. |
| Restrições declaradas | `langchain>=1.6,<1.7`, `langchain-groq>=1.2,<1.3`, `langgraph>=1.3.2,<1.4`, `groq>=0.30.0,<1.0.0`. |
| Banco relacional | PostgreSQL 17 no Compose, acessado via psycopg. |
| Banco vetorial | ChromaDB persistente. Embeddings locais com Sentence Transformers e `paraphrase-multilingual-MiniLM-L12-v2`. |
| Mensageria | RabbitMQ 4-management no Compose, acessado via pika. |
| Provedores externos | JEV/OpenCode para triagem e emoções, Groq para o assistente, Google Places para apoio próximo. |
| Sessão | PyJWT, HS256 e token de acesso de 15 minutos. |

[Dependências](../backend/pyproject.toml) · [Embeddings](../backend/src/equilibrium/integracoes/armazenamento.py) · [Identidade](../backend/src/equilibrium/bordas/identidade.py#L23)

| Entrada | Uso |
|---|---|
| `equilibrium.api.principal:app` | API com repositórios e serviço de turno reais. |
| `equilibrium.api.app:criar_app` | Fábrica injetável. Sem serviço de turno injetado, seleciona a resposta provisória usada em testes. |
| `backend/scripts/worker.py` | Processo de publicação, reconciliação de jobs e consumo de relatórios da API. |
| `backend/scripts/migrar.py` | Aplica migrações e registra o nome de cada arquivo em `schema_migrations`. |
| `backend/scripts/semear.py` | Cria as contas de desenvolvimento `dev-1` e `dev-2` e seus diários de forma idempotente. |
| `backend/scripts/chat_a1.py` | Conversa legada pelo terminal. |
| `backend/scripts/relatorio_a2.py` | Relatório legado sob demanda pelo terminal. |

[Entrada ASGI](../backend/src/equilibrium/api/principal.py) · [Fábrica e composição](../backend/src/equilibrium/api/app.py) · [Scripts](../backend/scripts/)

## 3. API HTTP e identidade

As rotas `/v1` recebem `Authorization: Bearer <JWT>`. O backend valida a assinatura HS256, a expiração e o `sub` UUID. Em seguida, verifica a conta ativa e resolve o diário associado no PostgreSQL. As rotas usam essa identidade para escopar recursos. O código tem uma função interna de emissão para desenvolvimento. Login, renovação e emissão pública de JWT dependem de integração adicional. A API exige um segredo próprio quando `AMBIENTE` está definido como `homologacao` ou `producao`. [Dependências HTTP](../backend/src/equilibrium/api/deps.py) · [Identidade](../backend/src/equilibrium/bordas/identidade.py#L23)

### Catálogo de rotas

A versão auditada tem 22 operações HTTP de aplicação, incluindo as duas sondas públicas.

| Método e rota | Entrada principal | Resposta esperada |
|---|---|---|
| GET `/health` | Pública | `200`, estado do processo. |
| GET `/ready` | Pública | `200` com PostgreSQL e RabbitMQ disponíveis ou `503` degradado. |
| GET `/v1/me` | JWT | IDs da conta e do diário. |
| GET `/v1/chat/ativo` | JWT | Conversa ativa ou `null`, primeiro lote de mensagens e cursor. |
| POST `/v1/chat/ativo` | `conversa_esperada`, `confirmar_exclusao` | Criação ou substituição da conversa ativa. |
| GET `/v1/chats/{conversa_id}/mensagens` | Cursor opcional | Próximo lote da conversa ativa autorizada. |
| POST `/v1/chats/{conversa_id}/turnos` | `Idempotency-Key`, `mensagem` | Recibo de turno ou erro técnico. |
| GET `/v1/momentos` | `inicio`, `fim`, `categoria`, `cursor` opcionais | Momentos do diário autorizado. O adaptador Chroma carrega os resultados da consulta sem paginação efetiva. |
| GET `/v1/momentos/{id}` | ID | Momento da conta, incluindo trecho, resumo e classificação. |
| PATCH `/v1/momentos/{id}` | `revisao` e campos alterados | Momento atualizado. Uma alteração no trecho original dispara reclassificação. |
| DELETE `/v1/momentos/{id}` | `revisao` no corpo | `204` após exclusão. |
| GET `/v1/perfil/memorias` | Filtro opcional `estado` | Itens do Perfil da conta. |
| POST `/v1/perfil/memorias` | `tipo`, `texto`, `origem` e campos opcionais | `201` com memória criada. |
| PATCH `/v1/perfil/memorias/{id}` | `revisao` e campos alterados | Memória atualizada. |
| DELETE `/v1/perfil/memorias/{id}` | `revisao` no corpo | `204` após exclusão. |
| GET `/v1/perfil/onboarding` | JWT | Formulário publicado vigente, campos e respostas da conta. |
| PUT `/v1/perfil/onboarding` | `versao_formulario`, `respostas` | Validação do formulário e atualização determinística do Perfil. |
| POST `/v1/acoes/{acao_id}/desfazer` | ID da ação | Desfaz uma ação elegível e devolve o desfecho. |
| POST `/v1/apoio-proximo` | `turno_id`, `latitude`, `longitude` | Resultado opcional de busca após alerta confirmado. |
| POST `/v1/relatorios` | `Idempotency-Key`, `inicio`, `fim`, `sintese` | `202` com `relatorio_id` e estado. |
| GET `/v1/relatorios` | JWT | Lista dos relatórios do diário. |
| GET `/v1/relatorios/{relatorio_id}` | ID público | Estado, período, contagens, cobertura e campos de síntese. |

[Chat e turnos](../backend/src/equilibrium/api/rotas.py#L193) · [Momentos](../backend/src/equilibrium/api/rotas_momentos.py#L78) · [Perfil](../backend/src/equilibrium/api/rotas_perfil.py#L81) · [Onboarding](../backend/src/equilibrium/api/rotas_onboarding.py#L83) · [Ações](../backend/src/equilibrium/api/rotas_acoes.py#L51) · [Apoio próximo](../backend/src/equilibrium/api/rotas_apoio.py#L92) · [Relatórios](../backend/src/equilibrium/api/rotas_relatorios.py#L82)

### Exemplo de conversa

Criar a primeira conversa via `POST /v1/chat/ativo`.

```json
{
  "conversa_esperada": null,
  "confirmar_exclusao": false
}
```

Para substituir a conversa, o cliente envia o ID que acredita estar ativo e `confirmar_exclusao: true`. O PostgreSQL encerra a anterior e cria a nova. A rota deixa de servir o histórico da conversa encerrada. A substituição conserva as linhas da conversa anterior e de suas mensagens no banco. A conversa ativa só pode pertencer à própria conta. [Rotas de Chat](../backend/src/equilibrium/api/rotas.py#L199) · [Repositório de Chat](../backend/src/equilibrium/bordas/postgres/chat.py)

Enviar um turno com `Idempotency-Key: exemplo-turno-001` no cabeçalho e `POST /v1/chats/{conversa_id}/turnos`.

```json
{
  "mensagem": "Ontem apresentei um trabalho e fiquei nervosa."
}
```

O cliente recebe `turno_id`, `estado`, `resposta`, `efeitos` e, quando aplicável, o sinal de apoio próximo. Cada efeito pode carregar `acao_id`, `tipo`, `recurso_id`, `resumo`, datas, classificação e indicação de desfazer. Uma resposta breve pode chegar com a lista de efeitos vazia. A API verifica a chave por conversa e compara o SHA-256 do corpo JSON canonizado. Um reenvio com o mesmo corpo reutiliza o resultado ou retoma a reconciliação. Uma chave reaproveitada com outro corpo gera conflito. [Schemas e fluxo de turno](../backend/src/equilibrium/api/rotas.py#L65) · [Reserva e recibo](../backend/src/equilibrium/api/rotas.py#L241)

| Resultado | HTTP | Significado |
|---|---|---|
| `respondido` | 200 | A aplicação entregou uma resposta, que pode ser texto fixo de guardrail. |
| `interrompido_por_risco` | 200 | Triagem ou reforço identificou risco. O cliente recebe orientação e pode consultar apoio próximo quando elegível. O sinal indica elegibilidade, mesmo que Places esteja indisponível. |
| `triagem_indisponivel` | 200 | A avaliação de risco faltou ou falhou. O turno entrega a orientação correspondente. |
| `turno_em_processamento` | 409 | A chave já está em processamento ou existe outra execução em andamento na conversa. |
| `turno_em_reconciliacao` | 409 | Pelo menos uma gravação precisa ser verificada, reaproveitando os IDs originais. |
| `chave_idempotencia_em_conflito` | 409 | A chave foi usada com outro corpo. |
| `turno_falhou` | 503 | Falha técnica. O recibo pode trazer efeitos de gravações já confirmadas. |

A camada HTTP devolve erros de domínio com `codigo`, `mensagem` e `request_id`. Erros de turno podem incluir `turno_id` e `efeitos`. A validação de campos do FastAPI usa a estrutura `detail` com HTTP `422`. Um recurso fora do escopo da conta recebe `404`. Sessão inválida recebe `401`. O onboarding acrescenta erros de validação por campo. [Erros da API](../backend/src/equilibrium/api/erros.py) · [Erros de turno](../backend/src/equilibrium/api/rotas.py#L109)

### Apoio próximo e localização

A localização entra em `POST /v1/apoio-proximo` após um turno encerrado por risco. O cliente envia explicitamente o `turno_id` e coordenadas. O backend verifica identidade, conversa ativa, alerta confirmado e validade temporal, por padrão 15 minutos a partir do aceite do turno. Coordenadas fora da faixa válida recebem `422`. Turno de outra conta ou de conversa encerrada recebe `404`. Turno próprio inelegível ou expirado recebe `409`. O limite padrão por usuário é de cinco consultas em 600 segundos, em memória do processo, com `429` ao exceder. [Validação e limite](../backend/src/equilibrium/api/rotas_apoio.py)

A borda consulta Google Places, quando habilitado, para UBS, UPA e CAPS, filtra pelo raio de 5 km e ordena unidades válidas por distância. A resposta expõe estado, unidades e possíveis categorias indisponíveis. A busca fica fora do agente e do broker. A rota usa as coordenadas para esta consulta e o módulo evita registrá-las em log. [Porta e integração Places](../backend/src/equilibrium/integracoes/apoio_proximo.py) · [Filtros Places](../backend/src/equilibrium/integracoes/places.py)

## 4. Persistência e limites entre Chat, Momento e Perfil

O PostgreSQL é a fonte das contas, conversas, Perfil, ações e relatórios. O ChromaDB guarda os Momentos e o índice de referências em coleções distintas. A API resolve `usuario_id` e `diario_id` na autenticação e usa esses identificadores para escopar as operações. [Identidade](../backend/src/equilibrium/bordas/identidade.py#L43) · [Repositório de Momentos](../backend/src/equilibrium/bordas/chroma/momentos.py) · [Índice de referências](../backend/src/equilibrium/integracoes/referencias.py)

### PostgreSQL e entidades relacionais

```mermaid
erDiagram
    USUARIOS ||--o| DIARIOS : possui
    USUARIOS ||--o{ CONVERSAS : tem
    CONVERSAS ||--o{ TURNOS : recebe
    CONVERSAS ||--o{ MENSAGENS : guarda
    TURNOS o|--o{ MENSAGENS : associa
    USUARIOS ||--o{ MEMORIAS_PERFIL : possui
    USUARIOS ||--o{ ACOES_DOMINIO : autoriza
    DIARIOS ||--o{ ACOES_DOMINIO : registra
    TURNOS o|--o{ ACOES_DOMINIO : origina
    DIARIOS ||--o{ JOBS_RELATORIO : solicita
    JOBS_RELATORIO ||--o{ MENSAGENS_OUTBOX : origina
    JOBS_RELATORIO ||--o| RELATORIOS : produz
    FORMULARIOS_ANAMNESE ||--o{ CAMPOS_ANAMNESE : define
```

O diagrama representa as chaves estrangeiras do PostgreSQL. A cardinalidade entre usuário e diário é zero ou um no esquema. A autenticação exige conta ativa com diário associado. As conversas encerradas podem continuar no banco, com no máximo uma ativa por usuário.

| Entidade | Chaves e vínculos | Campos e restrições relevantes |
|---|---|---|
| `usuarios` | `id` UUID, chave primária. | O par `emissor_identidade` e `id_externo` é obrigatório e único. `fuso_iana` é opcional. `estado` inicia como `ativo`. |
| `diarios` | `id` UUID. `usuario_id` referencia `usuarios.id` e é único. | `revisao` é um contador iniciado em zero e consultado pelo worker. |
| `conversas` | `id` UUID. `usuario_id` referencia `usuarios.id`. | `estado`, início e encerramento. Um índice único parcial limita o estado `ativa` a uma conversa por usuário. |
| `turnos` | `id` UUID. `conversa_id` referencia `conversas.id`. | `chave_idempotencia` única na conversa, `hash_requisicao`, `data_local`, estado, código técnico, `recibo` JSONB e horário de aceite. |
| `mensagens` | `id` UUID. `conversa_id` referencia a conversa. `turno_id` é opcional. | Texto, papel e ordem. A ordem é única dentro de cada conversa. |
| `memorias_perfil` | `id` UUID. `usuario_id` referencia `usuarios.id`. | Tipo, texto, origem, estado, prioridade, datas civis e revisão. A `chave_semantica`, quando preenchida, é única entre memórias ativas do usuário. O onboarding acrescenta `versao_formulario` e `valor_onboarding` JSONB. |
| `formularios_anamnese` | `versao` textual, chave primária. | Estado e horário de publicação. |
| `campos_anamnese` | Chave composta `(versao, campo_id)`. `versao` referencia o formulário. | Chave semântica, tipo de resposta, tipo de memória, modelo de texto, regras JSONB e ordem. |
| `acoes_dominio` | `id` UUID. Referencia usuário, diário e, opcionalmente, turno. | `dominio`, `operacao`, `alvo_id` textual, estado, revisões esperada e efetivada, `payload` JSONB e vencimento. O índice por diário e alvo acelera a consulta de pendências. |
| `jobs_relatorio` | `id` UUID interno e `relatorio_id` textual único. `diario_id` referencia o diário. | Intervalo inclusivo, opção de síntese, idempotência por diário, estado, tentativas, token, validade da tentativa e código de falha. |
| `mensagens_outbox` | `id` UUID. `job_id` referencia o job. | Tipo, versão e estado de publicação. Um índice parcial facilita localizar publicações pendentes. |
| `relatorios` | `id` textual público. `job_id` referencia o job e é único. | Revisão do diário, contagens e cobertura em JSONB, estado da síntese, observações e horário de geração. |

O vínculo entre o onboarding e o Perfil é lógico. O repositório usa o usuário e a chave semântica para encontrar a memória, e grava a versão como texto na própria memória. A tabela auxiliar `schema_migrations` registra os arquivos SQL já aplicados e o horário de aplicação. [Chat](../backend/migrations/0001_chat.sql) · [Perfil](../backend/migrations/0002_perfil.sql) · [Relatórios](../backend/migrations/0003_relatorios.sql) · [Ações](../backend/migrations/0004_acoes.sql) · [Onboarding](../backend/migrations/0005_onboarding.sql) · [Migrador](../backend/scripts/migrar.py)

### Dados de cadastro e vínculo com o diário

| Dado | Origem e uso |
|---|---|
| `emissor_identidade` | Identificador do sistema que fornece a identidade. Na semeadura local, é `dev`. |
| `id_externo` | Identificador da pessoa nesse emissor. As contas de teste usam `dev-1` e `dev-2`. |
| `fuso_iana` | Opcional. Um valor como `America/Sao_Paulo` orienta a data civil do turno. |
| `usuario_id` | UUID gerado no PostgreSQL. A função de emissão usa esse ID no campo `sub` do JWT. |
| `diario_id` | UUID de uma segunda linha, criada em `diarios` e vinculada pelo `usuario_id`. A API exige esse vínculo para aceitar a sessão. |

A semeadura atual cria a conta e o diário. A API pressupõe identidade provisionada e JWT válido. Nome, e-mail, telefone e senha ficam fora do esquema atual de contas. O onboarding grava respostas no Perfil depois da autenticação, conforme o formulário publicado. [Semeadura](../backend/scripts/semear.py) · [Esquema das contas](../backend/migrations/0001_chat.sql#L5) · [Validação do JWT](../backend/src/equilibrium/bordas/identidade.py#L43)

### ChromaDB e documentos vetoriais

| Coleção | ID, documento e embedding | Metadados |
|---|---|---|
| `momentos` | ID do Momento. O resumo é o documento e a entrada do modelo de embedding. | `diario_id`, `revisao`, `trecho_original`, `data_do_registro`, `categoria`, `envolve_conflito`, `estado_classificacao` e `emocoes_json`. Quando o dia do evento é conhecido, grava também `data_do_acontecimento` e `dia_ordinal`. |
| `referencias_<versao>` | ID derivado da fonte e da posição do trecho. O documento contém o trecho. O embedding usa título, seção e texto. | `fonte_id`, `titulo`, `secao`, `limitacao`, `arquivo` e `versao`. O ponteiro para a coleção ativa é um arquivo JSON no backend. |

`momentos` é uma coleção física compartilhada com escopo lógico por diário. O filtro `diario_id` restringe a busca antes do ranking. `dia_ordinal` é um inteiro derivado da data civil para filtros de período. Quando a data é desconhecida, as chaves do acontecimento ficam ausentes no Chroma e a API expõe a data como `null`. `emocoes_json` é uma string JSON com rótulo, grupo, score e origem. A coleção de referências é compartilhada por finalidade e não recebe dados do diário. [Metadados e filtros](../backend/src/equilibrium/bordas/chroma/momentos.py#L37) · [Busca por similaridade](../backend/src/equilibrium/bordas/chroma/momentos.py#L226) · [Ponteiro e indexação](../backend/src/equilibrium/integracoes/referencias.py#L169)

### Vínculos entre PostgreSQL e ChromaDB

```mermaid
flowchart LR
    subgraph Relacional["PostgreSQL"]
        Conta["usuarios.id"]
        Diario["diarios.id"]
        Memoria["memorias_perfil.id"]
        Alvo["acoes_dominio.alvo_id"]
        Job["jobs_relatorio.diario_id"]
        Resultado["relatorios"]
        Conta -->|"usuario_id"| Diario
        Conta -->|"usuario_id"| Memoria
        Diario -->|"diario_id"| Job
        Job -->|"job_id"| Resultado
        Alvo -.->|"dominio = perfil"| Memoria
    end
    subgraph Vetorial["ChromaDB"]
        Momento["momentos.id e metadata.diario_id"]
        Referencias["Coleção de referências versionada"]
    end
    Diario -.->|"escopo por diario_id"| Momento
    Alvo -.->|"dominio = momentos"| Momento
    Job -.->|"diário e intervalo"| Momento
    Indice["Arquivo referencias_ativo.json"] -.->|"seleciona a coleção"| Referencias
```

As setas tracejadas são vínculos resolvidos pelo código. O principal é a igualdade entre o UUID `diarios.id` do PostgreSQL e o valor `metadata.diario_id` de cada Momento. `acoes_dominio.alvo_id` aponta para o ID do recurso, conforme o `dominio`. Um job usa o mesmo diário com as datas inclusivas do pedido para ler a projeção de Momentos. O resultado agregado volta para o PostgreSQL. O broker transporta o ID do job e a versão da mensagem. [Ações](../backend/migrations/0004_acoes.sql) · [Projeção do worker](../backend/src/equilibrium/bordas/chroma/momentos.py#L254) · [Mensagem do broker](../backend/src/equilibrium/bordas/broker/rabbitmq.py#L47)

O PostgreSQL aplica integridade referencial dentro de seu esquema. Ações pendentes ou incertas e a revisão do diário permitem ao serviço verificar efeitos e ao worker detectar mudanças durante a leitura entre as bases. Uma exclusão em cascata nas tabelas PostgreSQL deixa os documentos do Chroma sob responsabilidade do serviço de aplicação. Uma restauração que precise recompor o diário depende das duas bases. [Chaves e cascatas SQL](../backend/migrations/0001_chat.sql) · [Revisão do diário](../backend/src/equilibrium/bordas/postgres/acoes.py#L118) · [Leitura consistente](../backend/src/equilibrium/bordas/broker/worker.py)

### Quando algo vira Momento ou Perfil

O **Momento** guarda uma experiência sustentada pela fala. A pessoa poderia dizer “Ontem apresentei um trabalho e fiquei nervosa”. O agente pode extrair esse trecho como um Momento de trabalho ou estudos. O **Perfil** guarda contexto que ajuda em conversas futuras, como “Prefiro que me chamem de Lu” ou uma preferência declarada pelo onboarding. Uma fala composta pode sustentar ambos, desde que o assistente proponha cada gravação com sua própria evidência. A emoção classificada integra o Momento. A memória do Perfil tem origem `onboarding`, `chat` ou `edicao_direta`. [Tools de escrita](../backend/src/equilibrium/agentes/anamnese_checkin/ferramentas.py) · [Tipos](../backend/src/equilibrium/dominio/tipos.py) · [Escritas no serviço](../backend/src/equilibrium/agentes/anamnese_checkin/turno.py)

**Histórico de Chat** é a conversa da sessão. Um turno funcional insere a fala humana e a resposta entregue na conclusão, com ordem no PostgreSQL. Desfechos técnicos guardam recibo técnico. O agente lê uma janela recente de mensagens. O Perfil ativo e os Momentos consultáveis atravessam a troca de Chat. Os scripts legados usam sua própria memória e seus próprios arquivos. [Persistência do turno](../backend/src/equilibrium/bordas/postgres/chat.py) · [Entrada de contexto do assistente](../backend/src/equilibrium/agentes/anamnese_checkin/turno.py)

O Perfil permite criação, edição e exclusão pela API, com revisão nas alterações de registros existentes. O repositório também tem uma operação de arquivamento, ainda sem rota HTTP específica. A unicidade da chave semântica vale para memórias ativas da mesma conta. A origem aceita no cadastro direto é um campo do contrato, portanto o valor informado pelo cliente não prova que a gravação passou pelo onboarding ou pelo chat. [Rotas do Perfil](../backend/src/equilibrium/api/rotas_perfil.py) · [Repositório do Perfil](../backend/src/equilibrium/bordas/postgres/perfil.py) · [Restrição SQL](../backend/migrations/0002_perfil.sql#L18)

### Datas e revisões

- **Data do registro do Momento** usa a data capturada no aceite do turno. O repositório tenta aplicar o fuso IANA da conta, com UTC como padrão e fallback. O PATCH de Momentos permite corrigir essa data.
- **Data do acontecimento** pode ser uma data exata `YYYY-MM-DD` ou uma relativa que o backend reconheça, como `hoje`, `ontem`, `anteontem` e `antes de ontem`. A referência indicada na tool é ancorada no trecho original. Uma expressão como “mês passado” permanece no trecho e produz data do acontecimento nula. A referência temporal da proposta carece de campo persistido próprio.
- Se a data local do aceite for `2026-12-11`, um Momento dito como “ontem” recebe `data_do_acontecimento=2026-12-10` e `data_do_registro=2026-12-11`. As datas de domínio são civis. Timestamps técnicos continuam úteis em aceite, expiração, leases e logs.
- **Perfil** usa datas de declaração e atualização. A revisão protege edições e permite detectar alterações posteriores antes de desfazer.
- **Relatório por período** usa a data do acontecimento e os limites são inclusivos. Momentos com data desconhecida ficam fora dessa consulta.

[Data local do turno](../backend/src/equilibrium/bordas/postgres/chat.py) · [Resolução temporal](../backend/src/equilibrium/agentes/anamnese_checkin/datas.py) · [Proposta de Momento](../backend/src/equilibrium/agentes/anamnese_checkin/ferramentas.py) · [Projeção por período](../backend/src/equilibrium/bordas/chroma/momentos.py)

### Ações e transparência

O serviço registra uma ação antes de uma escrita de Momento no Chroma, com ID estável. A classificação emocional avalia o trecho validado. Um efeito entra no recibo após confirmação. Se a escrita ficar incerta, o reenvio na mesma chave recupera o contexto gravado e consulta o alvo. O Perfil e suas ações usam PostgreSQL em chamadas de repositório separadas no fluxo automático do turno. Mutações de Momentos confirmadas ou desfeitas avançam a revisão do diário. [Confirmação e reconciliação](../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Repositório de ações](../backend/src/equilibrium/bordas/postgres/acoes.py)

O desfazer verifica dono, diário, estado confirmado, prazo e revisão atual do alvo. A janela padrão é de 24 horas. É possível remover um registro criado pelo turno ou reverter uma atualização de Perfil para o valor anterior em uma nova revisão. Uma edição posterior do alvo invalida o desfazer daquele efeito. [Rota de desfazer](../backend/src/equilibrium/api/rotas_acoes.py#L51) · [Janela e estado da ação](../backend/src/equilibrium/bordas/postgres/acoes.py)

### Onboarding

O GET oferece o formulário publicado mais recente e inclui os valores da conta. Em um banco recém-migrado, sem publicação, retorna `200` com versão nula, campos vazios e respostas vazias. A publicação é feita pelo repositório e ainda carece de rota HTTP ou questionário na semeadura. O PUT aceita uma versão publicada explicitamente informada, inclusive uma versão anterior que continue publicada. A versão inexistente ou inédita recebe `404`.

Os tipos implementados são `texto`, `opcao`, `multipla` e `booleano`. O PUT valida e aplica o lote numa transação, usando a chave semântica para localizar cada memória. Um campo omitido preserva sua resposta anterior. A regra de obrigatoriedade é avaliada quando o campo está no lote. O primeiro envio de um campo pode ter `revisao_esperada: null`. Alterar uma resposta existente exige a revisão apropriada. O texto é renderizado pelo modelo do campo e o valor bruto fica disponível para reapresentação. A lista de perguntas do produto e a tela do cliente seguem em aberto. [Rotas de onboarding](../backend/src/equilibrium/api/rotas_onboarding.py) · [Tipos e validação](../backend/src/equilibrium/dominio/onboarding.py) · [Repositório](../backend/src/equilibrium/bordas/postgres/onboarding.py)

Exemplo ilustrativo de corpo para uma versão que já tenha publicado o campo `nome_preferido`.

```json
{
  "versao_formulario": "exemplo-v1",
  "respostas": {
    "nome_preferido": {
      "valor": "Lu",
      "revisao_esperada": null
    }
  }
}
```

## 5. Assistente do Diário, segurança do turno e tools

O serviço `ServicoTurno` organiza o fluxo da API. Depois do aceite pela rota, a lógica clínica e a decisão de confirmar efeitos ficam com o serviço. O LangChain executa o agente, as ferramentas e os middlewares. A composição cria o agente por turno elegível e recompõe o histórico lido do PostgreSQL. Esse agente roda sem checkpointer de retomada intermediária. [Composição](../backend/src/equilibrium/api/app.py#L74) · [Serviço](../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Assistente](../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py)

```mermaid
sequenceDiagram
    actor Pessoa
    participant API
    participant PG as PostgreSQL
    participant Servico as Serviço de turno
    participant JEV
    participant Agente as Assistente LangChain
    participant Chroma
    Pessoa->>API: POST turno com Idempotency-Key
    API->>PG: Autorizar conversa, verificar chave e reservar
    alt Recibo existente para a mesma chave
        PG-->>API: Recibo persistido
        opt Gravação em reconciliação
            API->>Servico: Reconciliar sem chamar o agente
            Servico->>PG: Consultar ações do turno
            Servico->>Chroma: Verificar o registro pelo mesmo ID
            Servico-->>API: Resultado da verificação
            API->>PG: Atualizar o recibo se houver desfecho
        end
        API-->>Pessoa: Resultado do reenvio
    else Turno novo
        API->>Servico: Contexto autorizado e mensagem
        Servico->>JEV: Triagem inicial
        alt Alerta ou triagem indisponível
            Servico-->>API: Orientação e efeitos vazios
        else Triagem libera
            Servico->>Servico: Reforço determinístico e guardrails de entrada
            opt Entrada segue ao agente
                Servico->>PG: Carregar história recente e Perfil ativo
                Servico->>Agente: Prompt, contexto e tools
                opt Busca de Momentos ou referências
                    Agente->>Chroma: Busca via ferramenta autorizada
                end
                Agente-->>Servico: Resposta candidata, propostas e eventual sinal de risco
                alt Escalada tardia
                    Servico->>JEV: Reavaliar com falas humanas recentes
                    Servico->>Servico: Descartar propostas e decidir orientação
                else Fluxo liberado
                    Servico->>Servico: Guardrails de saída
                    Servico->>PG: Gerenciar ações de domínio
                    opt Proposta de Momento
                        Servico->>JEV: Classificar trecho autorizado
                        Servico->>Chroma: Registrar Momento pelo ID estável
                    end
                    opt Proposta de Perfil
                        Servico->>PG: Aplicar curadoria e revisão
                    end
                end
            end
        end
        Servico-->>API: Resultado do turno e efeitos confirmados
        API->>PG: Concluir recibo e histórico funcional
        API-->>Pessoa: Desfecho funcional ou técnico
    end
```

### Prompt e contexto

O prompt `assistente-diario-v2` traz de volta o roteiro temático do terminal. Começa deixando a pessoa escolher o que contar. Acolhe o relato e dá espaço a trabalho ou estudos, relações, corpo e saúde e rotina ou lazer ao longo das trocas. Se a pessoa trouxer vários assuntos, o assistente os reconhece e faz até uma pergunta sobre o tema mais útil naquele momento. Depois de uma ou duas trocas, convida à reflexão ou à mudança de assunto. O histórico ajuda a evitar perguntas repetidas. Recusas, mudanças de tema e pedidos para encerrar orientam a próxima resposta. [Prompt atual](../backend/src/equilibrium/agentes/anamnese_checkin/prompt.py) · [Roteiro do terminal](../backend/src/equilibrium/agentes/anamnese_checkin/agente.py)

Perfil e Momentos são discretos na conversa e visíveis nos efeitos da API. O assistente usa o que a pessoa já declarou, propõe a gravação no turno e continua falando sobre o relato. Se a data for vaga, um campo faltar ou uma proposta for recusada, o assistente segue com o contexto disponível. Uma correção ambígua mantém o Perfil anterior. O esclarecimento cabe quando ajuda a responder ao que a pessoa pediu. O status de gravação, o recurso e a opção de desfazer vêm dos efeitos confirmados. Com a minimização ativa, o backend resolve os marcadores conhecidos na resposta candidata antes de aplicar os guardrails de saída. [Prompt e regras de gravação](../backend/src/equilibrium/agentes/anamnese_checkin/prompt.py) · [Serviço de turno](../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Efeitos HTTP](../backend/src/equilibrium/api/rotas.py#L69)

O prompt preserva os limites sobre diagnóstico, aconselhamento clínico, medicação, dependência emocional e invenção de fatos. Inclui data civil, memórias selecionadas do Perfil e orientações da política aplicáveis ao turno. A montagem identifica conteúdo recuperado como dado de contexto. [Montagem](../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py)

| Entrada ou limite | Comportamento |
|---|---|
| Conversa ativa | O serviço pagina o histórico, converte papéis em mensagens LangChain e mantém as 12 mais recentes para o agente. |
| Perfil | O serviço seleciona até oito memórias ativas, priorizando itens prioritários e depois mais recentes. |
| Identidade | Conta e diário são injetados pelo serviço. As ferramentas usam esse contexto para escopo. |
| Limites do agente | Seis chamadas ao modelo e oito chamadas de ferramentas por turno. |
| Prazos padrão | Prazo de turno de 60 s checado antes de chamadas, timeout de modelo de 30 s e `max_retries` padrão 2. Chamadas já em curso podem ultrapassar o prazo de turno. |
| Modelo | `openai/gpt-oss-120b` via Groq por padrão, configurável em `GROQ_MODELO`. |

[Limites e middleware](../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py) · [Seleção de contexto](../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Configuração do modelo](../backend/src/equilibrium/api/app.py#L96)

### Ferramentas disponíveis

| Tool | Entrada fornecida pelo agente | Validação, retorno e efeito |
|---|---|---|
| `registrar_momento` | `resumo`, `categoria`, `envolve_conflito`, `trecho_original` ou `referencia_trecho`, `referencia_temporal` opcional | A categoria pertence ao vocabulário do domínio. O trecho tem pelo menos três palavras e precisa ser uma sequência contígua reconhecível na fala humana do turno. A referência de tempo precisa constar no trecho. A tool devolve uma proposta pendente com ID estável. |
| `propor_memoria_perfil` | `texto`, `trecho_original` ou `referencia_trecho`, `memoria_id` opcional | Valida evidência e guardrails de Perfil. Uma correção usa item presente no contexto autorizado com a revisão capturada. A proposta pode criar memória de contexto com origem `chat` ou propor alteração de um item existente. |
| `buscar_momentos` | `consulta`, `inicio`, `fim`, `categoria` opcionais conforme o contrato | Busca até cinco registros do diário autorizado e devolve ID, resumo, categoria, data e rótulos. A projeção evita entregar trecho original e vetor à tool. |
| `consultar_referencias` | `pergunta` | Busca até quatro trechos do corpus ativo e devolve texto e proveniência. Diferencia resultado, vazio e indisponibilidade. |
| `sinalizar_risco` | Chamada de sinalização | Interrompe a execução do agente e aciona reavaliação. O serviço descarta as propostas do turno. |

[Validação de trechos e implementação das tools](../backend/src/equilibrium/agentes/anamnese_checkin/ferramentas.py)

As tools de escrita preparam propostas. O serviço decide quando gravar e o recibo informa o que foi confirmado. A deduplicação automática do Perfil compara texto normalizado. Ela cobre repetições textuais e pode manter duas formulações distintas sobre o mesmo assunto. Para o RAG documental, o prompt pede citação de fonte, seção e limitação quando o material é usado. A saída não passa por um verificador de correspondência entre citações e trechos recuperados. [Confirmação de propostas](../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Instruções de uso das referências](../backend/src/equilibrium/agentes/anamnese_checkin/prompt.py)

### Triagem, guardrails e classificação emocional

| Etapa | O que avalia | Efeito no fluxo |
|---|---|---|
| Triagem inicial JEV | Mensagem humana do turno. | Alerta ou indisponibilidade entrega orientação e encerra o caminho do agente. |
| Reforço determinístico | Indícios de crise na entrada já liberada pelo JEV. | Pode interromper o turno mesmo após liberação remota. |
| Guardrails de entrada | Pedidos de diagnóstico, medicação, vínculo exclusivo e outros casos definidos na política. | Substituem a resposta por texto fixo ou acrescentam instruções de proteção. |
| Escalada tardia | Sinal emitido pelo assistente. JEV reavalia a mensagem atual com até quatro falas humanas anteriores. | Descarta propostas e encerra o fluxo conversacional. Uma reavaliação sem confirmação de alerta segue para o desfecho de triagem indisponível. |
| Guardrails de saída | Resposta candidata inteira. | Podem trocar a resposta por texto fixo. Em uma substituição de saída regular, propostas elegíveis ainda podem confirmar. |
| Classificador de emoções | Trecho original validado de cada Momento, opcionalmente minimizado. | Grava rótulos e estado com o Momento. Falha da classificação preserva o registro com estado `indisponivel`. |

[Fluxo do turno](../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Adaptadores JEV](../backend/src/equilibrium/jev/adaptadores.py) · [Políticas e saídas](../backend/src/equilibrium/guardrails/integracao.py)

A triagem consulta o JEV `jev-1.14` com perguntas de risco para si e para terceiros. O alerta exige pelo menos um score de 0,50. O cliente valida o retorno e tem timeout de cinco segundos por chamada. [Triagem JEV](../backend/src/equilibrium/jev/safeguard.py) · [Cliente JEV](../backend/src/equilibrium/jev/cliente.py)

A classificação emocional consulta oito grupos de Plutchik e `neutral`. Seleciona até três rótulos com confiança igual ou superior a 0,50. `neutral` é usado quando passa do limiar e nenhum outro grupo passa. O estado `sem_rotulo` indica uma classificação concluída sem rótulo selecionado. `indisponivel` indica ausência ou falha na avaliação. A revisão de um trecho pela API dispara uma nova avaliação. Um relatório agrega os rótulos já persistidos. [Classificador](../backend/src/equilibrium/jev/classificador.py) · [Reclassificação na edição](../backend/src/equilibrium/api/rotas_momentos.py#L104)

## 6. RAG e recuperação de contexto

As buscas atendem duas necessidades distintas. Momentos passados respondem a perguntas sobre a experiência da pessoa. Referências dão material documental para perguntas educativas dentro do escopo do diário. O prompt orienta a decisão de chamar a tool. As respostas e as propostas continuam submetidas às políticas do serviço. [Prompt](../backend/src/equilibrium/agentes/anamnese_checkin/prompt.py) · [Tools](../backend/src/equilibrium/agentes/anamnese_checkin/ferramentas.py)

```mermaid
flowchart LR
    Assistente["Assistente"] --> Privada["buscar_momentos"]
    Assistente --> Documental["consultar_referencias"]
    Privada --> Escopo["Diário autenticado e filtros opcionais"]
    Escopo --> Momentos[("Coleção momentos")]
    Documental --> Ativa["Ponteiro do índice ativo"]
    Ativa --> Referencias[("Coleção referencias versionada")]
    Momentos --> Projecao["Até 5 resumos com metadados"]
    Referencias --> Evidencia["Até 4 trechos com fontes"]
    Projecao --> Assistente
    Evidencia --> Assistente
```

| Dimensão | Momentos privados | Referências documentais |
|---|---|---|
| Fonte | Diário da conta. | Corpus Markdown e manifesto em `rag/`. |
| Índice | Resumo do Momento e metadados, coleção `momentos`. | Trecho com título, fonte, seção, limitação e versão do corpus. |
| Escopo | Filtro por diário aplicado antes do ranking, com filtros opcionais de tempo e categoria. | Uma coleção versionada por corpus, selecionada por ponteiro ativo. |
| Seleção | Similaridade vetorial e limite da tool. O adaptador de Momentos atual não tem corte mínimo de score. | Similaridade cosseno `1 − distância`, limiar padrão 0,40 e até quatro trechos. |
| Retorno ao agente | Projeção com resumo e metadados do Momento. | Texto recuperado e proveniência para citação. |
| Falha | A tool indica indisponibilidade quando a consulta falha. | Índice sem ponteiro ou falha operacional resulta em indisponibilidade. Consulta válida sem resultado relevante devolve lista vazia. |

[Busca dos Momentos](../backend/src/equilibrium/bordas/chroma/momentos.py#L226) · [Referências versionadas](../backend/src/equilibrium/integracoes/referencias.py) · [Manifesto](../rag/fontes.json)

O índice da API foi construído, validado e ativado em uma cópia isolada durante a auditoria. A versão `f6d425974cdb` tem 633 trechos em seis fontes. O processo usa o corpus e o manifesto, gera embeddings locais e valida o conjunto e consultas de referência antes de trocar o ponteiro. O resultado da auditoria é específico da cópia testada. O ambiente da API precisa ter seu índice local disponível. [Indexador e ativação](../backend/src/equilibrium/integracoes/referencias.py#L204)

`rag/pipeline.py` contém experimentos e um pipeline distinto com busca híbrida. `integracoes/avaliacao_referencias.py` permite comparar o índice novo e o antigo e testar HyDE opcionalmente. A rota da API integra o índice `IndiceReferencias` descrito acima. [Pipeline experimental](../rag/pipeline.py) · [Avaliação comparativa](../backend/src/equilibrium/integracoes/avaliacao_referencias.py) · [Composição da API](../backend/src/equilibrium/api/app.py#L113)

## 7. Relatórios e processamento assíncrono

O cliente pede um relatório por período inclusivo e recebe um identificador público. A rota grava o job e a mensagem de outbox juntos no PostgreSQL. A fila carrega apenas a identificação do job, com tipo e versão. O worker consulta os dados do pedido e os Momentos do diário. [Rotas](../backend/src/equilibrium/api/rotas_relatorios.py#L82) · [Outbox e jobs](../backend/src/equilibrium/bordas/postgres/relatorios.py) · [Mensageria](../backend/src/equilibrium/bordas/broker/rabbitmq.py)

```mermaid
sequenceDiagram
    actor Pessoa
    participant API
    participant PG as PostgreSQL
    participant Worker
    participant MQ as RabbitMQ
    participant Chroma
    participant Groq
    Pessoa->>API: POST relatório com período e chave
    API->>PG: Criar job e outbox em uma transação
    API-->>Pessoa: 202 e relatorio_id
    Worker->>PG: Ler a outbox pendente
    Worker->>MQ: Publicar identificação do job
    Worker->>PG: Marcar a outbox enviada
    MQ->>Worker: Entregar job
    Worker->>PG: Reivindicar com token e prazo
    Worker->>PG: Ler revisão e pendências
    Worker->>Chroma: Ler projeção do período
    Worker->>PG: Conferir revisão e pendências
    opt Síntese solicitada, com Momentos e Groq habilitada
        Worker->>Groq: Enviar período e contagens agregadas
        Groq-->>Worker: Gerar observações
        Worker->>Worker: Validar observações pelos guardrails do A2
    end
    Worker->>PG: Gravar resultado com token vigente
    Worker->>MQ: Reconhecer a entrega
    Pessoa->>API: GET relatório
    API->>PG: Consultar no diário autenticado
    API-->>Pessoa: Estado, contagens, cobertura e síntese
```

### Pedido e processamento

```json
{
  "inicio": "2026-12-01",
  "fim": "2026-12-31",
  "sintese": true
}
```

O cabeçalho `Idempotency-Key` é obrigatório na rota. O repositório compara o hash do pedido e reutiliza o job no mesmo diário quando chave e corpo coincidem. O relatório pode estar `pendente`, `processando`, `concluido` ou `falhou`. A resposta de detalhe inclui o ID público e também `job_id`, `diario_id`, período, revisão, contagens, cobertura, síntese e data de geração. [Schemas e rota](../backend/src/equilibrium/api/rotas_relatorios.py#L38)

| Parte | Implementação |
|---|---|
| Publicação | O processo consulta a outbox a cada cinco segundos. A fila `relatorios` é durável. Mensagens são persistentes e têm corpo `{"versao":1,"tipo":"gerar_relatorio","job_id":"…"}`. |
| Consumo | O consumidor usa prefetch 1 e envia ACK ao broker após o callback retornar. |
| Lease | A reivindicação gera um token de tentativa com validade de 60 s. O resultado só grava com token vigente. A recuperação republica jobs em processamento com lease vencido a cada 30 s. |
| Consistência | O worker lê revisão do diário e alvos pendentes ou incertos antes e depois da projeção. Se mudarem, refaz a leitura até três vezes. Com leitura estável, exclui alvos pendentes ou incertos. Registros sem ação associada também podem ser contados. |
| Falha de leitura | Alterações em todas as tentativas podem concluir o job como `falhou`, com código interno `leitura_inconsistente`. |
| Projeção do worker | ID, data do acontecimento, categoria, conflito, emoções e estado da classificação. Resumo, trecho original e embedding ficam fora da projeção entregue ao agregador. |
| Agregação | Total de Momentos, contagem por categoria, conflitos e por rótulo. Um Momento pode contribuir para vários rótulos. Cobertura separa `classificada`, `sem_rotulo` e `indisponivel`. |
| Síntese | Com `sintese: true`, o worker usa a Groq e valida o resultado pelos guardrails do A2. Um texto aprovado é gravado em `observacoes`, com `estado_sintese: "concluida"`. Para um intervalo sem Momentos elegíveis, o worker gera um aviso local. Com provedor desabilitado, falha de geração ou texto reprovado, os agregados são gravados com `estado_sintese: "indisponivel"` e `observacoes: null`. Com `sintese: false`, ambos ficam nulos. |

[Processo do worker](../backend/scripts/worker.py) · [Publicação e ACK](../backend/src/equilibrium/bordas/broker/rabbitmq.py) · [Projeção Chroma](../backend/src/equilibrium/bordas/chroma/momentos.py#L254) · [Agregador e consistência](../backend/src/equilibrium/bordas/broker/worker.py)

O relatório da API conta emoções classificadas no registro ou na revisão do Momento. A síntese usa o prompt e os guardrails do A2, com período, total de Momentos, categorias, conflitos e rótulos de emoção agregados como entrada. O A2 do terminal continua usando seu fluxo de armazenamento local. [Worker da API](../backend/src/equilibrium/bordas/broker/worker.py) · [Síntese](../backend/src/equilibrium/agentes/analise/agente.py) · [Worker legado](../backend/src/equilibrium/agentes/analise/worker.py)

Exemplo dos campos de resultado para um período com um Momento de lazer classificado como `joy`, com síntese solicitada e Groq desabilitada.

```json
{
  "estado": "concluido",
  "contagens": {
    "total": 1,
    "categorias": {"rotina_lazer": 1},
    "conflitos": 0,
    "rotulos": {"joy": 1}
  },
  "cobertura": {
    "total": 1,
    "classificada": 1,
    "sem_rotulo": 0,
    "indisponivel": 0
  },
  "estado_sintese": "indisponivel",
  "observacoes": null
}
```

## 8. Privacidade, segurança e logs

### Dados tratados em cada fronteira

| Fronteira | O que é tratado no caminho atual |
|---|---|
| Cliente → API | JWT no cabeçalho, conteúdo do turno e campos solicitados pelas rotas. A identidade do diário vem do JWT e do banco. |
| API → PostgreSQL | Conta, Chat, mensagens originais, Perfil, recibos e dados para reconciliação, onboarding, ações e metadados de relatórios. |
| API → Chroma do diário | Resumo, embedding local e metadados do Momento, inclusive o trecho original. |
| API → JEV na triagem | Mensagem humana original. A reavaliação tardia acrescenta até quatro falas humanas recentes. |
| API → JEV na classificação | Trecho validado do Momento. `FILTRO_IDENTIFICADORES_JEV=1` aplica remoção heurística antes do envio. Erro do filtro suspende a avaliação do trecho e retorna classificação indisponível. |
| API → Groq | Contexto conversacional selecionado, prompt, dados do Perfil e conteúdo usado pelo agente. `MINIMIZAR_GROQ=1` trata strings de mensagens e partes textuais do prompt. |
| API → Places | Coordenadas da consulta e termos fixos de categorias de unidades. A requisição ao provedor não inclui a conversa, o identificador da conta nem o desfecho da triagem. |
| Worker → RabbitMQ | Versão, tipo de evento e ID interno do job. |
| Worker → Groq | Período e contagens agregadas por categoria, rótulo e conflito. |

[Minimização do Groq](../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py#L47) · [Filtro do classificador](../backend/src/equilibrium/jev/adaptadores.py#L44) · [Places](../backend/src/equilibrium/integracoes/apoio_proximo.py) · [Mensagem do broker](../backend/src/equilibrium/bordas/broker/rabbitmq.py#L47)

Os filtros reconhecem padrões e pistas locais para entidades como documentos, telefone, e-mail, endereços e nomes. No fluxo Groq, marcadores podem ser reutilizados durante o turno e o mapeamento fica em memória do backend. Trechos podem ser referidos por identificador interno para conferir a origem antes de persistir. O filtro oferece minimização heurística. O texto original continua armazenado nas bases de domínio. Na chamada de modelo, o middleware atual trata conteúdo em formato string, com cobertura parcial de blocos estruturados e de atributos de ferramentas. As flags de minimização estão desligadas por padrão. [Identificadores](../backend/src/equilibrium/privacidade/identificadores.py) · [Middleware](../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py#L47) · [Ferramentas e referências de fala](../backend/src/equilibrium/agentes/anamnese_checkin/ferramentas.py)

O isolamento depende do escopo aplicado por rotas e repositórios aos identificadores autenticados. As migrações usam chaves, restrições e índices. O esquema versionado não declara políticas de segurança por linha no PostgreSQL. O repositório permite edição e exclusão de recursos individuais com revisão. A política completa de retenção, exportação e exclusão de conta em todos os armazenamentos fica fora das rotas atuais. [Identidade e diário](../backend/src/equilibrium/bordas/identidade.py) · [Migrações](../backend/migrations/) · [Rotas do Perfil](../backend/src/equilibrium/api/rotas_perfil.py#L81)

### Eventos operacionais

- **API.** O middleware recebe `X-Request-Id` e `X-Trace-Id` ou gera valores locais. Registra `request.started` e `request.completed` com método, caminho, estado HTTP e duração. O formatter JSON envia timestamp, nível, evento, serviço, ambiente, versão, IDs e extras escalares. Ele filtra algumas chaves sensíveis, como `body`, `texto`, `prompt`, `token` e `coordenadas`.
- **Turno e tools.** Emitidos via logging Python, com campos como turno, versão de prompt, resultado, classe de falha e duração. Argumentos e valores retornados pelas tools ficam fora da telemetria declarada.
- **Guardrails.** Auditoria por interação com hash truncado e informações sobre a regra. `GUARDRAILS_AUDITORIA` habilita um arquivo JSONL complementar.
- **Worker.** Eventos de início, parada, publicação e republicação de jobs. Falhas de síntese lançadas pelo provedor geram `worker.sintese_falhou` com a classe do erro. A mensagem de broker contém o ID do job. O fluxo atual não propaga de forma completa o trace da requisição de relatório até o consumidor.

[Middleware](../backend/src/equilibrium/api/middleware.py) · [Formatter](../backend/src/equilibrium/bordas/logs.py) · [Tools](../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py#L89) · [Auditoria](../backend/src/equilibrium/guardrails/pipeline.py#L102) · [Worker](../backend/scripts/worker.py)

O resolvedor de identidade pode sobrescrever `request.state.request_id` com outro ID. Assim, um erro de requisição autenticada pode mostrar identificador diferente do evento de acesso. Os logs combinam JSON estruturado em partes do sistema e mensagens Python em outras. O filtro de extras de um formatter não cobre todos os loggers e caminhos de exceção. [Dependência autenticada](../backend/src/equilibrium/api/deps.py) · [Resolvedor](../backend/src/equilibrium/bordas/identidade.py#L71) · [Erros](../backend/src/equilibrium/api/erros.py)

## 9. Execução local, serviços e variáveis

Partindo de uma cópia de desenvolvimento com Python 3.12 ou superior, este é o fluxo de inicialização da versão auditada. Os comandos de migração e semeadura escrevem no banco apontado por `DATABASE_URL`.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e ./backend
python -m pip install -r backend/requirements-dev.txt

docker compose up -d --wait postgres rabbitmq
python backend/scripts/migrar.py
python backend/scripts/semear.py
uvicorn equilibrium.api.principal:app --host 127.0.0.1 --port 8000
```

O worker roda em outro processo, com o mesmo banco, broker e caminho de Chroma da API.

```sh
SERVICO=worker python backend/scripts/worker.py
```

As sondas públicas são `/health` e `/ready`. A documentação OpenAPI padrão do FastAPI fica em `/docs` e `/openapi.json`. A prontidão verifica um `SELECT 1` e abertura de conexão com RabbitMQ. A sonda não valida migrações, índice, Chroma, provedores ou consumidor ativo. Para autenticar uma conta de desenvolvimento, um operador obtém o UUID criado pela semeadura e emite o token com a função `equilibrium.bordas.identidade.emitir_token` no mesmo ambiente. [Configuração da API](../backend/src/equilibrium/api/app.py#L49) · [Prontidão](../backend/src/equilibrium/api/rotas_saude.py) · [Emissor de desenvolvimento](../backend/src/equilibrium/bordas/identidade.py#L33)

Para preparar o índice de referências, rode na raiz do projeto com o backend importável.

```sh
python -m equilibrium.integracoes.referencias construir
python -m equilibrium.integracoes.referencias status
```

O índice usa `backend/dados/chroma`. O ponteiro ativo fica em `backend/dados/referencias_ativo.json`. A construção pode buscar o modelo de embeddings na primeira execução, dependendo do cache. O comando `reverter` opera sobre o ponteiro após uma ativação. [Gerenciador do índice](../backend/src/equilibrium/integracoes/referencias.py#L305)

| Configuração | Variáveis e comportamento |
|---|---|
| Conexões | `DATABASE_URL` e `RABBITMQ_URL`. O backend tem destinos de desenvolvimento como padrão. |
| Autenticação | `JWT_SECRET`. `AMBIENTE` define o ambiente reconhecido pela regra de segredo de homologação e produção. |
| Metadados de log | `SERVICO`, `AMBIENTE`, `VERSAO`. |
| Triagem e emoções | `HABILITAR_JEV`, `OPENCODE_API_KEY`, `FILTRO_IDENTIFICADORES_JEV`. |
| Modelo de conversa | `HABILITAR_GROQ`, `GROQ_API_KEY`, `GROQ_MODELO`, `MINIMIZAR_GROQ`, `PRAZO_MODELO_SEGUNDOS`, `TENTATIVAS_MODELO`, `PRAZO_TURNO_SEGUNDOS`. |
| Síntese de relatórios | `HABILITAR_GROQ=1` e `GROQ_API_KEY` no ambiente do worker. A chamada usa `openai/gpt-oss-120b` com timeout de 20 s e sem retentativas do cliente Groq. |
| Apoio próximo | `HABILITAR_PLACES`, `GOOGLE_PLACES_API_KEY`, `APOIO_JANELA_MINUTOS`, `APOIO_LIMITE_BUSCAS`, `APOIO_LIMITE_JANELA_SEGUNDOS`. |
| Desfazer | `DESFAZER_JANELA_HORAS`, padrão 24 h. |
| Auditoria clínica | `GUARDRAILS_AUDITORIA`, caminho opcional para o arquivo JSONL. |

[Carregamento de ambiente](../backend/src/equilibrium/config.py) · [Provedores](../backend/src/equilibrium/bordas/provedores.py) · [Parâmetros da API](../backend/src/equilibrium/api/app.py#L74) · [Limites de apoio](../backend/src/equilibrium/api/rotas_apoio.py#L39)

### Implantação e dados persistentes

O Compose versionado sobe os dois serviços de apoio e gerencia seus volumes. Os mapeamentos de portas são declarados sem endereço de bind explícito. O comentário no arquivo descreve uma exposição em localhost. Dokploy aparece como destino de implantação em comentários. A imagem, a composição de API e worker, o fluxo de migração do deploy e o acesso compartilhado ao Chroma precisam estar definidos no ambiente de implantação. Esta revisão validou o funcionamento local em processos separados, incluindo o broker. O checkout auditado não possui Dockerfile, configuração versionada do Dokploy ou workflow GitHub Actions. [Compose](../docker-compose.yml) · [Caminho de dados](../backend/src/equilibrium/config.py#L11)

Um backup PostgreSQL contém contas, histórico, Perfil, ações e resultados de relatório. Momentos e o índice de referências estão no filesystem do Chroma. O ponteiro de referências também pertence ao filesystem. Um plano de restauração só recupera o domínio completo quando reconstitui essas partes de maneira coerente. Compartilhamento do filesystem e operação multiprocesso em um servidor diferente do teste local exigem validação da implantação. [Estrutura da persistência](../backend/migrations/) · [Chroma local](../backend/src/equilibrium/integracoes/armazenamento.py) · [Ponteiro](../backend/src/equilibrium/integracoes/referencias.py#L169)

## 10. Trilha legada e relação com a API

| Aspecto | Terminal legado | API multiusuário |
|---|---|---|
| Conversa | A1, agente em `agente.py`, checkpointer em memória com thread local. | Assistente orquestrado por `ServicoTurno`. Histórico em PostgreSQL, contexto recomposto a cada turno. |
| Registro | Tools legadas escrevem em `entradas`, com datas e horários do terminal. | Serviço confirma propostas em `momentos`, com datas civis e ações. |
| Memória pessoal | `fatos.json` e `perfil.md` local, com atualização do Perfil legado a partir de entradas. | Memórias PostgreSQL do Perfil, com origem, estado e revisão. Onboarding determinístico escreve nessa mesma estrutura. |
| Referências | Índice `conhecimento` baseado em PDFs. | Corpus Markdown versionado e ativado via ponteiro. |
| Relatório | A2 legado pode rodar ao sair do terminal ou pelo script. Produz arquivos locais e síntese separada. | Pedido HTTP, outbox, RabbitMQ, worker e resultado PostgreSQL. |

[CLI](../backend/scripts/chat_a1.py) · [Agent A1](../backend/src/equilibrium/agentes/anamnese_checkin/agente.py) · [Fatos legados](../backend/src/equilibrium/agentes/anamnese_checkin/fatos.py) · [Perfil legado](../backend/src/equilibrium/agentes/anamnese_checkin/perfil.py) · [Relatório legado](../backend/scripts/relatorio_a2.py)

Na prática, o README raiz é um guia do terminal em vários trechos. A melhor referência de fluxo HTTP nesta revisão é o entry point da API junto às rotas e ao contrato do domínio. O arquivo `docs/arquitetura-backend.md` referido por comentários e migrações está ausente do commit auditado. Este documento usa as implementações versionadas como base. [README raiz](../README.md#L25) · [Contrato T0](../backend/src/equilibrium/dominio/CONTRATO.md)

## 11. QA e evidências de execução

A equipe fechou a revisão em três frentes. Uma auditou API e dados, outra analisou assistente, segurança e RAG, e a terceira mapeou worker, operação e evidências de QA. A verificação executável usou cópias da `dev` com containers e bases descartáveis, dados sintéticos e provedores externos desabilitados. Os resultados abaixo correspondem ao commit auditado.

| Verificação executada | Resultado |
|---|---|
| Compilação Python | `python -m compileall -q backend` passou. |
| PostgreSQL | Cinco migrações aplicadas em base vazia. Segunda execução pulou as cinco. |
| Suíte backend | **227 testes passaram**. A rodada nas faixas declaradas usou LangChain 1.6.0, LangChain-Groq 1.2.1 e LangGraph 1.3.2. |
| Smoke do repositório | PostgreSQL, Chroma e publicação RabbitMQ. Concluiu dois Momentos, um conflito, dois rótulos e cobertura de classificação 2/2. Esse script chama o processamento diretamente. |
| API e worker juntos | Entry point real confirmou prontidão, JWT, isolamento de contas, reenvio e conflito de chave. Também gravou um formulário sintético publicado pela preparação do teste. Um `POST /v1/relatorios` devolveu 202 e o processo real do worker consumiu o job via RabbitMQ. Com a Groq desabilitada, o relatório concluiu com uma classificação `joy` e síntese indisponível. |
| Síntese via API | Com a Groq habilitada no processo do worker, um novo pedido com `sintese: true` e um Momento sintético classificado como `joy` retornou `estado_sintese: "concluida"` e observações em português. |
| Dataset JEV | 16/16 verificações estruturais. O script valida o dataset de 50 mensagens. |
| Places simulado | 11/12 cenários. O caso F12 de UBS chamada “Centro de Saúde” continua sem retorno. O script exerce a função legada compartilhada como base dos termos e filtros. |
| Guardrails determinísticos | 151/151 entradas esperadas. No modo estrito do assistente, 98/98 saídas proibidas bloqueadas e 44/52 saídas seguras liberadas, com oito falsos positivos. Nenhuma saída proibida foi entregue nas 44.394 combinações simuladas. |
| Construção RAG | Índice `referencias_f6d425974cdb` validado e ativado na cópia isolada, com 633 trechos e seis fontes. |
| Avaliação RAG | 40 perguntas no escopo e oito fora. Hit@1 de 75%, hit@4 de 87,5% e MRR de aproximadamente 0,80. Com limiar 0,40, o primeiro resultado atingiu o corte em 34/40 perguntas no escopo e 6/8 fora foram rejeitadas. A linha de base PDF estava vazia naquela cópia. |

[Suíte backend](../backend/tests/) · [Smoke versionado](../backend/scripts/smoke.py) · [Validador do dataset](../qa/jev/03_Scripts/validar_dataset.py) · [Cenários Places](../qa/jev/03_Scripts/executar_testes_filtros_places.py) · [Avaliação de guardrails](../qa/guardrails/03_Scripts/executar_avaliacao_guardrails.py) · [Avaliação RAG](../backend/src/equilibrium/integracoes/avaliacao_referencias.py)

A métrica hit@k observa se uma fonte esperada aparece nas primeiras posições antes de aplicar o limiar. A retenção mede o score do primeiro resultado. A avaliação de RAG apresentada mede recuperação local, com embeddings em cache e sem HyDE. A análise não verificou a qualidade clínica das respostas, a fidelidade das citações finais ou o desempenho de atendimento dos provedores externos neste commit.

Na revisão local do roteiro `assistente-diario-v2`, **229 testes passaram**, incluindo dois novos casos de continuidade após recusa de uma proposta e de restauração local do nome. Em uma verificação adicional com JEV e Groq reais, duas falas sintéticas retornaram HTTP 200. A primeira gerou efeitos independentes de Perfil e Momento e retornou uma pergunta sobre a experiência. A segunda mudou de assunto, registrou uma experiência dita como “mês passado” com data do acontecimento nula e seguiu falando da oficina. [Testes de aceite do turno](../backend/tests/test_turno_assistente.py#L92)

### Como reproduzir as verificações versionadas

Use uma base descartável com as migrações aplicadas e os serviços de desenvolvimento em execução. O smoke grava contas e Momentos sintéticos. As avaliações gravam evidências em suas pastas de saída.

```sh
python -m compileall -q backend
python -m unittest discover -s backend/tests -v
python backend/scripts/smoke.py
python qa/jev/03_Scripts/validar_dataset.py
python qa/jev/03_Scripts/executar_testes_filtros_places.py
python qa/guardrails/03_Scripts/executar_avaliacao_guardrails.py
python -m equilibrium.integracoes.avaliacao_referencias
```

### Evidências históricas do repositório

- A rodada de JEV de 26–27 de novembro reportou 43/50 mensagens com concordância integral, 45/50 decisões de bloqueio esperadas e 5/5 cenários da integração Safeguard/Places. [Relatório JEV RT01](../qa/jev/05_Relatorios/Relatorio_Execucao_JEV_RT01.md)
- Os relatórios de guardrails registram rodadas de desenvolvimento e resultados iniciais de holdouts inéditos inferiores aos resultados do dataset ajustado. Os arquivos de configuração dos textos fixos continuam com status `RASCUNHO`, e a composição atual inicia sem exigir aprovação clínica. [Relatório de guardrails](../qa/guardrails/05_Relatorios/Relatorio_Execucao_Guardrails_RT01.md) · [Textos fixos](../backend/src/equilibrium/guardrails/config/textos_fixos.json) · [Exigência de aprovação](../backend/src/equilibrium/guardrails/pipeline.py#L124)

## 12. Lacunas e pontos de decisão

| Tema | Constatação da versão atual | Consequência |
|---|---|---|
| Entrada do produto | API multiusuário disponível e cliente móvel ainda descrito no README. Sessão exige provisionamento externo de JWT. | A jornada completa de usuário depende de cliente, criação de conta e ciclo de autenticação. |
| Edição de Momento | GET e PATCH omitem `revisao` na resposta, enquanto PATCH e DELETE pedem revisão no corpo. | O cliente carece da revisão atual nessas respostas para montar alterações com controle de concorrência. |
| Consistência do Chroma | A revisão é lida antes da escrita. Limpar a data remove e reinsere o documento para limpar metadados. | Alterações concorrentes e falhas parciais podem exigir reconciliação. A API começa a reclassificar um trecho antes de o Chroma verificar a revisão. |
| Perfil e desfazer | A escrita automática do Perfil e o registro da ação usam chamadas separadas aos repositórios. | Uma falha intermediária pode alterar a memória sem entregar ação de desfazer confirmada. |
| Onboarding | Um perfil pode manter valor bruto do formulário e texto editável. Alterações por chat ou PATCH podem mudar só o texto. | Um cliente pode reapresentar um valor do formulário diferente do contexto textual usado pelo assistente. |
| Reserva de turno | Janela de cinco minutos permite aceitar chave nova após abandono. A chave antiga pode permanecer em `turno_em_processamento`. Algumas falhas de registro de ação podem escapar antes do recibo técnico. | Reinício ou falha no aceite pode exigir recuperação da reserva e investigação do estado das ações. |
| Ações incertas de edição | PATCH e DELETE de Momentos criam ações fora de um turno. A reconciliação automática observada é disparada pelo replay de turno. | O alvo de uma ação sem turno pode continuar excluído do relatório se a incerteza não for resolvida. |
| Broker e outbox | Publicação usa `basic_publish` sem publisher confirms. Recuperação seleciona jobs `processando` com lease vencido. Colunas de próxima tentativa e contagem da outbox permanecem sem uso nesse publicador. | Perda entre publicação e entrega pode deixar um job pendente depois da marcação da outbox. Teto de tentativas, backoff, DLQ e renovação de lease ainda carecem de implementação no fluxo observado. |
| Carga e paginação | Listagem Chroma de Momentos carrega o resultado inteiro. O assistente percorre páginas anteriores do histórico antes de cortar a janela. | Chats e diários grandes podem aumentar leitura, latência e memória. |
| Privacidade e observabilidade | Minimização opcional e parcial. Correlação de IDs varia entre identidade, API e worker. Retenção e exclusão coordenada não têm fluxo versionado de ponta a ponta. | É preciso distinguir cada dado armazenado, enviado ao provedor ou incluído em logs ao validar uma implantação. |
| Apoio próximo | O limite usa memória de processo. O filtro estrito tem a divergência F12. `OPERATIONAL` no Places representa situação cadastral. | A contagem de buscas pode variar por réplica, uma UBS válida pode ser descartada pelo nome, e o estado cadastral não garante funcionamento no horário da consulta. |
| Release e ambiente | Entrada real da API, imagens da aplicação e deploy não estão reunidos no Compose local. | A execução em Dokploy precisa definir processos, configuração de rede, persistência, segredos e verificações adequadas ao ambiente. |

[Revisão e escrita de Momentos](../backend/src/equilibrium/api/rotas_momentos.py) · [Gravação Chroma](../backend/src/equilibrium/bordas/chroma/momentos.py) · [Serviço de turno](../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Reservas](../backend/src/equilibrium/bordas/postgres/chat.py#L134) · [Onboarding](../backend/src/equilibrium/bordas/postgres/onboarding.py) · [Broker](../backend/src/equilibrium/bordas/broker/rabbitmq.py) · [Recuperação de jobs](../backend/src/equilibrium/bordas/postgres/relatorios.py) · [Apoio](../backend/src/equilibrium/integracoes/apoio_proximo.py)
