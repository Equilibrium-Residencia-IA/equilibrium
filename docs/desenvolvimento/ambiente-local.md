# Ambiente de desenvolvimento

[Documentação](../README.md)

Partindo de uma cópia de desenvolvimento com Python 3.12 ou superior, este é o fluxo de inicialização da versão auditada. Os comandos de migração e semeadura escrevem no banco apontado por `DATABASE_URL`.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e ./backend
python -m pip install -r backend/requirements-dev.txt

docker compose up -d --wait postgres rabbitmq
python backend/scripts/migrar.py
python backend/scripts/semear.py
AMBIENTE=dev uvicorn equilibrium.api.principal:app --host 127.0.0.1 --port 8000
```

O worker roda em outro processo (`SERVICO=worker`), com o mesmo banco, broker e caminho de Chroma da API. As dependências do pacote incluem `psycopg-pool` (sem `openai`, `rich` ou `langgraph-checkpoint-sqlite`).

```sh
AMBIENTE=dev SERVICO=worker python backend/scripts/worker.py
```

As sondas públicas são `/health` e `/ready`. A documentação OpenAPI padrão do FastAPI fica em `/docs` e `/openapi.json`. A prontidão verifica um `SELECT 1` e abertura de conexão com RabbitMQ. A sonda não valida migrações, índice, Chroma, provedores ou consumidor ativo. Para autenticar uma conta de desenvolvimento, um operador obtém o UUID criado pela semeadura e emite o token com a função `equilibrium.bordas.identidade.emitir_token` no mesmo ambiente. [Configuração da API](../../backend/src/equilibrium/api/app.py#L49) · [Prontidão](../../backend/src/equilibrium/api/rotas_saude.py) · [Emissor de desenvolvimento](../../backend/src/equilibrium/bordas/identidade.py#L33)

Depois de subir o backend, [prepare o índice de referências](../ia/rag.md#preparar-o-índice) e [obtenha um token de desenvolvimento](../api/integracao.md#obtenha-um-token-e-confira-sua-conta).

## Variáveis de ambiente

**Onde configurar:** `.env` na raiz do repositório (dev) ou a aba **Environment** do serviço
no Dokploy (produção). O Compose de desenvolvimento repassa somente as chaves presentes no bloco `environment` de cada serviço. Para ajustar outras variáveis em contêiner, declare-as no ambiente do serviço correspondente.

> ⚠️ **A chave sozinha não habilita nada.** A composição da API e do worker requer a flag
> `HABILITAR_<DESTINO>=true` (§6). O parser aceita também `1`, `sim` e `yes`, sem distinção de maiúsculas.

### Ambiente, identidade e conexões

| Variável | Exemplo | Para quê |
|---|---|---|
| `AMBIENTE` | `dev` | `dev` libera os textos clínicos em rascunho e o segredo padrão. Qualquer valor diferente de `dev` (incluindo variável ausente) falha fechado para `JWT_SECRET` vazio, em branco ou padrão e exige textos clínicos aprovados. |
| `JWT_SECRET` | `uma-string-aleatoria-com-32+caracteres` | Assina os tokens. Use pelo menos 32 caracteres em implantação. A checagem atual não impõe comprimento mínimo. |
| `DATABASE_URL` | `postgresql://equilibrium:equilibrium@localhost:5432/equilibrium` | PostgreSQL (contas, chat, perfil, jobs, outbox). |
| `RABBITMQ_URL` | `amqp://guest:guest@localhost:5672/%2f` | Filas dos relatórios. |

### Provedores externos (chave + flag)

| Chave | Flag | Para quê | Onde obter |
|---|---|---|---|
| `OPENCODE_API_KEY` | `HABILITAR_JEV=true` | Triagem de risco + classificação emocional (JEV). | opencode.ai |
| `GROQ_API_KEY` | `HABILITAR_GROQ=true` | Modelo conversacional da API e síntese do worker. | console.groq.com |
| `GOOGLE_PLACES_API_KEY` | `HABILITAR_PLACES=true` | Busca de UPA/UBS/CAPS no apoio próximo. | Google Cloud → Places API |

Comportamento sem cada um:

| Falta | Efeito |
|---|---|
| JEV (chave ou flag) | Todo turno retorna `estado: "triagem_indisponivel"`, sem efeitos. |
| Groq (chave ou flag) | Turnos que chegam à etapa do modelo falham com `503 turno_falhou`, sem efeitos. No worker, a síntese fica indisponível para períodos com Momentos, e os agregados são preservados. |
| Places (chave ou flag) | `/v1/apoio-proximo` responde `estado: "indisponivel"`. |

### Opcionais (ajuste fino)

| Variável | Padrão | Efeito |
|---|---|---|
| `GROQ_MODELO` | `openai/gpt-oss-120b` | Modelo de conversa e de síntese. O worker usa temperatura 0,2, timeout de 20 s e zero retentativas no cliente Groq. |
| `JEV_URL`, `JEV_MODELO` | Endpoint SystemOne do OpenCode, modelo `jev-1.14` | Destino e modelo para triagem e classificação. |
| `JEV_USER_AGENT`, `JEV_TIMEOUT_SEGUNDOS` | `Equilibrium/1.0`, `5` | Cabeçalho User-Agent e timeout da chamada JEV. |
| `PRAZO_MODELO_SEGUNDOS` | `30` | Timeout por chamada ao modelo. |
| `TENTATIVAS_MODELO` | `2` | Retries do SDK do Groq. |
| `PRAZO_TURNO_SEGUNDOS` | `60` | Prazo total do turno. |
| `DESFAZER_JANELA_HORAS` | `24` | Janela para `POST /v1/acoes/{id}/desfazer`. |
| `APOIO_JANELA_MINUTOS` | `15` | Validade do alerta para apoio próximo. |
| `APOIO_LIMITE_BUSCAS` | `5` | Buscas de apoio por usuário na janela. |
| `APOIO_LIMITE_JANELA_SEGUNDOS` | `600` | Janela do limite acima. |
| `MINIMIZAR_GROQ` | `0` | `1` ativa a remoção de identificadores no envio ao modelo. |
| `FILTRO_IDENTIFICADORES_JEV` | `0` | `1` ativa o filtro no classificador emocional. |
| `GUARDRAILS_AUDITORIA` | — | Caminho de um `.jsonl` para a auditoria dos guardrails. |
| `SERVICO` / `VERSAO` | `api` / `0.1.0` | Campos `service`/`version` dos logs em JSON (`AMBIENTE` acima também entra neles). Use `SERVICO=worker` no processo de relatórios. |
| `DB_POOL_MAX` | `10` | Tamanho máximo do pool `psycopg-pool`. |
| `MOMENTOS_BACKEND` | `pgvector` / `chroma` | Seleciona o backend de persistência/busca de momentos. |
| `REFERENCIAS_BACKEND` | `pgvector` / `chroma` | Seleciona o backend de busca das referências clínicas. |
| `SUPABASE_AUTH_URL` | — | Opcional; quando preenchida, desativa as rotas locais `/v1/auth/*`. |

### Exemplo de `.env` mínimo (dev, sem provedores)

```bash
AMBIENTE=dev
JWT_SECRET=troque-por-uma-string-aleatoria-de-32-caracteres
DATABASE_URL=postgresql://equilibrium:equilibrium@localhost:5432/equilibrium
RABBITMQ_URL=amqp://guest:guest@localhost:5672/%2f
```

Subindo assim, a API funciona para contas, chat (sem LLM), Momentos, Perfil e relatórios;
o turno responde `triagem_indisponivel`.

### Exemplo de `.env` completo (dev, com provedores)

```bash
AMBIENTE=dev
JWT_SECRET=troque-por-uma-string-aleatoria-de-32-caracteres
DATABASE_URL=postgresql://equilibrium:equilibrium@localhost:5432/equilibrium
RABBITMQ_URL=amqp://guest:guest@localhost:5672/%2f

OPENCODE_API_KEY=<sua-chave>
HABILITAR_JEV=true

GROQ_API_KEY=<sua-chave>
HABILITAR_GROQ=true

GOOGLE_PLACES_API_KEY=<sua-chave>
HABILITAR_PLACES=true
```

> **Segurança:** nunca versione o `.env` (ele está no `.gitignore`). Em produção use os
> **Secrets** do Dokploy e rotacione qualquer chave que tenha aparecido em log/terminal.
