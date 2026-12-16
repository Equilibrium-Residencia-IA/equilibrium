# Handoff Completo — Integração Frontend com a API Equilibrium

Este documento reúne tudo que o frontend precisa saber para implementar autenticação, chat com assistente, Momentos, Perfil/Onboarding, ações (desfazer), apoio próximo e relatórios assíncronos contra o backend atual (`integration/backend-v2`).

- **Base URL pública (HTTPS, fora da Tailscale):** `https://ic-docker.tail44e7f0.ts.net:10000` *(exposta via Tailscale Funnel)*
- **Base URL interna (dentro da Tailscale):** `http://ic-docker.tail44e7f0.ts.net`
- **Swagger / OpenAPI:** `https://ic-docker.tail44e7f0.ts.net:10000/docs`
- **CORS (Web/Browser):** habilitado em `AMBIENTE=dev` para qualquer origem (`*`), ou configurável via `CORS_ORIGINS` (lista separada por vírgula). Funciona direto tanto no mobile quanto no navegador.
- **Saúde:** `GET /health` (`200 {"status": "ok"}`) e `GET /ready` (`200 {"status": "ok", "dependencies": {"postgres": "ok", "rabbitmq": "ok"}}`)

---

## 1. Convenções Gerais (Headers, Erros, Paginação e Revisões)

### Headers
- `Authorization: Bearer <access_token>` — obrigatório em todas as rotas `/v1/*`, exceto `/v1/auth/*`.
- `Content-Type: application/json` — obrigatório em todos os `POST`, `PUT`, `PATCH` e `DELETE` com corpo.
- `Idempotency-Key: <uuid>` — obrigatório em `POST /v1/chats/{conversa_id}/turnos` e `POST /v1/relatorios`.
- `X-Request-Id: <uuid>` *(opcional)* — se enviado pelo cliente, o backend o propaga nos logs e no corpo de erro; caso contrário, gera um automaticamente.

### Formato Padrão de Erro
Toda resposta `4xx`/`5xx` tratada pelo backend segue:

```json
{
  "codigo": "conflito | nao_autorizado | nao_encontrado | requisicao_invalida | erro_interno | ...",
  "mensagem": "Texto legível",
  "request_id": "uuid-da-requisicao"
}
```

- `401` (`nao_autorizado`): token ausente, expirado, inválido ou conta inativa.
- `404` (`nao_encontrado`): recurso inexistente **ou pertencente a outro usuário** (isolamento estrito).
- `409` (`conflito` ou código específico): revisão desatualizada, e-mail já cadastrado ou estado concorrente.
- `422`: erro de validação de payload (FastAPI/Pydantic ou `respostas_invalidas` no onboarding).
- `429` (`limite`): excesso de buscas no `/v1/apoio-proximo`.
- `503` (`turno_falhou` / `indisponivel`): falha temporária em provedor externo ou turno.

### Controle de Concorrência Otimista (`revisao`)
Momentos e memórias do Perfil possuem `revisao: int`. Toda edição (`PATCH`) ou exclusão (`DELETE`) exige o envio da `revisao` atual lida pelo app. Se outro processo ou aba alterou o registro antes, o backend responde **`409`**: o app deve recarregar o item atualizado e reapresentar/mesclar antes de reenviar.

### Paginação por Cursor
Listagens paginadas (`GET /v1/chat/ativo`, `GET /v1/chats/{id}/mensagens`, `GET /v1/momentos`) retornam `proximo_cursor: str | None`. Enquanto não for `null`, envie `?cursor=<proximo_cursor>` na próxima página.

---

## 2. Autenticação Local e Ciclo de Sessão

| Ação | Método e Rota | Body | Sucesso | Erros Comuns |
|---|---|---|---|---|
| Cadastro | `POST /v1/auth/cadastro` | `{"email": str, "senha": str}` | `201` | `409` e-mail já cadastrado; `422` validação |
| Login | `POST /v1/auth/login` | `{"email": str, "senha": str}` | `200` | `401` credenciais inválidas; `422` validação |
| Renovar | `POST /v1/auth/renovar` | `{"refresh_token": str}` | `200` | `401` token inválido, expirado ou já usado |
| Sair | `POST /v1/auth/sair` | `{"refresh_token": str}` | `204` | — *(idempotente)* |
| Conta atual | `GET /v1/me` | — | `200` | `401` |

- **Regras de validação:** `email` entre 3 e 254 caracteres (normalizado para minúsculas); `senha` entre **8 e 128 caracteres**.
- **Resposta de `/cadastro` e `/login`:**
  ```json
  {
    "access_token": "eyJ...",
    "refresh_token": "...",
    "usuario_id": "uuid",
    "diario_id": "uuid"
  }
  ```
- **Resposta de `/renovar`:**
  ```json
  {
    "access_token": "eyJ...",
    "refresh_token": "..."
  }
  ```
- **Resposta de `GET /v1/me`:**
  ```json
  {
    "usuario_id": "uuid",
    "diario_id": "uuid"
  }
  ```
- **Validades:** `access_token` expira em **15 minutos**; `refresh_token` expira em **30 dias**.
- **Regra crítica de refresh no cliente (mutex/fila):** `/v1/auth/renovar` faz **rotação atômica** — o `refresh_token` usado é revogado imediatamente e um novo par é devolvido. Se o app disparar 3 requisições em paralelo com token expirado e todas chamarem `/renovar` ao mesmo tempo, apenas a 1ª vence e as outras recebem `401`. Implemente um **lock/fila único de refresh** no interceptor HTTP para renovar uma vez e reexecutar as chamadas pendentes com o novo `access_token`.
- **Armazenamento:** salve `access_token` e `refresh_token` em armazenamento seguro no dispositivo (`expo-secure-store` no mobile). Ao sair (`POST /v1/auth/sair`), limpe os tokens locais independentemente da resposta de rede.

---

## 3. Chat, Conversa Ativa e Turnos

### 3.1 Abrir ou Retomar o Chat
1. Chame `GET /v1/chat/ativo`:
   ```json
   {
     "conversa": {
       "id": "uuid",
       "estado": "ativa",
       "inicio": "2026-12-15T...",
       "encerramento": null
     },
     "mensagens": [
       {"id": "uuid", "ordem": 1, "papel": "usuario", "texto": "...", "turno_id": "uuid"},
       {"id": "uuid", "ordem": 2, "papel": "assistente", "texto": "...", "turno_id": "uuid"}
     ],
     "proximo_cursor": null
   }
   ```
2. Se `conversa` for `null` (primeiro acesso do usuário), crie a primeira conversa com `POST /v1/chat/ativo`:
   ```json
   {"conversa_esperada": null, "confirmar_exclusao": false}
   ```
   Retorna `200` com `ConversaResposta` (`{id, estado, inicio, encerramento}`).
   - **Saudação inicial:** ao criar a conversa com `POST /v1/chat/ativo` e carregar via `GET /v1/chat/ativo`, a saudação inicial já abre direto no Step 1 personalizado com a `ocupacao` do perfil.
3. **Trocar de conversa (encerrar a atual e iniciar nova):**
   Envie `POST /v1/chat/ativo` com `{"conversa_esperada": "<id_conversa_atual>", "confirmar_exclusao": true}`. Se `conversa_esperada` não bater com a conversa ativa no servidor, retorna `409`.

### 3.2 Listar Histórico
`GET /v1/chats/{conversa_id}/mensagens?cursor=...` → `200`:
```json
{
  "itens": [
    {"id": "uuid", "ordem": 1, "papel": "usuario | assistente", "texto": "...", "turno_id": "uuid | null"}
  ],
  "proximo_cursor": "str | null"
}
```

### 3.3 Enviar Mensagem (Turno do Assistente)
`POST /v1/chats/{conversa_id}/turnos`
- **Header obrigatório:** `Idempotency-Key: <uuid>`
- **Body:** `{"mensagem": "texto não vazio"}`
- **Resposta `200` (`TurnoResposta`):**
  ```json
  {
    "turno_id": "uuid",
    "estado": "respondido | interrompido_por_risco | triagem_indisponivel",
    "resposta": "Texto do assistente",
    "efeitos": [
      {
        "acao_id": "uuid",
        "tipo": "momento_criado | ...",
        "recurso_id": "uuid",
        "resumo": "Resumo do momento/efeito",
        "data_do_acontecimento": "YYYY-MM-DD | null",
        "data_do_registro": "YYYY-MM-DD | null",
        "classificacao": "classificada | sem_rotulo | indisponivel | null",
        "desfazivel": true
      }
    ],
    "apoio_proximo_disponivel": true,
    "conversa_encerrada": false
  }
  ```
- **O que o frontend precisa tratar no turno:**
  - **Idempotência / Retry:** gere **1 UUID por mensagem digitada**. Se a conexão cair ou der timeout, o botão "Tentar novamente" **deve reutilizar o mesmo `Idempotency-Key`** e o mesmo `mensagem` — o backend devolve o mesmo resultado (`200`) sem reexecutar o LLM nem duplicar registros. Enviar texto diferente com a mesma chave retorna `409` (`chave_idempotencia_em_conflito`).
  - **Erros específicos de turno:**
    - `409` (`turno_em_processamento` ou `turno_em_reconciliacao`): já existe um envio em andamento para esta conversa/chave; aguarde e refaça com a mesma chave.
    - `503` (`turno_falhou`): erro temporário no processamento do turno; o usuário pode tentar novamente com nova chave.
  - **Efeitos colaterais (`efeitos`):** exiba cartões/chips discretos abaixo da resposta do assistente quando `efeitos` vier preenchido. Se `desfazivel === true`, mostre botão "Desfazer" chamando `POST /v1/acoes/{acao_id}/desfazer`.
  - **Botão de Apoio Próximo:** se `apoio_proximo_disponivel === true` (ou `estado === "interrompido_por_risco"`), habilite a opção para o usuário buscar locais de apoio próximo enviando `turno_id` para `POST /v1/apoio-proximo`.
  - **Encerramento da conversa (`conversa_encerrada`):** quando `conversa_encerrada === true`, exiba a mensagem final, bloqueie novos envios naquela conversa e mostre o CTA **"Iniciar novo check-in"** (que chama `POST /v1/chat/ativo` seguido de `GET /v1/chat/ativo`).

---

## 4. Desfazer Ações e Apoio Próximo

### 4.1 Desfazer Ação
`POST /v1/acoes/{acao_id}/desfazer` → `200`:
```json
{
  "acao_id": "uuid",
  "estado": "pendente | incerto | confirmado | desfeita | descartada",
  "tipo": "momento_criado | ...",
  "recurso_id": "uuid"
}
```
- Retorna `404` se a ação não existir ou for de outra conta; `409` se não puder mais ser desfeita (ex.: o registro já foi editado depois ou já foi desfeito).

### 4.2 Apoio Próximo
`POST /v1/apoio-proximo`
- **Body:** `{"turno_id": "uuid", "latitude": -23.55, "longitude": -46.63}` *(`latitude` em `[-90, 90]`, `longitude` em `[-180, 180]`)*
- **Resposta `200`:**
  ```json
  {
    "estado": "encontrado | sem_resultados | parcial | indisponivel",
    "categorias_indisponiveis": ["..."],
    "unidades": [
      {
        "id": "str",
        "categoria": "str",
        "nome": "str",
        "endereco": "str",
        "distancia_metros": 1200,
        "link_mapa": "https://... | null"
      }
    ]
  }
  ```
- **Erros:** `404` (turno inválido), `409` (turno não elegível/expirado), `422` (coordenadas inválidas), `429` (`codigo: "limite"` — muitas buscas em pouco tempo).

---

## 5. Momentos (Diário Emocional)

Momentos são criados automaticamente pelo assistente nos turnos (não existe `POST /v1/momentos`). O usuário pode listar, visualizar, corrigir e excluir.

- **Listar:** `GET /v1/momentos`
  - Query params opcionais: `inicio` (`YYYY-MM-DD`), `fim` (`YYYY-MM-DD`), `categoria`, `cursor`.
  - Resposta `200`: `{"itens": [MomentoResposta, ...], "proximo_cursor": "str | null"}`.
- **Obter um:** `GET /v1/momentos/{id}` → `200 MomentoResposta` (`404` se não existir/de outro diário).
- **Estrutura de `MomentoResposta`:**
  ```json
  {
    "id": "uuid",
    "revisao": 1,
    "resumo": "Texto resumido",
    "trecho_original": "Fala original",
    "categoria": "str",
    "envolve_conflito": false,
    "data_do_acontecimento": "2026-12-14 | null",
    "data_do_registro": "2026-12-15",
    "estado_classificacao": "classificada | sem_rotulo | indisponivel",
    "emocoes": [{"rotulo": "...", "grupo": "...", "score": 0.9, "origem": "classificada"}]
  }
  ```
- **Editar:** `PATCH /v1/momentos/{id}`
  - Body: `revisao` **obrigatório**, e qualquer subconjunto opcional de `resumo`, `trecho_original`, `categoria`, `envolve_conflito`, `data_do_acontecimento` *(pode enviar `null` para limpar a data)*, `data_do_registro`.
  - Se `trecho_original` mudar, o backend reclassifica automaticamente `estado_classificacao` e `emocoes`.
  - Retorna `200 MomentoResposta` atualizado (com nova `revisao`) ou `409` se `revisao` estiver desatualizada.
- **Excluir:** `DELETE /v1/momentos/{id}` com body `{"revisao": 1}` → `204` (`409` se `revisao` divergente).

---

## 6. Perfil e Construção de perfil

### 6.1 Construção de perfil (Formulário `checkin-v1`)
- **Carregar formulário e respostas atuais:** `GET /v1/perfil/onboarding` → `200`:
  ```json
  {
    "versao_formulario": "checkin-v1",
    "campos": [
      {"campo_id": "ocupacao", "chave_semantica": "ocupacao", "tipo": "opcao", "regras": {"obrigatorio": false, "rotulo": "Qual é sua principal ocupação hoje?", "opcoes": ["Trabalho", "Faculdade / Estudos", "Trabalho e faculdade", "Outra atividade cotidiana"]}},
      {"campo_id": "lazer_bem_estar", "chave_semantica": "lazer_bem_estar", "tipo": "texto", "regras": {"obrigatorio": false, "max_caracteres": 200, "rotulo": "O que você gosta de fazer no tempo livre ou que costuma fazer você se sentir bem (atividade física, leitura, etc.)?"}},
      {"campo_id": "convivio_social", "chave_semantica": "convivio_social", "tipo": "texto", "regras": {"obrigatorio": false, "max_caracteres": 200, "rotulo": "Com quem você costuma interagir no dia a dia (colegas de trabalho, faculdade, familiares ou amigos) e com que frequência?"}},
      {"campo_id": "sono_geral", "chave_semantica": "sono_geral", "tipo": "opcao", "regras": {"obrigatorio": false, "rotulo": "Geralmente, como é a qualidade do seu sono?", "opcoes": ["Péssima", "Ruim", "Mediana", "Boa", "Ótima"]}},
      {"campo_id": "situacoes_desafiadoras", "chave_semantica": "situacoes_desafiadoras", "tipo": "texto", "regras": {"obrigatorio": false, "max_caracteres": 200, "rotulo": "Existe alguma situação da sua rotina que costuma gerar preocupação, estresse ou cansaço emocional?"}}
    ],
    "respostas": {
      "ocupacao": {"memoria_id": "uuid", "valor": "...", "texto": "...", "revisao": 1, "estado": "ativo | arquivado"}
    }
  }
  ```
  - Os 5 campos publicados em `checkin-v1` são `ocupacao` (`opcao`), `lazer_bem_estar` (`texto`), `convivio_social` (`texto`), `sono_geral` (`opcao`) e `situacoes_desafiadoras` (`texto`), todos opcionais (`obrigatorio: false`) com `regras.rotulo` e `regras.opcoes` (nos campos `opcao`).
  - Na interface do usuário, o fluxo deve se chamar **"Construção de perfil"** (não "Anamnese"), mantendo o endpoint técnico `/v1/perfil/onboarding`.
  - As respostas salvas viram memórias de perfil com `prioritario: true`.
- **Salvar/atualizar respostas:** `PUT /v1/perfil/onboarding`
  - Body:
    ```json
    {
      "versao_formulario": "checkin-v1",
      "respostas": {
        "ocupacao": {"valor": "...", "revisao_esperada": 1}
      }
    }
    ```
    *(Para primeira resposta de um campo, envie `"revisao_esperada": null`.)*
  - Retorna `200 OnboardingResposta` atualizado; `404` se `versao_formulario` não estiver publicada; `409` se `revisao_esperada` estiver desatualizada; `422` (`{"codigo": "respostas_invalidas", "campos": {...}}`) se algum campo falhar na validação.

### 6.2 Memórias do Perfil
- **Listar:** `GET /v1/perfil/memorias` *(query opcional: `?estado=ativo` ou `arquivado`)* → `200 {"itens": [MemoriaResposta, ...]}`.
- **Criar:** `POST /v1/perfil/memorias` → `201 MemoriaResposta`
  - Body: `{"tipo": str, "texto": str, "origem": "onboarding | chat | edicao_direta", "prioritario": false, "chave_semantica": null}`
- **Editar:** `PATCH /v1/perfil/memorias/{id}` → `200 MemoriaResposta`
  - Body: `{"revisao": int, "texto": str?, "tipo": str?, "estado": "ativo | arquivado"?, "prioritario": bool?, "chave_semantica": str?}`
- **Excluir:** `DELETE /v1/perfil/memorias/{id}` com body `{"revisao": int}` → `204`.

---

## 7. Relatórios Assíncronos

1. **Solicitar geração:** `POST /v1/relatorios`
   - **Header obrigatório:** `Idempotency-Key: <uuid>`
   - **Body:** `{"inicio": "YYYY-MM-DD", "fim": "YYYY-MM-DD", "sintese": false}` *(`inicio <= fim`; `sintese: true` pede observações textuais geradas por IA quando habilitada no servidor)*
   - **Resposta `202`:** `{"relatorio_id": "rel_...", "estado": "pendente"}`
2. **Acompanhar / Ler resultado:** `GET /v1/relatorios/{relatorio_id}` (polling a cada ~2–3 s enquanto `estado` for `"pendente"` ou `"processando"`).
3. **Listar relatórios:** `GET /v1/relatorios` → `200 {"itens": [RelatorioResposta, ...]}`.
4. **Estrutura de `RelatorioResposta`:**
   ```json
   {
     "id": "rel_...",
     "job_id": "uuid",
     "diario_id": "uuid",
     "periodo_inicio": "2026-12-01",
     "periodo_fim": "2026-12-15",
     "estado": "pendente | processando | concluido | falhou",
     "revisao_diario": 3,
     "contagens": {
       "total": 10,
       "dias_com_registro": 6,
       "conflitos": 2,
       "categorias": {"trabalho_estudos": 4, "corpo_saude": 3},
       "rotulos": {"ansiedade": 3, "calma": 4},
       "por_semana": {
         "2026-W50": {"total": 6, "conflitos": 1, "rotulos": {"ansiedade": 2}}
       },
       "por_dia_semana": {"seg": 2, "ter": 3, "qua": 1},
       "emocoes_por_categoria": {"trabalho_estudos": {"ansiedade": 2}},
       "conflitos_por_categoria": {"trabalho_estudos": 2}
     },
     "cobertura": {"total": 10, "classificada": 9, "sem_rotulo": 1, "indisponivel": 0},
     "estado_sintese": "concluida | indisponivel | dispensada | null",
     "observacoes": "Texto opcional em tópicos (até 2500 chars) ou null",
     "gerado_em": "2026-12-15T... | null"
   }
   ```
   - *Nota:* se `estado === "concluido"` e `estado_sintese === "indisponivel"`, os números em `contagens` e `cobertura` continuam válidos e devem ser exibidos normalmente (apenas sem o texto de síntese).
   - *Nota:* os subcampos `dias_com_registro`, `por_semana`, `por_dia_semana`, `emocoes_por_categoria` e `conflitos_por_categoria` são opcionais (trate como ausentes em relatórios antigos). Renderize `observacoes` preservando quebras de linha (`white-space: pre-wrap`). Se o diário não mudou (`revisao_diario` igual), o backend reutiliza automaticamente a síntese em cache.

---

## 8. Referências no Repositório

- [Contrato HTTP detalhado](contrato.md)
- [Guia de Integração com exemplos cURL](integracao.md)
