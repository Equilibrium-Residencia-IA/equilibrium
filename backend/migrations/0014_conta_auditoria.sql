-- B6.4 ciclo de vida da conta e B6.5 auditoria de dados. Nenhuma das duas tabelas guarda conteúdo pessoal.
-- `auditoria_dados` não tem FK para `usuarios`: o evento de exclusão precisa sobreviver à conta (retenção própria).
CREATE TABLE IF NOT EXISTS auditoria_dados (
    id bigserial PRIMARY KEY,
    ocorrido_em timestamptz NOT NULL DEFAULT now(),
    usuario_id uuid NOT NULL,
    acao text NOT NULL,
    recurso_tipo text NOT NULL,
    recurso_id text,
    resultado text NOT NULL CHECK (resultado IN ('ok', 'conflito', 'nao_encontrado', 'invalido', 'indisponivel', 'erro')),
    request_id text
);
CREATE INDEX IF NOT EXISTS auditoria_dados_usuario ON auditoria_dados (usuario_id, ocorrido_em);

-- Índice mínimo de exclusões: só ids, o hash HMAC da identidade externa e o estado. Sem FK (sobrevive à conta e,
-- depois de B6.7, vai para fora do alcance dos backups restauráveis).
CREATE TABLE IF NOT EXISTS exclusoes_conta (
    usuario_id uuid PRIMARY KEY,
    diario_id uuid NOT NULL,
    identidade_hash text NOT NULL,
    estado text NOT NULL DEFAULT 'bloqueada' CHECK (estado IN ('bloqueada', 'concluida')),
    solicitado_em timestamptz NOT NULL DEFAULT now(),
    concluido_em timestamptz
);
