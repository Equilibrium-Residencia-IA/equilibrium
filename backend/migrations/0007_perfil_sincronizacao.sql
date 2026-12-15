-- E3: revisão de sincronização entre Perfil e onboarding.
ALTER TABLE memorias_perfil ADD COLUMN IF NOT EXISTS revisao_sincronizacao bigint;
