# Progresso da execução do backend (Prompt 2)

Releia este arquivo ao começar cada sessão. Fonte: `docs/BACKLOG.md`. Auditoria: `docs/AUDITORIA_ARQUITETURA.md`.

## E0 · Linha de base — CONCLUÍDA (15/12/2026)

| Item | Resultado | Evidência |
|---|---|---|
| B0.1 Isolar a suíte da base de dev | Feito | `backend/scripts/testar.py`, `backend/tests/test_isolamento_testes.py` |
| B0.2 Teste do JWT dependente do `.env` | Feito, sem editar o teste: removido o `load_dotenv()` redundante de `bordas/identidade.py` | `TestSegredoJwt` passa com o `.env` presente |
| B0.3 Lock e linha de base | Feito, **com hashes** (decisão 11) | `backend/requirements.lock`, `docs/LINHA_DE_BASE.md` |
| B0.4 Verificador de artefatos de QA | Feito | `qa/verificar_artefatos.py`, `backend/tests/test_verificar_artefatos.py` (8 testes) |
| Adendos registrados | Feito | `docs/ADENDO_SPEC.md` |

Suíte: 231 testes OK no banco efêmero; 239 no `unittest discover` puro com 1 falha ambiental restante (linhas antigas da outbox na base de dev).

Nenhum teste, script, dataset ou rótulo de QA existente foi alterado.

## E1 · Núcleo do turno — CONCLUÍDA (15/12/2026)

| Item | Resultado | Evidência |
|---|---|---|
| B1.1 Status de escrita | Feito: `sem_alteracao`, `requer_esclarecimento`, `indisponivel` decididos pela ferramenta | `ferramentas.py`, `test_e1_turno.py` `TestStatusDeEscrita` |
| B1.2 Curadoria por assunto | Feito (heurística de palavras de conteúdo; limiares a calibrar) | `curadoria.py`, `TestCuradoria`, `TestContextoDoPerfil` |
| B1.3 Últimas N mensagens | Feito: `ChatRepo.ultimas_mensagens`, uma consulta limitada | `TestHistoricoLimitado`, `TestUltimasMensagensPostgres` |
| B1.4 Versões de prompt/ferramentas/políticas | Feito | `rastreabilidade/versoes.py`, `test_rastreabilidade.py` |
| B1.5 Classificação tardia | Coberta por teste; **sem mudança de código** (a checagem de revisão já descarta) | `TestClassificacaoTardia` |
| Manifesto (2.B camada 1) | Feito: `manifest_hash` em `turnos` e `jobs_relatorio`, registro deduplicado (migração `0006_manifestos.sql`) | `rastreabilidade/manifesto.py`, `bordas/postgres/manifestos.py`, `test_manifesto_persistido.py` |
| Runner fake (2.B camada 4) | Feito: 14 cenários, baseline, gate | `evals/run.py`, `test_evals.py` |
| Modo local (2.D) | **Não iniciado**; vai para a E2 | — |

Suíte: 272 testes OK no banco efêmero; `compileall` OK; runner fake com 14 cenários e gate em 0. Nenhum teste, script ou dataset de QA existente foi alterado.

## E2 · API, contas e Chat — EM ANDAMENTO (15/12/2026)

**Parte 1, modo local (Adendo D): concluída.** **Parte 2: B2.1, B2.3, B2.4, B2.5, B2.6 e B2.7 concluídos; B2.8 e D.5 concluídos; B2.2 adiado (decisão 1). E2 concluída.**

| Item | Resultado | Evidência |
|---|---|---|
| Decisão 15, ambiente | Feito: `ENVIRONMENT` novo, `AMBIENTE` alias, `dev`≡`local`, ausente/desconhecido = produção | `bordas/ambiente.py`, `test_ambiente.py` |
| Decisão 16, provedores falsos | Feito: `EQ_PROVIDERS=fake`, recusa fora de `local`, não lê chaves | `bordas/provedores.py`, `modo_local/provedores_falsos.py`, `test_modo_local.py` |
| D.2 Seed de 2 contas | Feito: 4 Momentos, 3 memórias, chat e relatório por conta; idempotente | `modo_local/semente.py`, `scripts/semear.py`, `test_semente.py` |
| D.3 Token de DEV | Feito, fora do OpenAPI, só em `local` | `api/rotas_dev.py` |
| D.4 CORS | Feito para `localhost:5173`, só em `local` | `test_modo_local.py` |
| D.5 OpenAPI | Parcial: acessível e com as rotas; **faltam exemplos** de corpo e de erro | `test_app_local_ponta_a_ponta.py` |
| D.6 Um comando | Feito sem contêiner da API (venv): `backend/scripts/dev.ps1` | validado contra banco efêmero |
| Ganchos de falha | Feito: 8 ganchos por `X-Debug-Simulate`; `broker_lento` faz a outbox respeitar `proxima_tentativa` | `modo_local/simulacao.py`, `test_gancho_broker.py` |
| Cabeçalhos de depuração | Feito: `X-Debug-Trace-Id`, `X-Debug-Manifest-Hash` | `api/rotas_dev.py` |
| `docs/API_LOCAL.md` | Feito | `docs/API_LOCAL.md` |
| B2.2 Provedor de identidade | **Adiado** (decisão 1) | — |
| B2.1 Contrato de erros | Feito: 401/404/405/409/422/429/503, `X-Request-Id` único (corpo = cabeçalho = logs), sem eco de entrada nem de exceção | `api/erros.py`, `test_erros_contrato.py` |
| B2.3 Paginação por cursor | Feito: Momentos, memórias, relatórios; padrão 20, máx. 100 | `dominio/paginacao.py`, `test_paginacao.py` |
| B2.4 Turno abandonado | Feito: reconciliação e `turno_falhou` estável; conflito de chave no relatório | `postgres/chat.py`, `turno.py`, `test_idempotencia_abandonada.py` |
| B2.5 `/ready` por função | Feito (`/ready` geral mantido) | `api/rotas_saude.py`, `test_saude_funcoes.py` |
| B2.6 Trava de edição | Feito: `pg_advisory_xact_lock` por Momento (edição, exclusão e desfazer) | `postgres/acoes.py`, `test_trava_edicao.py` |
| B2.7 Fuso | Feito: migração `0007`; sem fuso válido, "ontem" não resolve | `test_fuso.py` |
| B2.8 IDs com prefixo | Feito: conversão só na borda HTTP (`api/ids.py`); OpenAPI descreve o formato | `test_ids_publicos.py` |
| D.5 OpenAPI | Feito: esquema `Erro` com exemplo e status por operação; cobertura das rotas da §3 | `api/openapi.py`, `test_openapi.py` |

Suíte: **356 testes OK** no banco efêmero; `compileall` OK; runner fake em 0.
`web/` só usa `crypto.randomUUID()` para `Idempotency-Key` e trata IDs do servidor como opacos: **não depende do formato** (decisão 8).

## Decisões tomadas

- Lock com hashes via `uv pip compile` (uv instalado num venv fora do projeto; `pip freeze` quebra com acento no caminho). Específico de Windows/3.13; o lock Linux sai com o Dockerfile.
- Banco de testes separado (decisão 13): `testar.py` cria um banco efêmero por execução, em vez de um `equilibrium_test` fixo.
- Regra de `docs/DECISOES.md`: nenhum commit sem pedido do dono. Os arquivos da E0 estão no working tree/staged, sem commit.
- Gate do runner: códigos 0/1/2/3; o hash de comportamento exclui commit, pacote, lock e flags (mudam a cada build). Baseline em `evals/baselines/turno.json`.
- A curadoria usa só palavras de conteúdo (sem modelo). Sinônimos não são equivalentes ainda.
- O rótulo `environment` dos logs continua `dev` por padrão (`test_logs.py` o exige), mas só informa: o gate usa `resolvido()`/`e_local()`.
- Sem `JWT_SECRET`, a API só sobe com `ENVIRONMENT=local` explícito (fail-closed); em CI sem `.env`, defina `JWT_SECRET` ou `ENVIRONMENT=local`.
- O runner isolado é um script novo, para não editar os testes existentes (§8).

## Pendências e decisões que dependem do usuário

Ver o final de `docs/ADENDO_SPEC.md` ("Divergências de nome entre o Prompt 2 e o repositório") e as perguntas feitas ao fim da E0.

## Próxima entrega

Segunda parte da E2: B2.1 (erros), B2.5 (`/ready`), B2.7 (fuso), B2.3 (paginação), B2.4 (idempotência abandonada), B2.6 (trava no Chroma), B2.8 (IDs com prefixo). Pendências herdadas da E1: curadoria calibrável, arquivar/restaurar memória, `manifest_hash` na resposta (2.D).

## Avisos de edição de testes existentes (E2)

Autorizados pelo dono durante a E2:
- `test_api.py:99`, `test_api_momentos.py:145`, `test_api_perfil.py:136`: a asserção de `request_id` passou de "igual ao do resolvedor de identidade" para "igual ao cabeçalho `X-Request-Id`" (B2.1).
- `test_api_momentos.py:33`: o fake de `listar` ganhou `limite=None` na assinatura (B2.3).
- `test_turno_assistente.py` (2 testes de desfazer): o ID devolvido pela API passa por `ids.interno(...)` antes de consultar o fake (B2.8, autorizado).

## E3 · Perfil e Momentos (concluída; B3.6 sem validação clínica)

| Item | Estado | Evidência |
|---|---|---|
| B3.1 arquivar/restaurar memória | Feito: `PATCH` com `estado`, revisão, 409 em chave ativa duplicada | `test_arquivar_memoria.py` |
| B3.2 ação incerta fora da busca | Feito: `pendente`/`incerto` somem de `buscar_momentos` | `test_busca_momentos.py` |
| B3.3 reconciliador de ações | Feito: `ReconciliadorAcoes` + thread no worker (testes com fakes e consulta Postgres; falta ponta a ponta com Chroma real) | `test_reconciliador_acoes.py` |
| B3.4 coleção com modelo/dim/métrica | Feito: `abrir_colecao_fixada`; falha explícita com outro modelo | `test_colecao_fixada.py` |
| B3.5 busca limitada | Feito: `BUSCA_N_RESULTADOS` (padrão 20) | `test_busca_momentos.py` |
| B3.6 questionário de onboarding | Feito: `anamnese-v1` (8 campos), migração `0009`, `publicar_formulario.py`, flag do sono, doc `ONBOARDING_QUESTIONARIO.md`; **sem validação clínica**; frontend em `PROTOTIPO_LACUNAS.md` | `test_onboarding_v1.py` |
| Roteiro do check-in (5 etapas) + `anamnese-v2` | Feito: `roteiro.py` (perguntas e ordem do backend, personalizadas pelo Perfil), flag `EQ_ROTEIRO`, questionário v2 com as 4 áreas novas; **sem validação clínica**; doc `ROTEIRO_CHECKIN.md` | `test_roteiro.py`, `test_onboarding_v2.py` |
| B3.7 CHECKs e FK composta | Feito: migração `0008` | `test_restricoes_dominio.py` |
| B3.8 migrações reversíveis | Feito: runner próprio com `.down.sql` e checksum (escolha do dono) | `test_migracoes_reversiveis.py` |

Suíte: **430 testes OK** no banco efêmero.

Decisões do dono sobre a lista de pessoas (pergunta 5): item ausente de um novo envio é **preservado**; o mesmo item é identificado pelo **nome normalizado**. Divergência avisada: as opções da pergunta 7 seguem as categorias de Momento do código (`relacoes`, `corpo_saude`, `rotina_lazer`, `outro`), não os valores do pedido.

## Adendo A · Concluir o check-in apaga a conversa (REQ-12)

| Item | Estado | Evidência |
|---|---|---|
| A.1 `POST /v1/chats/{id}/concluir` | Feito: confirmação, `Idempotency-Key`, 200/404/409/422/503 | `test_concluir_checkin.py` |
| A.2 recibo esvaziado | Feito: ficam id, estado, código, chave e hash; payload de reconciliação das ações descartado | idem |
| A.3 substituição apaga igual | Feito, **com uma diferença**: não espera turno em andamento (a §3 exige o turno tardio não gravar) | idem + `test_correcoes_bordas.py` |
| A.4 checkpoints | Documentado e testado: o agente roda sem checkpointer | `TestCheckpoints` |
| A.5 Desfazer após concluir | Feito (decisão 5b): vale na janela de 24 h; o payload da ação é apagado quando a janela vence (`limpar_payloads_vencidos`, rodado pelo worker) | idem |
| Índice de exclusões e restauração | `exclusoes_conversa` (migração `0010`) e `scripts/reaplicar_exclusoes.py` | `TestBackupERestauracao` |

Suíte: **454 testes OK** no banco efêmero (inclui os 25 do `test_concluir_checkin.py`).

## E4 · RAG

| Item | Estado | Evidência |
|---|---|---|
| B4.1 ponteiro em `indices_referencia` | Feito: migração `0011`, `PonteiroPostgres` (ativar/reverter transacionais), padrão no `IndiceReferencias`, na avaliação e na CLI | `test_ponteiro_referencias.py` (7) |
| B4.2 Chroma como serviço HTTP | Feito no código: `criar_cliente` (`CHROMA_HOST/PORT/SSL/TOKEN`), produção sem host falha fechada, três pontos de uso migrados. **Falta:** rodar contra um contêiner real (E6) | `test_cliente_chroma.py` (6) |

Suíte: **467 testes OK** no banco efêmero. Na base de dev: `python backend/scripts/migrar.py` (0010 e 0011) e depois `python -m equilibrium.integracoes.referencias construir` para gravar o ponteiro no banco (o arquivo antigo deixa de ser lido).

## E5 · Relatórios assíncronos

| Item | Estado | Evidência |
|---|---|---|
| B5.1 reconciliação completa | Feito: republica concessão vencida, job adiado e fila perdida; teto de 5 republicações | `test_relatorios_e5.py` |
| B5.2 backoff e tentativas | Feito: outbox 5 s·2ⁿ (teto 600 s, abandona em 20); job com falha transitória adia (teto 5); permanente falha na hora | idem |
| B5.3 renovação do prazo e reentrega | Feito: heartbeat (`LEASE/3`), desfechos (`concluido/falhou/adiado/perdido/vigente/terminal`); consumidor só confirma após o desfecho e devolve `vigente` com atraso | idem + `test_consumidor_rabbit.py` |
| B5.4 resultado único | Feito: `INSERT`, segundo resultado é `Conflito`, token zerado ao encerrar | idem |
| B5.5 paginação estável | Feito: cursor por `(data, id)`; edição entre páginas descarta e relê | `test_relatorio_publico_e_paginacao.py` |
| B5.6 síntese validada | Feito: `agentes/analise/sintese.py`, ligada em `scripts/worker.py` | `test_sintese_relatorio.py` |
| B5.7 resposta pública | Feito: sem `job_id`/`diario_id`, com `codigo_erro`; 366 dias (`RELATORIO_MAX_DIAS`) | `test_relatorio_publico_e_paginacao.py` |
| B5.8 correlação até o worker | Feito: `correlacao` gravada, restaurada nos logs, `attempt_id` por tentativa. **OpenTelemetry fica no Adendo B** | `test_relatorios_e5.py` |

Migração `0012`. Suíte: **511 testes OK** no banco efêmero. Na base de dev: `python backend/scripts/migrar.py`.

## Adendo C · Desidentificação (REQ-14)

| Item | Estado | Evidência |
|---|---|---|
| Matriz por destino versionada (`desid-v1`) e no manifesto | Feito | `privacidade/politica.json`, `versoes.py` |
| Camada determinística: handle, placa, nascimento, CPF com DV e com espaços, e-mail e telefone falados | Feito | `test_desidentificacao.py` |
| Filtro por destino, ativação por ambiente, falha fechada (inclui a triagem) | Feito; **triagem segue desligada** sem o relatório de regressão do JEV real | idem + `test_desidentificacao_req14.py` |
| Corpus sintético (92 casos), recall/precisão por tipo, casos difíceis separados | Feito | `qa/desidentificacao/` |
| Regressão da triagem com e sem minimização | Harness pronto; medido só com o reforço determinístico (sem queda). **Falta rodar com o JEV real** | `regressao_triagem.py` |
| Documento de privacidade, limites e decisões | Feito | `docs/PRIVACIDADE_DESIDENTIFICACAO.md` |
| NER (spaCy/Presidio), teste de utilidade, tipo ORG, apelido de preferência no turno | **Pendente** (decisões no documento) | — |

Suíte: **540 testes OK** no banco efêmero. Edição aprovada em teste existente: `test_identificadores.py:85-90` (asserção do filtro da classificação, agora por comportamento).

## Adendo B · Rastreabilidade (REQ-13), parte 2

| Item | Estado | Evidência |
|---|---|---|
| OpenTelemetry: um span por fase do turno e por etapa do job | Feito, só atributos da lista permitida (`rastreabilidade/telemetria.py`) | `test_telemetria.py` |
| `traceparent` do POST pela outbox até o worker | Feito (`jobs_relatorio.correlacao`) | idem |
| `repro --request-id` (só metadados) e `turnos.request_id` (migração `0013`) | Feito | idem |
| Sentinelas em logs, spans e `run_report.json` | Feito | idem |
| `opentelemetry-api/sdk` como dependência direta | Feito (já estavam no lock, via chromadb) | `pyproject.toml` |
| Runner `live-sintetico`, gate no CI, MLflow opt-in, coletor OTLP, monitoramento por versão | **Pendente** (E6: CI e Compose) | — |

Suíte: **550 testes OK** no banco efêmero. Na base de dev: `python backend/scripts/migrar.py` (0011 a 0013).

## E6 (parcial) · B6.4 conta e B6.5 auditoria

| Item | Estado | Evidência |
|---|---|---|
| `DELETE /v1/me`: bloqueia, grava registro mínimo, purga ChromaDB e PostgreSQL | Feito | `test_conta_auditoria.py` (`TestExclusao`) |
| Purga parcial retomável (`retomar_pendentes`, chamado pelo worker) e `reaplicar_exclusoes` depois de restaurar backup | Feito | idem; `scripts/reaplicar_exclusoes.py` |
| `POST /v1/me/exportacoes` (só a própria conta) | Feito, síncrono | idem (`TestExportacao`) |
| Rotas só em local/homologação ou com `EQ_CONTA_CICLO_DE_VIDA=1` | Feito (decisão conservadora: a spec exige aprovar prazos antes de abrir ao público) | `TestHabilitacao` |
| Auditoria de dados sem conteúdo (migração `0014`) | Feito | `TestAuditoriaDeDados` |
| Worker recusar job de conta bloqueada antes de ler; índice de exclusões fora dos backups; retenção da auditoria | **Pendente** (B6.7) | — |
| B6.1 Dockerfile, B6.2 Compose Dokploy, B6.3 CI, B6.6 logs, B6.7 backup, B6.8 smoke, B6.9 limites | **Pendente** | — |

Suíte: **563 testes OK** no banco efêmero; `compileall` limpo. Na base de dev: `python backend/scripts/migrar.py` (0011 a 0014).

## E6 (parcial) · B6.1 Dockerfile, B6.2 Compose Dokploy, B6.3 CI

| Item | Estado | Evidência |
|---|---|---|
| B6.1 Dockerfile único (API, worker, migração), sem `.env`, `--require-hashes`, usuário `eq` | Feito; imagem construída (556 MB) | `backend/Dockerfile`, `.dockerignore`, `test_deploy.py` |
| Lock para Linux com hashes e PyTorch de CPU (sem CUDA) | Feito (`uv pip compile`, mesmas versões do lock do Windows) | `backend/requirements.linux.lock` |
| B6.2 Compose Dokploy: 6 serviços, só a API exposta, volumes nomeados, migração antes do deploy, imagens fixadas | Feito e **executado**: `up --wait` saudável, `/ready` verde, nenhuma porta publicada | `deploy/` |
| B6.3 CI (§12) | Escrito e validado localmente; **ainda não rodou no GitHub** | `.github/workflows/ci.yml` |
| Defeito achado ao subir o contêiner: `config.py` criava `backend/dados` no import (sem permissão) | Corrigido: `EQ_DADOS_DIR` (`/data`, volume `dados`) | `config.py` |

Suíte: **579 testes OK**; `compileall` limpo; `validar_dataset` PASS; gate de avaliação 14 cenários; medição de desidentificação sem regressão.
Pendente da E6: B6.6 logs em todo o backend, B6.7 backup e restauração, B6.8 smoke pós-deploy, B6.9 limites configuráveis.

## E6 (parcial) · B6.7 Backup e restauração coordenados

| Item | Estado | Evidência |
|---|---|---|
| Backup lógico consistente (snapshot `REPEATABLE READ`) + Chroma com embeddings + manifesto + `COMPLETO` | Feito | `operacao/backup.py`, `test_backup_restauracao.py` |
| Pausa de mutações compartilhada (migração `0015`, 503 `manutencao`) | Feito | `operacao/manutencao.py`, `api/middleware.py` |
| Registro externo de exclusões de conta, fora dos backups | Feito | `operacao/registro_exclusoes.py`; `ContaRepoPostgres` grava antes de purgar |
| Restauração em banco isolado, reaplica exclusões, verifica e mantém fechado; `--reabrir` condicionado | Feito | `operacao/restauracao.py`, `scripts/restaurar.py` |
| Ensaio de ponta a ponta no Compose isolado | **Executado**: 1 exclusão reaplicada, só a conta B voltou, 7 verificações OK | `docs/RESTAURACAO.md` |
| Defeito achado no ensaio: reaplicar exclusões usava a listagem de domínio do Chroma | Corrigido (`tem_momentos`) | `bordas/chroma/momentos.py` |
| Destino fora do servidor + cifragem, agendamento e teste periódico, registro externo de conversas, PITR | **Pendente / decisão sua** | `docs/RESTAURACAO.md` |

Suíte: **592 testes OK**; `compileall` limpo. Na base de dev: `python backend/scripts/migrar.py` (0011 a 0015).
Pendente da E6: B6.6 logs em todo o backend, B6.8 smoke pós-deploy, B6.9 limites configuráveis.

## E6 (parcial) · B6.6 Logs JSON com lista permitida em todo o backend

| Item | Estado | Evidência |
|---|---|---|
| `CAMPOS_PERMITIDOS`: só campos da lista saem; o resto vira só o nome em `campos_descartados` | Feito | `bordas/logs.py` |
| Mensagem livre, argumentos, `exc_info` e traceback nunca saem; chamada fora de `evento()` vira `log.nao_estruturado` | Feito | `test_logs_lista_permitida.py` |
| 22 chamadas de logging com texto livre convertidas para `evento()` (turno, ferramentas, erros, apoio, guardrails, JEV) com severidade preservada (`nivel=`) | Feito | varredura por AST na suíte |
| Logger raiz e uvicorn com o mesmo formatador; acesso do uvicorn desligado | Feito e **verificado no contêiner** (linhas do uvicorn em JSON, sem mensagem) | `uvicorn_logging.json`, `Dockerfile` |
| Sentinela: exceção com conteúdo no turno não chega ao log | Feito | `TestTurnoSemConteudoNoLog` |
| Lista por evento (hoje é global); A2 legado intacto | **Resíduo documentado** | auditoria item 36 |

Erro meu corrigido no caminho: ao trocar para `evento()` rebaixei falhas de WARNING para INFO; dois testes antigos (`test_classificador`) apontaram e agora `evento(nivel=)` preserva a severidade.

Suíte: **605 testes OK**; `compileall` limpo; gate de avaliação 14 cenários; imagem reconstruída.
Pendente da E6: B6.8 smoke pós-deploy, B6.9 limites configuráveis.

## E6 (parcial) · B6.8 Smoke pós-deploy e B6.9 Limites configuráveis

| Item | Estado | Evidência |
|---|---|---|
| B6.9 fonte única `limites.py` e `GET /v1/limites` público | Feito | `test_limites.py` (11) |
| Mensagem acima do limite: 422 `mensagem_longa` antes de reservar turno | Feito | `TestMensagem` |
| Página acima do máximo configurado: 422 `limite_invalido` em Momentos, memórias e relatórios | Feito | `TestPaginaEIntervalo` |
| Intervalo de consulta e de relatório: 422 `intervalo_excedido` / `intervalo_invalido`, contagem inclusiva | Feito | idem |
| Janelas (desfazer, apoio) e paginação passam a ler da mesma fonte que é publicada | Feito | `test_o_que_e_publicado_e_o_que_os_modulos_aplicam` |
| B6.8 `operacao/smoke.py` + `scripts/smoke_deploy.py` | Feito | `test_smoke_deploy.py` (11) |
| Smoke contra pilha real (Postgres, Chroma, RabbitMQ, API, worker; provedores falsos) | **Aprovado**: 14 request_id rastreados nos logs, relatório concluído pelo worker, Momento recuperado | execução manual, pilha `eq-smoke` derrubada com `down -v` |
| Smoke recusa conta com conversa ativa e a preserva | Feito e verificado na pilha real | `TestContaDedicada` |

Decisão minha: criei `smoke_deploy.py` em vez de reescrever `smoke.py` (verificação de integração da trilha B, referência). O backlog dizia `scripts/smoke.py`.

Dois erros meus achados na verificação real e corrigidos: (1) o CLI lia os logs antes do fluxo, então nunca veria os `request_id` novos; agora lê depois, com novas tentativas. (2) o teste dependia de Postgres e RabbitMQ da máquina; agora as sondas são isoladas.

Suíte: **627 testes OK**; `compileall` limpo; gate de avaliação 14 cenários; OpenAPI com 20 caminhos.
Pendente da E6: destino e criptografia do backup, agendamento, CI nunca rodou no GitHub, retenção da auditoria, homologação com provedores reais.
