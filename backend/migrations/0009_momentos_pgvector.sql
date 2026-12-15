CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS momentos (
    id text PRIMARY KEY,
    diario_id uuid NOT NULL REFERENCES diarios(id) ON DELETE CASCADE,
    revisao bigint NOT NULL DEFAULT 1 CHECK (revisao >= 1),
    resumo text NOT NULL,
    trecho_original text NOT NULL,
    categoria text NOT NULL,
    envolve_conflito boolean NOT NULL,
    data_do_acontecimento date,
    data_do_registro date NOT NULL,
    estado_classificacao text NOT NULL,
    emocoes jsonb NOT NULL DEFAULT '[]'::jsonb,
    embedding vector(384) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_momentos_diario_registro
    ON momentos (diario_id, data_do_registro, id);

CREATE INDEX IF NOT EXISTS idx_momentos_diario_acontecimento
    ON momentos (diario_id, data_do_acontecimento, id);
