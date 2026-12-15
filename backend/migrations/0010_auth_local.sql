-- E7: autenticação local com credenciais e sessões de refresh token.

CREATE TABLE IF NOT EXISTS credenciais_locais (
    usuario_id uuid PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
    email text NOT NULL UNIQUE,
    senha_hash text NOT NULL,
    criado_em timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessoes_refresh (
    token_hash text PRIMARY KEY,
    usuario_id uuid NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    expira_em timestamptz NOT NULL,
    revogado_em timestamptz,
    criado_em timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_sessoes_refresh_usuario_id
    ON sessoes_refresh (usuario_id);
