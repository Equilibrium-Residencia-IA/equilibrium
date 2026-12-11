-- E5: Relatórios assíncronos. Tabelas seguem docs/arquitetura-backend.md §2 "PostgreSQL"
-- (jobs_relatorio, mensagens_outbox, relatorios) e §5 "Broker e relatórios".

CREATE TABLE IF NOT EXISTS jobs_relatorio (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    relatorio_id text NOT NULL UNIQUE,
    diario_id uuid NOT NULL REFERENCES diarios(id) ON DELETE CASCADE,
    inicio date NOT NULL,
    fim date NOT NULL,
    sintese boolean NOT NULL DEFAULT false,
    chave_idempotencia text,
    hash_pedido text,
    estado text NOT NULL DEFAULT 'pendente',
    tentativas integer NOT NULL DEFAULT 0,
    token_tentativa text,
    token_valido_ate timestamptz,
    codigo_erro text,
    correlacao text,
    criado_em timestamptz NOT NULL DEFAULT now(),
    CHECK (inicio <= fim)
);

-- Chave de idempotência única por diário (§2).
CREATE UNIQUE INDEX IF NOT EXISTS jobs_relatorio_chave_por_diario
    ON jobs_relatorio (diario_id, chave_idempotencia)
    WHERE chave_idempotencia IS NOT NULL;

-- Reprocessamento por estado (§5).
CREATE INDEX IF NOT EXISTS jobs_relatorio_reprocessar
    ON jobs_relatorio (estado) WHERE estado IN ('pendente', 'processando');

CREATE TABLE IF NOT EXISTS mensagens_outbox (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id uuid NOT NULL REFERENCES jobs_relatorio(id) ON DELETE CASCADE,
    tipo text NOT NULL,
    versao integer NOT NULL DEFAULT 1,
    estado_publicacao text NOT NULL DEFAULT 'pendente',
    tentativas integer NOT NULL DEFAULT 0,
    proxima_tentativa timestamptz,
    criado_em timestamptz NOT NULL DEFAULT now()
);

-- Publicações pendentes (§5).
CREATE INDEX IF NOT EXISTS mensagens_outbox_pendentes
    ON mensagens_outbox (estado_publicacao) WHERE estado_publicacao = 'pendente';

CREATE TABLE IF NOT EXISTS relatorios (
    id text PRIMARY KEY,  -- ID público (= jobs_relatorio.relatorio_id)
    job_id uuid NOT NULL UNIQUE REFERENCES jobs_relatorio(id) ON DELETE CASCADE,
    revisao_diario bigint,
    contagens jsonb,
    cobertura jsonb,
    estado_sintese text,
    observacoes text,
    gerado_em timestamptz
);
