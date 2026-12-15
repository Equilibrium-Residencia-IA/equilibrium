# Arquitetura atual

[Documentação](../README.md)

Referência de `integration/backend-v2`. Consulte a [proposta](../propostas/evolucao-backend.md) para as mudanças planejadas.

O Equilibrium é um diário emocional com um assistente conversacional. A pessoa conversa com o assistente, que pode propor registros de experiências e atualizações de contexto pessoal. O backend faz triagem de risco antes do agente, valida a resposta, registra efeitos elegíveis e devolve ao cliente o que mudou. Relatórios consultam os Momentos do diário e agregam ocorrências e emoções por período. [Composição da API](../../backend/src/equilibrium/api/app.py) · [Serviço de turno](../../backend/src/equilibrium/chat/turno.py) · [Worker](../../backend/src/equilibrium/bordas/broker/worker.py)

| Área | Estado no checkout auditado |
|---|---|
| Cliente móvel | `app/` contém o README da proposta em Expo Router. |
| API multiusuário | FastAPI com autenticação local e JWT (`api/rotas_auth.py`), Chat, Perfil, Momentos, onboarding, apoio próximo, desfazer e relatórios. |
| Conversa | Assistente via LangChain no serviço de turno (`chat/turno.py`). As rotas e os repositórios são integrados no entry point real. |
| Memória | Histórico da conversa ativa e Perfil no PostgreSQL (`psycopg_pool` com `check_connection`). Momentos no ChromaDB (com lock inter-processo `fcntl.flock`) ou `pgvector`. |
| Conteúdo de referência | Corpus Markdown e manifesto versionados (`rag/`). O índice Chroma ou `pgvector` precisa ser construído, validado e ativado no ambiente. |
| Relatórios | Processamento assíncrono com PostgreSQL, RabbitMQ e worker. O resultado inclui contagens, cobertura da classificação emocional e síntese textual opcional. |
| Terminal | O chat e o relatório legados continuam com scripts e armazenamento próprios. |
| Infraestrutura | O Compose de desenvolvimento define PostgreSQL, RabbitMQ, API e worker. API e worker também têm entradas Python separadas. |

[Cliente móvel](../../app/README.md) · [Infraestrutura local](../../docker-compose.yml) · [Contrato do domínio](../../backend/src/equilibrium/dominio/CONTRATO.md)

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

[Módulos e entradas](backend.md) · [Persistência](banco-de-dados.md) · [Mensageria](mensageria.md) · [Lacunas conhecidas](#lacunas-e-pontos-de-decisão)

## Lacunas e pontos de decisão

| Tema | Constatação da versão atual | Consequência |
|---|---|---|
| Entrada do produto | API multiusuário disponível e cliente móvel ainda descrito no README. Sessão exige provisionamento externo de JWT. | A jornada completa de usuário depende de cliente, criação de conta e ciclo de autenticação. |
| Edição de Momento | Em `516a238` o GET e a resposta do PATCH omitem `revisao`, exigida nas alterações e exclusões. | O cliente não consegue obter a revisão atual pela leitura. A gravação entre bancos também requer reconciliação. |
| Consistência do Chroma | A revisão é lida antes da escrita. Limpar a data usa a atualização do Chroma com valores nulos para remover os metadados de data e ordinal. | Alterações concorrentes e falhas parciais podem exigir reconciliação. A API começa a reclassificar um trecho antes de o Chroma verificar a revisão. |
| Perfil e recibo | A gravação de cada memória e de sua ação é transacional. A conclusão do turno ocorre depois. | Um desfecho técnico de turno pode incluir efeitos de Perfil já confirmados. |
| Onboarding | Um perfil pode manter valor bruto do formulário e texto editável. Alterações por chat ou PATCH podem mudar só o texto. | Um cliente pode reapresentar um valor do formulário diferente do contexto textual usado pelo assistente. |
| Reserva de turno | Janela de cinco minutos permite aceitar chave nova após abandono. O reenvio da chave abandonada pode fechar a tentativa como `turno_falhou`. Algumas falhas de registro de ação podem escapar antes do recibo técnico. | Reinício ou falha no aceite pode exigir recuperação da reserva e investigação do estado das ações. |
| Ações incertas de edição | PATCH e DELETE de Momentos criam ações fora de um turno. A reconciliação automática observada é disparada pelo replay de turno. | O alvo de uma ação sem turno pode continuar excluído do relatório se a incerteza não for resolvida. |
| Broker e outbox | Confirmação protege a publicação e a reconciliação recupera leases vencidos e entregas sem reivindicação. Colunas de próxima tentativa e contagem da outbox permanecem sem uso. | A reentrega pode atrasar ou duplicar mensagens. O fluxo atual não tem teto de tentativas, backoff por job, fila de mensagens mortas ou renovação de lease. |
| Carga e paginação | Listagem Chroma de Momentos carrega o resultado inteiro. | Diários grandes podem aumentar leitura, latência e memória na API e na projeção de relatórios. |
| Privacidade e observabilidade | Minimização opcional e parcial. Correlação de IDs varia entre identidade, API e worker. Retenção e exclusão coordenada não têm fluxo versionado de ponta a ponta. | É preciso distinguir cada dado armazenado, enviado ao provedor ou incluído em logs ao validar uma implantação. |
| Apoio próximo | O limite usa memória de processo. O filtro estrito tem a divergência F12. `OPERATIONAL` no Places representa situação cadastral. | A contagem de buscas pode variar por réplica, uma UBS válida pode ser descartada pelo nome, e o estado cadastral não garante funcionamento no horário da consulta. |
| Release e ambiente | O Compose versionado reúne API, worker e dependências para desenvolvimento. | A execução em Dokploy precisa definir processos, configuração de rede, persistência, segredos e verificações adequadas ao ambiente. |

[Revisão e escrita de Momentos](../../backend/src/equilibrium/api/rotas_momentos.py) · [Gravação Chroma](../../backend/src/equilibrium/bordas/chroma/momentos.py) · [Serviço de turno](../../backend/src/equilibrium/chat/turno.py) · [Reservas](../../backend/src/equilibrium/bordas/postgres/chat.py#L134) · [Onboarding](../../backend/src/equilibrium/bordas/postgres/onboarding.py) · [Broker](../../backend/src/equilibrium/bordas/broker/rabbitmq.py) · [Recuperação de jobs](../../backend/src/equilibrium/bordas/postgres/relatorios.py) · [Apoio](../../backend/src/equilibrium/apoio/servico.py) · [Ações](../../backend/src/equilibrium/acoes/servico.py) · [Autenticação local](../../backend/src/equilibrium/autenticacao/local.py)
