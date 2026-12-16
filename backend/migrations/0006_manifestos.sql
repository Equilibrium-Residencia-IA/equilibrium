-- E1 / Adendo B: manifesto de execução. Registro deduplicado por hash; turnos e jobs guardam só a referência.
-- Só metadados (versões, parâmetros, flags permitidas). Nunca conteúdo de pessoa, segredos ou URLs de conexão.

CREATE TABLE IF NOT EXISTS manifestos_execucao (
    manifest_hash text PRIMARY KEY,
    conteudo jsonb NOT NULL,
    criado_em timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE turnos ADD COLUMN IF NOT EXISTS manifest_hash text REFERENCES manifestos_execucao(manifest_hash);
ALTER TABLE jobs_relatorio ADD COLUMN IF NOT EXISTS manifest_hash text REFERENCES manifestos_execucao(manifest_hash);

-- Reversão (manual, até a ferramenta de migração reversível da decisão 4):
--   ALTER TABLE jobs_relatorio DROP COLUMN manifest_hash;
--   ALTER TABLE turnos DROP COLUMN manifest_hash;
--   DROP TABLE manifestos_execucao;
