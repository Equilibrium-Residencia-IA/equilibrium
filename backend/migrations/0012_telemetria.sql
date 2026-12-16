CREATE TABLE IF NOT EXISTS telemetria_eventos (
    id bigserial PRIMARY KEY,
    criado_em timestamptz NOT NULL DEFAULT now(),
    servico text NOT NULL,
    tipo text NOT NULL,
    request_id text,
    duracao_ms double precision NOT NULL,
    sucesso boolean NOT NULL,
    codigo_erro text,
    dados jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_telemetria_tipo_criado
    ON telemetria_eventos (tipo, criado_em DESC);
