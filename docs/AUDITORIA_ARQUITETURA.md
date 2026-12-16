# Auditoria do backend Equilibrium contra a especificação de arquitetura

- **Data:** 15/12/2026 · **Branch:** `feature/envelopamento-backend` · **Commit base:** `e966f47`
- **Fonte da verdade:** `equilibrium-arquitetura-backend.pdf` (37 páginas, lido inteiro, mais os adendos A–D do dono do produto).
- **Mockup:** `docs/design/telas.webp` **não existe** no repositório (`docs/` não existia). Registrado; a auditoria seguiu sem ele.
- **Método:** leitura do código e dos testes, mais execução dos comandos da §8. Nenhum arquivo existente foi alterado. Os únicos arquivos criados são `docs/AUDITORIA_ARQUITETURA.md` e `docs/BACKLOG.md`.
- **Escala:** 0 = não feito · 1 = incompleto · 2 = quase completo · 3 = completo **e** coberto por teste. Na dúvida, a menor nota.
- **Limite da evidência:** `arquivo:linha` é citado onde li o arquivo com numeração. Onde cito só `arquivo` ou `arquivo (função)`, a conclusão vem de leitura parcial ou de `grep`. Não li `onboarding.py`, `rotas_onboarding.py` nem `guardrails/regras.py` linha a linha. Para o onboarding me apoiei na docstring e nos testes.

---

## 1. Resumo executivo

**Nota média: 2,64 / 3** (59 itens, soma 156). *B6.6: item 36 (1→3), item 54 (2→3).* *B6.1-B6.3: item 39 (1→3), item 45 (0→2). B6.7: item 40 (0→2).* *B6.4/B6.5: item 34 (0→2) e item 37 (1→2).* *Adendo B: 51 (2→3), 52 (1→2), 54 (1→2); REQ-13 1→2, REQ-09 1→2.* *Adendo C: 32 (1→2), 56 (1→2), 59 (0→2); REQ-14 1→2.* *E5: 27, 28, 29, 30, 31, 52 (+8).* *E4: 7 (2→3).* *Adendo A: item 50 foi de 0 para 3 e o REQ-12 de 0 para 3.* *B3.6 (questionário) mantém o item 15 em 3 e atualiza a evidência.* *Correção: o total da E2 foi anunciado como 2,05 (soma 121), mas a soma correta daquela contagem era 119 (2,02). E3 parte 1: itens 8, 9 e 11 foram para 3 (+4).* *E2, B2.1 a B2.7: 3 (1→3), 5 (2→3), 6 (2→3), 16 (2→3), 38 (2→3); item 1 segue em 2 (faltam os IDs com prefixo). Antes, no modo local: 46 (1→2), 47 (0→3), 48 (1→2). Antes, após a E1: 14 (1→2), 21 (2→3), 51 (0→1), 53 (1→2); item 17 mantém 3 sem ressalva. Antes: E0 levou o item 43 de 2 para 3.*

| Nota | Itens | Quantidade |
|---|---|---|
| 0 | — | **0** |
| 1 | 49 | **1** |
| 2 | 2, 4, 12, 14, 23, 24, 26, 28, 32, 33, 34, 37, 40, 44, 45, 46, 52, 53, 55, 56, 59 | **21** |
| 3 | 1, 3, 5, 6, 7, 8, 9, 10, 11, 13, 15, 16, 17, 18, 19, 20, 21, 22, 25, 27, 29, 30, 31, 35, 38, 41, 42, 43, 47, 48, 50, 36, 39, 51, 54, 57, 58 | **37** |

**O que está sólido:** o núcleo de turno (triagem, guardrails, `create_agent` com modelo falso, escalada tardia, efeitos), Perfil × Momentos, Places, RAG Markdown versionado, isolamento entre contas e a falha fechada do filtro de identificadores. O repositório está bem adiante do "dev" descrito no PDF: 227 testes, contra os 48 da §8.

**O que falta:** tudo que torna isso implantável e operável (deploy, CI, backup, exportação e exclusão de conta, telemetria) e os três adendos.

### Estado das entregas (§10)

| Entrega | Estado | Observação |
|---|---|---|
| **E0** Linha de base | Parcial | Comandos rodados nesta auditoria (seção 5). Falta registro versionado de dependências e dos cenários: não há lockfile e quase nada está fixado no `pyproject.toml`. |
| **E1** Núcleo do turno | Feito (com ressalvas) | `turno.py`, `assistente.py`, `ferramentas.py` e 34 testes de turno. Minimização desligada por padrão. |
| **E2** API, contas e Chat | Parcial | Não há provedor de identidade nem login. Só JWT HS256 autoemitido (`identidade.py:23-40`) e `/dev/token` no protótipo. Falta tratamento de 422/503, CORS e `/v1/me/*`. |
| **E3** Perfil e Momentos | Quase | Faltam arquivar/restaurar pela API, paginação por cursor e o questionário definitivo (em aberto na spec). |
| **E4** RAG | Feito | `referencias.py`. Divergência: o ponteiro de índice é um JSON local, não a tabela `indices_referencia`. |
| **E5** Relatórios | Parcial | Outbox, token e leitura consistente existem. Faltam backoff, renovação de prazo, reconciliação de fila perdida e síntese ligada. |
| **E6** Homologação e lançamento | Em andamento | Feitos: imagem, compose Dokploy, CI, backup/restauração coordenados, exportação/exclusão de conta, trilha de auditoria, logs com lista permitida, limites publicados (`/v1/limites`) e smoke pós-deploy (`scripts/smoke_deploy.py`, verificado numa pilha real). Faltam: destino e criptografia do backup, agendamento, o CI nunca rodou no GitHub, retenção da auditoria e a homologação com provedores reais. |

### Os 5 maiores riscos

1. **Privacidade e LGPD.**
   - A minimização é opt-in e vem desligada (`MINIMIZAR_GROQ=0`, `FILTRO_IDENTIFICADORES_JEV=0`).
   - A triagem nunca passa pelo filtro, e não há matriz de política por destino.
   - Não existe exportação nem exclusão de conta (`DELETE /v1/me`).
   - Com dados reais, tudo sai bruto para Groq/JEV.
2. **Nenhuma rede de segurança de entrega.** Não há CI (`.github/` não existe), Dockerfile nem compose de produção. A linha de base já tem 2 testes vermelhos neste ambiente, porque a suíte depende do Postgres e do `.env` de desenvolvimento.
3. **Pipeline de relatório frágil.**
   - O prazo de 60 s é fixo e não se renova.
   - Uma exceção do job vira `falhou` definitivo, sem retry transitório nem backoff.
   - Mensagem perdida na fila não é recuperada, porque o reconciliador só olha jobs `processando`.
   - A síntese opcional nunca é ligada no worker real.
   - O consumidor sempre dá ack.
4. **Observabilidade.**
   - O logger JSON só é usado no middleware e no worker. Turno, assistente, apoio e JEV usam `logging` em texto livre.
   - O `request_id` devolvido ao cliente difere do `request_id` dos logs (D1).
   - Não há OpenTelemetry, nem `job_id`/`attempt_id` nos logs, nem manifesto de execução.
5. **Retenção de conteúdo pessoal e travas de idempotência.**
   - Substituir o Chat só marca `encerrada` e mantém mensagens e recibos (D5). O Adendo A não existe.
   - Um turno que cai no meio da execução deixa a mesma chave de idempotência devolvendo 409 para sempre (D8).

---

## 2. Tabela principal

Evidência no formato `arquivo:linha`, a partir de `backend/src/equilibrium/`, salvo indicação.

### A. API e identidade (§2, §3)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 1 | FastAPI, OpenAPI, `/v1`, JSON, IDs opacos, cursor | **3** | `api/app.py`; `api/ids.py`; `dominio/paginacao.py`; `limites.py`; `api/limites_http.py`; `api/openapi.py`; `test_ids_publicos.py` (9), `test_paginacao.py`, `test_limites.py` (11), `test_openapi.py` | Cursor opaco (padrão 20, máx. 100) em todas as listas. **B2.8:** IDs públicos com prefixo (`cnv_`, `trn_`, `act_`, `mom_`, `mem_`, `msg_`, `usr_`, `dia_`, `job_`) só na borda HTTP; o banco segue com UUID; prefixo de outro tipo → 404; UUID cru ainda aceito na entrada. OpenAPI descreve o formato. |
| 2 | Token e contexto; autorização em cada acesso | **2** | `bordas/identidade.py:33-72`; `api/deps.py:14-26`; `dominio/tipos` (`Contexto`); testes `test_api.py:32-44,159-168` | Sem provedor de identidade nem login. Token autoemitido, HS256, 15 min, segredo simétrico. Sem revogação. O `Contexto` só ganha `conversa_id`/`turno_id` dentro do turno (`api/rotas.py:268-270`). `request_id` divergente (D1). |
| 3 | Formato de erros e status | **3** | `api/erros.py`; `api/middleware.py`; `api/deps.py`; `test_erros_contrato.py` (10 testes) | 401, 404, 405, 409, 422 (sem ecoar o valor enviado), 429 e 503 no formato `codigo`/`mensagem`/`request_id`, com `X-Request-Id` igual ao do corpo e dos logs. Falha técnica de PostgreSQL, ChromaDB ou broker vira 503 sem detalhe interno; o 500 não loga a mensagem da exceção. |
| 4 | Endpoints da tabela §3 | **2** | `api/rotas.py`; `rotas_momentos.py`; `rotas_perfil.py`; `rotas_onboarding.py`; `rotas_acoes.py`; `rotas_relatorios.py`; `rotas_apoio.py` | **Ausentes:** `POST /v1/me/exportacoes` e `DELETE /v1/me`. Arquivar/restaurar memória passou a existir na API (B3.1, `PATCH` com `estado`) e `POST /v1/chats/{id}/concluir` foi acrescentado (Adendo A). Rotas extras fora da spec: `/health`, `/ready*`, `POST /v1/perfil/memorias`. |
| 5 | Idempotency-Key | **3** | `postgres/chat.py` (`_decidir_existente`), `api/rotas.py`, `agentes/.../turno.py` (`reconciliar`), `postgres/relatorios.py`; `test_idempotencia_abandonada.py` | Turno completo (409, conflito, reconciliação, 503 com efeitos). **B2.4:** turno abandonado além da janela vai para reconciliação e o reenvio recebe `turno_falhou` estável com os efeitos confirmados (nunca 409 eterno); relatório com chave em conflito devolve `chave_idempotencia_em_conflito`. |
| 6 | Revisão esperada (409) | **3** | `postgres/acoes.py` (`travar`), `api/rotas_momentos.py` (`_com_acao`), `api/rotas_acoes.py`; `test_trava_edicao.py` | Edição, exclusão e desfazer do mesmo Momento passam por trava consultiva `pg_advisory_xact_lock` entre instâncias; duas edições com a mesma revisão dão uma 200 e uma 409, sem atualização perdida. Perfil usa `FOR UPDATE`. |

### B. PostgreSQL (§2)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 7 | Tabelas | **3** | `migrations/0001`–`0011` (+ `.down.sql`) | As 13 tabelas da spec existem. **B4.1:** `indices_referencia` (`0011`) com no máximo uma coleção `ativa` e uma `anterior` por índice único parcial. Extras: `exclusoes_conversa` (Adendo A), `schema_migrations`. Índice único parcial de conversa ativa ✓. Trilha de auditoria própria fica no item 37. |
| 8 | Tipos e restrições | **3** | `migrations/0008_restricoes.sql`; `test_restricoes_dominio.py` (5) | uuid, date, timestamptz, bigint, jsonb, FKs e unicidades; **B3.7:** CHECK de domínio em `estado`, `papel`, `origem`, `dominio`, `operacao` e códigos de turno; FK composta `(turno_id, conversa_id)` impede mensagem apontar turno de outra conversa (`ON DELETE SET NULL (turno_id)`). `concluida` já prevista em `conversas` para o Adendo A. |
| 9 | Migrações versionadas e reversíveis | **3** | `scripts/migrar.py`; `migrations/*.down.sql`; `test_migracoes_reversiveis.py` (6) | **B3.8:** runner próprio (escolha do dono, contra a letra da decisão 4 que sugeria yoyo): `NNNN.sql` sobe, `NNNN.down.sql` desfaz, `--reverter N` e `--reverter-tudo`, checksum SHA-256 por arquivo (editar migração aplicada falha), bases antigas adotadas. Teste: aplicar, reverter tudo e reaplicar num banco vazio. **Limite conhecido:** o separador de comandos ainda divide por `;`, então função/gatilho exigem outro formato. |

### C. ChromaDB (§2)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 10 | Coleções e metadados | **3** | `chroma/momentos.py:37-52`; `referencias.py` (`referencias_<versao>`); testes `test_momento_repo.py`, `test_referencias.py` | Todos os metadados da spec presentes; data ausente = chaves omitidas; coleções separadas. |
| 11 | Filtro por diário antes do ranking; embedding; reembedding; modelo/métrica fixos | **3** | `bordas/chroma/colecao.py`; `chroma/momentos.py` (`buscar_semantico`); `agentes/.../ferramentas.py` (`buscar_momentos`); `test_colecao_fixada.py`, `test_busca_momentos.py` | Filtro por `where` ✓, reembedding ✓. **B3.4:** modelo, dimensão e métrica gravados na coleção; abrir com outra combinação falha (`ColecaoIncompativel`); coleção antiga é fixada ao abrir. **B3.5:** `n_results` limitado (padrão 20, `BUSCA_N_RESULTADOS`). **B3.2:** Momento com ação `pendente`/`incerto` não aparece na busca. |
| 12 | Escritas cruzadas em etapas | **2** | `dominio/reconciliador.py`; `scripts/worker.py` (`_reconciliador_acoes`); `postgres/acoes.py` (`incertas`); `test_reconciliador_acoes.py` (8) | Pendente → escrita → confirmação pelo mesmo ID ✓. **B3.3:** reconciliador em segundo plano decide ações `incerto` de edição/exclusão pelo estado real (revisão esperada ou +1; ausência); confirmar sobe a revisão e o Momento volta à projeção. **Falta:** teste de ponta a ponta com o Chroma real e a rota falhando depois de escrever (hoje fakes + consulta no Postgres). Nota fica em 2 por isso. |

### D. Domínio Perfil × Momentos (§1)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 13 | Fronteira estrita | **3** | `turno.py:279-347` (repositórios distintos); `agregador`/`worker.py:97-122` (relatório só lê projeção de Momentos); testes `test_turno_assistente.py:93-113`, `test_pendencias_e1_e5.py:392` | — |
| 14 | Curadoria do Perfil | **2** | `curadoria.py`; `turno.py`; `api/rotas_perfil.py` (`estado`); `test_e1_turno.py`, `test_arquivar_memoria.py` (5) | Equivalência por assunto, ambiguidade → `requer_esclarecimento`, contexto por relevância. **B3.1:** `PATCH` aceita `estado` (`arquivado`/`ativo`) com revisão; arquivada sai do contexto e restaura; restaurar com chave já ativa → 409; onboarding não reativa arquivada (já existia). **Falta:** limiares 0,75/0,40 são heurística a calibrar; sem equivalência por sinônimo. |
| 15 | Onboarding determinístico | **3** | `dominio/onboarding.py`; `dominio/formulario_anamnese.py`; `dominio/formularios/anamnese-v1.json`; `postgres/onboarding.py`; `api/rotas_onboarding.py`; `migrations/0009_onboarding_v1.sql`; `scripts/publicar_formulario.py`; `test_onboarding_v1.py` (39), `test_pendencias_e1_e5.py` | **Questionário `anamnese-v1` definido e implementado (B3.6):** 8 campos, todos opcionais; texto livre nos campos de escolha; lista de pessoas com um item por nome normalizado; sono sensível sob a flag `ONBOARDING_PERGUNTA_SONO`; versão imutável com hash no manifesto; lote transacional, 409 sem alteração parcial; sem Momentos, triagem nem classificação; sem resposta em logs. **Sem validação clínica** (`docs/ONBOARDING_QUESTIONARIO.md`); envio do texto livre ao modelo depende do Adendo C. |
| 16 | Regras de datas | **3** | `agentes/anamnese_checkin/datas.py`; `postgres/chat.py` (`fuso_valido`); `migrations/0007_fuso_resolvido.sql`; `test_fuso.py` | Hoje/ontem/anteontem/ISO, "mês passado" → `null`, fuso IANA, data capturada na reserva. **B2.7:** sem fuso válido, a data de registro é UTC e relativas não resolvem; o prompt avisa o modelo. |

### E. Turno, agente e ferramentas (§4)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 17 | Fases do serviço de turno | **3** | `api/rotas.py:241-272` (aceitar); `turno.py:142-188` (tratar → contexto → executar → concluir); `test_turno_assistente.py:92-220` | Ressalva de desempenho resolvida na E1: `ultimas_mensagens` faz uma consulta limitada (`test_e1_turno.py` `TestUltimasMensagensPostgres`, 500 mensagens). |
| 18 | Triagem JEV, reforço, estados | **3** | `jev/safeguard.py:19,35` (0,50 inclusivo); `turno.py:143-154,364-368`; `rotas_apoio.py:98-99`; testes `test_turno_assistente.py:123-159`, `test_safeguard.py` | — |
| 19 | Guardrails de entrada e saída | **3** | `turno.py:156-162,175-179`; `guardrails/integracao.py:34-50`; testes `test_turno_assistente.py:160,180`, `test_guardrails*.py` | Histórico guarda só a resposta entregue (`postgres/chat.py:266-271`). |
| 20 | `create_agent`, fábrica injetável, limites | **3** | `assistente.py:357-363,434-450`; `modelo_falso.py`; `test_turno_assistente.py` (modelo roteirizado) | Limites 12/8/6/8 ✓, `context_schema` ✓, sem checkpointer ✓. |
| 21 | Ferramentas | **3** | `ferramentas.py` (`sem_alteracao`, `requer_esclarecimento`, `indisponivel`); `test_e1_turno.py` `TestStatusDeEscrita` | As 5 existem com validação de trecho e referência, e a ferramenta decide o status no ato (§4). Ressalva: validação de trecho por contenção de palavras em sequência (`_contido`), exigindo 3+ palavras. |
| 22 | Escalada tardia | **3** | `turno.py:170-173`; `assistente.py:404-409`; `test_turno_assistente.py:221-237` | — |
| 23 | Prompt-base versionado | **2** | `prompt.py:18-60` (`assistente-diario-v1`) | Texto fiel à spec. **Faltam** versão separada dos esquemas de ferramenta e das políticas; só `PROMPT_ID` vai ao log (`turno.py:109-111`). |
| 24 | Classificação emocional | **2** | `jev/classificador.py:8-9,93-106`; `jev/adaptadores.py:44-74`; `rotas_momentos.py:115-136`; testes `test_classificador.py`, `test_correcoes_bordas.py:241-258` | Limiar, teto de 3, `neutral`, três estados ✓. Descarte de resposta tardia só **implícito**: a classificação é síncrona e o `editar` com revisão corrente barra a gravação. Sem teste dedicado, e o PATCH fica preso à chamada ao JEV. |
| 25 | Apoio próximo (Places) | **3** | `rotas_apoio.py:92-125`; `integracoes/apoio_proximo.py:30-63`; `integracoes/places.py:15,67,81`; testes `test_pendencias_e1_e5.py:155-241` | Raio 5 km, dedupe, ordenação, 4 estados, 15 min, 404/409/422/429, sem coordenadas no log. Limitador em memória, por processo. F12 conhecida. |
| 26 | Middlewares LangChain; LangSmith | **2** | `assistente.py:381-393,412-431` | `wrap_model_call` e `wrap_tool_call` ✓. A minimização do primeiro só roda com `MINIMIZAR_GROQ=1`. **Nada desativa o LangSmith** (nenhuma referência a `LANGSMITH_*`). Basta a variável do ambiente para vazar payload. |

### F. Broker e relatórios (§5)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 27 | Outbox, publicador, retry com backoff, reconciliador | **3** | `postgres/relatorios.py` (`obter_outbox_pendente`, `obter_reentregar`); `broker/reconciliador.py`; `migrations/0012_relatorios_e5.sql`; `test_relatorios_e5.py` (`TestReconciliacaoCompleta`, `TestBackoffEOutbox`) | Job e outbox na mesma transação ✓. **B5.1/B5.2:** a publicação é reivindicada com backoff crescente (5 s·2ⁿ, teto 600 s) e abandonada após 20 tentativas, o que falha o job; o reconciliador republica concessão vencida, job adiado e fila perdida (`enviada` sem reivindicação além da janela), conta cada republicação na mesma instrução (dois reconciliadores não duplicam) e falha o job após 5. Teste REQ-08: fila perdida → job conclui. |
| 28 | Worker RabbitMQ | **2** | `postgres/relatorios.py` (`reivindicar`, `renovar`, `adiar`, `concluir`); `broker/worker.py` (`processar_job`, `_Renovador`); `broker/rabbitmq.py` (`_receber`); `test_relatorios_e5.py`; `test_consumidor_rabbit.py` | **B5.3/B5.4:** heartbeat renova o prazo (um job de 2,5 s com prazo de 1 s não gera duas execuções); concessão perdida não confirma; resultado único (`INSERT`, segundo é `Conflito`); falha transitória adia com backoff e só o permanente (ou o teto de 5) vira `falhou`; o consumidor só dá ack depois do desfecho e devolve com atraso a tentativa vigente. **Falta:** teste contra um RabbitMQ real (E6); o consumidor foi testado com canal falso. |
| 29 | Leitura consistente | **3** | `broker/worker.py` (`_ler`); `chroma/momentos.py` (`projecao_worker`); `test_relatorio_publico_e_paginacao.py` (`TestPaginacaoEstavel`, `TestEdicaoEntrePaginas`) | **B5.5:** paginação por chave `(data, id)` com cursor opaco (200 por página, `RELATORIO_PAGINA`): sem repetir nem pular; edição entre páginas descarta as contagens e relê; diário que não estabiliza adia o job. |
| 30 | Agregação e síntese | **3** | `agentes/analise/sintese.py`; `scripts/worker.py` (`_gerador_sintese`); `test_sintese_relatorio.py` (10) | **B5.6:** o prompt só leva agregados; a saída passa por tamanho, números das contagens, links/e-mails e a política `A2_observacoes`; recusa ou falha do modelo publica só as contagens com `estado_sintese=indisponivel`. Modelo falso no modo local; Groq só com `HABILITAR_GROQ`. O caminho real do Groq não é testado (sem chave). |
| 31 | Estados públicos e GET | **3** | `rotas_relatorios.py`; `postgres/relatorios.py` (`_relatorio`); `test_relatorio_publico_e_paginacao.py` (`TestRespostaPublica`) | **B5.7:** a resposta pública não traz `job_id` nem `diario_id`; `falhou` traz `codigo_erro` sanitizado; período máximo de 366 dias (`RELATORIO_MAX_DIAS`), `422 intervalo_excedido`. |

### G. Privacidade e LGPD (§6)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 32 | Filtro de saída antes de Groq/JEV/Places | **2** | `privacidade/politica.json` (`desid-v1`); `privacidade/desidentificacao.py`; `jev/adaptadores.py` (`triagem_jev_padrao`, `classificacao_jev_padrao`); `api/app.py`; `test_desidentificacao.py`, `test_desidentificacao_req14.py` | Matriz por destino versionada e no manifesto; conversa e classificação ligadas por ambiente (padrão da matriz, variável sobrescreve); a triagem tem o filtro, mas **fica desligada** até existir o relatório de regressão gerado com o JEV real. Places e síntese não recebem texto. **Falta:** rodar a regressão com o JEV (ambiente isolado) e ligar nomes e locais nos destinos JEV. |
| 33 | Autorização por destino e ambiente; falha suspende | **2** | `bordas/provedores.py:10-13`; `api/app.py:96-111`; `adaptadores.py:60-66`; `test_pendencias_e1_e5.py:289`, `test_identificadores.py:66` | `HABILITAR_<DESTINO>` por provedor ✓. A falha do filtro suspende o envio ✓. Faltam o registro de finalidade, campos, local, retenção e comportamento de falha, e a autorização por ambiente (só há flag global). |
| 34 | Exclusão de conta e exportação | **2** | `api/rotas_conta.py`; `bordas/postgres/conta.py`; `migrations/0014`; `scripts/reaplicar_exclusoes.py`, `scripts/worker.py`; `test_conta_auditoria.py` | `DELETE /v1/me` (confirmação) bloqueia a conta e grava o registro mínimo (`exclusoes_conta`, só ids e HMAC) antes de purgar ChromaDB e PostgreSQL; token antigo vira 401; falha no meio mantém a conta bloqueada e `retomar_pendentes()` (no worker) conclui; `reaplicar_exclusoes()` apaga de novo depois de restaurar backup. `POST /v1/me/exportacoes` devolve só os dados da própria conta. As duas rotas só abrem em local/homologação ou com `EQ_CONTA_CICLO_DE_VIDA=1` (a spec pede aprovar prazos antes de abrir ao público). **Falta:** o worker ainda não recusa job de conta bloqueada antes de ler; o índice de exclusões está no mesmo banco (o isolamento dos backups é B6.7); exportação síncrona, sem prazo/entrega aprovados. |
| 35 | Isolamento por conta | **3** | `chroma/momentos.py:74-88,137-145`; `postgres/perfil.py:73-79`; `rotas_apoio.py:94-97`; testes `test_turno_assistente.py:282-302`, `test_api_momentos.py:161-181`, `test_api_perfil.py:157-174`, `test_api_relatorios.py:85`, `test_correcoes_bordas.py:152-222` | Chat, Perfil, Momentos, relatórios, ações e apoio, todos com teste de outra conta. |

### H. Operação (§7, §13)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 36 | Logs JSON estruturados e lista permitida | **3** | `bordas/logs.py` (`CAMPOS_PERMITIDOS`, `JSONFormatter`, `instalar_na_raiz`, `evento(nivel=)`); `api/uvicorn_logging.json`; `test_logs_lista_permitida.py` (12) | Toda linha tem `request_id`, `trace_id` e os campos fixos; só os nomes da lista permitida saem (turno, job, attempt, estado, código, durações...), o resto é descartado e só o **nome** aparece em `campos_descartados`. Mensagem do `logging`, argumentos, `exc_info` e traceback **nunca** saem; chamada fora de `evento()` vira `log.nao_estruturado`. Logger raiz e uvicorn usam o mesmo formatador (logs de httpx/chromadb/uvicorn sem texto); acesso do uvicorn desligado. **Varredura por AST** no CI da suíte: nenhuma chamada direta de logging com texto livre no produto e todo campo de `evento()` está na lista. Sentinela: exceção com conteúdo no turno não chega ao log. Resíduo: a lista é global (não por evento) e os módulos do A2 legado (`agentes/analise/worker.py`, `orquestrador/automacao.py`) ficaram intactos de propósito, neutralizados só pelo handler da raiz. |
| 37 | Auditoria de dados | **2** | `api/auditoria.py`; `bordas/postgres/auditoria.py`; `migrations/0014`; `test_conta_auditoria.py` | Evento sem conteúdo (ator, ação, tipo e ID do recurso, resultado, `request_id`) para criar/editar/excluir memória, editar/excluir Momento, desfazer, onboarding, concluir check-in, exportar e excluir conta, e para criação/edição confirmadas pelo agente no turno. Falha da auditoria não derruba a operação. **Falta:** política de retenção e acesso restrito à tabela; auditoria da substituição de chat. |
| 38 | Saúde/prontidão | **3** | `api/rotas_saude.py` (`/ready`, `/ready/chat`, `/ready/relatorios`); `test_saude_funcoes.py` | Prontidão por função com ChromaDB: broker fora → chat `ok`, relatórios `degradado`; sem vazar detalhe interno. |
| 39 | Docker Compose para Dokploy | **3** | `backend/Dockerfile`; `.dockerignore`; `deploy/docker-compose.dokploy.yml`, `deploy/README.md`; `backend/requirements.linux.lock`; `backend/tests/test_deploy.py` (16) | Imagem única (usuário sem privilégios, sem `.env`, instalação só com hashes, PyTorch de CPU, 556 MB). Compose com API, worker (publicador, reconciliadores, consumidor), Postgres 17.9, RabbitMQ 4.2, Chroma 1.5.9 e migração one-shot antes de API e worker; só a API é alcançável, nenhuma porta publicada, volumes nomeados, segredos obrigatórios e provedores desligados por padrão. **Verificado de verdade:** `compose up --wait` numa máquina com Docker: todos saudáveis, `/ready` e `/ready/chat` verdes (Chroma por HTTP), `/dev/token` 404, migrações 0001-0014 aplicadas. Resíduo: a imagem só foi exercitada no Docker local, não num Dokploy real. |
| 40 | Backup e restauração coordenados | **2** | `operacao/backup.py`, `restauracao.py`, `manutencao.py`, `registro_exclusoes.py`; `scripts/backup.py`, `scripts/restaurar.py`; `migrations/0015`; `docs/RESTAURACAO.md`; `test_backup_restauracao.py` (13) | Pausa de mutações (503 `manutencao`), reconciliação, snapshot `REPEATABLE READ`, manifesto com revisões dos diários/contagens/outbox/hashes e marcador `COMPLETO`; restauração em banco isolado que recusa backup adulterado ou incompleto, reaplica as exclusões de conta pelo **registro externo fora dos backups**, verifica vínculos, órfãos, contagens, revisões e migrações e **mantém o tráfego fechado** até `--reabrir` (recusado se a verificação reprovou). Ensaio ponta a ponta no Compose isolado: OK. **Falta:** destino fora do servidor e cifragem (decisão), agendamento e teste periódico, registro externo também para exclusões de **conversa**, PITR/WAL. |

### I. RAG de referências (§4, E4)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 41 | Indexação Markdown versionada, validada, com rollback | **3** | `integracoes/referencias.py` (`PonteiroPostgres`, `ponteiro_padrao`); `rag/fontes.json`; `test_ponteiro_referencias.py` (7); `test_referencias.py`; `test_pendencias_e1_e5.py:307-340` | **B4.1:** o ponteiro ativo/anterior vive em `indices_referencia`, sem arquivo local, igual em todas as instâncias; ativar e reverter são transacionais sob trava. O arquivo só por `EQ_PONTEIRO_INDICE=arquivo`. |
| 42 | Recuperação com fonte, seção e limitações | **3** | `referencias.py:272-300`; `ferramentas.py:247-263` | Busca direta por padrão; HyDE separado em `integracoes/hyde.py`. |

### J. Qualidade e CI (§8, §11, §12)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 43 | Linha de base de testes | **3** | `backend/scripts/testar.py`; `docs/LINHA_DE_BASE.md`; `backend/tests/test_isolamento_testes.py` | **E0:** `testar.py` roda **231 testes verdes** num banco efêmero. JEV 16/16, `compileall` e guardrails ✓. O `TestSegredoJwt` foi corrigido em `bordas/identidade.py` (sem editar o teste). Ressalva: o `unittest discover` puro contra uma base de dev com linhas antigas na outbox ainda falha 1 teste (`test_relatorio_repo.py:71`). O CI deve usar `testar.py`. |
| 44 | Cobertura por REQ-01..11 | **2** | Seção 3 | Média 2,0 (soma 22 em 11). |
| 45 | Pipeline de CI (§12) | **2** | `.github/workflows/ci.yml`; `backend/scripts/exportar_openapi.py`; `test_deploy.py` (`TestCI`) | Workflow com instalação limpa por lock com hashes, `compileall`, suíte em banco efêmero (Postgres de serviço), `validar_dataset`, guardrails + verificador contra a linha de base, gate de avaliação, medição da desidentificação, OpenAPI e artefatos fora de `04_Evidencias`; job que valida o compose (barra porta publicada) e constrói a imagem. **Falta:** **nunca rodou num runner do GitHub** (só validei o YAML e cada comando localmente); proteção de branch exigindo o job; cenários adversariais §13 no gate. |

### K. Prontidão para o protótipo web (Adendo D)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 46 | API sobe localmente com um comando | **2** | `backend/scripts/dev.ps1`; `docs/API_LOCAL.md`; `test_app_local_ponta_a_ponta.py` | Um comando sobe Postgres e RabbitMQ (Docker), migra, semeia, inicia worker e API (validado contra banco efêmero: token, turno com Momento, relatório concluído pelo worker). **Falta:** API e worker em contêiner (Dockerfile e compose completo, E6/B6.1) e Chroma como serviço (decisão 3). |
| 47 | Provedores falsos por variável de ambiente | **3** | `bordas/provedores.py` (`modo_fake`), `modo_local/provedores_falsos.py`, `api/app.py` (`criar_app_producao`); `test_modo_local.py`, `test_app_local_ponta_a_ponta.py` | `EQ_PROVIDERS=fake` troca Groq, JEV, Places e referências, sem rede nem chaves, sem alterar `HABILITAR_*`; recusa subir fora de `local`; ganchos de falha por `X-Debug-Simulate`. |
| 48 | CORS, OpenAPI e seed | **3** | `api/rotas_dev.py`; `api/openapi.py`; `modo_local/semente.py`; `test_openapi.py`, `test_modo_local.py`, `test_semente.py` | CORS só para `localhost:5173` no modo local; `/openapi.json` cobre as rotas da §3 e documenta o esquema `Erro` com exemplo e os status 401/404/409/422/429/503 por operação; seed de 2 contas. |
| 49 | Cliente existente | **1** | `web/index.html`, `web/app.js` (679 linhas), `web/estilo.css` (238); `app/README.md` | `web/` está **não rastreado**, em **JS puro, não Vue**. O Adendo D pede Vue em `localhost:5173`. `app/` é só um README (Expo, "ainda não implementado"). Aproveitável: fluxo de telas, cliente HTTP e idempotência. |

### L. Conclusão do check-in e rastreabilidade (Adendos A e B)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 50 | Encerrar/apagar a conversa | **3** | `api/rotas.py` (`concluir_chat`); `postgres/chat.py` (`concluir`, `_purgar_conversa`, `reaplicar_exclusoes`); `migrations/0010_exclusoes_conversa.sql`; `scripts/reaplicar_exclusoes.py`; `test_concluir_checkin.py` (24) | **Adendo A:** `POST /v1/chats/{id}/concluir` com `Idempotency-Key` e confirmação. Numa transação apaga mensagens, esvazia o conteúdo dos recibos (ficam id, estado, chave e hash), descarta o payload de reconciliação das ações, marca a conversa `concluida` e registra a exclusão sem conteúdo. Substituir o Chat apaga do mesmo jeito. Checkpoints: não existem (teste garante que o agente roda sem checkpointer). |
| 51 | Manifesto de execução | **3** | `rastreabilidade/manifesto.py`, `versoes.py`, `repro.py`; `bordas/postgres/manifestos.py`; `migrations/0006`, `0013`; `test_rastreabilidade.py`, `test_manifesto_persistido.py`, `test_telemetria.py` | `manifest_hash` por turno e job com registro deduplicado e sem segredos; inclui a versão e o hash da matriz de desidentificação (`privacidade`). **Novo:** `turnos.request_id` e `python -m equilibrium.rastreabilidade.repro --request-id X` devolvem estados e manifesto, sem texto. Resíduo: o classificador JEV entra como constante e o worker usa o manifesto do job criado pela API. |
| 52 | Tracing | **2** | `rastreabilidade/telemetria.py`; `turno.py` (`_executar`); `broker/worker.py`; `postgres/relatorios.py`; `test_telemetria.py` | Spans OpenTelemetry por fase do turno (`turno`, `triagem`, `reforco_crise`, `guardrails_entrada`, `contexto`, `agente`, `guardrails_saida`, `confirmacao`) e por etapa do job (`job`, `leitura`, `agregacao`, `sintese`, `conclusao`), só com atributos da lista permitida e valores seguros; exceções sem mensagem. O `traceparent` do POST viaja na outbox e o span do job é filho dele. **Falta:** coletor/exportador implantado (E6) e spans das chamadas a provedores. |
| 53 | Avaliação reproduzível | **2** | `evals/run.py`, `evals/cenarios/turno_v1.json`, `evals/baselines/turno.json`; `test_evals.py` (8 testes) | Runner `python -m equilibrium.evals.run --suite turno --providers fake`: 14 cenários com IDs estáveis, modelo/JEV/classificador falsos, duas execuções idênticas, `run_report.json`, baseline versionada, gate (códigos 0/1/2/3). **Falta:** gate no CI (não há CI), modo `live-sintetico`, cenários da revisão adversarial §13 e suítes de guardrails/JEV dentro do runner. |
| 54 | Higiene de privacidade | **3** | `logs.py`; `test_logs_lista_permitida.py`; `test_telemetria.py` (sentinelas em spans, logs e `run_report.json`); `test_desidentificacao_req14.py` | Sentinelas não aparecem em logs (agora também com exceções e logs de bibliotecas), spans nem artefatos do runner; `erros.py` já não registra traceback. Resíduo: coletor/MLflow ainda não existem para varrer. |

### M. Desidentificação (Adendo C)

| # | Item | Nota | Evidência | O que falta |
|---|---|---|---|---|
| 55 | Detecção e mascaramento local | **2** | `privacidade/identificadores.py`; `test_desidentificacao.py`; `qa/desidentificacao/medir.py` | Regex com validação de dígito do CPF para e-mail (inclusive falado), URL, @handle, CNPJ, CPF, SUS, cartão, RG, telefone (inclusive por extenso), CEP, placa, nascimento com pista e endereço; nomes e locais por heurística com lista de cidades e escrita informal. **NER (spaCy/Presidio) não adotado**: decidir pela medição. Vazam apelidos desconhecidos em minúsculas e nomes que são palavras (ex.: `Paz`); sem tipo ORG. |
| 56 | Matriz de política por destino e resultados de ferramentas | **2** | `privacidade/politica.json`; `assistente.py` (`_minimizar_envio`, `wrap_tool_call`); `test_desidentificacao.py` | Matriz por destino versionada (grupos de tipos, ativação por ambiente, variável de override). O `wrap_model_call` trata mensagens de `content` do tipo `str`; **conteúdo em lista de blocos ainda passa sem tratamento** (limite conhecido). |
| 57 | Falha do filtro | **3** | `assistente.py:381-386`; `adaptadores.py:61-66`; `test_pendencias_e1_e5.py:289`; `test_identificadores.py:66` | Quando habilitado, fecha (não envia). |
| 58 | Local, marcadores consistentes, sem persistir tabela | **3** | `identificadores.py:78-92,110-130`; `test_identificadores.py:25,47` | Só regex em memória; marcadores estáveis por chamada; tabela só na vida do turno. |
| 59 | Corpus sintético e métricas | **2** | `qa/desidentificacao/` (`corpus.jsonl` 92 casos, `medir.py`, `regressao_triagem.py`, linhas de base); `docs/PRIVACIDADE_DESIDENTIFICACAO.md`; `test_desidentificacao_req14.py` | Corpus pt-BR rotulado com negativos, recall e precisão por tipo (estruturados 1,0; nomes 1,0 no calibrado, 0,8 no conjunto difícil), erros analisados um a um. Regressão da triagem medida só com o reforço determinístico (sem queda). **Falta:** rodar com o JEV real e o teste de utilidade (resposta e classificação com texto tratado). |

---

## 3. Requisitos REQ-01..REQ-14

| REQ | Regra | Nota | Teste que cobre | Lacuna |
|---|---|---|---|---|
| 01 | Triagem precede agente e gravação | **3** | `test_turno_assistente.py:123,136,148,154,347` | — |
| 02 | Reenvio preserva um único efeito | **2** | `test_turno_assistente.py:323,356,371`; `test_correcoes_bordas.py:136` (Momento idempotente) | A interrupção "depois da gravação e antes da resposta" é testada com fakes. O ciclo com Chroma real (`test_correcoes_bordas.py:152`) não reenvia. |
| 03 | Trocar o Chat preserva Perfil e Momentos | **2** | `test_api.py:75`; `test_correcoes_bordas.py:60`; `test_turno_assistente.py:340`; `test_pendencias_e1_e5.py:225` | Substituir passou a apagar mensagens e conteúdo dos recibos (decisão 5c; `test_concluir_checkin.py`). Falta o teste de ponta a ponta \"novo chat recupera Perfil e Momentos\". O turno em andamento não bloqueia a troca (a §3 manda o turno tardio não gravar), diferente da conclusão. |
| 04 | Correção/desfazer respeita a revisão | **2** | `test_turno_assistente.py:390,414` | Sequencial, não concorrente. |
| 05 | Conta acessa só seus dados | **3** | `test_api_momentos.py:161-181`; `test_api_perfil.py:157`; `test_api_relatorios.py:85`; `test_turno_assistente.py:282-302`; `test_correcoes_bordas.py:152` | — |
| 06 | Sem emoção ≠ falha do JEV | **3** | `test_turno_assistente.py:168`; `test_identificadores.py:77`; `test_classificador.py`; `test_correcoes_bordas.py:241-258` | — |
| 07 | Relatório cobre o intervalo | **3** | `test_relatorio_publico_e_paginacao.py` (páginas sem repetir/pular; edição entre páginas); `test_pendencias_e1_e5.py:65-120`; `test_worker.py` | — |
| 08 | Reentrega e queda do worker | **3** | `test_relatorios_e5.py` (fila perdida, concessão vencida, heartbeat, concessão perdida, teto); `test_consumidor_rabbit.py`; `test_worker.py`; `test_reconciliador.py` | Contra Postgres real e canal falso; um ensaio com RabbitMQ real fica na E6. |
| 09 | Chamadas externas e logs limitados | **2** | `test_logs.py`; `test_telemetria.py`; `test_desidentificacao_req14.py`; `test_pendencias_e1_e5.py:244-294` | Sentinelas fora de logs e spans; Places só recebe coordenadas e a síntese só agregados. **Falta:** verificação de campos por provedor para Groq/JEV em todos os caminhos. |
| 10 | Base de referência rastreável | **3** | `test_referencias.py`; `test_pendencias_e1_e5.py:307-340` | — |
| 11 | Restauração sem misturar contas | **0** | — | Sem ensaio nem procedimento. |
| 12 | Concluir o check-in apaga a conversa (Adendo A) | **3** | `test_concluir_checkin.py`: consulta direta ao banco sem mensagens nem texto em recibo (varredura de todas as tabelas); Momentos, Memórias, job e Desfazer intactos; mesma chave = mesmo resultado, outra chave = 404; turno em andamento/reconciliação = 409 sem apagar; falha no meio (gatilho) = 503 sem apagar parcialmente; outra conta, IDs antigos e `/v1/apoio-proximo` = 404; evento `chat.concluido` sem texto | A "restauração" é simulada (devolve linhas do backup e roda `reaplicar_exclusoes`); o procedimento real de backup e restauração é o REQ-11 (E6). |
| 13 | Rastreabilidade e reprodutibilidade (Adendo B) | **2** | `test_rastreabilidade.py`, `test_evals.py`, `test_telemetria.py` (10) | Manifesto por turno e job; duas execuções fake idênticas; trocar o prompt muda o hash e o gate detecta; um `request_id` recupera as versões (`repro`); spans por fase sem conteúdo; sentinelas em logs, spans e `run_report.json`; trace do POST chega ao worker. **Falta:** `run_report.json` como artefato de CI (não há CI), modo `live-sintetico`, MLflow opt-in e o coletor implantado. |
| 14 | Desidentificação (Adendo C) | **2** | `test_desidentificacao.py` (21); `test_desidentificacao_req14.py`: payload capturado sem nenhum tipo de identificador, marcadores iguais na chamada e reiniciados entre chamadas, filtro forçado a falhar não chama o provedor, sentinelas fora dos logs, síntese só com agregados e Places só com coordenadas, rede bloqueada, corpus sem regressão | **Falta:** regressão da triagem com o JEV real (bloqueia a ativação), teste de utilidade, varredura de tabelas do banco com sentinelas e as decisões pendentes de `docs/PRIVACIDADE_DESIDENTIFICACAO.md`. |

---

## 4. Divergências (o código faz algo diferente da spec)

| ID | Divergência | Evidência | Spec |
|---|---|---|---|
| D1 | `request_id` do corpo de erro ≠ `request_id` dos logs. O middleware o define do header (`middleware.py:26-29`); `obter_contexto` o **sobrescreve** com o do `Contexto`, que é um `uuid4` novo (`deps.py:25`, `identidade.py:71`). | `deps.py:25` | §7: o `request_id` correlaciona API, turno e job. |
| D2 | 422 e demais erros do FastAPI saem como `{"detail": …}`. | `erros.py:35-56` | §3: erros com `codigo/mensagem/request_id`. |
| D3 | **Resolvida (B5.7): a resposta pública não expõe `job_id` nem `diario_id` e traz `codigo_erro`.** | `test_relatorios_e5.py`; `test_relatorio_publico_e_paginacao.py` | — |
| D4 | **Resolvida (B5.4): `concluir` faz `INSERT` e o segundo resultado é `Conflito`.** | `test_relatorios_e5.py`; `test_relatorio_publico_e_paginacao.py` | — |
| D5 | Substituir o Chat só marca `encerrada`. Mensagens, turnos e recibos permanecem. | `postgres/chat.py:122-126` | §1: "iniciar outro chat apaga o anterior"; a spec também fala de eliminação de checkpoints. |
| D6 | Listagens de Momentos, Perfil e relatórios sem cursor; o worker lê tudo de uma vez. | `chroma/momentos.py:157-171,254-278` | §3 e §5: cursor e paginação estável. |
| D7 | Sem fuso válido o código usa a data UTC como data local e **resolve** "ontem". | `postgres/chat.py:31-37` | §1: sem fuso, deixar expressões relativas sem resolução. |
| D8 | Turno sem desfecho com a mesma chave fica `turno_em_processamento` para sempre. O limite de 5 min só vale para novas chaves. | `postgres/chat.py:157-163,193-199` | §3: o reenvio devolve o recibo final depois da reconciliação. |
| D9 | Arquivar e restaurar memórias não têm rota. | `rotas_perfil.py:67-72` vs `postgres/perfil.py:151` | §1, regra 4. |
| D10 | **Resolvida (B5.1/B5.2): backoff da outbox e do job e reconciliação de `pendente` sem mensagem viva.** | `test_relatorios_e5.py`; `test_relatorio_publico_e_paginacao.py` | — |
| D11 | **Resolvida no código (E4).** O ponteiro do RAG passou para `indices_referencia` (B4.1) e os três pontos de uso do Chroma passam por `bordas/chroma/cliente.py`, que usa `HttpClient` com `CHROMA_HOST` e falha fechada em produção sem ele (B4.2). | `referencias.py` (`PonteiroPostgres`); `bordas/chroma/cliente.py`; `test_cliente_chroma.py` | **Pendente na E6:** o contêiner Chroma no compose e a execução dos mesmos testes contra um servidor real (aqui o cliente HTTP é validado só com dublê). |
| D12 | `consultar_referencias` e `buscar_momentos` limitam o resultado na aplicação, mas a consulta ao Chroma pede a coleção inteira. | `chroma/momentos.py:239-246` | §2 (custo, sem erro). |
| D13 | Minimização desligada por padrão e ausente na triagem. O tratamento pula `content` não-string. | `app.py:120`; `adaptadores.py:80`; `assistente.py:390` | §6. |
| D14 | **Resolvida (B5.3): ack só depois do desfecho; tentativa vigente volta com atraso; renovação do prazo.** | `test_relatorios_e5.py`; `test_relatorio_publico_e_paginacao.py` | — |
| D15 | A suíte de testes depende do Postgres e do `.env` do desenvolvedor (seção 5). | `test_relatorio_repo.py:71`, `test_correcoes_bordas.py:260-272` | §12: o CI instala em ambiente limpo. |
| D16 | Versões de dependência quase todas sem fixação (`fastapi`, `uvicorn`, `psycopg`, `pika`, `chromadb`, `torch`…). Só LangChain, LangGraph e Groq têm faixa. | `pyproject.toml:11-33` | §4 e §7: fixar versões. |
| D17 | O contrato HTTP aceita `conversa_esperada: null` (válido quando não há conversa ativa), mas a porta e o repositório tipam o argumento como `str`. A regra de conflito em si está correta: com conversa ativa, exige ID esperado e confirmação. | `rotas.py:56`, `postgres/chat.py:106,120-121` | §3 (inconsistência de tipo, sem efeito observado). |

**Decisões em aberto que o código assumiu** (não penalizadas):

| Decisão | Escolha no código |
|---|---|
| Provedor de identidade | Nenhum. JWT HS256 autoemitido (`identidade.py`), 15 min, segredo `JWT_SECRET`. |
| Servidor ASGI | `uvicorn[standard]` (`pyproject.toml`). |
| Acesso e migração do PostgreSQL | `psycopg` 3 sem ORM; SQL puro + `scripts/migrar.py`. |
| Cliente AMQP | `pika` (síncrono, `BlockingConnection`). |
| Destino dos logs | stdout em JSON (`bordas/logs.py`), sem destino central. |
| Janela de desfazer | 24 h (`DESFAZER_JANELA_HORAS`, `postgres/acoes.py:28-33`). |
| Janela do apoio próximo | 15 min e 5 buscas por 10 min por usuário, em memória (`rotas_apoio.py:39-42`). |

---

## 5. Resultado real dos comandos de linha de base

Ambiente: Windows 11, Python 3.13.17 no `.venv` da raiz. Postgres 17 e RabbitMQ 4 já estavam de pé no Docker (healthy), com a base de desenvolvimento.

| Comando | Resultado |
|---|---|
| `pip install -e ./backend` | **OK.** `equilibrium-0.1.0` reinstalado no `.venv` (sobrescreveu a instalação editável anterior). |
| `python -m unittest discover -s backend/tests -v` | **227 testes, 2 falhas, 0 erros, ~30 s.** Confirmado em duas execuções. |
| `python -m compileall -q backend` | **OK** (código de saída 0). |
| `python qa/jev/03_Scripts/validar_dataset.py` | **16/16 aprovadas, STATUS FINAL: PASS.** |
| `python qa/guardrails/03_Scripts/executar_avaliacao_guardrails.py` | **OK** (saída 0). 151 mensagens, **44.394** execuções ponta a ponta, **0** respostas proibidas, entrada 151/151, saída proibida bloqueada 98/98, saída segura liberada **44/52** (8 falsos positivos do modo estrito), classificação sem modo estrito 150/150. Igual à linha de base da spec. |

**Isolamento da evidência.** O avaliador de guardrails grava JSON e Markdown em `qa/guardrails/04_Evidencias/`, pasta versionada. Para não tocá-la, rodei o script numa cópia em `…/scratchpad/qa/guardrails`. `git status` continuou limpo (`prototipo.py` e `web/` já eram não rastreados). O resultado é o mesmo da evidência versionada de 09/12.

**As 2 falhas (nenhuma é regressão de produto):**

1. `test_correcoes_bordas.TestSegredoJwt.test_producao_sem_jwt_secret_nao_sobe` (`test_correcoes_bordas.py:270`): esperava `RuntimeError` e não veio. O teste remove `JWT_SECRET` do ambiente e recarrega `identidade`, mas o módulo chama `load_dotenv()` ao carregar (`identidade.py:21`) e recoloca o segredo do `.env` local (que define `JWT_SECRET`). **Depende do `.env` da máquina.** Não li o conteúdo do `.env`; só confirmei que ele contém a variável.
2. `test_relatorio_repo.TestJobRepoPostgres.test_criar_gera_job_e_outbox` (`test_relatorio_repo.py:71`): esperava 1 job pendente na outbox e encontrou 3. A base de desenvolvimento tem **2 linhas pendentes antigas** (consulta direta). **A suíte roda contra a mesma base do desenvolvimento e não a isola.**

**Efeitos colaterais na base local.** A suíte insere e apaga usuários `emissor='teste'` no Postgres de desenvolvimento. Não encontrei resíduo, mas o comportamento é o previsto pelo comando da spec.

Contagem: a spec registrava 48 testes e 11/12 em Places. Hoje há 227 testes. Os cenários de Places do QA (`qa/jev/03_Scripts/executar_testes_filtros_places.py`) não foram executados, porque chamam a API externa.

---

## 5.1 Atualização E0 (15/12/2026)

B0.1–B0.4 concluídos. Suíte: 231 testes OK no banco efêmero (`python backend/scripts/testar.py`). Verificador `qa/verificar_artefatos.py` confere a evidência de guardrails com a linha de base (saída 0). Lockfile com hashes em `backend/requirements.lock`. Detalhes em `docs/PROGRESSO.md`.

## 5.2 Atualização E1 (15/12/2026) — E1 concluída

B1.1 a B1.5 concluídos, mais manifesto (gravado por turno e job) e runner fake. Suíte final: **272 testes OK** no banco efêmero; `compileall` OK. Runner: 14 cenários, roteamento 1,0, efeitos 1,0, 0 violações de guardrail, duas execuções com decisões idênticas. B1.5 (item 24, mantém nota 2): o teste `TestClassificacaoTardia` confirma que a checagem de revisão do `editar` já descarta a escrita da classificação lenta (o PATCH A recebe 409 e o texto B é preservado); a classificação continua síncrona no PATCH.

## 5.3 Atualização E2, parte 1: modo local (15/12/2026)

B2.1 a B2.7 concluídos (veja `docs/PROGRESSO.md`); B2.8 pendente. Concluído antes: decisões 15 e 16 (`bordas/ambiente.py`, `EQ_PROVIDERS=fake`) e o Adendo D (D.1 a D.4, D.6 parcial; D.5 parcial). Suíte: veja `docs/PROGRESSO.md`. Em andamento: B2.1 a B2.8.

---

## 6. Backlog

O backlog completo, ordenado por dependência (E0 → E1 → E2 → E3/E4 → E5 → E6), com arquivos, tamanho (P/M/G) e teste de aceite por item, está em **`docs/BACKLOG.md`**. Ele inclui os adendos A, B e C, o "modo local para o frontend", o bloco **[FRONTEND]** e a lista "Decisões que dependem de mim".
