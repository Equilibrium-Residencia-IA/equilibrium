# Contrato HTTP e exemplos por recurso

[Documentação](../README.md)

Use o [tutorial de integração](integracao.md) para uma jornada completa. Para nomes, tipos e obrigatoriedade dos campos, consulte `/openapi.json` na instância em uso. Esta referência corresponde a `integration/backend-v2`.

[Convenções](#31-convenções) · [Autenticação](#32-autenticação) · [Contrato de erros](#33-contrato-de-erros) · [Idempotência e revisões](#34-idempotência-e-revisões) · [Saúde](#35-saúde) · [Conta](#36-conta) · [Chat e turnos](#37-chat-e-turnos) · [Momentos](#38-momentos) · [Perfil](#39-perfil) · [Onboarding (anamnese)](#310-onboarding-anamnese) · [Desfazer ação](#311-desfazer-ação) · [Apoio próximo](#312-apoio-próximo) · [Relatórios](../api/contrato.md#313-relatórios) · [Enums e vocabulários](#314-enums-e-vocabulários)

## Endereços da API

| Ambiente | URL base | Documentação interativa | Esquema |
|---|---|---|---|
| Desenvolvimento local | `http://localhost:8000` | `/docs` | `/openapi.json` |
| Servidor dev indicado na referência anterior | `http://ic-docker.tail44e7f0.ts.net:8000` | [Swagger do servidor dev](http://ic-docker.tail44e7f0.ts.net:8000/docs) | [OpenAPI do servidor dev](http://ic-docker.tail44e7f0.ts.net:8000/openapi.json) |

Use a URL base do ambiente em que a conta foi provisionada. O contrato desta seção foi conferido com o OpenAPI gerado localmente.

## Catálogo de rotas

A versão auditada tem 22 operações HTTP de aplicação, incluindo as duas sondas públicas.

| Método e rota | Entrada principal | Resposta esperada |
|---|---|---|
| GET `/health` | Pública | `200`, estado do processo. |
| GET `/ready` | Pública | `200` com PostgreSQL e RabbitMQ disponíveis ou `503` degradado. |
| POST `/v1/auth/cadastro` | `email`, `senha` (8–128 chars) | `201`, conta criada com `access_token` e `refresh_token`. |
| POST `/v1/auth/login` | `email`, `senha` | `200`, `access_token` e `refresh_token`. |
| POST `/v1/auth/renovar` | `refresh_token` | `200`, rotação de `refresh_token` e novo `access_token`. |
| POST `/v1/auth/sair` | `refresh_token` | `204`, revoga o `refresh_token`. |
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

[Chat e turnos](../../backend/src/equilibrium/api/rotas.py#L193) · [Momentos](../../backend/src/equilibrium/api/rotas_momentos.py#L78) · [Perfil](../../backend/src/equilibrium/api/rotas_perfil.py#L81) · [Onboarding](../../backend/src/equilibrium/api/rotas_onboarding.py#L83) · [Ações](../../backend/src/equilibrium/api/rotas_acoes.py#L51) · [Apoio próximo](../../backend/src/equilibrium/api/rotas_apoio.py#L92) · [Relatórios](../../backend/src/equilibrium/api/rotas_relatorios.py#L82)

## 3.1 Convenções

| Item | Regra |
|---|---|
| Formato | JSON UTF-8 (`Content-Type: application/json`) |
| Versionamento | Prefixo `/v1` no caminho |
| IDs | Opacos (`str`). Trate como texto; nunca assuma formato. |
| Datas de domínio | `YYYY-MM-DD` (sem hora). Timestamps ISO 8601 aparecem em campos técnicos como `inicio`, `encerramento` e `gerado_em`. |
| Paginação | Chat pagina por cursor de ordem. Momentos expõe o cursor na interface, mas a borda Chroma atual devolve a lista filtrada inteira. |
| Fuso | Datas relativas ("ontem") resolvidas no primeiro aceite do turno, pelo fuso da conta (fallback UTC). |


## 3.2 Autenticação

Toda rota protegida sob `/v1` exige um **Bearer token** (JWT HS256, curto). As rotas públicas `/v1/auth/cadastro` (`201`), `/v1/auth/login` (`200`), `/v1/auth/renovar` (`200`, com rotação do refresh token) e `/v1/auth/sair` (`204`) emitem e gerenciam tokens locais, com senha de 8 a 128 caracteres. Quando `SUPABASE_AUTH_URL` está preenchida, as rotas `/v1/auth/*` ficam desativadas.

```http
Authorization: Bearer <token>
```

O backend resolve `usuario_id` e `diario_id` a partir do token e da conta ativa. Um recurso
de outra conta responde **404** (nunca 403), para não revelar a existência do recurso.

Sem o cabeçalho `Authorization`, a API devolve HTTP `401` com `mensagem` igual a `Sessão ausente`. Para credencial inválida ou conta inativa, o corpo é o seguinte.

```json
{ "codigo": "nao_autorizado", "mensagem": "Sessão inválida", "request_id": "..." }
```
→ HTTP `401`.

```mermaid
sequenceDiagram
    actor Cliente
    participant API as Dependência HTTP
    participant JWT as Validador JWT
    participant PG as PostgreSQL
    Cliente->>API: Requisição /v1 com Authorization Bearer
    API->>JWT: Verificar assinatura HS256, expiração e sub
    alt Token aceito
        JWT-->>API: ID da conta
        API->>PG: Buscar conta ativa e diário vinculado
        alt Conta e diário encontrados
            PG-->>API: usuario_id e diario_id
            API->>API: Executar a rota com contexto autorizado
        else Sem conta ativa ou diário vinculado
            API-->>Cliente: 401 nao_autorizado
        end
    else Bearer ausente ou token inválido
        API-->>Cliente: 401 nao_autorizado
    end
```

### Token de desenvolvimento

O contrato de autenticação de produção (provedor de identidade) ainda está em aberto. Em
dev, o token pode ser emitido direto do backend:

```python
from equilibrium.bordas.identidade import emitir_token
emitir_token("<usuario_id>")   # JWT válido por 15 min
```

O segredo é `JWT_SECRET` (padrão `dev-secret`). Fora de `AMBIENTE=dev`, subir com o segredo
padrão é erro de configuração.


## 3.3 Contrato de erros

Erros de domínio usam o corpo abaixo. Validação automática de entrada usa `detail` (lista de erros do FastAPI).

```json
{
  "codigo": "nao_encontrado",
  "mensagem": "Recurso não encontrado",
  "request_id": "3f6a1c2e-..."
}
```

| HTTP | `codigo` típico | Quando |
|---|---|---|
| `400` | `requisicao_invalida` | Erro de domínio sem mapeamento específico. |
| `401` | `nao_autorizado` | Sessão ausente, inválida ou conta inativa. |
| `404` | `nao_encontrado` | Recurso ausente **ou** de outra conta. |
| `409` | `conflito` / `chave_idempotencia_em_conflito` / `turno_em_processamento` / `turno_em_reconciliacao` / `sem_elegibilidade` / `elegibilidade_expirada` | Conflito de estado, revisão ou idempotência. |
| `422` | `detail` ou `respostas_invalidas` | Campos, corpo, datas ou cabeçalhos inválidos usam `detail`. Falhas da validação de respostas no onboarding usam `respostas_invalidas` com `campos`. |
| `429` | `limite` | Limite de chamadas por usuário (apoio próximo). |
| `500` | `erro_interno` | Falha não tratada (sem vazar detalhe interno). |
| `503` | `turno_falhou` | Falha técnica no turno, com os efeitos já confirmados, se houver. |
| `503` | `status: degraded` | Formato próprio da sonda de prontidão. |

O middleware usa `X-Request-Id` e `X-Trace-Id` recebidos ou gera valores. A API não devolve esses cabeçalhos automaticamente. Veja [eventos operacionais](../ia/seguranca.md#eventos-operacionais) para a correlação entre erros e logs.


## 3.4 Idempotência e revisões

### `Idempotency-Key`

`POST /v1/chats/{id}/turnos` e `POST /v1/relatorios` **exigem** o header:

```http
Idempotency-Key: turno-2026-12-11-001
```

Turnos usam chave única por conversa e SHA-256 do corpo validado com JSON canonizado. Relatórios usam chave única por diário e SHA-256 da serialização Pydantic do pedido validado, que inclui o padrão de `sintese`.

| Situação | Resposta |
|---|---|
| Mesma chave, mesmo corpo | Turno devolve o recibo persistido ou resolve o estado da tentativa. Relatório devolve o mesmo ID e o estado atual do job. |
| Mesma chave, corpo diferente | `409` com `chave_idempotencia_em_conflito` no turno ou `conflito` no relatório. |
| Mesma chave, turno ainda executando | `409` `turno_em_processamento`. |
| Escrita incerta (falha entre bancos) | `409` `turno_em_reconciliacao`. Reenvie a mesma chave. |
| Falha técnica terminal do turno | `503` `turno_falhou` inclui `turno_id` e `efeitos`. O reenvio da chave devolve a falha armazenada sem executar outro turno. |

Uma reserva sem desfecho bloqueia novos turnos na mesma conversa por cinco minutos. Após a janela, uma nova chave pode ser aceita. Ao reenviar a chave abandonada, a API pode fechar a reserva como `turno_falhou` e recompor o recibo com as ações confirmadas.

### Reenvio de turno

```mermaid
flowchart TD
    Pedido["POST de turno no chat ativo"] --> Chave{"Chave registrada nesta conversa?"}
    Chave -->|Não| Reserva["Tentar reservar um novo turno"]
    Reserva -->|Conversa ocupada| Ocupada["409 turno_em_processamento"]
    Reserva -->|Reserva aceita| Executar["Executar o serviço de turno"]
    Chave -->|Sim| Hash{"Mesmo corpo validado?"}
    Hash -->|Não| Conflito["409 chave_idempotencia_em_conflito"]
    Hash -->|Sim| Recibo{"Estado da tentativa anterior"}
    Recibo -->|Recibo funcional ou falha terminal| Reuso["Devolver o desfecho gravado"]
    Recibo -->|Reserva em processamento| Ocupada
    Recibo -->|Reserva abandonada| Falha["Registrar e devolver 503 turno_falhou"]
    Recibo -->|Escrita incerta| Reconciliar["Verificar o efeito pelo ID original"]
```

### Revisão

Momentos e memórias do Perfil são editáveis com **revisão otimista**. Toda edição/exclusão envia `revisao` (a que o cliente leu). A checagem de existência (`404`) e revisão (`409 conflito`) ocorre antes da reclassificação em edições de Momento.


## 3.5 Saúde

### `GET /health` — liveness

```bash
curl http://localhost:8000/health
```
```json
{ "status": "ok" }
```

### `GET /ready` — prontidão (dependências)

```bash
curl http://localhost:8000/ready
```
```json
{ "status": "ok", "dependencies": { "postgres": "ok", "rabbitmq": "ok" } }
```

Se alguma dependência falhar → `503`:
```json
{ "status": "degraded", "dependencies": { "postgres": "ok", "rabbitmq": "falha" } }
```


## 3.6 Conta

### `GET /v1/me`

```bash
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/v1/me
```
```json
{ "usuario_id": "292bae51-b727-47ac-8456-03e90e811b84",
  "diario_id": "7c1f0a8e-3c62-4b5f-9d0e-6a5b0b3d1f2a" }
```


## 3.7 Chat e turnos

O modelo: **um Chat ativo por usuário**. Iniciar outro, após confirmação explícita,
substitui o anterior. Perfil e Momentos **não** são apagados na troca.

### `GET /v1/chat/ativo`

Conversa ativa e até 100 mensagens em ordem crescente no primeiro lote.

```bash
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/v1/chat/ativo
```
```json
{
  "conversa": { "id": "5660a1c0-...", "estado": "ativa", "inicio": "2026-12-11T18:27:38+00:00", "encerramento": null },
  "mensagens": [
    { "id": "msg_1", "ordem": 1, "papel": "usuario", "texto": "Ontem apresentei um trabalho.", "turno_id": "trn_1" },
    { "id": "msg_2", "ordem": 2, "papel": "assistente", "texto": "Como você se sentiu depois?", "turno_id": "trn_1" }
  ],
  "proximo_cursor": null
}
```

Sem conversa ativa: `{ "conversa": null, "mensagens": [], "proximo_cursor": null }`.

### `POST /v1/chat/ativo`

Cria ou substitui a conversa ativa.

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"conversa_esperada": null, "confirmar_exclusao": false}' \
  http://localhost:8000/v1/chat/ativo
```

Corpo:

| Campo | Tipo | Regra |
|---|---|---|
| `conversa_esperada` | `string \| null` | Se já existe conversa ativa, deve ser o ID dela. |
| `confirmar_exclusao` | `bool` | Deve ser `true` para substituir uma conversa existente. |

Se há conversa ativa e a confirmação/ID não batem → `409` `conflito`.

Resposta `200` com o objeto `Conversa`. O PostgreSQL conserva a conversa encerrada e suas mensagens. As rotas só servem o chat ativo.

### `GET /v1/chats/{conversa_id}/mensagens`

Histórico do chat ativo, em páginas de até 100. Use o `proximo_cursor` anterior. A borda PostgreSQL converte o cursor para a ordem numérica da última mensagem devolvida. UUID ou cursor inválido retorna erro de domínio ou `404` (não `500`).

```bash
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/v1/chats/5660a1c0-.../mensagens?cursor=40"
```
```json
{ "itens": [ { "id": "msg_41", "ordem": 41, "papel": "usuario", "texto": "...", "turno_id": "trn_9" } ],
  "proximo_cursor": null }
```

Conversa inexistente, encerrada (substituída) ou de outra conta → `404`.

### `POST /v1/chats/{conversa_id}/turnos` ⚠️ exige `Idempotency-Key`

Processa uma mensagem: triagem de risco → guardrails → assistente → guardrails de saída →
confirmação de efeitos.

```bash
curl -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: turno-2026-12-11-001" \
  -d '{"mensagem":"Ontem apresentei um trabalho e fiquei nervoso antes de começar."}' \
  http://localhost:8000/v1/chats/5660a1c0-.../turnos
```

Corpo: `{ "mensagem": string }` (mínimo 1 caractere).

**Resposta `200` — turno respondido com efeitos:**

```json
{
  "turno_id": "trn_123",
  "estado": "respondido",
  "resposta": "Entendo, foi um momento de bastante ansiedade. Como você lidou com o nervosismo antes de começar?",
  "efeitos": [
    {
      "acao_id": "4b1c...",
      "tipo": "momento_criado",
      "recurso_id": "a9f2...",
      "resumo": "Apresentou um trabalho e ficou nervoso antes de começar.",
      "data_do_acontecimento": "2026-12-10",
      "data_do_registro": "2026-12-11",
      "classificacao": "classificada",
      "desfazivel": true
    }
  ],
  "apoio_proximo_disponivel": null
}
```

**Resposta `200` — interrompido por risco:**

```json
{
  "turno_id": "trn_124",
  "estado": "interrompido_por_risco",
  "resposta": "Vou interromper o diário por agora. Você merece apoio neste momento. No Brasil, ...",
  "efeitos": [],
  "apoio_proximo_disponivel": true
}
```

**Resposta `200` — triagem indisponível:**

```json
{ "turno_id": "trn_125", "estado": "triagem_indisponivel",
  "resposta": "A triagem está indisponível. O diário foi interrompido por agora. ...",
  "efeitos": [], "apoio_proximo_disponivel": null }
```

Estados possíveis (`estado`):

| `estado` | Significado | Efeitos |
|---|---|---|
| `respondido` | Resposta validada (do agente ou texto fixo de guardrail). | Gravações confirmadas, se houver. |
| `interrompido_por_risco` | Risco reconhecido. | Sempre `[]`. |
| `triagem_indisponivel` | Triagem técnica falhou (JEV indisponível/desabilitado). | Sempre `[]`. |

**Erros técnicos** de reconciliação (`409`) e de falha (`503`) incluem a lista `efeitos` já confirmados. `turno_id` aparece quando a rota tem o ID da reserva. Os demais conflitos de turno podem omitir esses campos.

```json
{ "codigo": "turno_falhou", "mensagem": "Falha técnica ao processar o turno.",
  "request_id": "...", "turno_id": "trn_126", "efeitos": [] }
```

### Efeitos

Cada item de `efeitos` é uma gravação **confirmada**:

| `tipo` | Significado |
|---|---|
| `momento_criado` | Novo Momento no diário. |
| `momento_atualizado` | Valor previsto pelo schema. Edição de Momento ocorre via PATCH e retorna o próprio recurso. |
| `memoria_perfil_criada` | Nova memória no Perfil. |
| `memoria_perfil_atualizada` | Memória do Perfil corrigida. |

O `acao_id` de um efeito serve para [`POST /v1/acoes/{id}/desfazer`](#311-desfazer-ação).


## 3.8 Momentos

Um **Momento** é uma experiência narrada, com data do acontecimento (quando conhecida),
categoria, rótulos emocionais inferidos (automático) e estado da classificação.

### `GET /v1/momentos`

```bash
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/v1/momentos?inicio=2026-12-01&fim=2026-12-31&categoria=trabalho_estudos"
```

| Query | Tipo | Observação |
|---|---|---|
| `inicio` / `fim` | `date` | Inclusivos, pela **data do acontecimento**. |
| `categoria` | string | Filtro por valor exato. Consulte o [vocabulário](#314-enums-e-vocabulários). |
| `cursor` | string | Aceito pela rota. O adaptador Chroma ignora o cursor e devolve `proximo_cursor: null`. |

```json
{
  "itens": [
    {
      "id": "a9f2...",
      "resumo": "Apresentou um trabalho e ficou nervoso antes de começar.",
      "trecho_original": "Ontem apresentei um trabalho e fiquei nervoso antes de começar.",
      "categoria": "trabalho_estudos",
      "envolve_conflito": false,
      "data_do_acontecimento": "2026-12-10",
      "data_do_registro": "2026-12-11",
      "estado_classificacao": "classificada",
      "emocoes": [ { "rotulo": "fear", "grupo": "fear", "score": 0.93, "origem": "classificada" } ]
    }
  ],
  "proximo_cursor": null
}
```

### `GET /v1/momentos/{id}`

Mesmo objeto `Momento`. Ausente ou de outro diário → `404`.

### `PATCH /v1/momentos/{id}`

```bash
curl -X PATCH -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"revisao":1,"resumo":"Apresentou um trabalho.","categoria":"trabalho_estudos"}' \
  http://localhost:8000/v1/momentos/a9f2...
```

| Campo | Editável | Observação |
|---|---|---|
| `revisao` | — | **Obrigatório.** Revisão esperada, retornada em `MomentoResposta` na leitura e edição. |
| `resumo` | ✅ | Muda o embedding. |
| `trecho_original` | ✅ | Mudar o trecho **invalida os rótulos** e reclassifica automaticamente. |
| `categoria`, `envolve_conflito` | ✅ | |
| `data_do_acontecimento` | ✅ | `null` limpa a data do acontecimento. |
| `data_do_registro` | ✅ | Aceita uma data civil. `null` é ignorado. |
| `estado_classificacao`, `emocoes` | ❌ | Inferência do JEV, não editável pelo cliente. |

Revisão antiga gera `409 conflito` (verificada junto com `404` antes de qualquer reclassificação). `MomentoResposta` inclui `revisao` na listagem, no GET por ID e no PATCH. A listagem ordena por data do registro e usa o ID como desempate. Com filtro de período, itens sem data do acontecimento ficam fora.

### `DELETE /v1/momentos/{id}`

Corpo com a revisão (DELETE com body):

```bash
curl -X DELETE -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"revisao":2}' http://localhost:8000/v1/momentos/a9f2...
```
→ `204 No Content`.


## 3.9 Perfil

Memórias pessoais declaradas ("Clara é minha irmã", "prefiro uma pergunta por vez") que
atravessam conversas. **Separado dos Momentos**: salvar um Momento não altera o Perfil.

### `GET /v1/perfil/memorias?estado=ativo`

```bash
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/v1/perfil/memorias?estado=ativo"
```
```json
{
  "itens": [
    {
      "id": "f3a1...",
      "usuario_id": "292b...",
      "tipo": "contexto",
      "texto": "Clara é minha irmã e é uma pessoa importante para mim.",
      "origem": "chat",
      "estado": "ativo",
      "prioritario": false,
      "declarado_em": "2026-12-10",
      "atualizado_em": "2026-12-10",
      "revisao": 1,
      "chave_semantica": null,
      "versao_formulario": null
    }
  ]
}
```

| Query | Valores |
|---|---|
| `estado` | `ativo` \| `arquivado` (opcional). Se omitido, inclui os dois estados. |

### `POST /v1/perfil/memorias` → `201`

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"tipo":"preferencia","texto":"Prefiro uma pergunta por vez","origem":"edicao_direta","prioritario":true}' \
  http://localhost:8000/v1/perfil/memorias
```

| Campo | Obrigatório | Observação |
|---|---|---|
| `tipo` | ✅ | Aberto; novas perguntas não criam coluna. |
| `texto` | ✅ | |
| `origem` | ✅ | `onboarding` \| `chat` \| `edicao_direta`. |
| `prioritario` | ❌ | Padrão `false`. |
| `chave_semantica` | ❌ | Único entre itens ativos do usuário (colisão → `409`). |

### `PATCH /v1/perfil/memorias/{id}`

```bash
curl -X PATCH -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"revisao":1,"texto":"Prefiro uma pergunta por vez, sem pressa"}' \
  http://localhost:8000/v1/perfil/memorias/f3a1...
```
O PATCH aceita `texto`, `tipo`, `prioritario`, `chave_semantica` e `estado` opcional, sempre com `revisao`. Campos omitidos são preservados. Envie `chave_semantica: null` para limpar a chave. A resposta é a memória atualizada. Revisão antiga gera `409 conflito`. Recurso de outra conta recebe `404`.

### `DELETE /v1/perfil/memorias/{id}`

```bash
curl -X DELETE -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"revisao":2}' http://localhost:8000/v1/perfil/memorias/f3a1...
```
→ `204`.

O `DELETE` remove o registro. Em `516a238` o PATCH de Perfil ainda não aceita `estado` para arquivar ou reativar uma memória.


## 3.10 Onboarding (anamnese)

Fluxo determinístico do app: o formulário é conduzido no cliente; o backend valida e grava
no **mesmo Perfil** usado pelo Chat. Não cria Momentos e não chama o modelo.

> O questionário concreto ainda está em aberto: as rotas servem qualquer versão publicada.

### `GET /v1/perfil/onboarding`

```bash
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/v1/perfil/onboarding
```
```json
{
  "versao_formulario": "1",
  "campos": [
    { "campo_id": "nome_preferido", "chave_semantica": "nome", "tipo": "texto", "regras": { "max_caracteres": 60 } }
  ],
  "respostas": {
    "nome_preferido": { "memoria_id": "f3a1...", "valor": "Bia", "texto": "Pode me chamar de Bia", "revisao": 1, "estado": "ativo" }
  }
}
```

Sem questionário publicado: `{ "versao_formulario": null, "campos": [], "respostas": {} }`.

### `PUT /v1/perfil/onboarding`

```bash
curl -X PUT -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"versao_formulario":"1","respostas":{"nome_preferido":{"valor":"Bia","revisao_esperada":null}}}' \
  http://localhost:8000/v1/perfil/onboarding
```

Regras:

- `revisao_esperada` é `null` **só** para criação nova; item existente exige a revisão atual.
- Lote é atômico: qualquer conflito (`409`) cancela tudo.
- Valor idêntico não gera nova revisão; campo omitido preserva o anterior.
- Item arquivado ou excluído não é reativado por um formulário antigo.

Erro de validação → `422`:
```json
{ "codigo": "respostas_invalidas", "mensagem": "Algumas respostas não passaram na validação.",
  "request_id": "...", "campos": { "nome_preferido": "obrigatório" } }
```


## 3.11 Desfazer ação

Reverte uma gravação **automática** do turno dentro da janela (`DESFAZER_JANELA_HORAS`,
padrão 24 h).

### `POST /v1/acoes/{acao_id}/desfazer`

`acao_id` é o `acao_id` de um item de `efeitos`.

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" \
  http://localhost:8000/v1/acoes/4b1c.../desfazer
```
```json
{ "acao_id": "4b1c...", "estado": "desfeita", "tipo": "momento_criado", "recurso_id": "a9f2..." }
```

| Regra | Resposta |
|---|---|
| Ação de outra conta / inexistente | `404` |
| Ação não confirmada / já desfeita | `409` |
| Janela expirada | `409` |
| Recurso alterado depois (revisão diferente) | `409` — a edição posterior prevalece |
| Momento criado → excluído; memória criada → excluída; memória atualizada → restaura o texto e a data de declaração anteriores em nova revisão | `200` |


## 3.12 Apoio próximo

Disponível **após** um turno `interrompido_por_risco`. O app oferece a busca; a pessoa
compartilha a localização; o backend consulta o Google Places (se habilitado).

### `POST /v1/apoio-proximo`

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"turno_id":"trn_124","latitude":-23.55,"longitude":-46.63}' \
  http://localhost:8000/v1/apoio-proximo
```
```json
{
  "estado": "parcial",
  "categorias_indisponiveis": ["CAPS"],
  "unidades": [
    { "id": "local_exemplo", "categoria": "UPA", "nome": "UPA Exemplo",
      "endereco": "Endereço fictício", "distancia_metros": 1200, "link_mapa": null }
  ]
}
```

| Regra | Resposta |
|---|---|
| Turno de outra conta, ausente ou Chat substituído | `404` |
| Turno próprio sem alerta | `409` `sem_elegibilidade` |
| Alerta fora da janela (15 min) | `409` `elegibilidade_expirada` |
| Coordenadas fora do intervalo / não finitas | `422` |
| Muitas buscas em curto intervalo | `429` `limite` |

Estados (`estado`) — resultados de negócio:

| `estado` | Significado |
|---|---|
| `encontrado` | As três buscas (UPA, UBS e CAPS) concluíram e pelo menos uma unidade passou nos filtros. |
| `sem_resultados` | Concluídas, nenhuma unidade passou no filtro (raio 5 km). |
| `parcial` | Parte das consultas concluiu; `categorias_indisponiveis` lista as que falharam. |
| `indisponivel` | Integração desativada ou nenhuma consulta concluiu. |

As coordenadas **não** são gravadas nem enviadas ao broker; entram apenas na consulta ao
Places. O campo cadastral `OPERATIONAL` do Places indica situação de cadastro, sem confirmar abertura na hora da consulta. O raio efetivo é de 5 km e as unidades são ordenadas por distância. A validade começa no aceite do turno (15 min por padrão). `apoio_proximo_disponivel: true` indica elegibilidade sinalizada pelo turno, independente da habilitação ou disponibilidade do Places. O limite padrão de cinco buscas em 600 s é por usuário e mantido em memória de cada processo. [Rota](../../backend/src/equilibrium/api/rotas_apoio.py) · [Integração Places](../../backend/src/equilibrium/integracoes/apoio_proximo.py)


## 3.13 Relatórios

Assíncronos: `POST` registra o pedido (`202`), um worker processa (outbox → broker →
worker) e o resultado é consultado por `GET`.

### `POST /v1/relatorios` ⚠️ exige `Idempotency-Key` → `202`

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: rel-2026-12-11-001" \
  -d '{"inicio":"2026-12-01","fim":"2026-12-31","sintese":false}' \
  http://localhost:8000/v1/relatorios
```

| Campo | Regra |
|---|---|
| `inicio` / `fim` | `date`, **inclusivos**; `inicio <= fim` (senão `422`). |
| `sintese` | `bool`, padrão `false`. Síntese é opcional (texto do modelo). |

```json
{ "relatorio_id": "rel_90162227eff34563a15e868b4c0bf16c", "estado": "pendente" }
```

Reenviar a mesma chave com o mesmo pedido devolve o mesmo `relatorio_id` e o estado atual. Com outro pedido, devolve `409 conflito`.

### `GET /v1/relatorios`

Lista os pedidos do diário, mais recentes primeiro, em `itens` e sem paginação. Cada item tem o mesmo schema da consulta por ID.

```bash
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/v1/relatorios
```
```json
{ "itens": [ { "id": "rel_9016...", "estado": "concluido", "...": "..." } ] }
```

### `GET /v1/relatorios/{relatorio_id}`

```bash
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/v1/relatorios/rel_9016...
```
```json
{
  "id": "rel_90162227eff34563a15e868b4c0bf16c",
  "job_id": "0f3c...",
  "diario_id": "7c1f...",
  "periodo_inicio": "2026-12-01",
  "periodo_fim": "2026-12-31",
  "estado": "concluido",
  "revisao_diario": 3,
  "contagens": {
    "total": 1,
    "categorias": { "trabalho_estudos": 1 },
    "conflitos": 1,
    "rotulos": { "fear": 1 }
  },
  "cobertura": { "total": 1, "classificada": 1, "sem_rotulo": 0, "indisponivel": 0 },
  "estado_sintese": null,
  "observacoes": null,
  "gerado_em": "2026-12-11T18:44:12.123456+00:00"
}
```

Estados (`estado`): `pendente` → `processando` → `concluido` \| `falhou`.

- Antes do resultado ou após uma falha, `contagens` e `cobertura` são objetos vazios. `revisao_diario`, `estado_sintese`, `observacoes` e `gerado_em` ficam nulos.
- Momentos **sem data do acontecimento** ficam fora das contagens do período.
- Um mesmo Momento pode somar em mais de um rótulo.
- `cobertura` separa `classificada`, `sem_rotulo` (execução válida sem rótulo) e
  `indisponivel` (falha do JEV).
- `estado_sintese`: `null` (não pedida), `concluida` ou `indisponivel` (falhou/rejeitada).
- Ausente ou de outro diário → `404`.

## 3.14 Enums e vocabulários

### Categoria do Momento

`trabalho_estudos` · `relacoes` · `corpo_saude` · `rotina_lazer` · `outro`

### Estado da classificação emocional

| Valor | Significado |
|---|---|
| `classificada` | JEV retornou rótulos acima do limiar. |
| `sem_rotulo` | Execução válida, nenhum rótulo acima do limiar. |
| `indisponivel` | Falha/resposta inválida do JEV. |

### Grupos emocionais (Plutchik)

`joy` · `trust` · `fear` · `surprise` · `sadness` · `disgust` · `anger` · `anticipation` · `neutral`

Cada emoção traz `rotulo`, `grupo`, `score` (0..1, confiança do classificador — **não** é
intensidade sentida) e `origem` (`classificada` | `declarada`).

### Origem da memória do Perfil

`onboarding` · `chat` · `edicao_direta`

### Estado da memória do Perfil

`ativo` · `arquivado`

### Papel da mensagem

`usuario` · `assistente`

### Estados do relatório

`pendente` · `processando` · `concluido` · `falhou`

---
