UPDATE mensagens_outbox SET estado_publicacao = 'pendente' WHERE estado_publicacao = 'abandonada';
ALTER TABLE mensagens_outbox DROP CONSTRAINT IF EXISTS outbox_estado_ck;
ALTER TABLE mensagens_outbox ADD CONSTRAINT outbox_estado_ck CHECK (estado_publicacao IN ('pendente', 'enviada'));
ALTER TABLE jobs_relatorio DROP COLUMN IF EXISTS ultima_publicacao;
ALTER TABLE jobs_relatorio DROP COLUMN IF EXISTS republicacoes;
ALTER TABLE jobs_relatorio DROP COLUMN IF EXISTS proxima_tentativa;
