# Persistência e modelo de dados

[Documentação](../README.md)

O PostgreSQL é a fonte das contas, conversas, Perfil, ações e relatórios. O ChromaDB guarda os Momentos e o índice de referências em coleções distintas. A API resolve `usuario_id` e `diario_id` na autenticação e usa esses identificadores para escopar as operações. [Identidade](../../backend/src/equilibrium/bordas/identidade.py#L43) · [Repositório de Momentos](../../backend/src/equilibrium/bordas/chroma/momentos.py) · [Índice de referências](../../backend/src/equilibrium/integracoes/referencias.py)

## PostgreSQL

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
| `mensagens_outbox` | `id` UUID. `job_id` referencia o job. | Tipo, versão, estado de publicação e `ultima_publicacao_em`. Um índice parcial facilita localizar publicações pendentes. |
| `relatorios` | `id` textual público. `job_id` referencia o job e é único. | Revisão do diário, contagens e cobertura em JSONB, estado da síntese, observações e horário de geração. |
| `credenciais_locais` | `usuario_id` referencia `usuarios.id`. | E-mail normalizado único e hash de senha para autenticação local (`0010_auth_local.sql`). |
| `sessoes_refresh` | `id` UUID. `usuario_id` referencia `usuarios.id`. | Token hash único, expiração, revogação e limpeza de sessões expiradas ou revogadas. |

O vínculo entre o onboarding e o Perfil é lógico. O repositório usa o usuário e a chave semântica para encontrar a memória, e grava a versão como texto na própria memória. A tabela auxiliar `schema_migrations` registra os arquivos SQL já aplicados e o horário de aplicação, protegida por `pg_advisory_lock` em `migrar.py`. As listagens de histórico e memórias aplicam `LIMIT` nas consultas. [Chat](../../backend/migrations/0001_chat.sql) · [Perfil](../../backend/migrations/0002_perfil.sql) · [Relatórios](../../backend/migrations/0003_relatorios.sql) · [Ações](../../backend/migrations/0004_acoes.sql) · [Onboarding](../../backend/migrations/0005_onboarding.sql) · [Última publicação da outbox](../../backend/migrations/0006_outbox_ultima_publicacao.sql) · [Sincronização de perfil](../../backend/migrations/0007_perfil_sincronizacao.sql) · [Referências pgvector](../../backend/migrations/0008_referencias_pgvector.sql) · [Momentos pgvector](../../backend/migrations/0009_momentos_pgvector.sql) · [Auth local](../../backend/migrations/0010_auth_local.sql) · [Migrador](../../backend/scripts/migrar.py)

## Dados de cadastro e vínculo com o diário

| Dado | Origem e uso |
|---|---|
| `emissor_identidade` | Identificador do sistema que fornece a identidade. Na semeadura local, é `dev`. |
| `id_externo` | Identificador da pessoa nesse emissor. As contas de teste usam `dev-1` e `dev-2`. |
| `fuso_iana` | Opcional. Um valor como `America/Sao_Paulo` orienta a data civil do turno. |
| `usuario_id` | UUID gerado no PostgreSQL. A função de emissão usa esse ID no campo `sub` do JWT. |
| `diario_id` | UUID de uma segunda linha, criada em `diarios` e vinculada pelo `usuario_id`. A API exige esse vínculo para aceitar a sessão. |

A semeadura atual cria a conta e o diário. A API pressupõe identidade provisionada e JWT válido. Nome, e-mail, telefone e senha ficam fora do esquema atual de contas. O onboarding grava respostas no Perfil depois da autenticação, conforme o formulário publicado. [Semeadura](../../backend/scripts/semear.py) · [Esquema das contas](../../backend/migrations/0001_chat.sql#L5) · [Validação do JWT](../../backend/src/equilibrium/bordas/identidade.py#L43)

## ChromaDB e documentos vetoriais

| Coleção | ID, documento e embedding | Metadados |
|---|---|---|
| `momentos` | ID do Momento. O resumo é o documento e a entrada do modelo de embedding. | `diario_id`, `revisao`, `trecho_original`, `data_do_registro`, `categoria`, `envolve_conflito`, `estado_classificacao` e `emocoes_json`. Quando o dia do evento é conhecido, grava também `data_do_acontecimento` e `dia_ordinal`. |
| `referencias_<versao>` | ID derivado da fonte e da posição do trecho. O documento contém o trecho. O embedding usa título, seção e texto. | `fonte_id`, `titulo`, `secao`, `limitacao`, `arquivo` e `versao`. O ponteiro para a coleção ativa é um arquivo JSON no backend. |

`momentos` é uma coleção física compartilhada com escopo lógico por diário. O filtro `diario_id` restringe a busca antes do ranking. `dia_ordinal` é um inteiro derivado da data civil para filtros de período. Quando a data é desconhecida, as chaves do acontecimento ficam ausentes no Chroma e a API expõe a data como `null`. `emocoes_json` é uma string JSON com rótulo, grupo, score e origem. A coleção de referências é compartilhada por finalidade e não recebe dados do diário. [Metadados e filtros](../../backend/src/equilibrium/bordas/chroma/momentos.py#L37) · [Busca por similaridade](../../backend/src/equilibrium/bordas/chroma/momentos.py#L226) · [Ponteiro e indexação](../../backend/src/equilibrium/integracoes/referencias.py#L169)

## Vínculos entre PostgreSQL e ChromaDB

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

As setas tracejadas são vínculos resolvidos pelo código. O principal é a igualdade entre o UUID `diarios.id` do PostgreSQL e o valor `metadata.diario_id` de cada Momento. `acoes_dominio.alvo_id` aponta para o ID do recurso, conforme o `dominio`. Um job usa o mesmo diário com as datas inclusivas do pedido para ler a projeção de Momentos. O resultado agregado volta para o PostgreSQL. O broker transporta o ID do job e a versão da mensagem. [Ações](../../backend/migrations/0004_acoes.sql) · [Projeção do worker](../../backend/src/equilibrium/bordas/chroma/momentos.py#L254) · [Mensagem do broker](../../backend/src/equilibrium/bordas/broker/rabbitmq.py#L47)

O PostgreSQL aplica integridade referencial dentro de seu esquema. Ações pendentes ou incertas e a revisão do diário permitem ao serviço verificar efeitos e ao worker detectar mudanças durante a leitura entre as bases. Uma exclusão em cascata nas tabelas PostgreSQL deixa os documentos do Chroma sob responsabilidade do serviço de aplicação. Uma restauração que precise recompor o diário depende das duas bases. [Chaves e cascatas SQL](../../backend/migrations/0001_chat.sql) · [Revisão do diário](../../backend/src/equilibrium/bordas/postgres/acoes.py#L118) · [Leitura consistente](../../backend/src/equilibrium/bordas/broker/worker.py)

As regras de datas, revisão e ações estão em [regras de negócio](../produto/regras-de-negocio.md).

## Onboarding

O GET oferece o formulário publicado mais recente e inclui os valores da conta. Em um banco recém-migrado, sem publicação, retorna `200` com versão nula, campos vazios e respostas vazias. A publicação é feita pelo repositório e ainda carece de rota HTTP ou questionário na semeadura. O PUT aceita uma versão publicada explicitamente informada, inclusive uma versão anterior que continue publicada. A versão inexistente ou inédita recebe `404`.

O campo `texto` usa o limite `max_caracteres` (200 por padrão, medidos após aparar espaços). `opcao` aceita um valor de `opcoes` e `multipla` aceita uma lista de valores do mesmo conjunto. `booleano` aceita valores JSON `true` e `false`. Enviar `null`, string vazia ou lista vazia gera erro de campo. Para remover uma resposta, use a edição ou remoção da memória no Perfil, conforme o desfecho desejado. O PUT valida e aplica o lote numa transação, usando a chave semântica para localizar cada memória. Um campo omitido preserva sua resposta anterior. A regra de obrigatoriedade é avaliada quando o campo está no lote. O primeiro envio de um campo pode ter `revisao_esperada: null`. Alterar uma resposta existente exige a revisão apropriada. O texto é renderizado pelo modelo do campo e o valor bruto fica disponível para reapresentação. A lista de perguntas do produto e a tela do cliente seguem em aberto. [Rotas de onboarding](../../backend/src/equilibrium/api/rotas_onboarding.py) · [Tipos e validação](../../backend/src/equilibrium/dominio/onboarding.py) · [Repositório](../../backend/src/equilibrium/bordas/postgres/onboarding.py)

### Gravação do onboarding

```mermaid
flowchart TD
    Entrada["PUT com versão, respostas e revisões"] --> Versao{"Versão publicada?"}
    Versao -->|Não| Ausente["404"]
    Versao -->|Sim| Validacao{"Respostas válidas?"}
    Validacao -->|Não| Invalidas["422 com campos inválidos"]
    Validacao -->|Sim| Transacao["Abrir transação e resolver memórias por chave semântica"]
    Transacao --> Conflito{"Algum campo em conflito?"}
    Conflito -->|Sim| Reverter["Reverter o lote e retornar 409"]
    Conflito -->|Não| Aplicar["Criar ou atualizar memórias com alterações"]
    Aplicar --> Resultado["Confirmar transação e retornar estado do formulário"]
```
