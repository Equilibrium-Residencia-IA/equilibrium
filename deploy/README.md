# Deploy no Dokploy

Compose: `deploy/docker-compose.dokploy.yml`. Imagem única (`backend/Dockerfile`) para a API, o worker e a migração.
Contexto de build = raiz do repositório.

| Serviço | O que faz | Exposto? |
|---|---|---|
| `postgres` (17.9) | dados da aplicação | não (rede interna) |
| `rabbitmq` (4.2) | fila de relatórios | não |
| `chroma` (1.5.9, mesma versão do cliente) | Momentos e referências | não |
| `migracao` | `python backend/scripts/migrar.py`, uma vez, antes de tudo | não |
| `api` | `uvicorn equilibrium.api.app:criar_app_producao` | **só ela** (`expose: 8000`; o Dokploy roteia o domínio) |
| `worker` | publicador da outbox, reconciliadores, retomada de exclusões de conta e consumidor | não |

Nenhuma porta é publicada no host. Volumes nomeados: `pgdata`, `rabbitmqdata`, `chromadata`, `modelos` (cache dos modelos de embedding) e `dados` (estado local em `EQ_DADOS_DIR=/data`).

## Variáveis (configure no Dokploy; nada disso entra na imagem nem no repositório)

Obrigatórias, o compose se recusa a subir sem elas: `POSTGRES_PASSWORD`, `RABBITMQ_PASSWORD`, `JWT_SECRET`, `EXCLUSOES_SEGREDO`.

Opcionais (padrão em negrito): `ENVIRONMENT` (**homologacao**), `EQ_IMAGEM` (imagem já construída), `HABILITAR_GROQ`, `HABILITAR_JEV`,
`HABILITAR_PLACES` (todas **0**), `GROQ_API_KEY`, `GOOGLE_PLACES_API_KEY`, `EQ_CONTA_CICLO_DE_VIDA` (vazio; `1` abre a exportação e a
exclusão de conta fora de local/homologação, só depois de aprovar prazos e forma de entrega), `OTEL_EXPORTER_OTLP_ENDPOINT`.

Em homologação use só dados sintéticos. `EQ_PROVIDERS=fake` não existe aqui de propósito: provedores falsos só rodam com `ENVIRONMENT=local`.

## Ensaiar na sua máquina

```powershell
$env:POSTGRES_PASSWORD="troque"; $env:RABBITMQ_PASSWORD="troque"; $env:JWT_SECRET="troque"; $env:EXCLUSOES_SEGREDO="troque"
docker compose -p eq-teste -f deploy/docker-compose.dokploy.yml -f deploy/docker-compose.teste-local.yml up --build -d
curl http://127.0.0.1:8000/ready      # postgres e rabbitmq "ok"
docker compose -p eq-teste -f deploy/docker-compose.dokploy.yml -f deploy/docker-compose.teste-local.yml down -v
```

A sobreposição `docker-compose.teste-local.yml` só publica a API em `127.0.0.1:8000`. Não use no Dokploy.

## Atualizar a versão

1. Construa e publique a imagem (ou deixe o Dokploy construir). 2. O deploy roda `migracao` antes da API e do worker; as migrações são
reversíveis (`python backend/scripts/migrar.py --reverter N`). 3. Depois de restaurar um backup, rode `python backend/scripts/reaplicar_exclusoes.py`
**antes de reabrir o tráfego** (apaga de novo conversas concluídas e contas excluídas).

## Smoke pós-deploy

`backend/scripts/smoke_deploy.py` confere a API publicada de ponta a ponta com dados sintéticos: saúde e prontidão, limites, sessão, turno
(repetido com a mesma chave), Momento, relatório até `concluido` (o worker precisa estar de pé), rastreio por `request_id` e limpeza.

```powershell
$env:EQ_SMOKE_TOKEN = "<token da conta de smoke>"
python backend/scripts/smoke_deploy.py --url https://api.exemplo --logs-cmd "docker compose -p <projeto> logs --no-log-prefix api worker"
```

- **Conta dedicada ao smoke, sem conversa ativa.** Se a conta já tem conversa ativa o smoke reprova e a preserva (não apaga conversa de ninguém).
- **Sessão:** o provedor de identidade ainda está em aberto (decisão 1); passe o token da conta de smoke em `--token` ou `EQ_SMOKE_TOKEN`. Só com `ENVIRONMENT=local` existe `--token-dev dev-1`.
- **`--logs-cmd`/`--logs`** (opcional) lê os logs depois do fluxo e confere que cada `request_id` aparece em `request.completed` e que o texto do turno não está em nenhuma linha.
- Com provedores reais o modelo decide se cria Momento; use `--exigir-momento` só com provedores falsos. Com Groq desabilitado o turno de homologação não responde: o smoke reprova, de propósito.
- Saída: uma linha por etapa; código 0 (aprovado) ou 1. Nunca imprime token, mensagem ou resposta.

Depois de restaurar um backup, rode o smoke antes de reabrir o tráfego (`docs/RESTAURACAO.md`).

## Limites

Mensagem, página e intervalos são configuração, publicados em `GET /v1/limites` (sem sessão). Veja `docs/LIMITES.md`.
