# PROMPT 1 de 3 — AUDITORIA (somente leitura)

Contexto do trabalho: o projeto Equilibrium será tocado por 3 prompts em sequência, cada um em uma sessão separada (podem ser modelos diferentes). Este é o PROMPT 1: auditar o código contra a especificação e produzir relatório e backlog. Os prompts 2 (backend) e 3 (protótipo web) usarão os arquivos que você gerar aqui. Você NÃO implementa nada.

Você é um engenheiro sênior de backend e revisor de arquitetura. Sua tarefa é auditar este repositório (Equilibrium) contra a especificação de arquitetura em @C:\Users\Enzo\Downloads\equilibrium-arquitetura-backend.pdf . O mockup das telas do app mobile está em @docs/design/telas.webp (se não existir, registre no relatório; não pare por isso).

## Adendos de produto que também fazem parte do que será auditado

Além do PDF, valem estas decisões do dono do produto (o PDF não as prevê; o Prompt 2 as implementa, aqui você só mede o que já existe):
- **Adendo A, concluir o check-in apaga a conversa na hora.** Contrato proposto: `POST /v1/chats/{id}/concluir` com Idempotency-Key e confirmação; apaga mensagens, conteúdo dos recibos de turno e checkpoints; mantém Momentos, Memórias e relatórios. Requisito REQ-12.
- **Adendo B, rastreabilidade e reprodutibilidade (AgentOps/MLOps) sem conteúdo pessoal.** Manifesto de execução por turno/job (versões de prompt, políticas, modelo, índice, commit), OpenTelemetry com atributos permitidos, runner de avaliação reproduzível com modelos falsos e gate de regressão, reprodução de incidente só com metadados, teste de strings sentinela. Requisito REQ-13.
- **Adendo C, desidentificação de dados pessoais.** Detecção local de identificadores e nomes antes de qualquer envio a provedor externo, política por destino (Groq, JEV, Places, logs), marcadores consistentes sem persistir a tabela de substituição, falha fechada, sem degradar a triagem de risco. Requisito REQ-14.
- **Adendo D, protótipo web.** Um cliente web (Vue) que consome a API local; exige que a API suba localmente com provedores falsos, CORS para localhost:5173, OpenAPI acessível e contas de seed.

Leia o PDF inteiro (37 páginas, em blocos de até 20 páginas) antes de olhar o código. Ele é a fonte da verdade. Depois explore TODO o repositório: estrutura de pastas, pyproject.toml, backend/, qa/, rag/, scripts, testes, Dockerfile/compose, migrações e configs. Não presuma nada: cada afirmação do relatório precisa citar arquivo:linha como evidência.

## AUDITORIA (somente leitura; o único arquivo que você cria é docs/AUDITORIA_ARQUITETURA.md e docs/BACKLOG.md)

Para cada item da lista abaixo, compare o que a spec exige com o que o código realmente faz e dê uma nota:

- 0 = não feito
- 1 = incompleto, com muitas coisas faltando
- 2 = quase completo
- 3 = completo

Regras de nota:
- Só dê 3 se TODOS os critérios de aceite do item existirem no código E houver teste cobrindo.
- Código que existe mas não está ligado ao fluxo, ou só existe no protótipo legado (ex.: backend/scripts/chat_a1.py com InMemorySaver), conta como 0 ou 1 para a arquitetura-alvo.
- Na dúvida entre duas notas, dê a menor e explique.
- Rode os comandos de linha de base da seção 8 do PDF (pip install -e ./backend, unittest discover, compileall, validar_dataset.py, executar_avaliacao_guardrails.py) e registre o resultado real. Não invente resultados.

### Itens a avaliar (nomes entre parênteses = seção do PDF)

A. API e identidade (§2, §3)
 1. FastAPI com OpenAPI, prefixo /v1, JSON UTF-8, IDs opacos, paginação por cursor
 2. Autenticação por token e contexto interno (user_id, diario_id, request_id, conversa_id, turno_id); autorização em cada acesso
 3. Formato de erros (codigo, mensagem, request_id) e status 401/404/409/422/429/503
 4. Todos os endpoints da tabela §3: /me, /chat/ativo (GET/POST), /chats/{id}/mensagens, /chats/{id}/turnos, /apoio-proximo, /momentos (+ GET/PATCH/DELETE por id), /perfil/memorias (+ PATCH/DELETE), /perfil/onboarding (GET/PUT), /acoes/{id}/desfazer, /relatorios (POST/GET/GET id), /me/exportacoes, DELETE /me
 5. Idempotency-Key em POST de turno e relatório (409 em processamento, conflito de chave, turno_em_reconciliacao, turno_falhou 503 com efeitos)
 6. Controle de concorrência por revisão esperada (409) em edição, desfazer e onboarding

B. PostgreSQL (§2 modelagem)
 7. Tabelas: usuarios, diarios, conversas (índice único parcial: uma ativa por usuário), turnos, mensagens, memorias_perfil, formularios_anamnese/campos_anamnese, acoes_dominio, jobs_relatorio, mensagens_outbox, relatorios, indices_referencia
 8. Tipos e restrições (UUID, date, timestamptz, bigint para revisão, jsonb), FKs, índices e unicidades descritas
 9. Migrações versionadas e reversíveis (a escolha da ferramenta está em aberto na spec; registre o que foi usado)

C. ChromaDB (§2)
 10. Coleção `momentos` (metadados: diario_id, revisao, trecho_original, datas, dia_ordinal, categoria, envolve_conflito, estado_classificacao, emocoes_json) e coleção `referencias_<versao>` separada
 11. Filtro por diario_id ANTES do ranqueamento; embedding gerado a partir do resumo; reembedding ao editar resumo; modelo/dimensão/métrica fixados por coleção
 12. Escritas cruzadas Postgres↔Chroma com confirmação em etapas (ação pendente → escrita → reconciliação pelo mesmo ID)

D. Domínio Perfil x Momentos (§1)
 13. Fronteira estrita: salvar Momento não altera Perfil e vice-versa; relatório lê só Momentos
 14. Regras de curadoria do Perfil (repetição, correção explícita, informação mutável com data, arquivar vs excluir, contexto do turno com prioridade)
 15. Onboarding determinístico (versão do formulário, validação em lote transacional, idempotente, sem criar Momentos)
 16. Regras de datas do domínio (YYYY-MM-DD, fuso IANA, "ontem"/"anteontem", data_do_acontecimento null quando desconhecida, data local capturada no primeiro aceite do turno)

E. Turno, agente e ferramentas (§4)
 17. Serviço de turno com as fases Aceitar → Tratar entrada → Montar contexto → Executar → Concluir
 18. Triagem JEV (limiar 0,50 inclusivo), reforço determinístico de crise, estados interrompido_por_risco / triagem_indisponivel, falha técnica = orientação sem Places
 19. Guardrails de entrada (texto fixo, efeitos: []) e de saída (resposta substituta, histórico só com o que foi entregue)
 20. create_agent com fábrica injetável (modelo falso em testes), context_schema, ToolRuntime, limites (12 mensagens, 8 itens de Perfil, 6 chamadas ao modelo, 8 execuções de ferramenta)
 21. Ferramentas: registrar_momento, buscar_momentos, consultar_referencias, propor_memoria_perfil, sinalizar_risco (com contratos, validação de trecho_original/referencia_trecho, propostas pendentes vs confirmação pelo serviço)
 22. Escalada tardia (sinalizar_risco descarta propostas e retorna efeitos: [])
 23. Prompt-base versionado `assistente-diario-v1` (texto e versão separados das políticas determinísticas)
 24. Classificação emocional (Plutchik + neutral, até 3 emoções ≥ 0,50, estados classificada/sem_rotulo/indisponivel, descarte de respostas tardias por revisão)
 25. Apoio próximo com Google Places (UPA/UBS/CAPS, raio 5 km, dedupe, ordenação por distância, estados encontrado/sem_resultados/parcial/indisponivel, validade de 15 min, coordenadas fora de logs/registros, rate limit)
 26. Middlewares LangChain (wrap_model_call para minimização, wrap_tool_call para telemetria sanitizada); LangSmith desativado com dados pessoais

F. Broker e relatórios (§5)
 27. Outbox transacional (job + mensagem na mesma transação), publicador, retry com backoff, reconciliador
 28. Worker RabbitMQ: reivindicação com token e prazo de tentativa, conclusão condicionada ao token, um único resultado por job, ack só após commit
 29. Protocolo de leitura consistente (revisão antes/depois, paginação estável, descarta contagens se mudou)
 30. Agregação (totais, categorias, conflitos, rótulos, sem_rotulo/indisponivel) e síntese opcional validada, com fallback para só contagens
 31. Estados públicos pendente/processando/concluido/falhou e GET /relatorios

G. Privacidade e LGPD (§6)
 32. Filtro de saída/minimização de dados antes de enviar a Groq/JEV/Places
 33. Autorização de envio por destino e ambiente; falha do filtro suspende o envio
 34. Fluxo de exclusão de conta (revogar sessão, bloquear, purga, registro mínimo de exclusão) e exportação
 35. Isolamento total por conta (nenhum acesso a dados de outro usuário, incluindo RAG)

H. Operação (§7, §13)
 36. Logs JSON estruturados com request_id, trace_id, turno_id, job_id, attempt_id e lista explícita de campos permitidos; sem conteúdo pessoal em logs
 37. Auditoria de dados (criação/edição/exclusão/desfazer/exportação)
 38. Endpoints de saúde/prontidão por dependência
 39. Docker Compose para Dokploy (API, publicador, worker, Postgres, Chroma, RabbitMQ; só a API exposta; volumes nomeados; migrações antes do deploy)
 40. Backup e restauração coordenados (manifesto de revisões, reaplicar exclusões)

I. RAG de referências (§4, E4)
 41. Indexação do corpus Markdown (rag/docs/) versionada, validada antes de ativar, com rollback para o índice anterior
 42. Recuperação com fonte, seção e limitações; busca direta como padrão

J. Qualidade e CI (§8, §11, §12)
 43. Testes existentes continuam passando (48 testes, 16 verificações JEV, compileall, guardrails 44.394 combinações)
 44. Cobertura nova por requisito REQ-01 a REQ-11 da matriz da §11 (avalie cada REQ separadamente: 0–3)
 45. Pipeline de CI conforme §12

K. Prontidão para o protótipo web (adendo D acima)
 46. A API sobe localmente com um comando (compose ou script), com Postgres/Chroma/RabbitMQ locais
 47. Modo local com provedores falsos (LLM, JEV, Places) selecionável por variável de ambiente, sem chaves reais
 48. CORS para http://localhost:5173, OpenAPI acessível em /openapi.json, dados sintéticos de seed (2 contas)
 49. Existe algum cliente/frontend no repositório? Avalie o que pode ser reaproveitado

L. Conclusão do check-in e rastreabilidade (adendos A e B acima)
 50. Existe hoje alguma forma de encerrar/apagar a conversa ativa além da substituição por outra? Como o código apaga mensagens, recibos de turno e checkpoints?
 51. Manifesto de execução: o código registra versões de prompt, esquemas de ferramentas, políticas, modelo/provedor/parâmetros, embeddings/índice e commit por turno e por job?
 52. Tracing: há OpenTelemetry (ou equivalente), propagação de trace_id/request_id pelo outbox até o worker, e spans por fase do turno, sem conteúdo?
 53. Avaliação reproduzível: existe runner de cenários com modelos falsos determinísticos, baseline versionado, relatório por execução e gate de regressão no CI?
 54. Higiene de privacidade: algum log, span ou artefato contém texto de conversa, argumentos de ferramenta ou coordenadas? (procure no código; teste de strings sentinela se existir)

M. Anonimização / desidentificação de dados pessoais (adendo C acima)
 55. Existe detecção e mascaramento de identificadores (CPF, telefone, e-mail, endereço, nomes, locais) antes de qualquer envio a provedor externo? Onde, e com qual cobertura?
 56. Há matriz de política por destino (Groq conversa, JEV triagem, JEV classificação, Groq síntese, Places, logs) e ela é aplicada também aos resultados de ferramentas enviados ao modelo?
 57. Comportamento em falha do filtro: fecha (não envia) ou envia o texto bruto?
 58. O detector roda 100% local (sem chamar serviço externo)? Marcadores são consistentes dentro da chamada e a tabela de substituição NÃO é persistida?
 59. Existe corpus sintético em pt-BR com identificadores rotulados e medição de recall/precisão por tipo? Existe teste de regressão da triagem com e sem minimização?

### Formato do relatório (salve em docs/AUDITORIA_ARQUITETURA.md)

1. Resumo executivo: nota média, contagem de itens por nota (0/1/2/3), estado de cada entrega E0–E6 (§10) e os 5 maiores riscos.
2. Tabela principal: `# | Item | Nota (0–3) | Evidência (arquivo:linha) | O que falta`.
3. Tabela dos REQ-01..REQ-14 (REQ-12 a REQ-14 são os adendos A, B e C) com nota e o teste que os cobre (ou a ausência dele).
4. Divergências: onde o código faz algo diferente da spec (não só "falta").
5. Resultado real dos comandos da linha de base.
6. Backlog ordenado por dependência (E0 → E1 → E2 → E3/E4 → E5 → E6), listando para cada item pendente, marcado como [BACKEND] ou [FRONTEND]: arquivos a criar/alterar, estimativa (P/M/G) e o teste de aceite.

Seja cético e específico. Se algo for "decisão em aberto" na spec (provedor de identidade, servidor ASGI, ferramenta de migração, cliente AMQP, destino de logs), não penalize a ausência, mas registre qual escolha o código assumiu.

## Saídas obrigatórias (os prompts 2 e 3 dependem delas)

1. `docs/AUDITORIA_ARQUITETURA.md` (formato acima).
2. `docs/BACKLOG.md`, com dois blocos separados: **[BACKEND]** (por entrega E0 a E6, com arquivos, tamanho P/M/G e teste de aceite; inclua explicitamente os adendos A, B e C e o item "modo local para o frontend": provedores falsos, seed de 2 contas, token de DEV, CORS, OpenAPI) e **[FRONTEND]** (o que o protótipo web precisará e hoje não existe).
3. Uma lista curta "Decisões que dependem de mim" com tudo que a auditoria achou ambíguo ou em aberto.

Não implemente nada, não altere código existente. Ao terminar, mostre o resumo executivo e diga que os prompts 2 e 3 já podem ser iniciados.
