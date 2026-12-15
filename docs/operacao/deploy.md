# Implantação e persistência

[Documentação](../README.md)

[Ambiente e variáveis](../desenvolvimento/ambiente-local.md) · [Saúde da API](../api/contrato.md#35-saúde) · [Falhas comuns](../api/integracao.md#troubleshooting)

## Implantação e dados persistentes

O Compose versionado é de desenvolvimento. `docker compose up -d --build --wait` sobe `postgres`, `rabbitmq`, `api` e `worker`. API e worker usam a mesma receita de imagem Python 3.12 slim, com Torch CPU, pacote instalado e corpus Markdown. O `Dockerfile` é endurecido com usuário não-root `app` e sem `ENV AMBIENTE=dev` embutido, aplicando as migrações antes de executar Uvicorn. O worker sobrescreve esse comando com `SERVICO=worker` para executar seu próprio script. Os dois aguardam as sondas de PostgreSQL e RabbitMQ. Em uma base nova, espere a API terminar o migrador antes de semear ou consumir jobs. Use `docker compose exec api python backend/scripts/semear.py` para criar as contas de desenvolvimento e consulte `/ready` antes do tutorial.

O Compose fixa `AMBIENTE=dev` nos serviços de aplicação e mapeia as portas 5432, 5672, 15672 e 8000 sem restringir o bind a loopback. Em `AMBIENTE=prod`, a trava clínica exige aprovação explícita e `DB_POOL_MAX` controla o limite de conexões do pool PostgreSQL por processo. Os volumes são `pgdata` (PostgreSQL), `rabbitmqdata` (RabbitMQ) e `dados` (compartilhado por API e worker em `/app/backend/dados`). Para construir e ativar o índice usado pelos contêineres, rode `docker compose exec api python -m equilibrium.rag.referencias construir`. A ativação altera o ponteiro no volume compartilhado.

Dokploy é o destino mencionado no Compose. Uma implantação precisa de configuração própria para rede, credenciais, aprovação clínica, migrações, serviços e persistência. O repositório inclui Dockerfile e Compose de desenvolvimento. A configuração de produção do Dokploy e o workflow de implantação não estão versionados. [Compose](../../docker-compose.yml) · [Dockerfile](../../backend/Dockerfile) · [Caminho de dados](../../backend/src/equilibrium/config.py)

Um backup PostgreSQL contém contas, histórico, Perfil, ações e resultados de relatório. Momentos e o índice de referências estão no filesystem do Chroma. O ponteiro de referências também pertence ao filesystem. Um plano de restauração só recupera o domínio completo quando reconstitui essas partes de maneira coerente. Compartilhamento do filesystem e operação multiprocesso em um servidor diferente do teste local exigem validação da implantação. [Estrutura da persistência](../../backend/migrations/) · [Chroma local](../../backend/src/equilibrium/integracoes/armazenamento.py) · [Ponteiro](../../backend/src/equilibrium/integracoes/referencias.py#L169)
