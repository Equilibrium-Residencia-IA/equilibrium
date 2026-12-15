# Relatórios e processamento assíncrono

[Documentação](../README.md)

O cliente pede um relatório por período inclusivo e recebe um identificador público. A rota grava o job e a mensagem de outbox juntos no PostgreSQL. A fila carrega apenas a identificação do job, com tipo e versão. O worker consulta os dados do pedido e os Momentos do diário. [Rotas](../../backend/src/equilibrium/api/rotas_relatorios.py#L82) · [Outbox e jobs](../../backend/src/equilibrium/bordas/postgres/relatorios.py) · [Mensageria](../../backend/src/equilibrium/bordas/broker/rabbitmq.py)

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
    Worker->>MQ: Reconhecer a entrega após retorno do callback
    Pessoa->>API: GET relatório
    API->>PG: Consultar no diário autenticado
    API-->>Pessoa: Estado, contagens, cobertura e síntese
```

## Pedido e processamento

O [contrato HTTP de relatórios](../api/contrato.md#313-relatórios) define o corpo do pedido e os campos de consulta. O processo do worker tem duas threads daemon com conexões próprias para publicação e reconciliação. O consumo bloqueante roda na thread principal com outro canal. O job é a unidade de reivindicação e o ID público é a unidade de consulta. O resultado materializado e a transição para `concluido` são gravados juntos no PostgreSQL; uma falha terminal grava `codigo_erro` no job, campo interno que a resposta HTTP não expõe. [Processo](../../backend/scripts/worker.py) · [Repositório](../../backend/src/equilibrium/bordas/postgres/relatorios.py)

| Parte | Implementação |
|---|---|
| Publicação | O processo consulta a outbox a cada cinco segundos. A fila `relatorios` é durável. O publicador usa confirmação do broker e roteamento obrigatório (`mandatory=True`). `_publicar_lote` fecha conexões mortas em caso de erro de publicação. Mensagens são persistentes e têm corpo `{"versao":1,"tipo":"gerar_relatorio","job_id":"…"}`. |
| Consumo | O consumidor usa prefetch 1, mantém heartbeat via `process_data_events` e envia ACK após o callback retornar. Mensagens inválidas são rejeitadas sem requeue com log `broker.mensagem_invalida`. `processar_job` relança erros transitórios para não confirmar entrega falha. Se ocorrer `AMQPConnectionError`, `AMQPChannelError` ou `psycopg.OperationalError`, o consumidor reconecta com espera progressiva de 1, 2, 4, 8, 16 até o limite de 30 s, reiniciando o intervalo após 30 s estáveis. Como contingência para falhas fora do ciclo tratado, o serviço `worker` usa `restart: unless-stopped`. |
| Lease | A reivindicação gera um token de tentativa com validade de 60 s. O resultado só grava com token vigente. A reconciliação roda a cada 30 s e republica jobs em processamento com lease vencido e jobs pendentes cuja outbox enviada tem `ultima_publicacao_em` ausente ou com pelo menos 60 s (`obter_reentregar` com `LIMIT 100`). |
| Consistência | O worker lê revisão do diário e alvos pendentes ou incertos antes e depois da projeção. Se mudarem, refaz a leitura até três vezes. Com leitura estável, exclui alvos pendentes ou incertos. Registros sem ação associada também podem ser contados. |
| Reentrega | A outbox só é marcada enviada depois da confirmação de publicação. Se a confirmação chegar e a marcação falhar, o job pode ser publicado de novo. Quedas antes do ACK também permitem reentrega pelo broker, sem garantia de entrega única. O consumidor protege a gravação com reivindicação condicional e token, e ignora jobs terminais ou com tentativa vigente. |
| Falha de leitura | Alterações em todas as tentativas podem concluir o job como `falhou`, com código interno `leitura_inconsistente`. |
| Projeção do worker | ID, data do acontecimento, categoria, conflito, emoções e estado da classificação. Resumo, trecho original e embedding ficam fora da projeção entregue ao agregador. |
| Agregação | Total de Momentos, contagem por categoria, conflitos e por rótulo. Um Momento pode contribuir para vários rótulos. Cobertura separa `classificada`, `sem_rotulo` e `indisponivel`. |
| Síntese | Com `sintese: true`, o worker usa a Groq e valida o resultado pelos guardrails do A2. Um texto aprovado é gravado em `observacoes`, com `estado_sintese: "concluida"`. Para um intervalo sem Momentos elegíveis, o worker gera um aviso local. Com provedor desabilitado, falha de geração ou texto reprovado, os agregados são gravados com `estado_sintese: "indisponivel"` e `observacoes: null`. Com `sintese: false`, ambos ficam nulos. |

[Processo do worker](../../backend/scripts/worker.py) · [Publicação e ACK](../../backend/src/equilibrium/bordas/broker/rabbitmq.py) · [Projeção Chroma](../../backend/src/equilibrium/bordas/chroma/momentos.py#L254) · [Agregador e consistência](../../backend/src/equilibrium/bordas/broker/worker.py)

O relatório da API conta emoções classificadas no registro ou na revisão do Momento. A síntese usa o prompt e os guardrails do A2, com período, total de Momentos, categorias, conflitos e rótulos de emoção agregados como entrada. O A2 do terminal continua usando seu fluxo de armazenamento local. [Worker da API](../../backend/src/equilibrium/bordas/broker/worker.py) · [Síntese](../../backend/src/equilibrium/agentes/analise/agente.py) · [Worker legado](../../backend/src/equilibrium/agentes/analise/worker.py)

## Recuperação de entregas e tentativas

```mermaid
stateDiagram-v2
    state "pendente com outbox pendente" as Aguardando
    state "pendente com outbox enviada" as Publicado
    state "processando com lease" as Processando
    state "concluido" as Concluido
    state "falhou" as Falhou

    [*] --> Aguardando : gravar job e outbox
    Aguardando --> Publicado : publicar com confirmação e marcar outbox
    Aguardando --> Processando : entrega antes da atualização da outbox
    Publicado --> Publicado : republicar sem reivindicação após janela
    Publicado --> Processando : consumir e reivindicar token
    Processando --> Processando : lease vencido e entrega reivindicada com novo token
    Processando --> Concluido : gravar resultado com token vigente
    Processando --> Falhou : registrar falha com token vigente
    Concluido --> [*]
    Falhou --> [*]
```
