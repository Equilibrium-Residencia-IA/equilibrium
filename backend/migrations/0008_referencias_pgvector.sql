CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS referencias_versoes (
    id text PRIMARY KEY,
    versao_corpus text NOT NULL,
    modelo text NOT NULL,
    configuracao jsonb NOT NULL,
    quantidade integer NOT NULL CHECK (quantidade >= 0),
    validada boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS referencias_trechos (
    versao_id text NOT NULL REFERENCES referencias_versoes(id) ON DELETE CASCADE,
    id text NOT NULL,
    texto text NOT NULL,
    metadados jsonb NOT NULL,
    embedding vector(384) NOT NULL,
    PRIMARY KEY (versao_id, id)
);

CREATE TABLE IF NOT EXISTS referencias_publicacao (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    ativa text REFERENCES referencias_versoes(id),
    anterior text REFERENCES referencias_versoes(id)
);
