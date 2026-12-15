# Evolução do backend e do RAG

[Documentação](../README.md)

> **Status em `integration/backend-v2`:** entregues a reestruturação modular, autenticação local (`scrypt`, dummy hash e rotação de refresh token), `chat/turno.py` com recuperação de reserva abandonada, pacote `rag/` com `pgvector` validado (`p50=22,54ms / p95=32,55ms`) e trava clínica fora de `dev`. Ficam adiados: integração com Supabase real (substituída por auth local) e DLQ. O texto abaixo preserva a proposta histórica original.

**14 de dezembro de 2026 · Proposta para revisão.** Referência de código em `dev`, commit `516a238`, considerando também as alterações locais de Perfil, Momentos e documentação. A [arquitetura atual](../arquitetura-backend.md) descreve o sistema em execução. Este documento descreve o destino e como chegar lá.

## Resumo das decisões

O objetivo é permitir que uma pessoa crie uma conta, converse, revise os registros e volte ao mesmo diário com segurança. A prioridade funcional é concluir o acesso ao produto. A prioridade técnica é tornar o processamento de uma mensagem testável de ponta a ponta e reduzir falhas entre bancos.

| Tema | Decisão proposta | Condição ou limite |
|---|---|---|
| Organização | Monólito modular em Python, por funcionalidade, em português | API FastAPI e worker em processos separados. Manter Python, psycopg, SQL e contratos públicos atuais. |
| Contas | Implementar cadastro, login e ciclo de sessão | Provedor de identidade e modalidades de acesso ainda em aberto. |
| Dados | PostgreSQL com pgvector como destino de Momentos e referências | Substituir o ChromaDB operacional só após comprovar equivalência, desempenho e reversibilidade. |
| Assistente e RAG | Manter LangChain, ferramentas, modelos, prompts e estratégias atuais | A troca de armazenamento precisa passar por testes próprios. O laboratório da raiz permanece intacto. |
| Mensageria | **Manter RabbitMQ**, outbox e worker de relatórios | A fila distribui trabalho. O PostgreSQL continua controlando o estado dos jobs. |
| Entrega | PRs pequenos para `integration/backend-v2`, derivada de `dev`, com testes e reversão por etapa | Sem promoção para `main`, criação de tag ou reorganização global nesta proposta. |

**Escopo.** Concentrar as mudanças futuras em `backend/`. Fora dele, prever apenas o ajuste mínimo de `docker-compose.yml` para disponibilizar pgvector quando chegar a etapa de validação. Após o PR documental, preservar `app/`, `qa/`, `rag/`, corpus, manifesto e CI/CD. Não há previsão de microsserviços, ORM novo, Redis ou Celery.

**Leitura rápida** · [Estrutura](#estrutura) · [Contas](#contas) · [Turnos](#turnos) · [RabbitMQ](#fila) · [RAG](#rag) · [Migração](#migracao) · [MLOps](#mlops) · [Entregas](#entregas)

## 1. O que o produto precisa preservar

O Equilibrium ajuda a pessoa a conversar sobre experiências, registrar o que viveu, corrigir registros e observar padrões ao longo do tempo. Uma pergunta sobre “quando isso aconteceu comigo?” e outra sobre “o que é regulação emocional?” exigem fontes diferentes. A primeira depende do diário autorizado. A segunda pode usar material educativo com fonte e limitação explícitas. Uma terceira pergunta, “quantas vezes isso aconteceu no mês?”, exige leitura completa do período. A seleção por similaridade é insuficiente para essa contagem.

| Informação | Responsabilidade atual | Regra a preservar |
|---|---|---|
| Histórico e Perfil | PostgreSQL, conversa ativa e memórias entre conversas | Respeitar escopo da conta, visibilidade e limites de contexto. |
| Momentos | Chroma, com ações e revisão do diário no PostgreSQL | Sustentar registros na fala da pessoa, aceitar data desconhecida, distinguir registro de acontecimento e permitir correção. |
| Referências | Corpus Markdown compartilhado e coleção versionada | Contexto educativo com procedência. Uma referência nunca autoriza gravar um fato pessoal. |
| Relatórios | Job e outbox no PostgreSQL, RabbitMQ e worker | Contagens e cobertura verificáveis, síntese opcional, leitura estável sem alvos pendentes ou incertos. |

O [prompt](../../backend/src/equilibrium/agentes/anamnese_checkin/prompt.py) e o [manifesto](../../rag/fontes.json) delimitam a finalidade. Diagnóstico, prescrição, aplicação automática das escalas do corpus e interpretação de confiança do classificador como intensidade emocional ficam fora do produto descrito. Conteúdo recuperado é dado, sem autoridade para mudar instruções.

O [cliente móvel](../../app/README.md) descreve memória local como intenção. A [API atual](../../backend/src/equilibrium/api/app.py) guarda os Momentos no servidor. Mudar essa fronteira exigiria uma decisão separada sobre sincronização, privacidade e relatórios.

<a id="estrutura"></a>

## 2. Organização do backend

### Arquitetura-alvo após validar o pgvector

```mermaid
flowchart LR
    C[Cliente] --> API[FastAPI]
    API --> Conta[Contas e sessão]
    API --> Chat[Chat e turno]
    Chat --> S[Triagem e guardrails]
    Chat --> A[Assistente e ferramentas]
    A --> R[Referências do backend]
    A -->|Leitura autorizada| M[Momentos e Perfil]
    Chat -->|Efeitos validados| M
    Conta --> DB[(PostgreSQL + pgvector)]
    Chat --> DB
    M --> DB
    R --> DB
    API -->|Pedido de relatório| J[Relatórios]
    J -->|Job e outbox| DB
    DB -->|Outbox| P[Publicador]
    P --> Q[RabbitMQ]
    Q --> W[Worker de relatórios]
    W -->|Reivindicar, ler e salvar| DB
```

O Compose continua com quatro serviços, API, worker, PostgreSQL e RabbitMQ. O publicador e o reconciliador podem continuar no processo do worker. Hoje o Chroma roda embarcado. A migração elimina a coordenação de duas persistências para Momentos, sem reduzir por si só o número de serviços do Compose.

### Estrutura de destino

```text
backend/
├── src/equilibrium/
│   ├── main.py                 # Composição da API
│   ├── worker.py               # Composição do consumidor e tarefas auxiliares
│   ├── config.py
│   ├── core/                   # Dependências, erros, logs, middleware e saúde
│   ├── banco/                  # Conexão e transações
│   ├── autenticacao/           # Identidade e ciclo de sessão
│   ├── usuarios/               # Conta e provisionamento do diário
│   ├── chat/                   # Conversas, histórico, turnos e recibos
│   ├── assistente/
│   │   ├── agente.py
│   │   ├── servico.py
│   │   ├── contexto.py
│   │   ├── prompt.py
│   │   ├── limites.py
│   │   └── ferramentas/        # Momentos, Perfil, referências e risco
│   ├── momentos/               # Registros, datas e busca semântica privada
│   ├── perfil/
│   │   └── onboarding/         # Formulário versionado e transformação de respostas
│   ├── acoes/                  # Efeitos, revisão, recuperação e desfazer
│   ├── relatorios/             # Jobs, agregação e síntese opcional
│   ├── mensageria/             # Conexão, publicador, consumidor e reconciliador
│   ├── rag/
│   │   ├── corpus.py
│   │   ├── embeddings.py
│   │   ├── indexador.py
│   │   ├── referencias.py
│   │   ├── repositorio.py
│   │   └── avaliacao.py
│   ├── seguranca/
│   │   ├── triagem.py
│   │   ├── privacidade.py
│   │   └── guardrails/
│   ├── emocoes/                # Taxonomia, classificação e interpretação
│   ├── apoio/                  # Elegibilidade e filtros de apoio próximo
│   └── integracoes/            # Clientes Groq, JEV e Places
├── migrations/                 # Preservar 0001 a 0006 e adicionar migrações
├── scripts/                    # Operação, carga e migração verificável
├── tests/                      # Agrupar por função à medida que os testes evoluírem
├── Dockerfile
└── pyproject.toml
```

Estrutura indicativa. Criar cada arquivo ao extrair uma responsabilidade concreta. Em cada módulo, usar `rotas.py` para HTTP, `schemas.py` para entrada e saída, `servico.py` para decisões e `repositorio.py` para SQL. Por exemplo, corrigir um Momento deve envolver principalmente `momentos/`. O código de conexão compartilhado não precisa conhecer suas consultas.

Preservar os pontos de entrada atuais, inclusive `equilibrium.api.principal:app`, `backend/scripts/worker.py` e a CLI de referências, por meio de encaminhamento durante a transição. Mover tipos específicos para seus consumidores e manter contratos realmente compartilhados em [dominio/](../../backend/src/equilibrium/dominio/CONTRATO.md) enquanto houver dependentes. Migrar os fakes de teste apenas depois de conferir quem os importa. Não remover scripts de terminal com base apenas no nome do diretório.

<a id="contas"></a>

## 3. Contas e acesso ao produto

**Estado atual.** O backend reconhece uma conta já provisionada. O [script de desenvolvimento](../../backend/scripts/semear.py) cria `dev-1`, `dev-2` e seus diários. O [módulo de identidade](../../backend/src/equilibrium/bordas/identidade.py) emite JWTs de 15 minutos a partir de um ID interno e resolve a conta ativa e o diário. O [tutorial](../arquitetura-backend.md#8-tutorial-de-integração) exige gerar o token fora da jornada do cliente. `GET /v1/me` exige esse token. O formulário de onboarding já pressupõe uma conta. Hoje uma pessoa que instala o aplicativo não tem como se cadastrar, entrar ou renovar sua sessão pelo produto.

**Proposta de primeira entrega funcional.** Separar a identidade usada para entrar da conta que possui o diário. A [migração inicial](../../backend/migrations/0001_chat.sql) já define unicidade por `(emissor_identidade, id_externo)` e um diário por usuário. Recomendo avaliar primeiro um provedor de identidade gerenciado para cadastro, login, recuperação de acesso e ciclo de sessão. É uma opção de arquitetura em aberto. Métodos de entrada, fornecedor, custos e quais dados de identidade podem sair do sistema ainda precisam de decisão. Nenhum conteúdo do diário é necessário para cadastrar a pessoa.

| Jornada proposta | Responsabilidade da aplicação |
|---|---|
| Criar conta | Após confirmação da identidade, criar usuário e diário numa única transação. Repetir a operação para a mesma identidade deve recuperar o mesmo par de IDs. |
| Entrar novamente | Resolver o vínculo existente e o estado da conta. Uma conta desativada continua desativada. Preservar o diário, o Perfil e a conversa ativa. |
| Primeiro acesso | Permitir consultar `/v1/me` após estabelecer a sessão. Tratar ausência de conversa como estado inicial e usar o fluxo de criação de chat existente. A criação da conta independe do preenchimento da anamnese. |
| Renovar, sair e recuperar acesso | Definir quem controla a sessão e como o cliente volta ao login. A recuperação da mesma identidade deve levar ao mesmo diário. Sair mantém a conta e os registros. |

**Fronteira proposta.** Um adaptador de identidade entrega a identidade verificada para `usuarios/servico.py`. O módulo resolve ou provisiona os IDs internos no PostgreSQL. O restante do backend continua consumindo `Contexto`. O resolvedor atual espera um UUID interno no `sub`. A integração precisa mapear o identificador externo antes de montar esse contexto. Evitar criar dois ciclos paralelos de renovação. Definir o contrato de sessão e eventuais rotas novas após escolher quem emite e renova a sessão. Manter as contas de desenvolvimento isoladas desse fluxo.

**Aceite.** Em banco vazio com migrações aplicadas, cadastrar uma pessoa sem executar `semear.py` ou emitir token manualmente. Repetir o primeiro acesso em paralelo e verificar um usuário e um diário. Simular falha entre as duas inserções e verificar rollback. Criar um Momento, sair e entrar novamente, inclusive após expiração e recuperação de acesso. Conferir o mesmo diário e o isolamento de uma segunda conta. Verificar que o login não substitui a conversa ativa.

<a id="turnos"></a>

## 4. Conversas e operações de negócio

### 4.1 Onde está a complexidade

Uma mensagem passa por três lugares que decidem o destino do turno. [A rota](../../backend/src/equilibrium/api/rotas.py) autoriza a conversa, calcula o hash, interpreta reenvios, decide sobre reservas abandonadas e conclui o recibo. [O serviço](../../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) aplica a política de segurança, chama LangChain, classifica, escreve dados e reconcilia ações. [O repositório](../../backend/src/equilibrium/bordas/postgres/chat.py) também decide sobre a mesma chave, serializa reservas e escolhe se grava o histórico. Para entender uma falha após a gravação de uma memória, é preciso reconstruir as três decisões.

Manteria um monólito modular com dois processos, API e worker. A unidade de organização seria a operação que o produto oferece. Consultas simples, como listar o Perfil, podem continuar chamando a porta de leitura diretamente. Operações com concorrência, vários efeitos ou recuperação precisam de um responsável explícito.

| Módulo proposto | O que decide | O que sai do código atual |
|---|---|---|
| `chat/turno.py` | Admitir mensagem, interpretar reserva, executar uma vez, recuperar e devolver recibo | A lógica de `criar_turno`, `_replay` e `_concluir` que hoje depende de Request e JSONResponse |
| `assistente/servico.py` | Sequência da triagem até a resposta validada e propostas elegíveis | SQL, protocolo de ações e detalhes de criação do agente ficam em colaboradores explícitos |
| `momentos/servico.py` | Criar, corrigir, excluir e desfazer com revisão e recuperação | Coordenação duplicada entre rota, confirmação do turno e desfazer |
| `perfil/servico.py` | Atualizar memórias, aplicar respostas do formulário e restaurar estado anterior | Seleção de transação na rota e regras de alteração distribuídas entre chat e HTTP |
| `apoio/servico.py` | Conferir elegibilidade, janela, limite e falhas do provedor | Decisões de negócio hoje em `rotas_apoio.py` |
| `relatorios/servico.py` | Produzir relatório para um job reivindicado e sua tentativa | Leitura, contagens e síntese hoje no pacote do broker |

A direção de dependência é simples. HTTP e consumidor de fila chamam operações de aplicação. Estas usam os tipos e protocolos de domínio. Adaptadores implementam esses protocolos. A composição dos processos conhece as implementações reais. Evitar criar uma interface para cada classe, copiar modelos Pydantic para cada camada ou introduzir um barramento interno de eventos.

### 4.2 Primeiro corte da refatoração — enviar uma mensagem

A função proposta `enviar_turno(contexto, conversa_id, chave, mensagem, hash_requisicao)` recebe valores já validados e devolve o desfecho com ID, estado ou código, resposta e efeitos. Preservar a canonicalização existente do corpo para que chaves anteriores continuem válidas. O adaptador HTTP cuida de cabeçalhos, validação, conversão para a resposta pública e códigos de status.

| Situação | Decisão da aplicação | Garantia do armazenamento |
|---|---|---|
| Conversa autorizada e chave nova | Executar triagem e, quando liberado, o assistente | Reserva exclusiva e data local do aceite |
| Mesma chave e corpo diferente | Devolver conflito | Preservar hash e recibo originais |
| Mesma chave em curso | Informar processamento ou verificar abandono | Encerramento condicional, sem tomar uma reserva vigente |
| Recibo final existente | Reproduzir o resultado com os mesmos efeitos | Nenhuma segunda gravação de mensagens |
| Escrita incerta | Consultar ações e concluir apenas o que for comprovado | Manter IDs e efeitos confirmados, sem chamar o modelo |
| Outra execução já concluiu | Reler o recibo vencedor | Atualização condicional, sem sobrescrever o vencedor |

**Redução concreta de trabalho.** Hoje a rota busca a chave antes de reservar. O repositório consulta novamente e repete a consulta sob bloqueio. Propor uma única operação de admissão do ponto de vista da aplicação, retornando um resultado tipado com o turno quando existir. Remover a pré-consulta da rota só depois de preservar o tratamento de abandono. Manter a verificação sob bloqueio e a unicidade no banco. Uma chamada da aplicação pode executar várias instruções SQL.

**Concorrência com troca de conversa.** A autorização da rota e a reserva pertencem a transações distintas. A troca bloqueia por usuário e a reserva por conversa. A consulta do fuso na reserva não exige estado ativo. Ao concluir uma conversa encerrada, o repositório pode salvar o recibo e pular as mensagens. Efeitos já podem ter sido confirmados nesse ponto. É um cenário inferido do código, ainda sem reprodução concorrente.

- Primeira correção proposta para essa janela de corrida — conferir titularidade e estado ativo dentro da admissão, sob o mesmo bloqueio por usuário usado na troca, com ordem fixa de aquisição dos bloqueios. Liberá-los antes da triagem. Se a troca venceu, rejeitar a reserva antiga antes de chamar provedores.
- Se o aceite venceu, há uma decisão de produto. Recomendo impedir a substituição enquanto houver um turno em execução, com conflito explícito e recuperação de reservas abandonadas. Isso muda quando o cliente pode trocar de chat. Entregar separadamente, após validar o contrato com o cliente. Até lá, caracterizar o comportamento atual.
- Teste determinístico com duas conexões e barreiras antes da reserva e antes da conclusão. Verificar as duas ordens, o número de chamadas do modelo, recibo, histórico, ações e visibilidade dos efeitos após a troca.

### 4.3 Assistente, tempo de execução e falhas parciais

Manter a sequência de [turno.py](../../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) visível em uma função. Triagem JEV → reforço de crise → guardrails de entrada → contexto e agente → eventual reavaliação de risco → guardrails de saída → confirmação de efeitos. O agente propõe registros. O backend valida e confirma. Reenvio da mesma chave deve continuar usando o recibo ou reconciliando sem repetir o agente. Preservar transações de Perfil e efeitos já confirmados mesmo se o turno falhar depois.


Manter LangChain como adaptador de execução. O [assistente](../../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py) já concentra limites, minimização, chamada de ferramentas e interrupção por sinal de risco. Isolar a montagem de mensagens e a invocação atrás de uma função injetável que devolva a resposta candidata, as propostas e o sinal de risco. O serviço continua decidindo se pode confirmar. Preservar a precedência do risco mesmo quando o agente atinge o limite.

O relógio do agente começa em `_rodar_agente`. A verificação antes do modelo não interrompe uma chamada já em curso. O prazo configurado para o turno tampouco mede autenticação, triagem e confirmação juntas. Medir essas etapas separadamente, incluindo espera por conexão e primeira carga do embedder. Depois, limitar a chamada externa ao orçamento restante do agente e testar resposta tardia com relógio falso. Tratar a mudança de timeout como alteração funcional separada. Nunca repetir o turno inteiro para recuperar uma chamada de classificação ou uma gravação de recibo.

O caso crítico é a queda **depois** do commit de Perfil e **antes** do recibo. A transação atual protege a memória e a ação juntas. Preservá-la. Ao recuperar uma reserva abandonada, consultar as ações pelo turno antes de declarar falha sem efeitos. Reconstruir os efeitos confirmados por ID, deduplicar os já presentes no recibo e encaminhar os incertos à reconciliação. Se faltar evidência para reproduzir a resposta, devolver o desfecho técnico com os efeitos comprovados. Não fabricar a fala do assistente.

### 4.4 Perfil e onboarding

[Onboarding](../../backend/src/equilibrium/bordas/postgres/onboarding.py) grava o valor estruturado e a representação em texto. [Perfil](../../backend/src/equilibrium/bordas/postgres/perfil.py) permite alterar o texto. Se a pessoa muda uma preferência pelo chat e depois reabre o formulário, o valor antigo pode reaparecer. Uma única revisão de linha protege contra concorrência, mas não explica qual representação ainda é válida.

Recomendo considerar o texto ativo a fonte do contexto conversacional e o valor estruturado a última declaração feita no formulário. Registrar em qual revisão o par foi sincronizado. Uma edição livre que altere o texto invalida a sincronização. Uma edição apenas de prioridade deve preservá-la. Ao reabrir o formulário, distinguir a resposta histórica de uma resposta atual. Essa apresentação requer acordo com o cliente e fica fora da extração inicial. Não deduzir automaticamente uma opção estruturada a partir da fala.

Cobrir a sequência formulário → edição livre → leitura → reenvio com revisão antiga → desfazer. Verificar que o desfazer respeita revisões posteriores e restaura a informação de sincronização junto com o texto. Definir a migração dos registros antigos como estado desconhecido quando não houver evidência suficiente.

### 4.5 Composição, identidade e infraestrutura

- **Inicialização.** [A fábrica](../../backend/src/equilibrium/api/app.py) aceita onze dependências opcionais e admite `turno_provisorio`. A entrada de produção injeta o serviço real. Separar a montagem de produção da fábrica de testes, exigir serviços essenciais na inicialização e deixar o provisório apenas em testes. Usar dependências FastAPI por operação, evitando `getattr` e seleção de transação em rotas. Manter provedores desabilitados com seus resultados atuais.
- **Identidade.** [O middleware](../../backend/src/equilibrium/api/middleware.py) cria ou aceita um identificador. [O resolvedor JWT](../../backend/src/equilibrium/bordas/identidade.py) escolhe outro e [a dependência](../../backend/src/equilibrium/api/deps.py) sobrescreve o valor da requisição. Definir uma origem por requisição no middleware e incorporar esse ID ao contexto autenticado. Continuar resolvendo conta ativa e diário pelo banco. Testar que log e corpo de erro compartilham o ID mesmo com duas requisições simultâneas.
- **Conexões.** [conectar()](../../backend/src/equilibrium/bordas/db.py) abre uma conexão física por chamada. Medir aberturas por turno, tempo de aquisição e pico sob concorrência. Adotar pool limitado por processo se a medição justificar. Compartilhar a gestão de conexão hoje repetida nos repositórios, mantendo explícitas as transações de Perfil e ações. Não reservar uma conexão durante a espera pelo LLM.
- **Apoio próximo.** [A rota](../../backend/src/equilibrium/api/rotas_apoio.py) testa titularidade, estado do turno, expiração e limite local. Extrair a política com relógio injetado. Se houver múltiplas réplicas, compartilhar o limite por conta no PostgreSQL e testar duas instâncias concorrentes. Não persistir coordenadas para controlar a frequência.

<a id="fila"></a>

## 5. Relatórios assíncronos e RabbitMQ

O [script do worker](../../backend/scripts/worker.py) roda publicador e reconciliador em threads e consome RabbitMQ no processo principal. O PostgreSQL já mantém pedido, outbox, token, validade e resultado. O broker entrega o ID. Uma falha do consumidor e uma falha da síntese precisam de tratamentos distintos.

1. Manter o POST assíncrono com 202 e chave idempotente. Preservar pedido e outbox na mesma transação.
2. Separar entrega da mensagem, reivindicação da tentativa e geração do relatório. A função de agregação recebe apenas a projeção. A síntese recebe período e contagens. Se falhar, preservar o resultado numérico e o estado da síntese.
3. Distinguir publicação falha, entrega sem reivindicação, tentativa vencida e falha terminal. Hoje `processar_job` pode marcar falha terminal por leitura inconsistente ou erro interno. Um atraso de republicação da outbox não recupera um job terminal. Medir idade do pedido mais antigo, tentativas, concessões expiradas e tempo até conclusão.

### Por que manter o RabbitMQ

A [integração existente](../../backend/src/equilibrium/bordas/broker/rabbitmq.py) usa fila durável, entrega o identificador do job com tipo e versão, configura `prefetch_count=1` e confirma a mensagem após o retorno do consumidor. Isso permite distribuir pedidos entre workers disponíveis e limitar o trabalho recebido por cada um. A [documentação de consumidores](https://www.rabbitmq.com/docs/consumers) detalha essa distribuição. O isolamento entre contas depende da autorização e do escopo por diário nas consultas. Uma fila compartilhada não garante equidade entre usuários.

Manter o broker evita reimplementar a distribuição no PostgreSQL enquanto a persistência vetorial muda. O custo é operar mais um serviço e reconciliar duas etapas de entrega. Preservar a [outbox transacional](../../backend/migrations/0003_relatorios.sql), a confirmação de publicação e a verificação do token vigente ao finalizar. Uma entrega duplicada pode ocorrer. Apenas uma tentativa válida deve produzir o resultado final.

- **Agora.** Usar a fila apenas para relatórios. Manter triagem, busca, conversa, validação e confirmação de efeitos no fluxo do turno. Registrar estado de publicação, atrasos, duração, tentativas vencidas, duplicatas e falhas de síntese em métricas separadas.
- **Confiabilidade.** Definir erros temporários e terminais antes de ativar retentativas com espera crescente e limite. Aproveitar os campos da outbox para publicação. Tratar falha de execução no estado do job. Encaminhar entregas irrecuperáveis a uma fila de mensagens mortas com procedimento de inspeção e reenvio por ID. Não enviar texto pessoal ao broker.
- **Crescimento.** Testar picos com várias contas e workers, incluindo uma conta com muitos pedidos. Medir espera por conta de teste, pressão no banco e limites dos provedores. Se houver monopolização, limitar pedidos simultâneos por diário. Aumentar workers só quando houver capacidade nos demais serviços.
- **Possibilidades futuras.** Separar filas para reindexação, reprocessamento de embeddings, exportação ou relatórios agendados apenas quando esses fluxos existirem. Workers com recursos próprios, inclusive GPU, podem ser dimensionados por tarefa. Uma rotina agendada ainda precisará de um componente que crie os jobs.

Há um detalhe importante para limpar o legado. O worker importa [gerar_observacoes_do_job](../../backend/src/equilibrium/agentes/analise/agente.py) do pacote de análise usado pelo terminal. Extrair essa função e suas dependências compartilhadas antes de retirar módulos antigos da inicialização. Manter os scripts utilizáveis até decidir sua descontinuação.

<a id="rag"></a>

## 6. RAG e memória privada

### Referências do assistente

A fábrica `criar_app_producao` injeta `IndiceReferencias` no serviço de turno. A consulta acontece quando o agente usa [consultar_referencias](../../backend/src/equilibrium/agentes/anamnese_checkin/ferramentas.py). O caminho de [construção e leitura](../../backend/src/equilibrium/integracoes/referencias.py) a preservar é o seguinte.

1. Conferir correspondência entre `rag/docs/*.md` e `rag/fontes.json`, exigir limitação, ordenar arquivos e derivar a versão dos bytes do manifesto, nomes e conteúdos.
2. Remover comentários, acompanhar a hierarquia de títulos, parar no cabeçalho bibliográfico reconhecido, agrupar parágrafos da mesma seção e quebrar os longos pelas regras atuais. Manter 500 caracteres de máximo, descarte abaixo de 80, ordem e IDs por fonte e posição.
3. Gerar embeddings locais normalizados com `paraphrase-multilingual-MiniLM-L12-v2` sobre `título — seção: texto`. Gravar texto e metadados na coleção Chroma por cosseno em lotes de 128.
4. Validar contagem, metadados, presença das fontes e recuperação da própria fonte entre os quatro resultados das perguntas de teste existentes. Ativar pelo ponteiro somente após validação. Manter reversão.
5. Consultar a coleção ativa com a pergunta da ferramenta, pedir quatro resultados e aplicar `1 - distância >= 0,40` **antes** de arredondar o score para três casas. Preservar ordem, estados e o JSON da ferramenta com texto, título, fonte, seção e limitação. ID, versão e score continuam internos.

### Memória privada e relatórios

[MomentoRepoChroma](../../backend/src/equilibrium/bordas/chroma/momentos.py) indexa o **resumo**. A consulta inclui `diario_id` no próprio filtro Chroma, com período e categoria quando fornecidos. O repositório pede até 50 candidatos sem limiar e a ferramenta mostra até cinco. O limiar 0,35 de `integracoes/armazenamento.py` pertence à trilha de entradas legadas. Reduzir a consulta a cinco ou aplicar um limiar seria uma mudança de comportamento.

O [worker](../../backend/src/equilibrium/bordas/broker/worker.py) usa `projecao_worker` por período, compara revisão e pendências antes e depois da leitura e exclui alvos pendentes ou incertos. Manter essa projeção separada da busca semântica. Preservar a distinção entre `sem_resultados` e `indisponivel` nas consultas do assistente.

### Experimentos e legado

[rag/pipeline.py](../../rag/pipeline.py) tem ciclo próprio. Preservar parsing estrutural, agrupamento por tamanho ou semântico, sobreposição e contexto opcionais conforme configuração, embeddings e BM25, filtros, fusão RRF, reranking e expansão para seção pai quando solicitados. Preservar também armazenamento NumPy ou Chroma, reconstrução do BM25 no carregamento, exportação e avaliação. Esse código não aparece na composição da API.

A coleção de PDFs de [conhecimento.py](../../backend/src/equilibrium/integracoes/conhecimento.py) e o HyDE opcional permitem comparações. Manter seus comandos e opções isolados. Não incorporar busca híbrida, HyDE, reranking ou uma segunda consulta ao turno. Compartilhar implementações apenas onde há contratos idênticos.

### Evidências que orientam as prioridades

A análise local executou em memória a leitura e o fatiamento atuais, sem construir coleção. Os textos foram medidos com o `tokenizer.json` local do MiniLM, revisão `e8f8c211`, sem truncamento nem preenchimento e com tokens especiais. O limite de 128 vem de `sentence_bert_config.json` dessa revisão.

| Medida | Resultado |
|---|---:|
| Versão do corpus | `f6d425974cdb` |
| Fontes e trechos | 6 e 633 |
| Trechos acima de 128 tokens considerando só o corpo | 94 |
| Entradas acima de 128 tokens na composição usada para embedding | 319 de 633 (50,4%) |

A distribuição foi Scherer 170, OPAS 161, ERQ 95, Zanon 75, Big Five 73 e Oliveira 59. Usar esses valores como referência **dessa versão**. A contagem indica exposição a truncamento do texto vetorizado. Ela não mede perda de relevância nem demonstra o estado de uma coleção instalada. Registrar a distribuição de tokens por fonte na avaliação offline. Alterar cortes, prefixos ou modelo fica fora do escopo.

O [dataset atual](../../backend/scripts/avaliacao_diario.py) tem 22 perguntas técnicas, 18 coloquiais e 8 fora do escopo. Os rótulos identificam fontes aceitáveis. Acertar a fonte não garante que o trecho sustente a resposta. O [avaliador](../../backend/src/equilibrium/integracoes/avaliacao_referencias.py) pede dez resultados com limiar desativado, descarta o status e usa scores já arredondados. Uma indisponibilidade pode contar como rejeição correta fora do escopo. Um score bruto de 0,3996 pode aparecer como 0,400 na análise e ser descartado pela API. A validação de construção também confere posição da fonte sem aplicar o limiar da ferramenta.

**Primeira entrega do RAG** — Conservar a avaliação exploratória e acrescentar uma execução separada pelo caminho real da ferramenta, com o mesmo índice fixado durante a rodada. Extrair os casos para um arquivo de dados comum, eliminando a importação dinâmica do script. Relatar falhas técnicas separadamente, marcar a rodada incompleta se houver falhas e comparar resultados por pergunta. Manter hit@1, hit@4 e MRR históricos, acrescentando fonte aceita entre os trechos efetivamente entregues e rejeições fora de escopo. Não alterar a regra de ativação com base nessa nova medição.

### Extração no backend

Mover o preparo de Markdown e o manifesto para `rag/corpus.py`, construção e publicação para `rag/indexador.py`, consulta para `rag/referencias.py` e persistência para `rag/repositorio.py` dentro de `backend/src/equilibrium/`. Extrair de [armazenamento.py](../../backend/src/equilibrium/integracoes/armazenamento.py) o carregamento tardio e a codificação normalizada em `rag/embeddings.py`. Compartilhar o codificador com Momentos e proteger a primeira carga concorrente. Manter consultas documentais e privadas com contratos distintos. Não alterar o pacote experimental da raiz.

<a id="migracao"></a>

## 7. PostgreSQL e pgvector

### Dados e transações

O ganho principal da mudança é salvar o Momento, seu vetor, a ação e a revisão do diário na mesma transação. Hoje o PATCH pode chamar o classificador antes de detectar uma revisão obsoleta. No desfazer, a exclusão no Chroma pode ter sucesso e a atualização da ação falhar. O replay de turno também não cobre automaticamente as ações manuais sem turno.

| Estrutura proposta | Conteúdo e garantia |
|---|---|
| `momentos` | Preservar ID, diário, revisão, resumo, trecho original, categoria, conflito, datas, estado da classificação, emoções e vetor do resumo. Data de acontecimento pode ser nula. |
| `acoes_dominio` e `diarios` | Reutilizar as estruturas atuais. Verificar o dono e a revisão na alteração e incrementar a revisão do diário uma vez por transição efetiva. |
| Versões de referências | Registrar versão do corpus, identificação da construção, revisão do modelo, dimensão, normalização, configuração e estado da validação. |
| Trechos de referência | Identificar por construção e ID do trecho. Preservar texto, fonte, título, seção, limitação, arquivo e embedding. Índice documental e memória pessoal continuam separados. |

Antes de classificar, conferir existência, diário e revisão. Gerar embeddings somente quando o resumo mudar ou o registro for novo. Classificação e codificação acontecem fora da transação. Na gravação, revalidar a revisão e atualizar os dados juntos. Se a revisão mudar, descartar o resultado calculado e devolver o conflito previsto. Preservar 404 para alvo ausente ou de outra conta, 409 para revisão divergente, limpeza de data e regras de desfazer. A transação por mutação não transforma automaticamente o turno inteiro em uma operação atômica.

Começar com busca exata por distância de cosseno sobre os vetores elegíveis e índices relacionais para diário e filtros. Validar dimensão e precisão dos vetores exportados antes de definir a coluna. A [documentação do pgvector](https://github.com/pgvector/pgvector#indexing) distingue a busca exata das opções aproximadas HNSW e IVFFlat. Avaliar estas últimas apenas se a latência medida justificar e repetir os testes com filtros seletivos. Os 633 trechos documentais não representam a carga de todos os diários.

### Publicação do índice

A versão atual identifica o corpus. Ela não identifica modelo, normalização nem versão das regras de corte. `Indexador.construir` reutiliza a coleção ativa de mesmo nome e pode apagar uma versão anterior ao reconstruí-la. `Ponteiro.ativar` usa substituição atômica, mas `reverter` escreve diretamente no arquivo. Se A era ativa, B foi publicada e uma reconstrução de A falha após apagá-la, o ponteiro de reversão de B perde seu destino válido.

Preservar a sequência construir → validar → ativar → reverter. Construir em versão isolada e imutável. No PostgreSQL, atualizar os identificadores da versão ativa e da anterior em uma transação curta, após validar a candidata. Fixar a versão em cada consulta e rodada de avaliação. Uma falha nunca deve substituir o índice válido. Manter as versões ainda usadas por leitores. Testar interrupção no segundo lote, dois publicadores simultâneos e reversão sem destino.

O [Compose](../../docker-compose.yml) atual compartilha o volume de dados entre API e worker. O [Dockerfile](../../backend/Dockerfile) copia o corpus. A [sonda de prontidão](../../backend/src/equilibrium/api/rotas_saude.py) verifica PostgreSQL e RabbitMQ. Acrescentar diagnóstico operacional independente para versão ativa, integridade e consulta sintética. Evitar reindexar na inicialização.

### Migração reversível

1. **Inventariar.** Separar coleções de Momentos, referências e legado. Levantar versões, contagens por diário, ações abertas e registros sem vínculo. Fazer backup consistente do PostgreSQL, dados Chroma e ponteiro. Ensaiar restauração em ambiente isolado.
2. **Preparar.** Manter as migrações existentes. Acrescentar extensão e tabelas por migrações aditivas. Usar uma imagem compatível com a versão atual do PostgreSQL. Implementar adaptadores selecionáveis separadamente para referências e Momentos, sem mudar as ferramentas.
3. **Copiar e conferir.** Carga idempotente em lotes, reaproveitando os mesmos vetores. Comparar IDs, conteúdo, metadados, dimensões, vínculos e revisões. Interromper em divergência sem sobrescrever a origem. Se faltarem vetores, tratar a reconstrução como experimento separado.
4. **Comparar.** Em cópias controladas, executar as mesmas consultas pelos dois adaptadores. Conferir resultados, ordem, scores e decisões próximas do limiar. Comparar latência p50/p95, memória, CPU e impacto sobre o chat com relatórios simultâneos. Aprovar orçamento de desempenho antes da troca.
5. **Trocar em etapas.** Primeiro referências, depois Momentos. Para Momentos, propor uma janela de manutenção curta, pausar escritas e drenar operações em andamento, reconciliar ações, sincronizar a diferença final incluindo exclusões e verificar os totais. Apontar todos os leitores e escritores, inclusive o worker, para a mesma base. Validar antes de reabrir escritas.
6. **Reverter se necessário.** Referências podem retornar à versão anterior validada. Para Momentos, antes de reabrir escritas basta retornar à origem intacta. Depois da reabertura, interromper mutações, aplicar ao Chroma uma exportação reversa testada que inclua alterações e exclusões e conferir ações e revisões. Sem esse procedimento validado, manter a troca bloqueada. Um simples revert do código pode perder dados recentes.
7. **Retirar o adaptador antigo** somente após estabilidade observada, restauração testada e revisão dos consumidores do legado. A retirada da operação da API não autoriza eliminar as opções de armazenamento de `rag/pipeline.py` nem apagar dados automaticamente.

<a id="mlops"></a>

## 8. Avaliação contínua

O [piloto de MLOps](../ia/mlops.md) propõe comparar cada mudança de IA com a referência de `dev`, começando pelas 48 perguntas do RAG. Registrar versões e métricas sem capturar conversas reais. O piloto usa Git e JSON, com MLflow opcional.

<a id="entregas"></a>

## 9. Plano de entrega e validação

Criar branches curtas a partir de `integration/backend-v2`. Cada PR volta para essa branch. Após validação integrada, abrir um PR de `integration/backend-v2` para `dev`. Registrar o SHA exato usado em cada comparação. Revisar separadamente as alterações locais de Perfil, Momentos e seus testes antes de gerar a linha de base. Não misturar reorganização de arquivos, alterações de contrato e migração de dados no mesmo PR. O Git protege o código. A restauração dos dados exige backup e ensaio próprios.

| Ordem sugerida | Entrega | Critério de saída |
|---|---|---|
| 1 | Caracterização e piloto de avaliação local | Executar a suíte de referência, registrar falhas conhecidas e repetir a comparação em duas execuções idênticas. |
| 2 | Contas e sessões | Concluir cadastro e retorno ao mesmo diário sem scripts de desenvolvimento. Fechar a escolha do provedor. |
| 3 | Chat e assistente | Extrair admissão, reenvio e conclusão sem alterar SQL ou prompts. Em outro PR, resolver a concorrência com troca de conversa e recuperar efeitos de reservas abandonadas. |
| 4 | Perfil, ações, apoio e segurança | Testar revisão, desfazer e elegibilidade. Separar a decisão de apresentação do onboarding. |
| 5 | Modularização do RAG atual | Mesma coleção, vetores e casos. Manter resultados da ferramenta e compatibilidade da CLI. |
| 6 | pgvector para referências | Comparativo dos dois motores aprovado, ativação e reversão ensaiadas. |
| 7 | Momentos transacionais | Migração conferida por diário, concorrência testada, relatórios equivalentes e retorno ao Chroma ensaiado com alterações posteriores. |
| 8 | Worker e mensageria | Reentregas e falhas simuladas, sem perda de pedidos ou resultados duplicados. Manter RabbitMQ. |
| 9 | Limpeza | Retirar dependências antigas da API apenas após revisar importações, scripts e janela de reversão. |

### Testes existentes a aproveitar

- **API e turno.** [API](../../backend/tests/test_api.py), [reservas](../../backend/tests/test_chat_repo.py) e [assistente](../../backend/tests/test_turno_assistente.py). Comparar status HTTP, corpo, sequência das mensagens e efeitos em sucesso, risco, conflito, indisponibilidade e replay.
- **Busca.** [Referências](../../backend/tests/test_referencias.py) e [Momentos](../../backend/tests/test_momento_repo.py). Incluir pergunta vazia, consulta sem resultado, banco indisponível, limite de 0,3996 contra 0,4000, diários com resumos idênticos e datas desconhecidas.
- **Mensageria.** [Worker](../../backend/tests/test_worker.py), [RabbitMQ](../../backend/tests/test_broker_rabbitmq.py) e [reconciliador](../../backend/tests/test_reconciliador.py). Interromper após publicar e antes de registrar a confirmação, após salvar e antes do ACK, e durante uma tentativa que expira. Simular a retomada em outro worker.

### Operação e limites da análise

Começar medindo tempo de primeira carga e de consultas seguintes, duração por etapa, quantidade de candidatos, estados das buscas e idade das ações abertas. Usar métricas agregadas sem fala, pergunta, embedding, trecho, dados de Perfil ou identificadores pessoais. Conferir o tráfego dos provedores com dados sintéticos.

A listagem e a projeção carregam todo o conjunto filtrado, e o worker ainda acumula todas as páginas. Medir memória e latência por volume antes de paginar. Uma paginação futura precisa preservar ordenação global, estabilidade entre páginas e reinício da agregação quando a revisão mudar. Paginar apenas no adaptador não resolve o acúmulo no worker.

**Limite desta análise** — Foram examinados código, testes, documentação, configuração de execução e dados de avaliação. As medições locais abrangem corpus e tokenização. Não foram executados a suíte, os provedores, o worker, a indexação ou benchmarks de recuperação. A [arquitetura existente](../arquitetura-backend.md) continua sendo a referência de operação. Para aprovação de textos, conferir também [api/principal.py](../../backend/src/equilibrium/api/principal.py), que exige aprovação fora de `AMBIENTE=dev`.
