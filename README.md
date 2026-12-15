# Equilibrium

Diário emocional com assistente conversacional, API multiusuário e geração assíncrona de relatórios.

[Documentação](docs/README.md) · [Arquitetura atual](docs/arquitetura/visao-geral.md) · [Contrato HTTP](docs/api/contrato.md) · [Proposta de evolução](docs/propostas/evolucao-backend.md)

| Diretório | Conteúdo |
|---|---|
| `app/` | Proposta do cliente móvel em Expo Router. |
| `backend/` | API Python, worker, migrações, scripts e testes. |
| `rag/` | Corpus de referências e pipeline de experimentação. |
| `qa/` | Planos, datasets, scripts e relatórios de QA. |

## Execução local

Com Python 3.12 ou superior, o ambiente virtual ativado e Docker Compose disponível:

```sh
python -m pip install -r backend/requirements-dev.txt -e ./backend
docker compose up -d --wait postgres rabbitmq
python backend/scripts/migrar.py
python backend/scripts/semear.py
AMBIENTE=dev uvicorn equilibrium.api.principal:app --host 127.0.0.1 --port 8000
```

Execute `AMBIENTE=dev SERVICO=worker python backend/scripts/worker.py` em outro terminal para processar relatórios. Esta documentação reflete a branch `integration/backend-v2`, com autenticação local via `/v1/auth/*` (`/cadastro`, `/login`, `/renovar`, `/sair`) e emissão de token dev no [tutorial de integração](docs/api/integracao.md).
