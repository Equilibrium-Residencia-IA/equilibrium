# API do Equilibrium — referência completa

**Versão do contrato:** `/v1` · **Base URL (dev):** `http://ic-docker.tail44e7f0.ts.net:8000`
**OpenAPI interativo:** `/docs` (Swagger) · `/openapi.json`

Este documento descreve todos os endpoints HTTP do backend multiusuário: autenticação,
contrato de erros, idempotência e exemplos de requisição e resposta com dados sintéticos.

> Referência de arquitetura: [arquitetura-backend.md](arquitetura-backend.md) §3.

---

## Índice

0. [Tutorial de uso (comece aqui)](#0-tutorial-de-uso-comece-aqui)
1. [Convenções](#1-convenções)
2. [Autenticação](#2-autenticação)
3. [Contrato de erros](#3-contrato-de-erros)
4. [Idempotência e revisões](#4-idempotência-e-revisões)
5. [Saúde](#5-saúde)
6. [Conta](#6-conta)
7. [Chat e turnos](#7-chat-e-turnos)
8. [Momentos](#8-momentos)
9. [Perfil](#9-perfil)
10. [Onboarding (anamnese)](#10-onboarding-anamnese)
11. [Desfazer ação](#11-desfazer-ação)
12. [Apoio próximo](#12-apoio-próximo)
13. [Relatórios](#13-relatórios)
14. [Enums e vocabulários](#14-enums-e-vocabulários)

---

## 0. Tutorial de uso (comece aqui)

Este tutorial leva do zero a um fluxo completo: abrir o chat, enviar uma mensagem, ver o
que foi salvo, corrigir, desfazer e pedir um relatório. Todos os exemplos usam `curl` e
Python; nenhum SDK é necessário.

### 0.1 O que você precisa

| Item | Valor |
|---|---|
| Base URL | `http://ic-docker.tail44e7f0.ts.net:8000` (dev) · em produção, o domínio HTTPS |
| Token | JWT do tipo Bearer (ver 0.3) |
| Header de conteúdo | `Content-Type: application/json` em POST/PATCH/PUT/DELETE |
| Header de idempotência | `Idempotency-Key` nos endpoints marcados ⚠️ |

```bash
export BASE_URL="http://ic-docker.tail44e7f0.ts.net:8000"
export TOKEN="<seu-token>"
```

### 0.2 Passo 1 — Verifique se a API está no ar

```bash
curl -s "$BASE_URL/health"          # { "status": "ok" }
curl -s "$BASE_URL/ready"           # dependências (postgres, rabbitmq)
```

`/health` = processo vivo. `/ready` = dependências essenciais prontas. Se `/ready` der `503`,
a API está de pé mas algo essencial (banco/broker) está fora.

### 0.3 Passo 2 — Obtenha um token e confira sua conta

Em **produção**, o token vem do provedor de identidade (contrato ainda em aberto). Em
**dev**, gere direto no backend do servidor:

```python
from equilibrium.bordas.identidade import emitir_token
print(emitir_token("<usuario_id>"))   # vale 15 min
```

> Em dev há duas contas semeadas: `python backend/scripts/semear.py` imprime o
> `usuario_id` de `dev/dev-1` e `dev/dev-2`.

```bash
curl -s -H "Authorization: Bearer $TOKEN" "$BASE_URL/v1/me"
```
```json
{ "usuario_id": "292b...", "diario_id": "7c1f..." }
```

`diario_id` é o vínculo opaco que escopa Momentos e relatórios — você nunca precisa enviá-lo
(é resolvido do token).

⏱️ **Token expira em 15 min.** Se receber `401`, gere outro e repita a requisição.

### 0.4 Passo 3 — Abra o chat

Só existe **um** chat ativo por conta. Veja se já há um:

```bash
curl -s -H "Authorization: Bearer $TOKEN" "$BASE_URL/v1/chat/ativo"
```

Se `conversa` for `null`, crie:

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"conversa_esperada": null, "confirmar_exclusao": false}' \
  "$BASE_URL/v1/chat/ativo"
```
```json
{ "id": "5660a1c0-...", "estado": "ativa", "inicio": "2026-12-11T18:27:38+00:00", "encerramento": null }
```

Guarde o `id`: é o `conversa_id` do próximo passo.

> Para **começar outro chat**, envie `{"conversa_esperada":"<id-da-atual>","confirmar_exclusao":true}`.
> A conversa anterior é encerrada; Perfil e Momentos **continuam**.

### 0.5 Passo 4 — Envie a primeira mensagem

```bash
curl -s -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(uuidgen)" \
  -d '{"mensagem":"Ontem apresentei um trabalho e fiquei nervoso antes de começar."}' \
  "$BASE_URL/v1/chats/$CONVERSA_ID/turnos"
```

Resposta (resumida):

```json
{
  "turno_id": "trn_123",
  "estado": "respondido",
  "resposta": "Entendo, foi um momento de bastante ansiedade. Como você lidou com o nervosismo?",
  "efeitos": [{
    "acao_id": "4b1c...", "tipo": "momento_criado", "recurso_id": "a9f2...",
    "resumo": "Apresentou um trabalho e ficou nervoso antes de começar.",
    "data_do_acontecimento": "2026-12-10", "data_do_registro": "2026-12-11",
    "classificacao": "classificada", "desfazivel": true
  }]
}
```

**Como ler a resposta:**

- `estado` diz o desfecho do turno (ver tabela em [§7](#7-chat-e-turnos)).
- `resposta` é o texto **efetivamente entregue** (pode ser um texto fixo de guardrail).
- `efeitos` lista **só o que foi salvo de fato** — use `recurso_id` para abrir o registro e
  `acao_id` para desfazer.

⚠️ **`Idempotency-Key` é obrigatório.** Use uma chave única por mensagem lógica. Em caso de
timeout/erro de rede, **repita com a mesma chave** — a API devolve o mesmo recibo e não
duplica o Momento.

### 0.6 Passo 5 — Leia o que foi salvo

```bash
# Momentos do período (filtro pela data do ACONTECIMENTO)
curl -s -H "Authorization: Bearer $TOKEN" \
  "$BASE_URL/v1/momentos?inicio=2026-12-01&fim=2026-12-31"
```

```bash
# Perfil (memórias pessoais declaradas)
curl -s -H "Authorization: Bearer $TOKEN" "$BASE_URL/v1/perfil/memorias?estado=ativo"
```

Um Momento traz `resumo`, `trecho_original`, `categoria`, `data_do_acontecimento`,
`data_do_registro`, `emocoes` (inferidas) e `estado_classificacao`.

### 0.7 Passo 6 — Corrija e desfaça

**Corrigir a categoria** de um Momento (envie a revisão que você leu):

```bash
curl -s -X PATCH -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"revisao":1,"categoria":"rotina_lazer"}' \
  "$BASE_URL/v1/momentos/$MOMENTO_ID"
```

**Desfazer** a gravação automática do turno (janela padrão de 24 h):

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" \
  "$BASE_URL/v1/acoes/$ACAO_ID/desfazer"
```

Se alguém editou o registro depois do turno, o desfazer responde `409` e **preserva a
edição** — é intencional.

### 0.8 Passo 7 — Peça um relatório (assíncrono)

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: rel-$(uuidgen)" \
  -d '{"inicio":"2026-12-01","fim":"2026-12-31","sintese":false}' \
  "$BASE_URL/v1/relatorios"
```
```json
{ "relatorio_id": "rel_9016...", "estado": "pendente" }
```

Consulte até concluir (sugestão: a cada 2 s, por até ~1 min):

```bash
curl -s -H "Authorization: Bearer $TOKEN" "$BASE_URL/v1/relatorios/rel_9016..."
```

`estado`: `pendente` → `processando` → `concluido` \| `falhou`. Só em `concluido` há
`contagens`/`cobertura`. Reenviar o `POST` com a mesma chave devolve o mesmo ID.

### 0.9 Passo 8 — Fluxo de crise (apoio próximo)

Se o turno vier com `estado: "interrompido_por_risco"` e `apoio_proximo_disponivel: true`,
o app pode oferecer a busca — **somente** com consentimento (a pessoa compartilha a
localização):

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"turno_id":"trn_124","latitude":-23.55,"longitude":-46.63}' \
  "$BASE_URL/v1/apoio-proximo"
```

O turno precisa ser seu, estar no chat ativo, ter alerta confirmado e menos de 15 min.
Nunca afirme que a unidade está aberta agora — mostre a lista e a distância.

### 0.10 Boas práticas para o cliente

1. **Sempre envie `Idempotency-Key`** (turno e relatório). Guarde a chave até receber a
   resposta final; em erro de rede, repita **a mesma**.
2. **Trate `401` gerando novo token** e repetindo uma vez.
3. **`409` é conflito de estado**, não bug: `turno_em_processamento` → aguarde e repita;
   `revisao_divergente` → releia o recurso e reaplique; `chave_idempotencia_em_conflito` →
   a chave foi reutilizada com outro corpo (use outra chave).
4. **`503 turno_falhou`** vem com `efeitos` já confirmados. Reenvie a mesma chave para obter
   o recibo final; não descarte os efeitos mostrados.
5. **Datas do domínio** são `YYYY-MM-DD`. Não envie hora em `data_do_acontecimento`.
6. **Datas relativas** ("ontem") são resolvidas no servidor, uma vez, no aceite do turno.
7. **Não assuma IDs UUID**: trate `id` como texto opaco.
8. **`404` é "não existe ou não é seu"** — nunca revele ao usuário que o recurso é de outra
   conta.
9. **Relatório não é polling apertado**: comece em 2 s e aumente o intervalo.

### 0.11 Cliente mínimo em Python

```python
import httpx, uuid

BASE = "http://ic-docker.tail44e7f0.ts.net:8000"

class Equilibrium:
    def __init__(self, token: str):
        self.cli = httpx.Client(base_url=BASE, headers={"Authorization": f"Bearer {token}"}, timeout=120)

    def me(self):
        return self.cli.get("/v1/me").json()

    def abrir_chat(self):
        atual = self.cli.get("/v1/chat/ativo").json()["conversa"]
        if atual:
            return atual["id"]
        r = self.cli.post("/v1/chat/ativo", json={"conversa_esperada": None, "confirmar_exclusao": False})
        return r.json()["id"]

    def enviar(self, conversa_id: str, mensagem: str, chave: str | None = None):
        chave = chave or str(uuid.uuid4())
        r = self.cli.post(
            f"/v1/chats/{conversa_id}/turnos",
            json={"mensagem": mensagem},
            headers={"Idempotency-Key": chave},
        )
        return r.status_code, r.json()

    def relatorio(self, inicio: str, fim: str):
        r = self.cli.post("/v1/relatorios", json={"inicio": inicio, "fim": fim},
                          headers={"Idempotency-Key": str(uuid.uuid4())})
        return r.json()["relatorio_id"]

# uso
eq = Equilibrium("<token>")
chat = eq.abrir_chat()
status, turno = eq.enviar(chat, "Hoje tive um dia difícil no trabalho.")
print(turno["estado"], turno["resposta"])
for efeito in turno["efeitos"]:
    print("salvo:", efeito["tipo"], efeito["recurso_id"], "desfazer:", efeito["acao_id"])
```

### 0.12 Troubleshooting

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `401 nao_autorizado` | Token ausente/expirado | Gere novo token e repita. |
| `404` em recurso seu | ID de outra conta, conversa substituída ou inexistente | Confirme o `conversa_id` atual com `GET /v1/chat/ativo`. |
| `409 turno_em_processamento` | Turno anterior da mesma conversa ainda rodando | Aguarde e repita com a mesma chave. |
| `409 revisao_divergente` | Alguém editou antes de você | Releia o recurso e reenvie com a revisão nova. |
| `estado: triagem_indisponivel` | JEV desabilitado/fora | Verifique `HABILITAR_JEV=true` e `OPENCODE_API_KEY` no servidor. |
| `estado: respondido` sem `efeitos` | Foi conversa/guardrail, não relato salvável | Normal; a mensagem não gerou Momento. |
| `POST /v1/relatorios` sempre `pendente` | Worker parado | Verifique o container `worker` e a fila no RabbitMQ (`/ready`). |
| `429 limite` no apoio próximo | Mais de 5 buscas em 10 min | Aguarde a janela; não insista. |
| `/ready` com `503` | Postgres ou RabbitMQ fora | Suba os serviços; a API continua de pé mas degradada. |

### 0.13 O fluxo completo em uma tela

```
1. GET  /health                    → processo vivo
2. GET  /ready                     → postgres + rabbitmq ok
3. GET  /v1/me                     → usuario_id, diario_id
4. GET  /v1/chat/ativo             → conversa ativa (ou null)
5. POST /v1/chat/ativo             → cria conversa
6. POST /v1/chats/{id}/turnos  ⚠️  → resposta + efeitos (Momentos/Perfil)
7. GET  /v1/momentos               → lê o que foi salvo
8. PATCH/DELETE /v1/momentos/{id}  → corrige/remove (com revisão)
9. POST /v1/acoes/{id}/desfazer    → desfaz uma gravação automática
10. POST /v1/relatorios        ⚠️  → 202 com relatorio_id
11. GET  /v1/relatorios/{id}       → acompanha até concluido
12. POST /v1/apoio-proximo         → só após interrompido_por_risco
```

⚠️ = exige `Idempotency-Key`.

### 0.14 Variáveis de ambiente e chaves necessárias

**Onde configurar:** `.env` na raiz do repositório (dev) ou a aba **Environment** do serviço
no Dokploy (produção). No Dokploy o `docker-compose.yml` repassa essas variáveis aos
containers `api` e `worker` por interpolação.

> ⚠️ **A chave sozinha não habilita nada.** Cada provedor externo exige também a flag
> `HABILITAR_<DESTINO>=true` (§6). Sem a flag, o recurso responde como indisponível.

#### Obrigatórias para subir

| Variável | Exemplo | Para quê |
|---|---|---|
| `AMBIENTE` | `dev` | `dev` libera os textos clínicos em rascunho e o segredo padrão. Qualquer outro valor **exige** `JWT_SECRET` forte e textos aprovados. |
| `JWT_SECRET` | `uma-string-aleatoria-com-32+caracteres` | Assina os tokens. Obrigatório fora de `dev` (falha fechada). |
| `DATABASE_URL` | `postgresql://equilibrium:equilibrium@localhost:5432/equilibrium` | PostgreSQL (contas, chat, perfil, jobs, outbox). |
| `RABBITMQ_URL` | `amqp://guest:guest@localhost:5672/%2f` | Filas dos relatórios. |

#### Provedores externos (chave + flag)

| Chave | Flag | Para quê | Onde obter |
|---|---|---|---|
| `OPENCODE_API_KEY` | `HABILITAR_JEV=true` | Triagem de risco + classificação emocional (JEV). | opencode.ai |
| `GROQ_API_KEY` | `HABILITAR_GROQ=true` | Modelo conversacional do assistente. | console.groq.com |
| `GOOGLE_PLACES_API_KEY` | `HABILITAR_PLACES=true` | Busca de UPA/UBS/CAPS no apoio próximo. | Google Cloud → Places API |

Comportamento sem cada um:

| Falta | Efeito |
|---|---|
| JEV (chave ou flag) | Todo turno retorna `estado: "triagem_indisponivel"`, sem efeitos. |
| Groq (chave ou flag) | O turno falha antes do modelo (`503 turno_falhou`), sem efeitos. |
| Places (chave ou flag) | `/v1/apoio-proximo` responde `estado: "indisponivel"`. |

#### Opcionais (ajuste fino)

| Variável | Padrão | Efeito |
|---|---|---|
| `GROQ_MODELO` | `openai/gpt-oss-120b` | Modelo do Groq. |
| `PRAZO_MODELO_SEGUNDOS` | `30` | Timeout por chamada ao modelo. |
| `TENTATIVAS_MODELO` | `2` | Retries do SDK do Groq. |
| `PRAZO_TURNO_SEGUNDOS` | `60` | Prazo total do turno. |
| `DESFAZER_JANELA_HORAS` | `24` | Janela para `POST /v1/acoes/{id}/desfazer`. |
| `APOIO_JANELA_MINUTOS` | `15` | Validade do alerta para apoio próximo. |
| `APOIO_LIMITE_BUSCAS` | `5` | Buscas de apoio por usuário na janela. |
| `APOIO_LIMITE_JANELA_SEGUNDOS` | `600` | Janela do limite acima. |
| `MINIMIZAR_GROQ` | `0` | `1` ativa a remoção de identificadores no envio ao modelo. |
| `FILTRO_IDENTIFICADORES_JEV` | `0` | `1` ativa o filtro no classificador emocional. |
| `GUARDRAILS_AUDITORIA` | — | Caminho de um `.jsonl` para a auditoria dos guardrails. |
| `SERVICO` / `VERSAO` | `api` / `0.1.0` | Campos `service`/`version` dos logs em JSON (`AMBIENTE` acima também entra neles). |

#### Exemplo de `.env` mínimo (dev, sem provedores)

```bash
AMBIENTE=dev
JWT_SECRET=troque-por-uma-string-aleatoria-de-32-caracteres
DATABASE_URL=postgresql://equilibrium:equilibrium@localhost:5432/equilibrium
RABBITMQ_URL=amqp://guest:guest@localhost:5672/%2f
```

Subindo assim, a API funciona para contas, chat (sem LLM), Momentos, Perfil e relatórios;
o turno responde `triagem_indisponivel`.

#### Exemplo de `.env` completo (dev, com provedores)

```bash
AMBIENTE=dev
JWT_SECRET=troque-por-uma-string-aleatoria-de-32-caracteres
DATABASE_URL=postgresql://equilibrium:equilibrium@localhost:5432/equilibrium
RABBITMQ_URL=amqp://guest:guest@localhost:5672/%2f

OPENCODE_API_KEY=<sua-chave>
HABILITAR_JEV=true

GROQ_API_KEY=<sua-chave>
HABILITAR_GROQ=true

GOOGLE_PLACES_API_KEY=<sua-chave>
HABILITAR_PLACES=true
```

> **Segurança:** nunca versione o `.env` (ele está no `.gitignore`). Em produção use os
> **Secrets** do Dokploy e rotacione qualquer chave que tenha aparecido em log/terminal.

---

## 1. Convenções

| Item | Regra |
|---|---|
| Formato | JSON UTF-8 (`Content-Type: application/json`) |
| Versionamento | Prefixo `/v1` no caminho |
| IDs | Opacos (`str`). Trate como texto; nunca assuma formato. |
| Datas de domínio | `YYYY-MM-DD` (sem hora). Horários técnicos não aparecem no contrato. |
| Paginação | Por cursor (`proximo_cursor`). Ausência = fim da lista. |
| Fuso | Datas relativas ("ontem") resolvidas no primeiro aceite do turno, pelo fuso da conta (fallback UTC). |

---

## 2. Autenticação

Toda rota sob `/v1` exige um **Bearer token** (JWT HS256, curto).

```http
Authorization: Bearer <token>
```

O backend resolve `usuario_id` e `diario_id` a partir do token e da conta ativa. Um recurso
de outra conta responde **404** (nunca 403), para não revelar a existência do recurso.

Sem token, token inválido ou conta inativa:

```json
{ "codigo": "nao_autorizado", "mensagem": "Sessão inválida", "request_id": "..." }
```
→ HTTP `401`.

### Token de desenvolvimento

O contrato de autenticação de produção (provedor de identidade) ainda está em aberto. Em
dev, o token pode ser emitido direto do backend:

```python
from equilibrium.bordas.identidade import emitir_token
emitir_token("<usuario_id>")   # JWT válido por 15 min
```

O segredo é `JWT_SECRET` (padrão `dev-secret`). Fora de `AMBIENTE=dev`, subir com o segredo
padrão é erro de configuração.

---

## 3. Contrato de erros

Todo erro usa o mesmo corpo:

```json
{
  "codigo": "nao_encontrado",
  "mensagem": "Recurso não encontrado",
  "request_id": "3f6a1c2e-..."
}
```

| HTTP | `codigo` típico | Quando |
|---|---|---|
| `401` | `nao_autorizado` | Sessão ausente, inválida ou conta inativa. |
| `404` | `nao_encontrado` | Recurso ausente **ou** de outra conta. |
| `409` | `conflito` / `chave_idempotencia_em_conflito` / `turno_em_processamento` / `turno_em_reconciliacao` / `revisao_divergente` / `sem_elegibilidade` / `elegibilidade_expirada` | Conflito de estado, revisão ou idempotência. |
| `422` | `respostas_invalidas` | Entrada malformada (validação do FastAPI ou do lote de onboarding). |
| `429` | `limite` | Limite de chamadas por usuário (apoio próximo). |
| `500` | `erro_interno` | Falha não tratada (sem vazar detalhe interno). |
| `503` | `turno_falhou` | Falha técnica durante o turno, após efeitos confirmados. |

`request_id` também vai no header `X-Request-Id` quando enviado pelo cliente.

---

## 4. Idempotência e revisões

### `Idempotency-Key`

`POST /v1/chats/{id}/turnos` e `POST /v1/relatorios` **exigem** o header:

```http
Idempotency-Key: turno-2026-12-11-001
```

A chave é vinculada ao usuário + recurso + operação + hash do corpo.

| Situação | Resposta |
|---|---|
| Mesma chave, mesmo corpo, já concluído | Devolve o **mesmo recibo** (não chama o modelo de novo). |
| Mesma chave, corpo diferente | `409` `chave_idempotencia_em_conflito`. |
| Mesma chave, turno ainda executando | `409` `turno_em_processamento`. |
| Escrita incerta (falha entre bancos) | `409` `turno_em_reconciliacao`. Reenvie a mesma chave. |
| Falha técnica após efeitos confirmados | `503` `turno_falhou` + `turno_id` + `efeitos` já confirmados. Reenvie a mesma chave para obter o recibo final. |

### Revisão

Momentos e memórias do Perfil são editáveis com **revisão otimista**. Toda edição/exclusão
envia `revisao` (a que o cliente leu). Revisão antiga → `409` e nada muda.

---

## 5. Saúde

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

---

## 6. Conta

### `GET /v1/me`

```bash
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/v1/me
```
```json
{ "usuario_id": "292bae51-b727-47ac-8456-03e90e811b84",
  "diario_id": "7c1f0a8e-3c62-4b5f-9d0e-6a5b0b3d1f2a" }
```

---

## 7. Chat e turnos

O modelo: **um Chat ativo por usuário**. Iniciar outro, após confirmação explícita,
substitui o anterior. Perfil e Momentos **não** são apagados na troca.

### `GET /v1/chat/ativo`

Conversa ativa e o primeiro lote de mensagens.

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

Resposta: objeto `Conversa`.

### `GET /v1/chats/{conversa_id}/mensagens`

Histórico visível, paginado.

```bash
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/v1/chats/5660a1c0-.../mensagens?cursor=40"
```
```json
{ "itens": [ { "id": "msg_41", "ordem": 41, "papel": "usuario", "texto": "...", "turno_id": "trn_9" } ],
  "proximo_cursor": "42" }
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

**Erros técnicos** (`409`/`503`) trazem `turno_id` e `efeitos` já confirmados:

```json
{ "codigo": "turno_falhou", "mensagem": "Falha técnica ao processar o turno.",
  "request_id": "...", "turno_id": "trn_126", "efeitos": [] }
```

### Efeitos

Cada item de `efeitos` é uma gravação **confirmada**:

| `tipo` | Significado |
|---|---|
| `momento_criado` | Novo Momento no diário. |
| `momento_atualizado` | Momento editado. |
| `memoria_perfil_criada` | Nova memória no Perfil. |
| `memoria_perfil_atualizada` | Memória do Perfil corrigida. |

O `acao_id` de um efeito serve para [`POST /v1/acoes/{id}/desfazer`](#11-desfazer-ação).

---

## 8. Momentos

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
| `categoria` | enum | [ver vocabulário](#14-enums-e-vocabulários). |
| `cursor` | string | Paginação. |

```json
{
  "itens": [
    {
      "id": "a9f2...",
      "revisao": 1,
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
| `revisao` | — | **Obrigatório.** Revisão esperada; GET/PATCH devolvem a revisão atual na resposta. |
| `resumo` | ✅ | Muda o embedding. |
| `trecho_original` | ✅ | Mudar o trecho **invalida os rótulos** e reclassifica automaticamente. |
| `categoria`, `envolve_conflito` | ✅ | |
| `data_do_acontecimento`, `data_do_registro` | ✅ | `null` remove a data. |
| `estado_classificacao`, `emocoes` | ❌ | Inferência do JEV, não editável pelo cliente. |

Revisão antiga → `409` `revisao_divergente`.

### `DELETE /v1/momentos/{id}`

Corpo com a revisão (DELETE com body):

```bash
curl -X DELETE -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"revisao":2}' http://localhost:8000/v1/momentos/a9f2...
```
→ `204 No Content`.

---

## 9. Perfil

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
| `estado` | `ativo` \| `arquivado` (opcional) |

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
Revisão antiga → `409`. Recurso de outra conta → `404`.

### `DELETE /v1/perfil/memorias/{id}`

```bash
curl -X DELETE -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"revisao":2}' http://localhost:8000/v1/perfil/memorias/f3a1...
```
→ `204`.

> **Arquivar** (soft delete) existe no domínio, mas ainda **não tem rota HTTP publicada**;
> hoje o cliente usa `DELETE` (remoção definitiva). Quando a rota de arquivamento for
> publicada, o item sai do contexto automático mas continua restaurável.

---

## 10. Onboarding (anamnese)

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

---

## 11. Desfazer ação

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
| Momento criado → excluído; memória criada → excluída; memória atualizada → volta ao texto anterior | `200` |

---

## 12. Apoio próximo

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
| `encontrado` | As 3 categorias (UPA/UBS/CAPS) concluídas com unidades válidas. |
| `sem_resultados` | Concluídas, nenhuma unidade passou no filtro (raio 5 km). |
| `parcial` | Parte das consultas concluiu; `categorias_indisponiveis` lista as que falharam. |
| `indisponivel` | Integração desativada ou nenhuma consulta concluiu. |

As coordenadas **não** são gravadas nem enviadas ao broker; entram apenas na consulta ao
Places. O app não deve afirmar que a unidade está aberta agora.

---

## 13. Relatórios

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

Reenviar a mesma `Idempotency-Key` devolve o **mesmo** `relatorio_id`.

### `GET /v1/relatorios`

Lista os pedidos do diário, mais recentes primeiro.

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

- Contagens só aparecem após `concluido`.
- Momentos **sem data do acontecimento** ficam fora das contagens do período.
- Um mesmo Momento pode somar em mais de um rótulo.
- `cobertura` separa `classificada`, `sem_rotulo` (execução válida sem rótulo) e
  `indisponivel` (falha do JEV).
- `estado_sintese`: `null` (não pedida), `concluida` ou `indisponivel` (falhou/rejeitada).
- Ausente ou de outro diário → `404`.

### Fluxo completo do relatório

```
Cliente ──POST /v1/relatorios──► API ── job + outbox (PostgreSQL, mesma transação)
                                   │
                       publicador ─┴─► RabbitMQ ──► worker
                                                       │ lê Momentos do período
                                                       ▼
Cliente ──GET /v1/relatorios/{id}──► API ◄── resultado + estado (PostgreSQL)
```

---

## 14. Enums e vocabulários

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

## Anexo — Limites e comportamento operacional

| Item | Valor padrão | Configurável por env |
|---|---|---|
| Validade do token dev | 15 min | — |
| Prazo do turno | 60 s | `PRAZO_TURNO_SEGUNDOS` |
| Janela de desfazer | 24 h | `DESFAZER_JANELA_HORAS` |
| Elegibilidade do apoio próximo | 15 min | `APOIO_JANELA_MINUTOS` |
| Buscas de apoio por usuário | 5 / 10 min | `APOIO_LIMITE_BUSCAS`, `APOIO_LIMITE_JANELA_SEGUNDOS` |
| Mensagens recentes no contexto | 12 | — |
| Memórias do Perfil no contexto | 8 | — |

**Habilitação de provedores (§6):** ter a chave (`GROQ_API_KEY`, `OPENCODE_API_KEY`,
`GOOGLE_PLACES_API_KEY`) **não** basta. É preciso a flag explícita `HABILITAR_GROQ`,
`HABILITAR_JEV`, `HABILITAR_PLACES` = `true`. Sem a flag, o recurso correspondente
responde como indisponível (turno → `triagem_indisponivel`; apoio → `indisponivel`).

**Privacidade:** coordenadas nunca são persistidas; relatos e identidade ficam no backend;
os logs de rotina não incluem texto da pessoa, prompts nem segredos.
