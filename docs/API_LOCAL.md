# API local (modo de desenvolvimento)

Para o protótipo web e para testes manuais. **Tudo aqui é só de desenvolvimento**: com qualquer outro ambiente
(`homologacao`, `producao`, variável ausente ou valor desconhecido), nada disto existe (fail-closed, decisão 15).

## Subir com um comando

Pré-requisitos: Docker, o venv em `.venv` com `pip install -e ./backend`.

```powershell
powershell -File backend/scripts/dev.ps1
```

O script: sobe Postgres e RabbitMQ (`docker compose`), aplica as migrações, semeia as 2 contas, inicia o worker de
relatórios e a API em `http://localhost:8000` (`PORTA_API` muda a porta). Ctrl+C encerra a API e o worker.
Esquema: `http://localhost:8000/openapi.json`. Interface: `http://localhost:8000/docs`.

> A API e o worker rodam no venv, não em contêiner. Um compose com API e worker depende do Dockerfile (E6, B6.1).

## Variáveis

| Variável | Efeito |
|---|---|
| `ENVIRONMENT=local` (alias `AMBIENTE=dev`) | Habilita token de DEV, ganchos, cabeçalhos de depuração, CORS local e o seed. `ENVIRONMENT` vence se as duas divergirem. |
| `EQ_PROVIDERS=fake` | Troca Groq, JEV e Places por falsos determinísticos. Não lê chaves, ignora `HABILITAR_*` e **recusa subir** fora de `local`. |
| `EQ_CHROMA_LOCAL_DIR` | Pasta do Chroma do modo fake (padrão `backend/dados/chroma_local`, embeddings determinísticos de 384 dimensões). |
| `CORS_ORIGENS` | Origens permitidas (padrão `http://localhost:5173`), só em `local`. |
| `DATABASE_URL`, `RABBITMQ_URL` | Já existentes; o padrão aponta para o `docker-compose.yml` da raiz. |

## Contas de seed e token

`dev-1` e `dev-2` (sintéticas), cada uma com 4 Momentos, 3 memórias do Perfil, um chat com uma troca e um relatório.
Rodar o seed de novo não duplica nada (`python backend/scripts/semear.py`, exige `ENVIRONMENT=local`).

```powershell
$tk = (Invoke-RestMethod -Method Post -Uri http://localhost:8000/dev/token -ContentType "application/json" -Body '{"conta":"dev-1"}').token
$h  = @{ Authorization = "Bearer $tk" }
Invoke-RestMethod -Uri http://localhost:8000/v1/chat/ativo -Headers $h
```

`/dev/token` não aparece no OpenAPI. O token vale 15 minutos. A emissão está isolada em `api/rotas_dev.py`
(`instalar`), o ponto a trocar quando houver provedor de identidade real.

## Turno de exemplo

```powershell
$chat = (Invoke-RestMethod -Uri http://localhost:8000/v1/chat/ativo -Headers $h).conversa.id
$corpo = [Text.Encoding]::UTF8.GetBytes('{"mensagem":"Hoje passei a tarde lendo no parque."}')
Invoke-WebRequest -UseBasicParsing -Method Post -Uri "http://localhost:8000/v1/chats/$chat/turnos" `
  -Headers @{ Authorization = "Bearer $tk"; "Idempotency-Key" = [guid]::NewGuid().ToString() } `
  -ContentType "application/json; charset=utf-8" -Body $corpo
```

O modelo falso registra um Momento quando a fala tem 3 ou mais palavras e não é pergunta; senão só conversa.

## Concluir o check-in (apaga a conversa)

```powershell
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/v1/chats/$chat/concluir" `
  -Headers @{ Authorization = "Bearer $tk"; "Idempotency-Key" = [guid]::NewGuid().ToString() } `
  -ContentType "application/json" -Body '{"confirmar_exclusao": true}'
# -> estado: concluida, mensagens_apagadas: n
```

Apaga as mensagens e o conteúdo dos recibos na hora. Momentos, Memórias e relatórios ficam, e o Desfazer vale
na janela. Depois, `GET /v1/chat/ativo` devolve `conversa: null`. 409 `turno_em_processamento` ou
`turno_em_reconciliacao` com turno em andamento; 404 se o chat é de outra conta ou já foi concluído;
422 sem `confirmar_exclusao`. Depois de restaurar um backup: `python backend/scripts/reaplicar_exclusoes.py`.

## Login (e-mail e senha)

Login próprio da API, em `/v1/auth/*` (migração `0017_credenciais`). Rotas públicas, sem sessão:

| Rota | O que faz |
|---|---|
| `POST /v1/auth/cadastro` `{email, senha}` | Cria a conta e já entra (201). 409 `email_ja_cadastrado`; 422 `email_invalido` ou `senha_fraca` (8 a 128 caracteres). |
| `POST /v1/auth/entrar` `{email, senha}` | Devolve `token` (15 min), `token_renovacao` e `expira_em_segundos`. 401 igual para e-mail desconhecido e senha errada. 5 erros seguidos bloqueiam a conta por 15 min (429). |
| `POST /v1/auth/renovar` `{token_renovacao}` | Troca o token de renovação (uso único, vale 30 dias) por um acesso novo e outro token de renovação. |
| `POST /v1/auth/sair` `{token_renovacao}` | Revoga o token de renovação (sempre 204). |
| `POST /v1/auth/esqueci-senha` `{email}` | Sempre 202. Em `local` devolve `token_dev` no lugar do e-mail (o envio ainda não existe). |
| `POST /v1/auth/redefinir-senha` `{token, senha}` | Código de uso único (30 min). Encerra as outras sessões. 422 `token_invalido`. |

A senha só existe em hash (scrypt, com sal); tokens de renovação e de redefinição, em SHA-256. Nenhuma rota registra
e-mail, senha ou token. `python backend/scripts/semear.py` dá login às contas de seed, **só em `local`**:
`voce@local.dev` (dev-1) e `voce2@local.dev` (dev-2), senha `equilibrium`. O token de DEV (`/dev/token`) continua existindo só para o painel de desenvolvedor.
Falta (produto): envio de e-mail, confirmação de e-mail, limite por IP.

## Aceite dos Termos (consentimento)

Duas finalidades separadas, `termos_e_privacidade` e `dados_de_saude`, sempre por versão do termo (vigente:
`termos-v1`, ou o valor de `TERMOS_VERSAO`). Migração `0016_consentimentos` (o `dev.ps1` e o `dev-real.ps1` já rodam `migrar.py`).

```powershell
Invoke-RestMethod -Uri "http://localhost:8000/v1/me/consentimentos" -Headers @{ Authorization = "Bearer $tk" }
# -> versao_vigente, finalidades_exigidas, itens[], completo

Invoke-RestMethod -Method Post -Uri "http://localhost:8000/v1/me/consentimentos" `
  -Headers @{ Authorization = "Bearer $tk" } -ContentType "application/json" `
  -Body '{"versao":"termos-v1","finalidades":["termos_e_privacidade","dados_de_saude"]}'
```

Aceitar é idempotente (repetir não muda a data). Versão que não é a vigente: 422 `versao_desatualizada`;
finalidade desconhecida: 422 `finalidade_invalida`. `DELETE /v1/me/consentimentos/{finalidade}` retira o
consentimento da versão vigente (404 se não havia aceite ativo). Cada operação é auditada, sem conteúdo.
Publicar uma versão nova do termo faz `completo` voltar a `false` até a pessoa aceitar de novo.
Nesta versão a API informa o estado, mas **não bloqueia** as demais rotas por falta de aceite.

## Ganchos de simulação de falha

Cabeçalho `X-Debug-Simulate` (lista separada por vírgula), por requisição. Nome desconhecido → 422
`simulacao_desconhecida`. Fora de `local` o cabeçalho é ignorado.

| Gancho | Efeito |
|---|---|
| `triagem_alerta` | O turno termina em `interrompido_por_risco` (habilita `/v1/apoio-proximo`). |
| `triagem_indisponivel` | O turno termina em `triagem_indisponivel`, sem Places. |
| `classificacao_indisponivel` | O Momento é salvo com `estado_classificacao: indisponivel`. |
| `falha_apos_gravacao` | O modelo falha depois da gravação: 503 `turno_falhou`. |
| `places_parcial` / `places_sem_resultados` / `places_indisponivel` | Estados da busca de apoio próximo. |
| `broker_lento` | Em `POST /v1/relatorios`, a publicação da outbox é adiada 30 s (o relatório fica `pendente`). |

## Cabeçalhos de depuração (só `local`)

`X-Debug-Trace-Id` e `X-Debug-Manifest-Hash` em todas as respostas. O manifesto completo está em
`manifestos_execucao`.

## O que ainda não existe

- Login real, refresh e revogação de sessão (decisão 1: adiado).
- O mesmo token de DEV não vale para o Chroma HTTP de produção (decisão 3).
- `dev/apoio-proximo` e o aceite de termos do protótipo (D.7) continuam só em `backend/scripts/prototipo.py`.
