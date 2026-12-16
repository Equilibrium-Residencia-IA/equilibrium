# Handoff Consolidado — Equilibrium (`integration/backend-v2`)

Documento de referência técnica, arquitetural, ética e operacional do backend do **Equilibrium** (diário emocional e check-in guiado multiusuário), consolidado após validação ponta a ponta em produção.

---

## 1. Ambiente no Ar e Repositórios

- **Branch de entrega:** `integration/backend-v2`
- **API pública (HTTPS via Tailscale Funnel):** `https://ic-docker.tail44e7f0.ts.net:10000`
- **Swagger / OpenAPI:** `https://ic-docker.tail44e7f0.ts.net:10000/docs`
- **Sondas:**
  - `GET /health` → `200 {"status": "ok"}`
  - `GET /ready` → `200 {"status": "ok", "dependencies": {"postgres": "ok", "rabbitmq": "ok"}}`
- **Site de teste integrado (mobile-first):** `github.com/gu-css/equilibrium-test-site` (`main`)

---

## 2. Arquitetura do Sistema

```mermaid
flowchart TB
    subgraph Clientes["Clientes"]
        Front["App Mobile / Web\n(equilibrium-test-site)"]
    end

    subgraph Borda["Exposição Pública"]
        Funnel["Tailscale Funnel HTTPS\n:10000 (CORS)"]
    end

    subgraph API["API FastAPI (equilibrium-api)"]
        Auth["Auth Local\n/v1/auth/* (scrypt + JWT + refresh rotativo)"]
        Perfil["Construção de Perfil & Memórias\n/v1/perfil/onboarding (checkin-v1)\n/v1/perfil/memorias (teto 20, prioritário)"]
        MomentosAPI["Momentos & Ações\n/v1/momentos | /v1/acoes/{id}/desfazer"]
        ApoioAPI["Apoio Próximo\n/v1/apoio-proximo"]
        RelAPI["Relatórios\nPOST/GET /v1/relatorios"]

        subgraph PipelineTurno["Pipeline do Turno (POST /v1/chats/{id}/turnos)"]
            T1["1. Triagem de Risco (JEV)"]
            T2["2. Reforço Crise + Guardrails Entrada"]
            T3["3. Checklist 5 Steps + Prompt\n(Perfil + Histórico + Diretriz)"]
            T4["4. Agente + Tools\n(registrar_momento, buscar_momentos,\npropor_memoria_perfil, consultar_referencias)"]
            T5["5. Trava 1 '?' / Próximo Step\n+ Guardrails Saída"]
            T6["6. Classificação JEV + Commit\n+ Encerramento Automático"]
            T1 --> T2 --> T3 --> T4 --> T5 --> T6
        end
    end

    subgraph Mensageria["Fila Assíncrona"]
        RMQ["RabbitMQ\n(Outbox + Reconciliador)"]
    end

    subgraph Worker["Worker de Relatórios (equilibrium-worker)"]
        W1["Leitura Consistente\n(Momentos completos + Perfil)"]
        W2["Agregador\n(por_semana, por_dia_semana,\nemocoes/conflitos por categoria)"]
        W3["Cache Síntese\n(por revisao_diario)"]
        W4["Síntese LLM + Guardrails A2\n(MAX_OBSERVACOES=2500)"]
        W1 --> W2 --> W3 --> W4
    end

    subgraph Dados["PostgreSQL + pgvector"]
        PG_Core["Tabelas Core\nusuarios, credenciais, conversas, turnos,\nmensagens, acoes_dominio, memorias_perfil,\nformularios_anamnese, jobs_relatorio, relatorios"]
        PG_Vec["pgvector\nmomentos (embeddings)\nreferencias_versoes / trechos (633 chunks)"]
        PG_Tel["Telemetria (sem PII)\ntelemetria_eventos\n(latências, modelo, fallback, tokens, cache)"]
    end

    subgraph Externos["Provedores / Modelos"]
        Groq["Groq LLM (fail-fast fallback)\ngpt-oss-120b → gpt-oss-20b → qwen3.8-27b"]
        JEV["JEV\n(Triagem de Risco + Emoções)"]
        Places["Google Places API\n(UBS / CAPS / UPA)"]
    end

    Front --> Funnel --> API
    Auth --> PG_Core
    Perfil --> PG_Core
    MomentosAPI --> PG_Vec
    ApoioAPI --> Places

    T1 --> JEV
    T4 --> Groq
    T4 --> PG_Vec
    T6 --> JEV
    T6 --> PG_Core
    T6 --> PG_Vec
    T6 -.->|best-effort| PG_Tel

    RelAPI --> PG_Core
    PG_Core -->|Outbox| RMQ --> W1
    W1 --> PG_Vec
    W1 --> PG_Core
    W3 -->|cache miss| W4 --> Groq
    W4 --> PG_Core
    W4 -.->|best-effort| PG_Tel
```

---

## 3. Fluxos Principais Implementados

1. **Autenticação local (`scrypt` + JWT + refresh rotativo):** sem dependência externa (Supabase removido). Tokens de refresh são rotacionados e revogados no PostgreSQL.
2. **Construção de perfil (`checkin-v1`):** formulário publicado em `GET/PUT /v1/perfil/onboarding` com 5 campos opcionais (`ocupacao`, `lazer_bem_estar`, `convivio_social`, `sono_geral`, `situacoes_desafiadoras`). Cada resposta vira memória em `memorias_perfil` com `prioritario = true` e teto de **20** itens no contexto do agente.
3. **Check-in rápido guiado (5 steps + encerramento automático):**
   - Saudação inicial já abre personalizada pela `ocupacao` do Perfil.
   - Máquina de estados determinística (`checkin.py`) marca `[x]`/`[ ]` dos 5 steps, aplica trava de **no máximo 1 `?` por turno** alinhada ao próximo step e encerra automaticamente a conversa (`conversa_encerrada: true`, `conversas.estado = 'encerrada'`) ao completar os 5 steps ou atingir 7 turnos.
4. **Resiliência de LLM (`fail-fast` fallback):** `max_retries=0` nos modelos com fallback seguinte (`openai/gpt-oss-120b` → `openai/gpt-oss-20b` → `qwen/qwen3.8-27b`), evitando bloqueio no `Retry-After` do SDK em `429`/`404`/timeout.
5. **Relatórios assíncronos ricos + cache:** worker agrega `dias_com_registro`, `por_semana`, `por_dia_semana`, `emocoes_por_categoria`, `conflitos_por_categoria`, lê os dados completos dos Momentos + Perfil prioritário para a síntese (`MAX_OBSERVACOES=2500`) e reaproveita a síntese em cache quando `revisao_diario` não mudou.
6. **Telemetria persistente sem PII (`0012_telemetria.sql`):** grava eventos em `telemetria_eventos` em modo *best-effort* (nunca derruba turno ou job), com exportação via `python backend/scripts/exportar_telemetria.py`.

---

## 4. Justificativa: Solução Ética e Explicável

### Ética por desenho
- **Segurança clínica *fail-closed*:** toda fala passa por triagem de risco (JEV) + reforço determinístico de crise (`E-CRI-01/02`) **antes** do LLM. Se a triagem falhar ou estiver indisponível, o sistema nunca libera o chat — interrompe, entrega orientação validada (SAMU 192 / UPA / UBS / CAPS) e oferece busca de apoio público próximo (`/v1/apoio-proximo`).
- **5 guardrails clínicos obrigatórios em código:** `crise`, `nunca_diagnosticar`, `nunca_indicar_medicacao`, `nunca_minimizar_sofrimento` e `nunca_criar_dependencia`. O sistema recusa subir se qualquer configuração tentar afrouxar um guardrail obrigatório.
- **Anti-dependência emocional:** o assistente não simula afeto nem vínculo pessoal e opera em formato de **check-in rápido com encerramento automático**, sem *dark patterns* de retenção.
- **Autonomia e soberania do usuário:** toda gravação automática gera efeito visível com **Desfazer** (`POST /v1/acoes/{id}/desfazer`); o usuário edita, arquiva e exclui memórias e momentos com trava otimista (`revisao`).
- **Privacidade:** isolamento estrito por conta (`404` para recursos de terceiros), ausência de IDs no system prompt e **zero PII** na auditoria de guardrails e em `telemetria_eventos`.

### Explicabilidade
- **Decisões críticas determinísticas:** a ordem do check-in, a trava de 1 pergunta, a seleção de perfil (`prioritario` → `onboarding` → mais recente) e os bloqueios clínicos (`regra_id`, ex.: `E-DIAG-01`) são regras em código, não "caixa-preta".
- **Ancoragem factual (*grounding*):** o agente só grava Momentos ou memórias de Perfil citando `trecho_original` literalmente presente na fala atual do usuário; no RAG, respostas citam fonte, seção e limitações do corpus.
- **Incerteza explícita nos relatórios:** separa contagens determinísticas da síntese textual opcional (`estado_sintese`) e expõe `cobertura` (`classificada`, `sem_rotulo`, `indisponivel`).

---

## 5. Dados Reais Medidos em Produção e Benchmarks

### Telemetria real coletada em produção (`telemetria_eventos`, bateria ao vivo)

| Métrica | Valor observado |
|---|---|
| **Total de eventos (`turno` + `relatorio`)** | **41** |
| **Taxa de sucesso global** | **97,56%** (`40/41`) |
| **Latência p50** | **2.152,23 ms** (~2,15 s) |
| **Latência p95** | **24.055,20 ms** (~24,06 s, inclui fallback + worker) |
| **Modelos que responderam** | `qwen/qwen3.8-27b`: **20** · `openai/gpt-oss-20b`: **4** |
| **Taxa de fallback acionada** | **58,54%** |
| **Tokens consumidos** | **87.642** entrada · **3.200** saída (**90.842** total) |
| **Trava determinística do roteiro acionada** | **4** vezes |
| **`registrar_momento` chamado pelo agente** | **6** vezes |
| **Relatórios processados / Cache hits** | **8** relatórios · **3** cache hits (`37,5%`) |

### Benchmarks técnicos e validação
- **RAG (`pgvector` vs. `chroma`, 48 casos de `qa/rag/casos_referencias.json`):** `633` chunks ativos, **`0` perdas de fonte aceita**, e latência `p95` da busca reduzida de **`325,03 ms` → `32,55 ms`** (~10x mais rápido com `ConnectionPool` + query única).
- **Carga multiusuário (`carga.py`):** 6 contas × 3 rodadas, `isolamento_ok: true`, `0` erros, pico de 6 conexões no Postgres.
- **Concorrência 10x na API pública (`:10000`):** `p95 = 80,4 ms`.
- **Qualidade estática:** `mypy` com **`0` erros em `103` arquivos**.

---

## 6. Referências de Contrato e Operação

- **Handoff detalhado para Frontend (rotas, payloads, headers e erros):** [api/handoff-frontend.md](api/handoff-frontend.md)
- **Contrato HTTP:** [api/contrato.md](api/contrato.md)
- **Guia de Integração (cURL):** [api/integracao.md](api/integracao.md)
- **Exportar telemetria no servidor:** `python backend/scripts/exportar_telemetria.py --csv telemetria.csv`

---

## 7. Limitações Conhecidas e Próximos Passos

- **Cota gratuita do Groq:** o fallback entre modelos manteve alta disponibilidade (`97,56%`), mas para zerar qualquer `503` transitório sob carga simultânea recomenda-se tier pago ou chave dedicada.
- **CI / MLOps automatizado:** próximo passo natural é ativar workflows no GitHub Actions para `mypy` + migrações + testes com `pgvector`/`RabbitMQ` e gate de regressão do RAG.
- **Exclusão formal de conta (LGPD):** hoje há exclusão individual de Momentos e memórias; um endpoint dedicado de exclusão completa de conta pode ser adicionado antes do lançamento público.
