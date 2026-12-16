ALTER TABLE jobs_relatorio DROP COLUMN IF EXISTS manifest_hash;
ALTER TABLE turnos DROP COLUMN IF EXISTS manifest_hash;
DROP TABLE IF EXISTS manifestos_execucao;
