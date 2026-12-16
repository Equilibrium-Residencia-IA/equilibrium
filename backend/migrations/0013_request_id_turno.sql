-- Adendo B: um request_id recupera as versões da execução (`repro --request-id`). Só o identificador, nunca conteúdo.
ALTER TABLE turnos ADD COLUMN IF NOT EXISTS request_id text;
CREATE INDEX IF NOT EXISTS turnos_request_id ON turnos (request_id) WHERE request_id IS NOT NULL;
