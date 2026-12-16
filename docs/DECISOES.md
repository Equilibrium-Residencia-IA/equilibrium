# Decisões de produto e engenharia (aprovadas)

Origem: lista "Decisões que dependem de mim" da auditoria (docs/AUDITORIA_ARQUITETURA.md), respondida em 2026-12-15. Estas decisões VALEM SOBRE o PDF e sobre os padrões assumidos pelo código quando divergirem. Onde um valor é "proposta", ele deve ser validado em homologação e pode ser revisto, mas até lá é o valor a implementar.

| # | Decisão | Resposta aprovada |
|---|---|---|
| 1 | Provedor de identidade e sessão | **Adiado.** Manter o token de DEV, ativo somente com `ENVIRONMENT=local`, isolado em um único módulo para ser trocado depois. A decisão precisa sair antes da homologação da entrega E2. Não implementar login real nem "criar conta"/"esqueci a senha" além de stubs marcados. |
| 2 | Vue vs. `web/` em JS puro | **Migrar.** O Prompt 3 lê `web/` apenas como referência de fluxos e chamadas e constrói o protótipo Vue em `frontend-proto/`. `web/` fica intacto (não apagar, não editar). |
| 3 | Chroma em produção | **Serviço HTTP na rede interna** (container separado com volume nomeado), conforme §7. Não usar `PersistentClient` compartilhado entre API e worker. Afeta B4.2 e B6.2. |
| 4 | Ferramenta de migração | **Alembic**, com `upgrade` e `downgrade` escritos à mão (SQL explícito). Se o projeto não usar SQLAlchemy, usar `yoyo-migrations` com SQL puro. Toda migração precisa ser reversível e testada. Afeta B3.8. |
| 5a | Janela de retry da idempotência ao concluir | **Preservar** o registro mínimo do recibo (ids, estado, chave de idempotência, hash do pedido, código HTTP) pelo tempo da janela de retry publicada. O conteúdo/payload é apagado na hora. |
| 5b | Efeitos já confirmados continuam desfazíveis após concluir | **Sim**, dentro da janela de desfazer (24 h). O `acoes_dominio.payload` guarda só o necessário (texto da memória anterior, resumo do efeito) e é **apagado quando a janela expira**. Esse conteúdo pertence ao Perfil/Momento, não ao chat. Documentar. |
| 5c | Substituir o chat apaga do mesmo jeito que concluir | **Sim** (A.3). Mesmo procedimento de apagamento, mesmos testes. |
| 6 | Minimização por padrão | **Ligar em homologação e local para Groq (conversa) e classificação emocional.** Triagem JEV permanece **desligada** até passar a regressão da C.4 contra a linha de base. Produção continua exigindo autorização por destino (§6). |
| 7 | Metas de recall/precisão (proposta) | Identificadores estruturados (CPF, CNPJ, e-mail, telefone, cartão): **recall ≥ 99% e precisão ≥ 95%**. Nomes, locais e organizações: **recall ≥ 90% e precisão ≥ 85%** como primeira meta. O gate reprova abaixo disso. Revisar após a primeira medição real no corpus sintético. |
| 8 | IDs públicos com prefixo | **Adotar já**: prefixo + o mesmo UUID (`trn_<uuid>`, `act_<uuid>`, `mom_<uuid>`, etc.). Antes de migrar, verificar se `web/` ou algum cliente depende do formato atual e registrar o achado. A API aceita só o formato novo após a migração (ou documentar a compatibilidade temporária). |
| 9 | Janelas e limites (proposta) | Desfazer: **24 h**. Apoio próximo: validade **15 min**, **5 buscas por 10 min** por usuário. Mensagem: até **4.000 caracteres**. Paginação: padrão **20**, máximo **100**. Relatório: intervalo máximo **366 dias**. Publicar na OpenAPI e em `docs/API_LOCAL.md` (§3 exige). Configuráveis por ambiente. |
| 10a | Aceite dos Termos | **Entra na API** (produto): ex.: `POST /v1/me/consentimentos` com versão do termo, finalidade e data; consulta do estado atual. Texto dos termos depende de revisão jurídica (§6). |
| 10b | Busca de apoio sem turno de risco | **Somente dev por enquanto.** O contrato de produção continua exigindo `turno_id` com alerta confirmado (§4). CVV e SAMU (`tel:`) ficam sempre disponíveis sem API. Mudar isso é decisão de produto futura. |
| 11 | Dependências sem versão | **Congelar tudo agora** com lockfile e hashes (`uv.lock` ou `pip-compile --generate-hashes`). Documentar como atualizar. |
| 12 | Mockup | Salvo em `docs/design/telas.webp`. |
| 13 | Base de testes | **Criar banco de testes separado** (ex.: `equilibrium_test`), nunca a base de desenvolvimento. A suíte não pode limpar a base usada no dia a dia. Afeta B0.1. |
| 14 | Dois testes vermelhos | **Corrigir na entrega E0** (B0.1 e B0.2), registrando antes/depois na auditoria. |

## Decisões adicionais (surgidas na execução da E0)

| # | Decisão | Resposta |
|---|---|---|
| 15 | Variável de ambiente | Aceitar **`ENVIRONMENT`** como nome novo, manter **`AMBIENTE`** como alias e tratar `dev` como `local`. Se as duas estiverem definidas e divergirem, `ENVIRONMENT` vence. Fail-closed: tudo que for exclusivo de dev (token de DEV, ganchos de simulação, cabeçalhos de depuração) só existe quando o valor resolvido for `local`/`dev` explicitamente; variável ausente ou valor desconhecido = comportamento de produção. Tem de haver teste para isso. |
| 16 | Provedores falsos | **`EQ_PROVIDERS=fake`** troca Groq, JEV e Places por falsos de uma vez e **não altera os `HABILITAR_*`**. No modo fake, os provedores reais nunca são chamados e as chaves nem são lidas, mesmo com `HABILITAR_*=true`. O modo fake recusa iniciar se o ambiente resolvido for de produção. |
| 17 | Nome dos comandos | Usar o pacote importável: **`python -m equilibrium.evals.run`** e **`python -m equilibrium.repro`** (no lugar de `backend.evals.run` e `backend.repro`). Os prompts em docs/prompts já foram atualizados. |
| 18 | Branch da execução | Criar um **branch próprio para a execução** (ex.: `feat/backend-e0`) a partir do estado atual; `git switch -c` leva junto as mudanças não commitadas. Ainda **sem commit sem consentimento**. Quando eu autorizar, separar em commits distintos: docs/prompts/decisões e código da E0. |

## Regras de trabalho acordadas

- **Nenhum commit sem consentimento explícito do dono.** Os agentes podem criar arquivos e rodar testes, mas não rodam `git commit`, `git push` nem abrem PR sem eu pedir. Ao fim de uma entrega, mostrem o `git status` e proponham a mensagem de commit.
- Trabalhar no branch `docs/decisoes-e-prompts` ou em branches criados a partir dele; não mexer em `feature/envelopamento-backend`.
- `web/`, `backend/scripts/prototipo.py` e os docs gerados estão não rastreados: não apagar.
- Dados sintéticos apenas; nenhuma chave real; qualquer mudança em testes, scripts ou datasets de QA existentes exige aviso prévio com arquivo, cenário, motivo e impacto (§8).
