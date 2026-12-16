# PROMPT 2 de 3 — EXECUÇÃO DO BACKEND

Contexto do trabalho: este é o PROMPT 2 de 3 (os outros: 1 = auditoria, 3 = protótipo web). Pode rodar em outra sessão e outro modelo. Você é um engenheiro sênior de backend Python.

Entradas obrigatórias: a especificação em @C:\Users\Enzo\Downloads\equilibrium-arquitetura-backend.pdf (leia as 37 páginas, em blocos de até 20), `docs/AUDITORIA_ARQUITETURA.md`, `docs/BACKLOG.md` (gerados pelo Prompt 1) e `docs/DECISOES.md` (decisões aprovadas pelo dono: valem sobre o PDF e sobre os padrões do código; leia antes de tudo). Se algum desses arquivos de docs não existir, PARE e me diga para rodar o Prompt 1 primeiro.

Como trabalhar: execute UMA entrega por vez (E0, E1, ...). Se eu disser qual entrega (ex.: "faça a E2"), faça só ela. Sem indicação, comece pela primeira entrega do backlog que ainda não esteja completa. Para não perder contexto entre sessões, mantenha `docs/PROGRESSO.md` (entrega, itens feitos, testes que passam, pendências, decisões tomadas) e releia-o ao começar.

Escopo: somente o backend (`backend/`, `qa/`, infraestrutura, migrações, docs). NÃO crie nem altere o frontend (`frontend-proto/`), que é o Prompt 3.

## REGRAS DE EXECUÇÃO

Implemente os itens [BACKEND] do backlog na ordem das entregas da spec (E0 → E6), uma entrega por vez:

- Antes de cada entrega, anuncie quais itens vai atacar e quais arquivos serão tocados.
- Escreva primeiro o teste de aceite do item, depois o código. Use modelos falsos para LLM, JEV, Places e broker nos testes unitários.
- Não altere testes, scripts, datasets ou rótulos de QA existentes sem me avisar antes (arquivo, cenário, motivo, impacto). A spec exige esse aviso prévio (§8).
- Não use dados reais, chaves reais nem chame provedores externos. Só dados sintéticos.
- Mantenha o CLI legado intacto como referência.
- Ao fim de cada entrega: rode a suíte completa, atualize a nota dos itens em docs/AUDITORIA_ARQUITETURA.md com a nova evidência e mostre o `git status` com uma mensagem de commit sugerida. NÃO rode `git commit`, `git push` nem abra PR sem meu consentimento explícito. Trabalhe no branch `docs/decisoes-e-prompts` (ou em um branch criado a partir dele) e não mexa em `feature/envelopamento-backend`.
- Se encontrar ambiguidade na spec, pare e me pergunte em vez de decidir sozinho.
- Ao fim de cada entrega, atualize também docs/PROGRESSO.md.

### 2.A Adendo de produto: concluir o check-in apaga a conversa na hora

Decisão de produto (minha, vale acima do PDF onde divergir): ao concluir o check-in, as mensagens da conversa são apagadas imediatamente. Momentos, Memórias do Perfil e relatórios NÃO são afetados (têm ciclo de vida próprio, §1 da spec). O PDF não prevê isso; crie docs/ADENDO_SPEC.md registrando esta decisão e a 2.B, com o raciocínio e o contrato, e trate o adendo como parte da spec.

Contrato proposto (ajuste ao padrão da API existente):
- `POST /v1/chats/{id}/concluir` com `Idempotency-Key` e corpo `{"confirmar_exclusao": true}`.
- Sucesso: 200 `{ "estado": "concluida", "mensagens_apagadas": <n> }`. Repetir com a mesma chave devolve o mesmo resultado, sem reapagar nem falhar.
- Erros: 404 (chat de outra conta, inexistente ou já concluído, sem revelar o dono); 409 `turno_em_processamento` ou `turno_em_reconciliacao` (nada é apagado); 422 sem confirmação; 503 técnico (nada é apagado, reenviar com a mesma chave).
- Depois de concluir, `GET /v1/chat/ativo` devolve `conversa: null` e o início de um novo check-in usa `POST /v1/chat/ativo`.

Procedimento do serviço:
1. Autorizar e serializar com o mesmo mecanismo de coordenação por conversa usado nos turnos (§3 da spec), inclusive entre instâncias.
2. Se houver turno em andamento, responder 409. Se houver ação de domínio incerta (efeito enviado ao ChromaDB e ainda não reconciliado), reconciliar antes de apagar ou responder 409 `turno_em_reconciliacao`.
3. Numa única transação do PostgreSQL: apagar as mensagens; apagar o payload/corpo dos recibos dos turnos, mantendo só o mínimo sem conteúdo (ids, estado, chave de idempotência e hash do pedido); apagar checkpoints do agente se existirem; marcar a conversa como concluída; revogar a autorização de `/v1/apoio-proximo` para turnos da conversa.
4. Manter intactos: Momentos (ChromaDB), memórias do Perfil, relatórios, jobs e `acoes_dominio` (referência ao turno sem conteúdo; o payload de reconciliação já confirmado é descartado). Padrão que você deve implementar e eu confirmo: o "Desfazer" continua disponível pela tela de Momentos/Memórias dentro da janela de desfazer da spec, mesmo depois de concluir.
5. Auditoria sem conteúdo: evento `chat.concluido` com request_id, contagem de mensagens apagadas e resultado. Nenhum texto em log.
6. Backups e restauração: registrar a conclusão no índice mínimo de exclusões (§6) para que uma restauração reaplique o apagamento antes de reabrir o tráfego. Documente que cópias de segurança só perdem a conversa quando a rotação expirar.

Cliente (tela 9 do Prompt 3, para você conhecer o consumidor): "Concluir check-in" abre confirmação no mesmo padrão do modal "Nova conversa" ("Ao concluir, a conversa será apagada. Seus Momentos e Memórias continuam guardados."), com "Continuar conversando" como ação padrão. "Agora não" NÃO apaga nada.

Requisito novo REQ-12 (teste de aceite):
- Após concluir, consulta direta ao banco não encontra mensagens nem texto em recibos da conversa.
- Momentos e Memórias continuam acessíveis; o "Desfazer" dentro da janela ainda funciona.
- Repetir a chamada com a mesma chave devolve o mesmo resultado; com outra chave num chat já concluído devolve 404.
- Concluir com turno em andamento devolve 409 e nada é apagado; falha técnica no meio da transação não apaga parcialmente.
- Outra conta recebe 404; IDs antigos de chat e turno e `/v1/apoio-proximo` com turno antigo devolvem 404.
- Restaurar um backup anterior e reaplicar o registro de exclusões não traz a conversa de volta.

### 2.B Rastreabilidade e reprodutibilidade (AgentOps/MLOps) com privacidade

Restrição central: a spec proíbe conteúdo pessoal em logs rotineiros (§7), desativa o rastreamento de payloads do LangSmith com dados pessoais (§4) e, com 2.A, as conversas deixam de existir ao concluir. Portanto NÃO se rastreia conteúdo. Rastreiam-se comportamento e versões. "Reproduzir" significa reexecutar cenários sintéticos versionados contra exatamente a mesma combinação de versões, e comparar decisões e efeitos (não frases idênticas, como a spec já diz na §4).

Implemente em camadas, da mais simples para a mais pesada. As camadas 1 a 4 não exigem infraestrutura nova.

1. **Manifesto de execução (run manifest).** Para cada turno e cada job, grave uma referência (manifest_hash) a um registro deduplicado com: commit git, versão do pacote, hash do lockfile de dependências, versão do prompt (`assistente-diario-v1`), hash dos esquemas de ferramentas, versões das políticas (triagem, guardrails de entrada e saída, minimização de dados), modelo/provedor/parâmetros (temperature, máx. de tokens, timeouts), versão do classificador emocional/JEV, modelo de embedding + dimensão + métrica, coleção/versão do corpus do Chroma, versão do formulário de anamnese, limites configurados (12 mensagens, 8 itens de Perfil, 6 chamadas ao modelo, 8 execuções de ferramenta) e flags de ambiente que mudam comportamento. Nada de conteúdo.
2. **Versionamento de artefatos.** Dependências travadas com hash (uv.lock ou equivalente), imagem Docker com tag = commit, prompt, políticas, esquemas de ferramentas e datasets de cenário em arquivos versionados com identificador de versão e hash, migrações versionadas, índices do Chroma já versionados (`indices_referencia`).
3. **Tracing com OpenTelemetry** (padrão aberto, sem dependência de fornecedor; casa com `request_id`/`trace_id` já exigidos na §7). Um span por fase do turno (aceitar, triagem, guardrails de entrada, montar contexto, chamada ao modelo, execução de ferramenta, guardrails de saída, concluir) e por etapa do job (publicar, receber, reivindicar, ler Momentos, síntese, persistir, confirmar). Atributos permitidos: IDs opacos, nome da ferramenta, decisão como enum, status, tentativa, latência, contagem de tokens, manifest_hash, versão de política. PROIBIDOS: texto de mensagens, argumentos e resultados de ferramentas, prompts, coordenadas, scores individuais de triagem, e-mails e tokens. Use a lista de atributos permitidos da §7 e desative qualquer captura de conteúdo das instrumentações (LangChain, HTTP, banco). Propague trace_id e request_id pelo outbox até o worker.
4. **Avaliação reproduzível (runner de cenários).** Crie `python -m equilibrium.evals.run --suite <nome> --providers fake|live-sintetico`. A suíte parte dos cenários existentes de qa/ (linha de base E0) e acrescenta os cenários de aceite de §4 e da revisão adversarial de §13, todos sintéticos, cada um com ID estável. Modo `fake`: modelos, JEV, Places e broker falsos e determinísticos, para o CI; o resultado (decisões e efeitos) deve ser idêntico em duas execuções seguidas. Modo `live-sintetico`: provedores reais SOMENTE com dados sintéticos, em homologação, com temperature mínima onde houver, N repetições e relatório de variabilidade. Cada execução produz `run_report.json` com manifest, commit, hash do dataset, resultado por cenário, métricas (acerto de roteamento da triagem, efeitos corretos, violações de guardrails = 0, latência p50/p95, tokens) e diferenças contra a linha de base. O CI publica o relatório como artefato e falha em regressão.
5. **Reprodução de incidente sem conteúdo.** `python -m equilibrium.repro --request-id <id>` lê só metadados (manifesto, sequência de spans, decisões e códigos), monta ou aponta o ambiente com o mesmo commit/prompt/política/modelo e executa um cenário sintético equivalente escolhido por quem investiga. Ele não recupera nem reconstrói texto de pessoa alguma, e a documentação deve dizer isso. Um "pacote de reprodução" com conteúdo real, com consentimento, fica FORA do escopo da primeira versão (depende da decisão jurídica da §6): registre como decisão futura.
6. **Registro de experimentos e avaliações (opcional, opt-in).** Recomendação padrão: MLflow self-hosted, como perfil `observability` do Docker Compose, ativo só em ambiente local e homologação com dados sintéticos. Usa Postgres (banco separado) e volume nomeado, não é exposto publicamente, e cobre: registro das execuções de avaliação (parâmetros, métricas, artefatos), tracing compatível com OpenTelemetry e registro de versões de prompt. Alternativas que avaliei e deixei de lado como padrão: Arize Phoenix (ótimo para traces, mas só resolve essa parte) e Langfuse (hospedagem própria mais pesada, com vários serviços). Se a sua escolha for outra, mantenha o OTel como contrato e troque só o destino. Em produção com dados reais, exporte somente os spans de metadados (item 3) para o destino de logs/telemetria que a equipe definir (decisão em aberto na spec).
7. **Monitoramento operacional (AgentOps leve).** Métricas agregadas por versão: latência por fase e por provedor, taxa de falha por provedor, retries, tool calls por turno, uso de tokens, taxa de `classificacao indisponivel`, idade da mensagem mais antiga na outbox, atrasos de job. Alertas conforme §7/§13. Eventos de risco individuais ficam fora das métricas rotineiras; só agregados.
8. **Gate de regressão.** Mudou modelo, prompt, política, esquema de ferramenta ou dependência de IA? O manifest_hash muda, a suíte roda no modo fake no CI e no modo live-sintetico em homologação, e o resultado é comparado com a linha de base antes de promover.

Requisito novo REQ-13 (teste de aceite):
- Dado um request_id de homologação, o manifesto recupera todas as versões envolvidas.
- A suíte em modo fake gera decisões e efeitos idênticos em duas execuções; trocar a versão do prompt muda o manifest_hash e o gate detecta.
- Teste de "strings sentinela": mensagens sintéticas contêm marcadores únicos (canary strings) e coordenadas fictícias; o teste varre logs, spans, saída do coletor, artefatos do runner e do MLflow e falha se qualquer marcador aparecer.
- O `run_report.json` de cada execução fica como artefato do CI.

Ordem sugerida: manifesto, versionamento e runner `fake` junto com E0/E1 (são a base do baseline); OTel e sentinelas com E1/E2; modo live-sintetico, MLflow opcional e monitoramento até E6. Atualize a matriz REQ da auditoria com REQ-12 e REQ-13.

### 2.C Anonimização (desidentificação) de dados pessoais

Pedido: precisamos de anonimização para dados pessoais. Implemente o que está abaixo, que concretiza a seção 6 do PDF ("Implementar o filtro de saída no backend", marcadores consistentes, sem gravar a tabela de substituição, falhar fechado) e a entrega E3 ("Origem e minimização").

**Terminologia e honestidade técnica (obrigatório).** O PDF distingue pseudonimização, remoção de identificadores e anonimização, e lembra que relatos e embeddings continuam sob os controles de dados pessoais. Texto livre de diário emocional é altamente identificável por contexto (cargo, cidade, parentesco, eventos). Logo, o que se implementa aqui é **desidentificação/minimização** (reduz exposição, mantém o texto utilizável), não anonimização irreversível. Nomeie módulos, funções e documentação como `desidentificar`/`minimizar`. Nunca escreva "anonimizado" em código, logs, Termos ou UI, a menos que a avaliação de risco de reidentificação (estudo técnico da ANPD, citado na spec) conclua isso por escrito. Decisões jurídicas ficam para antes da produção (§6).

**Onde aplicar (matriz por destino; versionada em arquivo e referenciada no manifesto da 2.B):**

| Destino | O que sai hoje | Política padrão proposta |
|---|---|---|
| Groq (conversa) | mensagem atual, histórico recente, memórias do Perfil, resultados de ferramentas | mascarar identificadores estruturados, nomes de terceiros, locais específicos, endereços, organizações identificáveis, contatos, @handles/URLs; manter parentesco/relação ("minha irmã"), conteúdo emocional e datas relativas |
| JEV (triagem) | mensagem | no início, só identificadores estruturados (documentos, contatos, endereços). Nomes e locais só depois de comparação no ambiente isolado com a linha de base (a spec exige) |
| JEV (classificação emocional) | trecho do Momento | mesma regra da triagem: validar primeiro no classificador |
| Groq (síntese do relatório) | só intervalo e agregados | nenhum texto livre pode entrar; teste afirma isso |
| Google Places | coordenadas + termos fixos | sem texto; coordenadas são dado pessoal e não são "anonimizáveis": proposta de truncar para 3 casas decimais (~100 m, suficiente para raio de 5 km). Decisão pendente, registre |
| Logs, spans, métricas, MLflow | nenhum conteúdo (2.B) | defesa em profundidade: scrubber no formatter de log e no processador de spans que remove padrões de identificadores e rejeita atributos fora da lista permitida |

Aplique a mesma política aos resultados de ferramentas enviados ao modelo (o `wrap_model_call` da spec já prevê isso) e a trechos recuperados do RAG antes de irem ao agente. O texto ORIGINAL continua no backend para autoria de Momentos e Perfil: o modelo trabalha com a cópia tratada e aponta o trecho por `referencia_trecho` emitida pelo backend (§4), nunca copiando a fala. O vínculo referência↔original dura só o turno.

**Pipeline técnico (rodando 100% local, sem chamar serviço externo para detectar):**
1. Camada determinística (regex + validadores): CPF e CNPJ (com dígito verificador), RG, telefone brasileiro (com/sem DDD, com/sem pontuação, WhatsApp), e-mail, CEP, cartão (Luhn), data de nascimento, URLs, @handles, placas, endereços ("Rua/Av./Travessa … nº"), números escritos por extenso ("onze nove oito…").
2. Camada de NER em português para pessoas, locais e organizações. Padrão: Microsoft Presidio (analyzer + anonymizer) com reconhecedores customizados pt-BR + modelo spaCy `pt_core_news_*`. Avalie no corpus de teste e troque por outro modelo se ficar pior; registre a escolha. Trate apelidos, "dona Maria", "Dr. Paulo", nomes comuns que são palavras ("Rosa", "Bento"), erros de digitação e escrita informal.
3. Substituição por marcadores tipados e consistentes dentro da chamada (`[PESSOA_1]`, `[LOCAL_1]`, `[ORG_1]`, `[CONTATO]`, `[DOCUMENTO]`), com o mapa só em memória e descartado ao fim da chamada. NÃO gravar a tabela de substituição em banco, log, cache ou checkpoint.
4. Preservar sinais de risco: a minimização NÃO pode apagar ou distorcer conteúdo de autoagressão, agressão a terceiros, negações, prazos ou atribuição a terceiros. Antes de ativá-la na triagem, compare decisões com e sem minimização em todos os cenários da linha de base (E0, incluindo as 44.394 combinações de guardrails) e nos casos adicionais da spec (referências, negações, prazos, nomes ambíguos, atribuição a terceiros). Qualquer queda de recall de risco bloqueia a ativação naquele destino.
5. **Falhar fechado:** se o filtro falhar depois de habilitado para um destino, suspender a chamada em vez de enviar texto bruto. Triagem: `triagem_indisponivel`. Modelo conversacional: falha recuperável preservando efeitos já confirmados. Síntese: relatório só com contagens. Classificação emocional: `indisponivel`. (Tudo conforme §6 e §13.)
6. Autorização de envio por destino e ambiente continua obrigatória para dados reais (§6); em homologação e QA, só dados sintéticos.

**Dado que o usuário vê e edita (decisões que você deve registrar, não decidir sozinho):**
- Nome/apelido de preferência da própria pessoa ("pode me chamar de Bia"): manter no envio ao modelo conversacional para o tom da resposta, ou mascarar? Padrão proposto: manter (é a identidade declarada para uso do assistente), mascarar nos demais destinos.
- Resumo do Momento indexado no ChromaDB e texto original: ficam como dado pessoal protegido, porque a pessoa lê, edita e busca neles. Não mascarar o que é armazenado para ela. Registre como decisão e como risco residual.
- Agregados entre usuários (se algum dia existirem, p.ex. métricas de produto): suprimir células pequenas com k mínimo configurável. A primeira versão só tem métricas operacionais agregadas.

**Qualidade e teste (crie qa/desidentificacao/, tudo sintético):**
- Corpus pt-BR com trechos rotulados por tipo de entidade: formatos variados de CPF/telefone/e-mail/endereço, nomes brasileiros comuns e incomuns, apelidos, locais (bairros, cidades, escolas, clínicas, empresas), escrita informal, abreviações e erros. Inclua casos negativos que NÃO devem ser mascarados ("estou em paz", "Rosa" como cor).
- Métricas por tipo: recall e precisão; priorize recall. Metas iniciais são proposta a validar em homologação, não promessa: identificadores estruturados (CPF, e-mail, telefone, cartão) com recall próximo de 100%; nomes e locais medidos e reportados, com os erros analisados um a um.
- Teste de utilidade: a resposta do assistente e a classificação emocional continuam adequadas com o texto tratado (comparar em cenários sintéticos, decisões e efeitos, não frases idênticas).
- Teste de reidentificação (qualitativo): para trechos sintéticos tratados, tente reidentificar por quase-identificadores (cargo + cidade + idade + evento) e relate o risco residual no documento abaixo.
- Rode o pipeline com a rede bloqueada para provar que a detecção é local.

**Entregáveis:** módulo `backend/.../privacidade/desidentificacao` com a matriz de política em arquivo versionado; testes; `docs/PRIVACIDADE_DESIDENTIFICACAO.md` com a matriz por destino, limites conhecidos, risco residual, métricas medidas e decisões pendentes; política com versão (entra no manifesto da 2.B). O texto dos Termos e qualquer microcopy de privacidade devem descrever o que realmente é feito ("removemos identificadores antes de enviar a provedores"), sem prometer anonimato.

Requisito novo REQ-14 (teste de aceite):
- Com um provedor falso que captura o payload recebido, mensagens sintéticas contendo cada tipo de identificador não chegam ao provedor; marcadores são consistentes dentro da chamada e diferentes entre chamadas.
- Nenhuma tabela de substituição aparece em banco, logs, spans ou cache (varredura com strings sentinela, junto do teste do REQ-13).
- Filtro forçado a falhar: nenhuma chamada externa sai e o estado devolvido é o previsto (triagem_indisponivel, falha recuperável, síntese só com contagens, classificação indisponivel).
- Triagem com minimização ativada não reduz o recall de risco em relação à linha de base; senão a ativação fica bloqueada.
- A síntese do relatório nunca recebe texto livre; Places recebe só coordenadas (truncadas, se a decisão for aprovada) e termos fixos.
- O pipeline funciona com a rede bloqueada.
Atualize a matriz REQ da auditoria com REQ-14. Ordem sugerida: camada determinística e matriz por destino com E3; NER e medição no corpus ainda em E3; ativação na triagem só após o teste de regressão; revisão final em E6.

### 2.D Modo local para o protótipo web (entregue cedo, junto com E1/E2)

O Prompt 3 constrói o protótipo web contra a API local. Entregue, nesta ordem de prioridade, e documente tudo em `docs/API_LOCAL.md` (como subir, portas, variáveis, contas de seed, exemplos de chamada em PowerShell):
1. Subir a API localmente com um único comando (script ou compose) com Postgres, ChromaDB e RabbitMQ locais.
2. Modo de provedores falsos por variável de ambiente (ex.: `EQ_PROVIDERS=fake`): LLM, JEV, Places e broker falsos e determinísticos, sem chaves reais.
3. Seed com 2 contas sintéticas (necessário para o teste de isolamento REQ-05).
4. Emissão de token de DEV para as contas de seed, ativa só com `ENVIRONMENT=local` (o provedor de identidade real está em aberto na spec). Isole em um único módulo para ser trocado depois.
5. OpenAPI em `/openapi.json` sempre atualizado, com exemplos; CORS liberado apenas para `http://localhost:5173` no modo local.
6. Ganchos de simulação de falha, só no modo local, para o painel de desenvolvedor do frontend: forçar triagem em alerta, triagem indisponível, JEV emocional indisponível, falha técnica após gravação (503 turno_falhou), Places parcial/sem resultados/indisponível, broker lento. Documente como acionar (ex.: cabeçalho `X-Debug-Simulate` ou endpoint de DEV), e garanta que não existam fora do modo local.
7. Cabeçalhos de depuração no modo local com `trace_id` e `manifest_hash` nas respostas.
Qualquer endpoint ou cabeçalho de DEV deve falhar fechado (inexistente) fora de `ENVIRONMENT=local`, e isso precisa de teste.

### Ao terminar uma entrega

Relate: itens concluídos com a nova nota (0 a 3) e a evidência, resultado real da suíte, o que ficou pendente e as decisões que dependem de mim.
