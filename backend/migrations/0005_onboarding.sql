-- E3: anamnese determinística. Segue docs/arquitetura-backend.md §1 e §2
-- (formularios_anamnese · campos_anamnese). O questionário ainda está em aberto: estas
-- tabelas guardam qualquer versão publicada, sem coluna por pergunta.

CREATE TABLE IF NOT EXISTS formularios_anamnese (
    versao text PRIMARY KEY,
    estado text NOT NULL DEFAULT 'rascunho',
    publicado_em timestamptz
);

CREATE TABLE IF NOT EXISTS campos_anamnese (
    versao text NOT NULL REFERENCES formularios_anamnese(versao) ON DELETE CASCADE,
    campo_id text NOT NULL,
    chave_semantica text NOT NULL,
    tipo text NOT NULL,
    tipo_memoria text NOT NULL,
    modelo_texto text NOT NULL,
    regras jsonb NOT NULL DEFAULT '{}'::jsonb,
    ordem integer NOT NULL DEFAULT 0,
    PRIMARY KEY (versao, campo_id)
);

-- Uma versão publicada é imutável (§2): o repositório só grava campos de versões ainda
-- em rascunho (`publicar` recusa versão existente). Sem gatilho aqui porque o migrar.py
-- separa os comandos por ponto e vírgula.

-- Valor bruto da resposta, para o app reapresentar o formulário preenchido.
ALTER TABLE memorias_perfil ADD COLUMN IF NOT EXISTS valor_onboarding jsonb;
