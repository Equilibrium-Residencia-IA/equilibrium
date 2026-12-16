-- B2.7: o aceite do turno registra se a conta tinha fuso IANA válido. Sem ele, `data_local` guarda a data UTC
-- (data de registro) e expressões relativas ("ontem") não são resolvidas.
ALTER TABLE turnos ADD COLUMN IF NOT EXISTS fuso_resolvido boolean NOT NULL DEFAULT true;

-- Reversão (manual, até a ferramenta reversível da decisão 4):
--   ALTER TABLE turnos DROP COLUMN fuso_resolvido;
