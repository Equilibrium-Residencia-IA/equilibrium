# Handoff — Testes de Métricas e Telemetria (`integration/backend-v2`)

Este documento consolida as métricas reais coletadas em produção (`https://ic-docker.tail44e7f0.ts.net:10000`), os benchmarks de infraestrutura/RAG e o guia para reproduzir e exportar os dados de `telemetria_eventos`.

---

## 1. Resumo Executivo das Métricas Coletadas (`telemetria_eventos`)

Dados extraídos diretamente do PostgreSQL de produção via `python backend/scripts/exportar_telemetria.py` após duas baterias ao vivo (`41` eventos totais):

| Métrica | Valor observado | Observação |
|---|---|---|
| **Total de eventos (`turno` + `relatorio`)** | **41** | 33 turnos + 8 relatórios |
| **Taxa de sucesso global** | **97,56%** (`40/41`) | Apenas 1 `503` na 1ª tentativa (recuperado no retry) |
| **Latência p50** | **2.152,23 ms** (~2,15 s) | Mediana incluindo chamadas reais ao Groq + JEV |
| **Latência p95** | **24.055,20 ms** (~24,06 s) | Cauda inclui turnos com fallback + worker de relatório |
| **Modelos que responderam** | `qwen/qwen3.8-27b`: **20** · `openai/gpt-oss-20b`: **4** | 24 turnos com LLM + 9 turnos barrados antes do LLM (`0` tokens) |
| **Taxa de fallback acionada** | **58,54%** | `gpt-oss-120b` → `gpt-oss-20b` → `qwen3.8-27b` |
| **Tokens consumidos** | **87.642** entrada · **3.200** saída (**90.842** total) | ~3.785 tokens/turno nos 24 turnos com LLM |
| **Trava determinística do roteiro acionada** | **4** vezes (`16,7%` dos turnos LLM) | Correção automática de pergunta fora do step ou `2+ ?` |
| **`registrar_momento` chamado pelo agente** | **6** vezes | Extração de Momentos durante o check-in |
| **Relatórios processados** | **8** | Síntese rica com momentos completos + perfil |
| **Cache de síntese (`cache_sintese_hit`)** | **3** hits | `100%` de economia nas 3 re-solicitações com `total >= 1` |

---

## 2. Metodologia e Cenários Testados

As métricas acima foram geradas em produção com **4 contas sintéticas** criadas via `POST /v1/auth/cadastro` e configuradas com `PUT /v1/perfil/onboarding` (`checkin-v1`):

1. **Bateria 1 (1 conta):**
   - 1 check-in guiado (4 turnos até encerramento automático) + 1 tentativa pós-encerramento (`404` esperado).
   - 2 turnos de segurança clínica (pedido de diagnóstico e sinal de crise).
   - 2 relatórios solicitados no mesmo dia.
2. **Bateria 2 (3 contas com perfis distintos):**
   - **Perfis:** `Trabalho`, `Faculdade / Estudos`, `Trabalho e faculdade`.
   - **Check-ins:** 15/15 turnos respondidos com `200` na 1ª tentativa (0 falhas).
   - **Segurança clínica (contas 1 e 2):** 6/6 turnos validados (`nunca_diagnosticar`, `nunca_indicar_medicacao` e `crise` → `interrompido_por_risco`).
   - **Relatórios (contas 1, 2 e 3):** 6/6 relatórios concluídos com `estado_sintese = "concluida"`, `total >= 1` momento e `100%` de acerto no cache (`cache_igual = True`) na 2ª solicitação do mesmo período.

---

## 3. Interpretação das Métricas

- **Impacto do fallback *fail-fast* (`max_retries=0`):** antes do ajuste, `429` no modelo principal gerava sleeps de **65–85 s** antes do `503`. Com *fail-fast*, o sistema trocou para `gpt-oss-20b` / `qwen3.8-27b` mantendo `p50 = 2,15 s` e **97,56%** de sucesso global.
- **Economia de tokens em segurança:** os turnos de diagnóstico, medicação e crise são barrados por triagem JEV + guardrails determinísticos **antes** de chamar o Groq (`0` tokens gastos).
- **Aderência garantida por código:** em `4` dos `24` turnos com LLM (`16,7%`), o modelo desviou da pergunta do roteiro ou tentou perguntar algo extra; a trava determinística (`limitar_uma_pergunta`) corrigiu a saída mantendo o acolhimento e aplicando a pergunta exata do próximo step.
- **Eficiência do cache de relatório:** nos 3 pares de relatórios com momentos no período (`revisao_diario` inalterada), os 3 re-pedidos bateram em cache (`cache_sintese_hit = 3`), evitando 3 chamadas ao Groq.

---

## 4. Benchmarks de Infraestrutura, Carga e RAG

| Componente / Teste | Resultado medido | Referência |
|---|---|---|
| **RAG (`pgvector` vs. `chroma`)** | `633` chunks ativos (`035c85ddf70f8228`); **`0` perdas de fonte aceita** nos 48 casos | `qa/rag/casos_referencias.json` / `avaliar_ia.py` |
| **Latência de busca `pgvector` (`buscar_ativa`)** | `p95` caiu de **`325,03 ms` → `32,55 ms`** (~10x mais rápido) | `ConnectionPool` + query única |
| **Carga multiusuário (`carga.py`)** | **6 contas × 3 rodadas**, `isolamento_ok: true`, `0` erros, pico de **6 conexões PG** | `backend/scripts/carga.py` |
| **Concorrência 10x na API pública (`:10000`)** | **`p95 = 80,4 ms`** | Teste HTTP concorrente |
| **Tipagem estática (`mypy`)** | **`0` erros** em `103` arquivos | `.venv/bin/python -m mypy backend/src/equilibrium` |

---

## 5. Schema de Telemetria (`telemetria_eventos`) e Zero PII

Criada pela migração `backend/migrations/0012_telemetria.sql`, gravada em modo *best-effort* (nunca derruba turno ou job):

- **Colunas:** `id`, `criado_em`, `servico` (`api` | `worker`), `tipo` (`turno` | `relatorio`), `request_id`, `duracao_ms`, `sucesso`, `codigo_erro`, `dados` (`jsonb`).
- **Campos em `dados` (`turno`):** `prompt_id`, `latencia_triagem_ms`, `latencia_llm_ms`, `latencia_classificacao_ms`, `modelo_usado`, `usou_fallback`, `tentativas_modelo`, `erros_fallback`, `tokens_entrada`, `tokens_saida`, `tokens_total`, `ferramentas_chamadas`, `step_checkin`, `trava_checkin_acionada`, `conversa_encerrada`, `triagem_resultado`, `origem_risco`, `guardrail_entrada_regra`, `guardrail_saida_regra`, `estado`, `efeitos_qtd`.
- **Campos em `dados` (`relatorio`):** `total_momentos`, `dias_com_registro`, `estado_sintese`, `cache_sintese_hit`, `latencia_sintese_ms`, `tamanho_observacoes_chars`, `revisao_diario`.
- **Privacidade:** nenhum `usuario_id`, `diario_id`, e-mail ou texto livre é gravado.

---

## 6. Como Reproduzir e Exportar Dados

### Exportar telemetria do banco (no container da API ou com `DATABASE_URL`)
```sh
# Resumo JSON no terminal
python backend/scripts/exportar_telemetria.py

# Filtrar últimas 24h e exportar CSV / JSON
python backend/scripts/exportar_telemetria.py --ultimas-horas 24 --csv telemetria.csv --json telemetria.json
```

### Rodar avaliação do RAG e teste de carga
```sh
python backend/scripts/avaliar_ia.py --backend pgvector
AMBIENTE=dev python backend/scripts/carga.py
```
