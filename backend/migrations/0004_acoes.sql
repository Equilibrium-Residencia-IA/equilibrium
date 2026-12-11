-- E3: ações de domínio. Segue docs/arquitetura-backend.md §2 "PostgreSQL" (acoes_dominio).
-- ID estável emitido antes da escrita; o alvo de um Momento é referência externa (ChromaDB).

CREATE TABLE IF NOT EXISTS acoes_dominio (
    id uuid PRIMARY KEY,
    usuario_id uuid NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    diario_id uuid NOT NULL REFERENCES diarios(id) ON DELETE CASCADE,
    turno_id uuid REFERENCES turnos(id) ON DELETE SET NULL,
    dominio text NOT NULL,
    operacao text NOT NULL,
    alvo_id text NOT NULL,
    estado text NOT NULL DEFAULT 'pendente',
    revisao_esperada bigint,
    revisao_efetivada bigint,
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    vence_em timestamptz,
    criado_em timestamptz NOT NULL DEFAULT now(),
    atualizado_em timestamptz NOT NULL DEFAULT now()
);

-- Pendências por diário e alvo (reconciliação e leitura consistente do worker).
CREATE INDEX IF NOT EXISTS acoes_dominio_pendentes
    ON acoes_dominio (diario_id, alvo_id) WHERE estado IN ('pendente', 'incerto');
CREATE INDEX IF NOT EXISTS acoes_dominio_turno ON acoes_dominio (turno_id);
