# Adendo à especificação (decisões do dono do produto)

Vale acima do PDF onde divergir. Registrado em 15/12/2026. Os requisitos novos são REQ-12 (2.A), REQ-13 (2.B) e REQ-14 (2.C). O modo local (2.D) apoia o protótipo web.

## 2.A Concluir o check-in apaga a conversa na hora

**Decisão.** Ao concluir, as mensagens da conversa são apagadas imediatamente. Momentos, Memórias do Perfil e relatórios não são afetados (ciclo de vida próprio, §1 da spec). A substituição do Chat pela §3 deve apagar do mesmo jeito (decisão de produto pendente de confirmação).

**Contrato.** `POST /v1/chats/{id}/concluir`, com `Idempotency-Key` e corpo `{"confirmar_exclusao": true}`.
- 200 `{"estado": "concluida", "mensagens_apagadas": n}`. Repetir com a mesma chave devolve o mesmo resultado, sem reapagar.
- 404: chat de outra conta, inexistente ou já concluído (sem revelar o dono). Outra chave num chat já concluído também dá 404.
- 409 `turno_em_processamento` ou `turno_em_reconciliacao`: nada é apagado.
- 422 sem confirmação. 503 técnico: nada é apagado; reenviar com a mesma chave.
- Depois, `GET /v1/chat/ativo` devolve `conversa: null`; um novo check-in usa `POST /v1/chat/ativo`.

**Procedimento.** Autorizar e serializar pelo mesmo mecanismo de coordenação por conversa dos turnos (§3). Com turno em andamento, 409. Ação de domínio incerta: reconciliar antes ou 409. Numa única transação: apagar as mensagens; esvaziar o payload dos recibos (ficam ids, estado, chave e hash); apagar checkpoints, se existirem; marcar a conversa como concluída; revogar o `/v1/apoio-proximo` dos turnos da conversa. Mantém Momentos, Perfil, relatórios, jobs e `acoes_dominio` (sem conteúdo do turno). O "Desfazer" continua disponível dentro da janela, depois de concluir (padrão a confirmar).

**Auditoria e backup.** Evento `chat.concluido` com `request_id`, contagem e resultado, sem texto. A conclusão entra no índice mínimo de exclusões (§6) para que a restauração a reaplique antes de reabrir o tráfego. Cópias de segurança só perdem a conversa quando a rotação expirar.

**Cliente.** "Concluir check-in" abre confirmação no padrão do modal "Nova conversa", com "Continuar conversando" como padrão. "Agora não" não apaga nada.

**REQ-12 (aceite).** Consulta direta ao banco não encontra mensagens nem texto em recibos. Momentos e Memórias seguem acessíveis e o Desfazer funciona na janela. Mesma chave devolve o mesmo resultado. Turno em andamento dá 409 sem apagar; falha no meio da transação não apaga parcialmente. Outra conta, IDs antigos e `/v1/apoio-proximo` com turno antigo dão 404. Restaurar um backup e reaplicar as exclusões não traz a conversa de volta.

## 2.B Rastreabilidade e reprodutibilidade, sem conteúdo pessoal

**Restrição.** Rastreia-se comportamento e versões, nunca conteúdo (§7; LangSmith sem payload, §4; as conversas deixam de existir ao concluir). "Reproduzir" é reexecutar cenários sintéticos versionados contra a mesma combinação de versões e comparar decisões e efeitos.

**Camadas.**
1. **Manifesto de execução** por turno e job (`manifest_hash` apontando a um registro deduplicado): commit, versão do pacote, hash do lockfile, versão do prompt, hash dos esquemas de ferramenta, versões das políticas, modelo/provedor/parâmetros, versão do JEV, embedding (modelo, dimensão, métrica), coleção e versão do corpus, versão do formulário, limites e flags de ambiente. Sem conteúdo.
2. **Versionamento de artefatos:** lock com hash, imagem com tag = commit, prompt, políticas, esquemas e datasets em arquivos com versão e hash, migrações, `indices_referencia`.
3. **OpenTelemetry:** um span por fase do turno e por etapa do job. Atributos permitidos: IDs opacos, nome da ferramenta, decisão como enum, status, tentativa, latência, tokens, `manifest_hash`, versão de política. Proibidos: texto, argumentos e resultados de ferramentas, prompts, coordenadas, scores de triagem, e-mails, tokens. `trace_id` e `request_id` propagam pela outbox até o worker.
4. **Runner de avaliação** (`--suite`, `--providers fake|live-sintetico`) com `run_report.json` por execução; modo fake idêntico em duas execuções; gate de regressão no CI.
5. **Reprodução de incidente sem conteúdo** (`repro --request-id`): lê só metadados; não recupera texto de ninguém. Pacote de reprodução com conteúdo real, com consentimento, está fora da primeira versão (decisão jurídica da §6; decisão futura).
6. **MLflow self-hosted, opt-in,** perfil `observability` do Compose, só em local e homologação com dados sintéticos.
7. **Monitoramento operacional** com métricas agregadas por versão; eventos individuais de risco ficam fora das métricas rotineiras.
8. **Gate de regressão:** mudou modelo, prompt, política, esquema ou dependência de IA, então `manifest_hash` muda, a suíte roda no modo fake no CI e no live-sintético em homologação.

**REQ-13 (aceite).** Um `request_id` de homologação recupera todas as versões. Modo fake idêntico em duas execuções; trocar a versão do prompt muda o `manifest_hash` e o gate detecta. Teste de strings sentinela varre logs, spans, coletor, artefatos do runner e MLflow. `run_report.json` fica como artefato do CI.

## 2.C Desidentificação de dados pessoais

**Terminologia.** O que se implementa é **desidentificação/minimização**, não anonimização irreversível. Nunca escrever "anonimizado" em código, logs, Termos ou UI, salvo avaliação de risco de reidentificação por escrito (estudo técnico da ANPD).

**Matriz por destino** (versionada em arquivo, referenciada no manifesto):

| Destino | Política padrão proposta |
|---|---|
| Groq (conversa) | mascarar identificadores estruturados, nomes de terceiros, locais específicos, endereços, organizações, contatos, @handles/URLs; manter parentesco, conteúdo emocional e datas relativas |
| JEV (triagem) | no início, só identificadores estruturados; nomes e locais só após comparação no ambiente isolado com a linha de base |
| JEV (classificação) | mesma regra da triagem, validando primeiro no classificador |
| Groq (síntese) | nenhum texto livre; teste afirma isso |
| Google Places | sem texto; coordenadas truncadas a 3 casas (decisão pendente) |
| Logs, spans, métricas, MLflow | nenhum conteúdo; scrubber como defesa em profundidade |

**Pipeline** 100% local: regex com validadores (CPF/CNPJ com dígito, RG, telefone, e-mail, CEP, cartão com Luhn, nascimento, URL, @handle, placa, endereço, números por extenso); NER em português (Presidio + spaCy `pt_core_news_*`, a avaliar no corpus); marcadores tipados e consistentes na chamada, mapa só em memória; preservar sinais de risco; falhar fechado; autorização por destino e ambiente.

**Decisões a registrar, não tomar sozinho:** manter o apelido de preferência no envio ao modelo conversacional (padrão proposto: manter); resumo e original do Momento no Chroma ficam como dado pessoal protegido, sem mascarar, como risco residual; agregados entre usuários com k mínimo.

**Qualidade.** `qa/desidentificacao/` sintético: corpus pt-BR rotulado com casos negativos, recall e precisão por tipo (priorizar recall), teste de utilidade, teste qualitativo de reidentificação, execução com rede bloqueada. Entregável: `docs/PRIVACIDADE_DESIDENTIFICACAO.md`.

**REQ-14 (aceite).** Provedor falso que captura o payload não recebe nenhum tipo de identificador; marcadores consistentes na chamada e diferentes entre chamadas. Nenhuma tabela de substituição em banco, logs, spans ou cache. Filtro forçado a falhar: nenhuma chamada sai e o estado é o previsto. Triagem com minimização não reduz o recall de risco, senão a ativação fica bloqueada. Síntese sem texto livre; Places só com coordenadas e termos fixos. Funciona com a rede bloqueada.

## 2.D Modo local para o protótipo web

Documentar em `docs/API_LOCAL.md`. Em ordem: subir a API com um comando (Postgres, Chroma e RabbitMQ locais); provedores falsos por variável de ambiente; seed de 2 contas; token de DEV só em modo local, num único módulo trocável; OpenAPI com exemplos e CORS apenas para `http://localhost:5173`; ganchos de simulação de falha só em modo local; cabeçalhos de depuração com `trace_id` e `manifest_hash`. Todo endpoint ou cabeçalho de DEV falha fechado fora do modo local, com teste.

## Divergências de nome entre o Prompt 2 e o repositório (aguardam decisão)

| Prompt 2 | Repositório hoje |
|---|---|
| `ENVIRONMENT=local` (também em `docs/DECISOES.md`, #1) | `AMBIENTE=dev` (valores `dev`, `homologacao`, `producao`). Proposta: aceitar `ENVIRONMENT` como nome novo e `AMBIENTE` como alias, `dev` ≡ `local` |
| `EQ_PROVIDERS=fake` | `HABILITAR_GROQ/JEV/PLACES` por destino |
| `python -m backend.evals.run`, `python -m backend.repro` | o pacote importável é `equilibrium` (`backend/src/equilibrium`); `backend/` não é pacote |
| `frontend-proto/` | `web/` (não rastreado, JS puro) |
| `uv.lock` | resolvido: `backend/requirements.lock` com hashes (via `uv pip compile`) |

## 2.A · Como ficou implementado (E3, Adendo A)

- **Coordenação:** a conclusão usa a mesma trava por conversa dos turnos (`pg_advisory_xact_lock('turno:<id>')`), então vale entre instâncias. Turno sem recibo dentro da janela de 5 minutos → 409 `turno_em_processamento`; turno em reconciliação ou ação `pendente`/`incerto` ligada a turno da conversa → 409 `turno_em_reconciliacao`. Um turno abandonado (sem recibo além da janela) não trava a conclusão.
- **O que se apaga, numa transação:** mensagens; `recibo` dos turnos (vira `{}`); a chave `efeito` do payload das ações do turno. **O que fica:** turnos (id, estado, código, chave, hash), ações de domínio (referência ao turno, sem conteúdo de reconciliação), Momentos, Memórias, jobs e relatórios.
- **Desfazer (decisão 5b):** continua valendo na janela de 24 h; o `payload` da ação (ex.: `texto_anterior`) é apagado quando a janela vence (`AcaoRepo.limpar_payloads_vencidos`, chamado pelo worker).
- **Turno que termina depois (§3):** `concluir_turno` não grava mensagem nem texto de recibo numa conversa que não está `ativa`.
- **Substituição (decisão 5c):** apaga do mesmo jeito (mesma rotina de purga) e registra o motivo `substituida`. **Diferença consciente:** não espera turno em andamento. A §3 manda o turno que termina depois da troca não gravar no histórico, e um teste existente cobre isso; bloquear a troca por 409 quebraria essa regra.
- **Índice de exclusões (§6):** `exclusoes_conversa` guarda só `conversa_id`, `usuario_id`, `motivo`, `chave_idempotencia`, `mensagens_apagadas` e `registrada_em` (nenhum texto). Serve também de recibo da conclusão: a mesma chave devolve a mesma contagem.
- **Restauração:** depois de restaurar um backup e **antes de reabrir o tráfego**, rode `python backend/scripts/reaplicar_exclusoes.py`. Ele apaga de novo o conteúdo de toda conversa do índice. Cópias de segurança só perdem a conversa quando a rotação delas expirar.
- **Auditoria:** evento `chat.concluido` (`request_id`, `mensagens_apagadas`, `resultado`) e `chat.conclusao_recusada` (código); nenhum texto em log.
- **Checkpoints:** o agente roda sem checkpointer, então não há o que apagar; se um dia houver `PostgresSaver`, a purga precisa apagá-los na mesma transação (um teste falha se um checkpointer for adicionado sem atualizar isto).
