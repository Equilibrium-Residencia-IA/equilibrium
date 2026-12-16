-- E5: reconciliação, backoff e resultado único dos relatórios (§5).
--  - `proxima_tentativa`: quando o job adiado pode voltar à fila (backoff).
--  - `republicacoes`: quantas vezes o reconciliador republicou o job (teto, depois `falhou`).
--  - `ultima_publicacao`: quando a mensagem foi publicada pela última vez (detecta fila perdida).
--  - outbox `abandonada`: a publicação esgotou as tentativas (o job vira `falhou`).
ALTER TABLE jobs_relatorio ADD COLUMN IF NOT EXISTS proxima_tentativa timestamptz;
ALTER TABLE jobs_relatorio ADD COLUMN IF NOT EXISTS republicacoes integer NOT NULL DEFAULT 0;
ALTER TABLE jobs_relatorio ADD COLUMN IF NOT EXISTS ultima_publicacao timestamptz;
ALTER TABLE mensagens_outbox DROP CONSTRAINT IF EXISTS outbox_estado_ck;
ALTER TABLE mensagens_outbox ADD CONSTRAINT outbox_estado_ck CHECK (estado_publicacao IN ('pendente', 'enviada', 'abandonada'));
