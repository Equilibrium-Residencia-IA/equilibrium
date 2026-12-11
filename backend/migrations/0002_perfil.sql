-- E3: Perfil. Tabela segue docs/arquitetura-backend.md §2 "PostgreSQL" (memorias_perfil).

CREATE TABLE IF NOT EXISTS memorias_perfil (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id uuid NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    tipo text NOT NULL,
    texto text NOT NULL,
    origem text NOT NULL,
    estado text NOT NULL DEFAULT 'ativo',
    prioritario boolean NOT NULL DEFAULT false,
    declarado_em date,
    atualizado_em date,
    revisao bigint NOT NULL DEFAULT 1,
    chave_semantica text,
    versao_formulario text
);

-- Chave semântica ativa única dentro do usuário (§2).
CREATE UNIQUE INDEX IF NOT EXISTS memorias_perfil_chave_ativa
    ON memorias_perfil (usuario_id, chave_semantica)
    WHERE estado = 'ativo' AND chave_semantica IS NOT NULL;
