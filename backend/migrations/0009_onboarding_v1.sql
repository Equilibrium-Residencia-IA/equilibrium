-- Questionário de onboarding v1: texto da pergunta, uso e marca de sensível por campo; texto livre da resposta.
-- A versão `anamnese-v1` é publicada por `scripts/publicar_formulario.py` (imutável depois de publicada).

ALTER TABLE campos_anamnese ADD COLUMN IF NOT EXISTS pergunta text NOT NULL DEFAULT '';
ALTER TABLE campos_anamnese ADD COLUMN IF NOT EXISTS uso text NOT NULL DEFAULT '';
ALTER TABLE campos_anamnese ADD COLUMN IF NOT EXISTS sensivel boolean NOT NULL DEFAULT false;
ALTER TABLE memorias_perfil ADD COLUMN IF NOT EXISTS texto_livre_onboarding text;
