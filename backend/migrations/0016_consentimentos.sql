-- Aceite dos Termos (decisão 10a, §6): prova do consentimento por finalidade e por versão do termo.
-- Não guarda conteúdo pessoal. Some junto com a conta (cascata). `revogado_em` permite retirar o consentimento.
CREATE TABLE IF NOT EXISTS consentimentos (
    usuario_id uuid NOT NULL REFERENCES usuarios (id) ON DELETE CASCADE,
    finalidade text NOT NULL CHECK (finalidade IN ('termos_e_privacidade', 'dados_de_saude')),
    versao_termo text NOT NULL,
    aceito_em timestamptz NOT NULL DEFAULT now(),
    revogado_em timestamptz,
    request_id text,
    PRIMARY KEY (usuario_id, finalidade, versao_termo)
);
