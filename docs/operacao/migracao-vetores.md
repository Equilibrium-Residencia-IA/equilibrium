# Runbook de Migração de Vetores (Chroma para pgvector / PostgreSQL)

Procedimento operacional para ambientes locais ou de homologação. Não assume produção validada.

## Pré-requisitos e Janela de Reversão

- Mantenha as dependências do Chroma (`chromadb` e persistência local) instaladas e íntegras durante toda a janela de reversão.
- `REFERENCIAS_BACKEND` se aplica apenas à API (`criar_app_producao`).
- API (`criar_app_producao`) e worker (`backend/scripts/worker.py`) devem compartilhar exatamente os mesmos valores de `MOMENTOS_BACKEND` e `MOMENTOS_COLECAO_CHROMA`.
- Nunca registre segredos ou strings de conexão com credenciais em arquivos versionados. Use apenas variáveis de ambiente do processo (`DATABASE_URL` e equivalentes).

## 1. Parada de Escrita e Backup

1. Pare a API (escrita) e o worker (`backend/scripts/worker.py`) antes de qualquer backup ou cópia.
2. Faça backup do PostgreSQL (`pg_dump`) e da pasta de persistência do Chroma.

## 2. Migrações de Schema

Execute as migrações pendentes no PostgreSQL. Sem `--pgvector`, um PostgreSQL sem a extensão disponível operando com Chroma adia as migrações `0008` e `0009`. Antes do corte, prepare o schema vetorial com `--pgvector`. O backend `postgres` para Momentos ou `pgvector` para referências exige a extensão ativa.

```bash
PYTHONPATH=backend/src python backend/scripts/migrar.py --pgvector
```

## 3. Referências (`REFERENCIAS_BACKEND`)

1. Copiar coleção Chroma para `pgvector`.

```bash
PYTHONPATH=backend/src python backend/scripts/migrar_referencias_pgvector.py copiar --colecao "$COLECAO"
```

2. Validar o inventário completo copiado e ativar a versão.

```bash
PYTHONPATH=backend/src python backend/scripts/migrar_referencias_pgvector.py ativar "$ID_VERSAO"
```

3. Ativação opt-in na API.

```bash
export REFERENCIAS_BACKEND=pgvector
```

## 4. Momentos por Diário (`MOMENTOS_BACKEND`)

1. Com escrita e worker parados, importe os Momentos por diário para o PostgreSQL e confira o inventário completo (contagem por `diario_id` e revisões). O valor padrão em `bordas/chroma/momentos.py` é `"momentos"`.

```bash
PYTHONPATH=backend/src python -m equilibrium.momentos.migracao importar --diario-id "$DIARIO_ID" --colecao "${COLECAO_MOMENTOS_ORIGEM:-momentos}"
```

2. Ativação opt-in em todos os processos (API e worker com as mesmas variáveis).

```bash
export MOMENTOS_BACKEND=postgres
```

3. Suba novamente API e worker.
4. Execute `smoke.py` apenas em ambiente descartável e com o worker parado, pois o script consome a outbox.

```bash
PYTHONPATH=backend/src python backend/scripts/smoke.py
```

## 5. Reversão (Rollback para Chroma)

### Sem dados novos pós-virada

1. Pare API e worker.
2. Ajuste em todos os processos.

```bash
export REFERENCIAS_BACKEND=chroma
export MOMENTOS_BACKEND=chroma
```

3. Suba API e worker.

### Com dados posteriores à virada

1. Pare escrita e worker.
2. Exporte os Momentos do PostgreSQL por diário para uma nova coleção Chroma compartilhada (nunca reutilize coleção antiga nem deixe coleção vazia).

```bash
PYTHONPATH=backend/src python -m equilibrium.momentos.migracao exportar --diario-id "$DIARIO_ID" --colecao "$COLECAO_NOVA"
```

3. Configure em todos os processos (API e worker).

```bash
export MOMENTOS_BACKEND=chroma
export MOMENTOS_COLECAO_CHROMA="$COLECAO_NOVA"
```

4. Suba API e worker e confira o inventário completo.

## 6. Evidência Local Registrada (Referências RAG)

- Base `5ff99a7`, código RAG `87bccf9`, 633 trechos na versão `5f8c7ba9d03023d3`.
- 48 casos executados duas vezes por motor (4 threads, cache de embeddings e versão fixa no PostgreSQL), com igualdade de status, IDs, ordem e scores retornados.
- Latência medida pós-pool (`DB_POOL_MAX=10`) e query única `buscar_ativa`: `p50=22,54ms / p95=32,55ms` (antes `229,16ms / 325,03ms`, ~10x mais rápido; 4 threads, embeddings em cache).
- Carga multiusuário (`backend/scripts/carga.py`): 6 contas, 3 rodadas, concorrência 6, pico de 6 conexões PostgreSQL, `isolamento_ok: true` e `0` erros.
- Suíte integrada: `364 testes OK` em `80,3s` com `TESTAR_PGVECTOR=1 TESTAR_RABBITMQ=1`.
- O Chroma permanece como backend padrão até o cumprimento dos critérios de retirada abaixo.

## 7. Critérios para retirada definitiva do Chroma

1. Equivalência em 48 consultas sem perda de fonte aceita via `avaliar_ia.py --comparar`.
2. Latência p95 dentro do orçamento validado sob carga multiusuário (`carga.py` com isolamento 100%).
3. Migração e rollback com dados posteriores ensaiados por diário.
4. Janela de observação estável em homologação/produção com `REFERENCIAS_BACKEND=pgvector` e `MOMENTOS_BACKEND=pgvector`.
5. Auditoria de scripts legados que ainda consomem Chroma.
