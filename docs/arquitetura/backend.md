# Módulos e pontos de entrada

[Documentação](../README.md)

## Organização do repositório e fronteiras do código

| Caminho | Responsabilidade |
|---|---|
| `backend/src/equilibrium/api/` | Fábricas FastAPI, rotas (incluindo `rotas_auth.py`), dependências, erros e middleware de correlação. |
| `backend/src/equilibrium/dominio/` | Tipos, portas e fakes usados pelos serviços e testes. |
| `backend/src/equilibrium/autenticacao/` | Autenticação local (`local.py`), hash de senha e emissão/rotação de tokens. |
| `backend/src/equilibrium/chat/` | Orquestração do turno conversacional (`turno.py`), prompt e políticas do assistente. |
| `backend/src/equilibrium/momentos/` | Regras de Momentos, validação de datas/revisão e migração de vetores. |
| `backend/src/equilibrium/relatorios/` | Síntese textual de relatórios (`sintese.py`) e suporte ao agregador. |
| `backend/src/equilibrium/apoio/` | Serviço de apoio próximo (`servico.py`) e integração com Google Places. |
| `backend/src/equilibrium/acoes/` | Serviço de ações de domínio e desfazer (`servico.py`). |
| `backend/src/equilibrium/rag/` | Indexação, busca e recuperação de referências (Chroma e `pgvector`). |
| `backend/src/equilibrium/agentes/anamnese_checkin/` | Assistente, prompt, tools e código legado do terminal. |
| `backend/src/equilibrium/agentes/analise/` | Lógica de análise do fluxo legado (sem `tools.py`, removido). O worker da API está em `bordas/broker/`. |
| `backend/src/equilibrium/bordas/` | Adaptadores PostgreSQL, Chroma e RabbitMQ, identidade, configuração de provedores e logs. |
| `backend/src/equilibrium/{jev,guardrails,privacidade,integracoes}/` | Triagem, emoções, políticas clínicas, tratamento de identificadores, busca e provedores. |
| `backend/migrations/` | Evolução do esquema PostgreSQL, aplicada em ordem de nome. |
| `backend/tests/` | Suíte automatizada do backend com fakes, PostgreSQL, Chroma e testes de integração. |
| `rag/` | Corpus e manifesto das referências, junto ao pipeline de corpus legado. |
| `qa/` | Planos, datasets, scripts e evidências de JEV, Places e guardrails. |
| `app/` | Direção do cliente móvel. |

## Stack e pontos de entrada

| Componente | Tecnologia e uso |
|---|---|
| Backend | Python 3.12 ou superior, FastAPI, Pydantic, Uvicorn. |
| Agente | LangChain `create_agent` e provedor `langchain-groq`. LangGraph é dependência do projeto e também aparece no checkpointer do terminal legado. |
| Restrições declaradas | `langchain>=1.6,<1.7`, `langchain-groq>=1.2,<1.3`, `langgraph>=1.3.2,<1.4`, `groq>=0.30.0,<1.0.0`. |
| Banco relacional | PostgreSQL 17 no Compose, acessado via `psycopg` e `psycopg_pool` (com `check_connection`). |
| Banco vetorial | ChromaDB persistente (com lock inter-processo `fcntl.flock` em `bordas/chroma/momentos.py`) ou `pgvector`. Embeddings locais com Sentence Transformers e `paraphrase-multilingual-MiniLM-L12-v2`. |
| Mensageria | RabbitMQ 4-management no Compose, acessado via pika. |
| Provedores externos | JEV/OpenCode para triagem e emoções, Groq para o assistente, Google Places para apoio próximo. |
| Sessão | PyJWT, HS256 e token de acesso de 15 minutos. |

[Dependências](../../backend/pyproject.toml) · [Embeddings](../../backend/src/equilibrium/integracoes/armazenamento.py) · [Identidade](../../backend/src/equilibrium/bordas/identidade.py#L23)

| Entrada | Uso |
|---|---|
| `equilibrium.api.principal:app` | API com repositórios e serviço de turno reais. |
| `equilibrium.api.app:criar_app` | Fábrica injetável. Sem serviço de turno injetado, seleciona a resposta provisória usada em testes. |
| `backend/scripts/worker.py` | Processo de publicação, reconciliação de jobs e consumo de relatórios da API. |
| `backend/scripts/migrar.py` | Aplica migrações e registra o nome de cada arquivo em `schema_migrations`. |
| `backend/scripts/semear.py` | Cria as contas de desenvolvimento `dev-1` e `dev-2` e seus diários de forma idempotente. |
| `backend/scripts/chat_a1.py` | Conversa legada pelo terminal. |
| `backend/scripts/relatorio_a2.py` | Relatório legado sob demanda pelo terminal. |

[Entrada ASGI](../../backend/src/equilibrium/api/principal.py) · [Fábrica e composição](../../backend/src/equilibrium/api/app.py) · [Scripts](../../backend/scripts/)

## Trilha legada

| Aspecto | Terminal legado | API multiusuário |
|---|---|---|
| Conversa | A1, agente em `agente.py`, checkpointer em memória com thread local. | Assistente orquestrado por `ServicoTurno`. Histórico em PostgreSQL, contexto recomposto a cada turno. |
| Registro | Tools legadas escrevem em `entradas`, com datas e horários do terminal. | Serviço confirma propostas em `momentos`, com datas civis e ações. |
| Memória pessoal | `fatos.json` e `perfil.md` local, com atualização do Perfil legado a partir de entradas. | Memórias PostgreSQL do Perfil, com origem, estado e revisão. Onboarding determinístico escreve nessa mesma estrutura. |
| Referências | Índice `conhecimento` baseado em PDFs. | Corpus Markdown versionado e ativado via ponteiro. |
| Relatório | A2 legado pode rodar ao sair do terminal ou pelo script. Produz arquivos locais e síntese separada. | Pedido HTTP, outbox, RabbitMQ, worker e resultado PostgreSQL. |

O terminal usa o checkpointer em memória e as tools `buscar_memoria`, `lembrar_fato` e `consultar_conhecimento`. A tool legada `registrar_momento` recebe um timestamp ISO, grava diretamente no Chroma e trata duplicatas no mesmo dia por similaridade (limiar 0,80). O A2 legado reúne contagens de entradas em arquivos locais e pode ser disparado pelo encerramento do chat. O fluxo legado inicializa provedores a partir das chaves e tem orientação de crise própria.

Para executar a trilha legada com o ambiente virtual ativo, use `python backend/scripts/chat_a1.py` ou `python backend/scripts/relatorio_a2.py`. O chat aceita `--localizacao LATITUDE LONGITUDE` para a busca opcional após alerta.

[CLI](../../backend/scripts/chat_a1.py) · [Agent A1](../../backend/src/equilibrium/agentes/anamnese_checkin/agente.py) · [Fatos legados](../../backend/src/equilibrium/agentes/anamnese_checkin/fatos.py) · [Perfil legado](../../backend/src/equilibrium/agentes/anamnese_checkin/perfil.py) · [Relatório legado](../../backend/scripts/relatorio_a2.py)
