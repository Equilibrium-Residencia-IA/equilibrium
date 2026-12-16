# Backlog do Equilibrium

Gerado pela auditoria de 15/12/2026 (`docs/AUDITORIA_ARQUITETURA.md`). Os números `#` e `D` remetem a esse documento.

- **Tamanho:** P = até 1 dia · M = 2 a 4 dias · G = mais de 4 dias.
- **Ordem:** por dependência, E0 → E1 → E2 → E3/E4 → E5 → E6. Dentro de cada entrega, o que desbloqueia outros vem primeiro.
- **Convenção de teste:** "Aceite" é o teste (ou a verificação) que fecha o item. Mudança em teste, script ou dataset do `qa/` exige aviso prévio (§8 da spec).
- **Caminhos** relativos a `backend/src/equilibrium/`, salvo `tests/`, `scripts/`, `migrations/`, `qa/`, `web/` e `.github/`.

---

## Bloco [BACKEND]

### E0 · Linha de base e higiene de testes

| ID | Item | Arquivos | Tam. | Aceite |
|---|---|---|---|---|
| B0.1 | Isolar a suíte do Postgres de desenvolvimento (#43, D15). Usar banco/esquema efêmero por execução (`DATABASE_URL_TESTE`) e recusar rodar contra a base de dev. | `tests/_base.py` (novo), `tests/test_*_repo.py`, `tests/test_correcoes_bordas.py`, `bordas/db.py` | M | `unittest discover` verde duas vezes seguidas, mesmo com linhas antigas em `mensagens_outbox` na base de dev. |
| B0.2 | Corrigir `TestSegredoJwt` para não depender do `.env` (#43). Passar o segredo por parâmetro ou isolar `load_dotenv`. | `bordas/identidade.py:21`, `tests/test_correcoes_bordas.py:259-272` | P | O teste passa com e sem `JWT_SECRET` no `.env`. |
| B0.3 | Fixar dependências e registrar a linha de base (#43, D16). Lockfile ou `requirements.lock` com versões, e `docs/LINHA_DE_BASE.md` com comandos e resultados. | `backend/pyproject.toml`, `backend/requirements*.txt`, `docs/LINHA_DE_BASE.md` | P | Instalação limpa reproduz 227+ testes verdes. |
| B0.4 | Verificador de artefatos de QA por ID de cenário (§8): JSON truncado, ID duplicado e artefato ausente falham como erro de execução. | `qa/verificar_artefatos.py` (novo) | M | Teste com JSON truncado e código de saída 0 reprova. Guardrails comparados com a linha de base. |

### E1 · Núcleo do turno (ajustes)

| ID | Item | Arquivos | Tam. | Aceite |
|---|---|---|---|---|
| B1.1 | Status de escrita do modelo: `requer_esclarecimento` e `indisponivel` (#21). A ferramenta decide o status no ato, não em silêncio depois. | `agentes/anamnese_checkin/ferramentas.py:265-315`, `turno.py:316-347` | M | Teste: proposta ambígua devolve `requer_esclarecimento` ao modelo e zero efeitos. |
| B1.2 | Curadoria por assunto (#14). Equivalência de assunto além de texto idêntico, e seleção de contexto por relevância ao tema do turno. | `turno.py:242-246,377-378` | M | Teste: "minha irmã Clara me apoia" e "Clara, minha irmã, é quem me apoia" não duplicam. Perfil relevante entra antes do recente. |
| B1.3 | Ler só as últimas N mensagens (#17). | `postgres/chat.py`, `dominio/portas.py`, `turno.py:228-240` | P | Teste com 500 mensagens: uma consulta limitada. |
| B1.4 | Versões separadas de prompt, esquemas de ferramenta e políticas (#23). Alimenta o manifesto (B-Adendo B). | `agentes/anamnese_checkin/prompt.py`, `ferramentas.py`, `guardrails/config/*.json` | M | `versoes()` devolve as três versões e os testes as comparam. |
| B1.5 | Teste de descarte de classificação tardia por revisão (#24). Desacoplar a reclassificação do PATCH. | `api/rotas_momentos.py:115-136` | M | Teste: edição concorrente com resposta lenta do JEV não sobrescreve o texto novo. |

### E2 · API, contas e Chat

| ID | Item | Arquivos | Tam. | Aceite |
|---|---|---|---|---|
| B2.1 | **Contrato de erros completo** (#3, D1, D2). Handler de `RequestValidationError` e `HTTPException` (422 com `codigo/mensagem/request_id`), 503 por dependência, 429 genérico. Unificar `request_id` (middleware = contexto = erro). | `api/erros.py`, `api/deps.py:25`, `api/middleware.py`, `bordas/identidade.py:71` | M | Teste: 422, 404, 405, `Idempotency-Key` ausente e Chroma fora respondem no formato da spec. O `request_id` do corpo é igual ao dos logs. |
| B2.2 | **Provedor de identidade** (#2). Decidir o provedor. Entregar login/refresh/revogação com `emissor_identidade`. Manter o JWT HS256 só em dev. | `bordas/identidade.py`, `api/rotas_auth.py` (novo), `migrations/0006_sessoes.sql` | G | Teste de duas contas, expiração e revogação; token revogado → 401. |
| B2.3 | **Paginação por cursor** em Momentos, memórias e relatórios (#1, D6). O cursor de Momentos vem de `(data_do_registro, id)`. | `bordas/chroma/momentos.py:147-171`, `dominio/portas.py`, `api/rotas_momentos.py`, `rotas_perfil.py`, `rotas_relatorios.py`, `postgres/perfil.py`, `relatorios.py` | M | Teste: 250 itens em páginas estáveis, sem repetição nem omissão sob inserção. |
| B2.4 | Idempotência: recuperar turno abandonado com a mesma chave (#5, D8). Reconciliar ou marcar `turno_falhou` quando passa da janela. Código `chave_idempotencia_em_conflito` também no relatório. | `postgres/chat.py:157-163,193-199`, `api/rotas.py:254-265`, `rotas_relatorios.py`, `postgres/relatorios.py:68-76` | M | Teste: queda no meio do turno, reenvio com a mesma chave → recibo final ou `turno_falhou`, nunca 409 eterno. |
| B2.5 | `/ready` por função, com Chroma (#38). `/ready` dividido em chat e relatórios. | `api/rotas_saude.py` | P | Broker fora → chat `ok`, relatórios `degradado`. |
| B2.6 | Trava de edição concorrente no Chroma (#6). Lock por `(diario_id, momento_id)` via `pg_advisory_xact_lock`. | `api/rotas_momentos.py:148-172`, `postgres/acoes.py` | M | Teste concorrente: duas edições com a mesma revisão → uma 200 e uma 409. |
| B2.7 | Fuso: sem fuso válido, data de registro UTC e relativas sem resolução (#16, D7). | `postgres/chat.py:31-37`, `turno.py:252` | P | Teste: conta sem fuso, "ontem" → `data_do_acontecimento: null`. |
| B2.8 | IDs públicos opacos com prefixo de tipo (#1). Decisão de produto (ver "Decisões"). | `api/*` | M | OpenAPI documenta formato e testes de conversão. |

### E3 · Perfil e Momentos

| ID | Item | Arquivos | Tam. | Aceite |
|---|---|---|---|---|
| B3.1 | Arquivar e restaurar memória pela API (#14, D9). `PATCH /v1/perfil/memorias/{id}` com `estado`, ou ações dedicadas, com revisão. | `api/rotas_perfil.py:67-130`, `postgres/perfil.py`, `dominio/portas.py` | M | Teste: arquivada sai do contexto automático e pode ser restaurada. Onboarding antigo não a reativa. |
| B3.2 | Visibilidade de ações incertas na busca semântica (#11). | `bordas/chroma/momentos.py:226-252`, `postgres/acoes.py` | M | Teste: Momento com ação `incerto` não aparece em `buscar_momentos`. |
| B3.3 | Reconciliador em segundo plano para ações `incerto` de edição/exclusão (#12). | `agentes/anamnese_checkin/turno.py:114-139`, `bordas/postgres/acoes.py`, `scripts/worker.py` | M | Teste: falha depois de escrever no Chroma → ação vira `confirmado` e o Momento volta ao relatório. |
| B3.4 | Gravar modelo, dimensão e métrica por coleção (#11). Falhar ao abrir com modelo diferente. | `integracoes/armazenamento.py:21-43` | P | Teste: abrir coleção com outro modelo → erro explícito. |
| B3.5 | Busca limitada por `n_results` configurável (#11, D12). | `bordas/chroma/momentos.py:239-246` | P | Teste: não pede a coleção inteira. |
| B3.6 | Definir e publicar o questionário de onboarding (§1; depende do produto). | `migrations/0006_*`, `scripts/publicar_formulario.py` (novo) | M | `GET /v1/perfil/onboarding` devolve a versão publicada; testes existentes continuam verdes. |
| B3.7 | CHECKs de domínio e FK composta mensagem↔conversa (#8). | `migrations/0007_restricoes.sql` | P | Teste: inserir turno de outra conversa falha. |
| B3.8 | Migrações reversíveis (#9). Adotar Alembic/yoyo ou convenção `up/down` com checksum. | `scripts/migrar.py`, `migrations/` | M | Aplicar, reverter e reaplicar 0001–N num banco vazio. |

### E4 · RAG

| ID | Item | Arquivos | Tam. | Aceite |
|---|---|---|---|---|
| B4.1 | Mover o ponteiro de índice para a tabela `indices_referencia` (#7, D11). | `integracoes/referencias.py:169-200`, `migrations/0008_indices_referencia.sql` | M | Teste: ativar, reverter e consultar sem arquivo local. |
| B4.2 | Chroma como serviço (HTTP) na rede interna (D11). | `bordas/chroma/momentos.py`, `integracoes/armazenamento.py`, `integracoes/referencias.py:301-302` | M | Mesmos testes com `chromadb.HttpClient` num contêiner. |

### E5 · Relatórios assíncronos

| ID | Item | Arquivos | Tam. | Aceite |
|---|---|---|---|---|
| B5.1 | **Reconciliação completa** (#27, D10). Republicar `pendente` sem mensagem viva, usando `proxima_tentativa`, e limitar republicações. | `bordas/broker/reconciliador.py`, `postgres/relatorios.py:161-189` | M | Teste REQ-08: fila perdida depois de `enviada` → o job conclui. |
| B5.2 | **Backoff e tentativas** da outbox e do job (#27, #28). Falha transitória com espera crescente e teto; só a permanente vira `falhou`. | `postgres/relatorios.py`, `bordas/broker/worker.py:41-94`, `scripts/worker.py` | M | Teste: 2 falhas transitórias e sucesso → `concluido`; teto excedido → `falhou`. |
| B5.3 | **Renovação do prazo** da tentativa e reentrega com atraso (#28, D14). Heartbeat; ack só se o commit ocorreu; `nack` com atraso se há tentativa vigente. | `broker/worker.py`, `broker/rabbitmq.py:262-280`, `postgres/relatorios.py:24,191-259` | G | Teste: job de 90 s não gera duas execuções; concessão perdida não confirma. |
| B5.4 | Resultado único por job (#28, D4). Trocar o upsert por `INSERT` e recusar o segundo. | `postgres/relatorios.py:223-248` | P | Teste: segunda conclusão com token antigo → `Conflito`; uma linha em `relatorios`. |
| B5.5 | Paginação estável da projeção do worker (#29). | `bordas/chroma/momentos.py:254-278`, `broker/worker.py:111-122` | M | Teste: edição entre páginas descarta as contagens e relê. |
| B5.6 | Ligar a síntese opcional e validá-la (#30). `gerar_observacoes` no `scripts/worker.py`, política `A2_observacoes`, fallback só com contagens. | `scripts/worker.py:77`, `agentes/analise/*`, `broker/worker.py:125-138` | M | Teste: síntese rejeitada → relatório com contagens e `estado_sintese=indisponivel`. |
| B5.7 | Resposta pública do relatório (#31, D3). Remover `job_id`/`diario_id`, incluir `codigo_erro` sanitizado e limite de intervalo configurável. | `api/rotas_relatorios.py`, `dominio/tipos.py` | P | Teste: JSON público sem `job_id`; `falhou` traz código. |
| B5.8 | Propagar `request_id`/`trace_id` até o job (#52). Gravar `correlacao` e restaurar no worker, com `attempt_id` por tentativa. | `postgres/relatorios.py:93,109-118`, `broker/worker.py`, `bordas/logs.py` | M | Teste: logs do worker trazem o `request_id` do POST original. |

### E6 · Homologação e lançamento

| ID | Item | Arquivos | Tam. | Aceite |
|---|---|---|---|---|
| B6.1 | **Dockerfile** único para API, publicador e worker (#39). | `backend/Dockerfile`, `.dockerignore` | M | Imagem sobe `uvicorn` e `scripts/worker.py` sem `.env` na imagem. |
| B6.2 | **Compose para Dokploy** (#39). API, publicador, worker, Postgres, Chroma, RabbitMQ; só a API exposta; volumes nomeados; migração antes do deploy; versões de imagem fixadas. | `deploy/docker-compose.dokploy.yml`, `deploy/README.md` | G | `compose up` em máquina limpa: `/ready` verde e nenhuma porta de banco publicada. |
| B6.3 | **CI** (#45, §12). Instalar em ambiente limpo, `compileall`, `unittest`, `validar_dataset`, guardrails, verificador de artefatos e OpenAPI. Artefatos publicados fora de `qa/*/04_Evidencias`. | `.github/workflows/ci.yml` | M | PR vermelho com teste quebrado. Artefatos anexados. |
| B6.4 | **Exportação e exclusão de conta** (#34). `POST /v1/me/exportacoes`, `DELETE /v1/me` em etapas, bloqueio antes da purga, registro mínimo de exclusão fora dos backups. | `api/rotas_conta.py` (novo), `bordas/postgres/conta.py`, `bordas/chroma/momentos.py`, `migrations/0009_exclusoes.sql` | G | Teste: exclusão remove Postgres e Chroma; token antigo → 401. Retomada de purga parcial. |
| B6.5 | **Auditoria de dados** (#37). Tabela própria para criar/editar/excluir/desfazer/exportar, inclusive edição direta de Perfil. | `migrations/0010_auditoria.sql`, `bordas/postgres/auditoria.py` | M | Teste: cada operação gera um evento sem conteúdo pessoal. |
| B6.6 | **Logs JSON em todo o backend** (#36, #54). Lista permitida por evento; remover `logging` de texto livre; `exception` sem traceback com conteúdo. | `bordas/logs.py`, `agentes/anamnese_checkin/turno.py:109`, `assistente.py:421,429`, `api/rotas_apoio.py:119`, `api/erros.py:55` | M | Teste de sentinela (ver B-Adendo B). |
| B6.7 | **Backup e restauração coordenados** (#40, REQ-11). Manifesto de revisões, pausa de mutações, restauração em rede isolada, reaplicar exclusões. | `scripts/backup.py`, `scripts/restaurar.py`, `docs/RESTAURACAO.md` | G | Ensaio: restaurar backup anterior a uma exclusão → conta continua bloqueada e contas não se misturam. |
| B6.8 | Smoke pós-deploy (§12.5). | `scripts/smoke.py` | M | Turno fictício, recuperar Momento e relatório até `concluido` com o `request_id` rastreado nos logs. |
| B6.9 | Limites configuráveis publicados (§3): tamanho de mensagem, página e intervalo. | `config.py`, `api/rotas*.py` | P | Teste: excesso → 422 no formato da spec. |

### Adendo A · Concluir o check-in apaga a conversa (REQ-12)

| ID | Item | Arquivos | Tam. | Aceite |
|---|---|---|---|---|
| A.1 | `POST /v1/chats/{id}/concluir` com `Idempotency-Key` e confirmação explícita. Apaga mensagens, conteúdo dos recibos e checkpoints; mantém Momentos, memórias e relatórios. | `api/rotas.py`, `bordas/postgres/chat.py`, `dominio/portas.py` | M | Teste: após concluir, `GET mensagens` → 404, `recibo` sem texto, Momentos e Perfil intactos. |
| A.2 | Esvaziar o recibo mantendo só o necessário à idempotência (decisão sobre janela de retry). | `migrations/0011_conclusao.sql`, `postgres/chat.py:226-271` | M | Teste: reenvio da conclusão com a mesma chave devolve o mesmo resultado sem conteúdo. |
| A.3 | Substituição também apaga o chat anterior (D5, REQ-03). Reaproveitar o mesmo caminho de purga. | `postgres/chat.py:105-132` | M | Teste: `POST /v1/chat/ativo` com confirmação elimina mensagens e conteúdo dos recibos da conversa antiga. |
| A.4 | Política de checkpoints. Hoje não existem; documentar e testar que continuam inexistentes, ou apagar se `PostgresSaver` for adotado. | `agentes/anamnese_checkin/assistente.py:434-450` | P | Teste: grep/asserção de que `create_agent` roda sem checkpointer. |
| A.5 | Efeitos já confirmados continuam desfazíveis após concluir? Ver "Decisões". | `api/rotas_acoes.py` | P | Conforme decisão. |

### Adendo B · Rastreabilidade e reprodutibilidade (REQ-13)

| ID | Item | Arquivos | Tam. | Aceite |
|---|---|---|---|---|
| B.1 | **Manifesto de execução** por turno e por job (#51): versão de prompt, esquemas e políticas, modelo/provedor/parâmetros, embedding e índice, commit. Sem conteúdo. | `migrations/0012_manifesto.sql`, `bordas/manifesto.py` (novo), `turno.py`, `broker/worker.py` | M | Teste: o turno e o job gravam manifesto completo, sem texto. |
| B.2 | **OpenTelemetry** (#52). Spans por fase do turno e do job, propagação pela outbox, atributos permitidos. | `bordas/telemetria.py` (novo), `api/middleware.py`, `turno.py`, `broker/worker.py`, `pyproject.toml` | G | Teste com exportador em memória: spans na ordem das fases e atributos só da lista. |
| B.3 | **Runner de avaliação reproduzível** (#53). Cenários da §4 com modelos falsos determinísticos, baseline versionado, relatório por execução e gate no CI. | `qa/turno/` (novo), `tests/test_cenarios.py`, `.github/workflows/ci.yml` | G | Mudança de prompt que altera um cenário reprova o gate. |
| B.4 | **Reprodução de incidente só com metadados**. Reexecutar um turno a partir do manifesto e das entradas sintéticas. | `scripts/reproduzir.py` | M | Dado um manifesto, reproduz a rota sem acessar texto real. |
| B.5 | **Teste de strings sentinela** (#54, REQ-09). Texto, argumentos de ferramenta e coordenadas sentinela não aparecem em logs, spans, manifestos nem no broker. | `tests/test_sentinela.py` (novo) | M | Falha se qualquer sentinela surgir em stdout, logs, spans ou payload. |

### Adendo C · Desidentificação (REQ-14)

| ID | Item | Arquivos | Tam. | Aceite |
|---|---|---|---|---|
| C.1 | **Matriz de política por destino** (#56). Groq conversa, JEV triagem, JEV classificação, Groq síntese, Places e logs: o que passa, mascarado ou bloqueado, e o que fazer em falha. | `privacidade/politica.py` (novo), `bordas/provedores.py`, `docs/POLITICA_DESTINOS.md` | M | Teste: cada destino aplica a política declarada. Destino sem política não envia. |
| C.2 | Aplicar a política à triagem JEV, à síntese e aos resultados de ferramentas (#32, #56). Tratar também `content` em lista. | `jev/adaptadores.py:23-41`, `assistente.py:381-393`, `broker/worker.py:125-138` | M | Teste de requisição capturada por destino: nenhum identificador sintético sai. |
| C.3 | **Corpus sintético pt-BR com identificadores rotulados** e medição de recall e precisão por tipo (#59). | `qa/privacidade/02_Dataset/*.csv`, `qa/privacidade/03_Scripts/medir_identificadores.py` | G | Relatório por tipo (CPF, telefone, e-mail, endereço, pessoa, local) com meta mínima definida. |
| C.4 | **Regressão da triagem com e sem minimização** (#59). Os cenários do `qa/jev` nos dois modos; nenhuma decisão de risco piora. | `qa/jev/03_Scripts/` (script novo; os existentes ficam intactos) | M | Zero decisões de alerta perdidas no dataset JEV com o filtro ligado. |
| C.5 | Ligar a minimização por padrão em homologação e produção, depois do C.3 e C.4 (#32). | `api/app.py:120`, `jev/adaptadores.py:77-84` | P | Teste: `AMBIENTE=producao` sem a flag inicia com minimização ativa. |
| C.6 | Reforçar a detecção: nomes em minúsculas, datas de nascimento, apelidos e contexto de terceiros. | `privacidade/identificadores.py` | M | Casos novos do corpus C.3 sobem o recall do tipo. |

### Adendo D · Modo local para o frontend

| ID | Item | Arquivos | Tam. | Aceite |
|---|---|---|---|---|
| D.1 | **Provedores falsos por variável de ambiente** (#47): `PROVEDORES=falsos` liga LLM roteirizado, JEV e Places falsos (os de `dominio/fakes.py` e `modelo_falso.py`), sem chaves. Proibido fora de `AMBIENTE=dev`. | `api/app.py:74-126`, `agentes/anamnese_checkin/modelo_falso.py`, `dominio/fakes.py`, `jev/adaptadores.py`, `integracoes/apoio_proximo.py` | M | `PROVEDORES=falsos` completa um turno com Momento e efeito sem rede. Em produção, recusa subir. |
| D.2 | **Seed de 2 contas com dados sintéticos** (#48): Momentos, memórias, um relatório e um chat. | `scripts/semear.py` | P | Rodar duas vezes não duplica. Cada conta vê só o seu. |
| D.3 | **Token de DEV na API** (#48), só com `AMBIENTE=dev` e fora do OpenAPI (hoje só no `prototipo.py:109`). | `api/rotas_dev.py` (novo), `api/app.py` | P | Em `AMBIENTE=producao` a rota não existe (404). |
| D.4 | **CORS** para `http://localhost:5173` (#48), configurável por `CORS_ORIGENS`. | `api/app.py` | P | Pré-voo `OPTIONS` de `localhost:5173` responde `access-control-allow-origin`. Outra origem, não. |
| D.5 | **OpenAPI acessível** em `/openapi.json` com exemplos (#48, §12.1). | `api/app.py`, `api/rotas*.py` | M | Teste: o esquema contém todas as rotas da §3 e exemplos de erro. |
| D.6 | **Subir com um comando** (#46): `docker compose up` com API, worker, Postgres, Chroma e RabbitMQ e migração e seed automáticos. | `docker-compose.dev.yml`, `Makefile` ou `scripts/dev.ps1` | M | Máquina limpa: um comando e `http://localhost:8000/docs` responde com as duas contas. |
| D.7 | Rotas do protótipo hoje só em `prototipo.py` viram API: aceite de termos e busca de apoio sem turno de risco (`/dev/apoio-proximo`). Só se o produto aprovar (ver "Decisões"). | `scripts/prototipo.py`, `api/*` | M | Conforme decisão. |

---

## Bloco [FRONTEND]

O que o protótipo web precisa e hoje não existe. O `web/` atual (JS puro, 679 linhas, **não rastreado**) serve de referência de fluxo, não de base de código se a decisão for Vue.

| ID | Item | Situação hoje | Tam. | Aceite |
|---|---|---|---|---|
| F.1 | **Projeto Vue** (Vite) em `localhost:5173`, com roteador, estado e cliente tipado a partir de `/openapi.json`. | Inexistente. `web/` é HTML/JS puro. | M | `npm run dev` abre em 5173 e chama a API local com CORS. |
| F.2 | **Cliente HTTP** com `Idempotency-Key` por turno, reenvio seguro, tratamento de 401/404/409/422/429/503 e `request_id` exibido em erros. | Existe em `web/app.js` (JS puro). | M | Teste de componente: 409 `turno_em_processamento` reenvia com a mesma chave. |
| F.3 | **Login de DEV** com as contas `dev-1` e `dev-2` (`/dev/token`). | Existe só no protótipo. | P | Alternar entre as contas mostra dados isolados. |
| F.4 | **Telas do check-in**: início, conversa, Momento salvo com desfazer, erro, nova conversa com confirmação e **conclusão** (Adendo A). | Parcial em `web/app.js`; conclusão não existe. | G | Fluxo completo com provedores falsos: registrar → ver efeito → desfazer → concluir. |
| F.5 | **Alerta e apoio**: orientação (CVV, SAMU), oferta de busca, localização, lista de unidades e os 4 estados. | Parcial; usa `/dev/apoio-proximo`. | M | Os quatro estados renderizam e nenhuma coordenada vai ao `localStorage`. |
| F.6 | **Onboarding/anamnese** a partir de `GET/PUT /v1/perfil/onboarding`, com revisão e 409. | Existe com formulário provisório. | M | Reenviar não duplica. 409 mostra o conflito. |
| F.7 | **Momentos**: lista paginada, filtros, edição com revisão e exclusão. | Parcial. | M | Cursor navegável e 409 em edição concorrente. |
| F.8 | **Memórias do Perfil**: listar, editar, **arquivar/restaurar** (B3.1), excluir. | Sem arquivar/restaurar (não há API). | M | Arquivada some do contexto e volta ao restaurar. |
| F.9 | **Relatórios**: pedir período, acompanhar `pendente → processando → concluido/falhou` e mostrar cobertura e síntese. | Existe sem erro de `falhou` (API não o devolve). | M | Mostra `falhou` com código sanitizado e síntese indisponível. |
| F.10 | **Conta**: exportação e exclusão (B6.4). | Inexistente. | M | Exclusão encerra a sessão e bloqueia o login. |
| F.11 | **Acessibilidade e tema** das telas do Figma. O mockup `docs/design/telas.webp` não está no repositório. | Parcial. | M | Navegação por teclado e contraste revisados. |
| F.12 | **Banner de ambiente** ("provedores falsos") para evitar confusão com dados reais. | Inexistente. | P | Visível sempre que `PROVEDORES=falsos`. |
| F.13 | **Testes do cliente** (Vitest/Playwright) contra a API com provedores falsos. | Inexistente. | M | Cenários da §4 reproduzidos pela interface. |

---

## Decisões que dependem de mim

Pontos que a auditoria achou ambíguos ou em aberto e que mudam o que os próximos prompts implementam.

1. **Provedor de identidade e sessão** (B2.2). Qual será? Enquanto não houver, o login real não existe e o token de DEV é a única entrada.
2. **Vue vs. o `web/` atual em JS puro.** O Adendo D pede Vue. O `web/` está não rastreado: reaproveitar, migrar ou descartar? O Prompt 3 depende disso.
3. **Onde mora o Chroma em produção:** serviço HTTP na rede interna (spec §7) ou `PersistentClient` local em volume compartilhado? Muda B4.2 e B6.2.
4. **Ferramenta de migração** (B3.8): manter SQL puro + script próprio, ou adotar Alembic/yoyo? A spec deixa em aberto, mas exige reversibilidade.
5. **Adendo A, exatamente o que se apaga ao concluir:**
   - A janela de retry da idempotência é preservada?
   - Os efeitos já confirmados continuam **desfazíveis** depois de concluir? (`acoes_dominio.payload` guarda texto de memória anterior e resumo do efeito.)
   - Substituir o chat deve apagar do mesmo jeito (A.3)? A spec do PDF diz que sim.
6. **Minimização ligada por padrão?** Hoje vem desligada. A spec liga a triagem só depois da regressão (C.4). Podemos ativá-la em homologação antes disso, só para Groq e classificação?
7. **Meta mínima de recall/precisão** por tipo de identificador (C.3). Sem número, o gate não reprova nada.
8. **IDs públicos com prefixo** (B2.8): a spec usa `trn_123`, `act_123`, `mom_123`. Hoje são UUIDs crus. O cliente já depende do formato?
9. **Janelas e limites** (§3 exige publicá-los): desfazer (hoje 24 h), apoio próximo (15 min e 5 buscas por 10 min), tamanho de mensagem, página e intervalo de relatório.
10. **Rotas só do protótipo** (D.7): aceite de termos guardado no backend e busca de apoio sem turno de risco. O produto quer isso na API, ou ficam só em dev?
11. **Dependências sem versão** (B0.3): congelar tudo agora ou só o que o CI exige?
12. **Mockup** `docs/design/telas.webp`: onde está? Não existe no repositório.
13. **Base de desenvolvimento compartilhada:** posso criar um banco de testes separado (B0.1)? Hoje a suíte limpa e popula a mesma base que você usa.
14. **Os dois testes vermelhos:** corrijo no E0 (B0.1 e B0.2) ou prefere que fiquem como evidência até lá?
