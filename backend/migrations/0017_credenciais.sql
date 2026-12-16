-- Login próprio por e-mail e senha (decisão 1 em aberto: este é o provedor local; trocar o provedor mexe só aqui e em api/rotas_auth.py).
-- Nunca guardamos a senha: só o hash (scrypt, com sal). Tokens de renovação e de redefinição também só existem em hash.
CREATE TABLE IF NOT EXISTS credenciais (
    usuario_id uuid PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
    email text NOT NULL UNIQUE,
    senha_hash text NOT NULL,
    falhas integer NOT NULL DEFAULT 0,
    bloqueado_ate timestamptz,
    criado_em timestamptz NOT NULL DEFAULT now(),
    atualizado_em timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessoes_renovacao (
    token_hash text PRIMARY KEY,
    usuario_id uuid NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    criado_em timestamptz NOT NULL DEFAULT now(),
    expira_em timestamptz NOT NULL,
    revogado_em timestamptz
);
CREATE INDEX IF NOT EXISTS sessoes_renovacao_usuario_idx ON sessoes_renovacao (usuario_id);

CREATE TABLE IF NOT EXISTS redefinicoes_senha (
    token_hash text PRIMARY KEY,
    usuario_id uuid NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    criado_em timestamptz NOT NULL DEFAULT now(),
    expira_em timestamptz NOT NULL,
    usado_em timestamptz
);
CREATE INDEX IF NOT EXISTS redefinicoes_senha_usuario_idx ON redefinicoes_senha (usuario_id);
