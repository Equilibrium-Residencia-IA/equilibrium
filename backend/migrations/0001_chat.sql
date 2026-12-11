-- E2: contas e Chat. Tabelas seguem docs/arquitetura-backend.md §2 "PostgreSQL".
-- IDs internos são UUID (gen_random_uuid, nativo do Postgres 13+). `diarios.id` é o
-- próprio diario_id usado para escopar o ChromaDB. Revisões e ordem são bigint.

CREATE TABLE IF NOT EXISTS usuarios (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    emissor_identidade text NOT NULL,
    id_externo text NOT NULL,
    fuso_iana text,
    estado text NOT NULL DEFAULT 'ativo',
    criado_em timestamptz NOT NULL DEFAULT now(),
    atualizado_em timestamptz NOT NULL DEFAULT now(),
    UNIQUE (emissor_identidade, id_externo)
);

CREATE TABLE IF NOT EXISTS diarios (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id uuid NOT NULL UNIQUE REFERENCES usuarios(id) ON DELETE CASCADE,
    revisao bigint NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS conversas (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id uuid NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    estado text NOT NULL DEFAULT 'ativa',
    inicio timestamptz NOT NULL DEFAULT now(),
    encerramento timestamptz
);

-- Uma conversa ativa por usuário (§2).
CREATE UNIQUE INDEX IF NOT EXISTS conversas_ativa_por_usuario
    ON conversas (usuario_id) WHERE estado = 'ativa';

CREATE TABLE IF NOT EXISTS turnos (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversa_id uuid NOT NULL REFERENCES conversas(id) ON DELETE CASCADE,
    chave_idempotencia text NOT NULL,
    hash_requisicao text NOT NULL,
    data_local date NOT NULL,
    estado text,
    codigo text,
    recibo jsonb,
    criado_em timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversa_id, chave_idempotencia)
);

CREATE TABLE IF NOT EXISTS mensagens (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversa_id uuid NOT NULL REFERENCES conversas(id) ON DELETE CASCADE,
    turno_id uuid REFERENCES turnos(id) ON DELETE SET NULL,
    ordem bigint NOT NULL,
    papel text NOT NULL,
    texto text NOT NULL,
    UNIQUE (conversa_id, ordem)
);
