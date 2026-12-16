-- B3.7: restrições de domínio e FK composta mensagem↔conversa (§2).
-- Reversão (manual até B3.8): DROP CONSTRAINT de cada uma das restrições abaixo, na ordem inversa.

-- Uma mensagem só pode apontar para um turno da MESMA conversa.
ALTER TABLE turnos ADD CONSTRAINT turnos_id_conversa_unico UNIQUE (id, conversa_id);
ALTER TABLE mensagens DROP CONSTRAINT IF EXISTS mensagens_turno_id_fkey;
ALTER TABLE mensagens ADD CONSTRAINT mensagens_turno_da_conversa_fk
    FOREIGN KEY (turno_id, conversa_id) REFERENCES turnos (id, conversa_id) ON DELETE SET NULL (turno_id);

ALTER TABLE usuarios ADD CONSTRAINT usuarios_estado_ck CHECK (estado IN ('ativo', 'bloqueado', 'excluido'));
-- `concluida` já fica prevista para o encerramento do check-in (Adendo A).
ALTER TABLE conversas ADD CONSTRAINT conversas_estado_ck CHECK (estado IN ('ativa', 'encerrada', 'concluida'));
ALTER TABLE turnos ADD CONSTRAINT turnos_estado_ck
    CHECK (estado IS NULL OR estado IN ('respondido', 'interrompido_por_risco', 'triagem_indisponivel'));
ALTER TABLE turnos ADD CONSTRAINT turnos_codigo_ck
    CHECK (codigo IS NULL OR codigo IN ('turno_em_processamento', 'turno_em_reconciliacao', 'turno_falhou',
                                        'chave_idempotencia_em_conflito'));
ALTER TABLE mensagens ADD CONSTRAINT mensagens_papel_ck CHECK (papel IN ('usuario', 'assistente'));
ALTER TABLE memorias_perfil ADD CONSTRAINT memorias_estado_ck CHECK (estado IN ('ativo', 'arquivado'));
ALTER TABLE memorias_perfil ADD CONSTRAINT memorias_origem_ck CHECK (origem IN ('onboarding', 'chat', 'edicao_direta'));
ALTER TABLE acoes_dominio ADD CONSTRAINT acoes_estado_ck
    CHECK (estado IN ('pendente', 'incerto', 'confirmado', 'desfeita', 'descartada'));
ALTER TABLE acoes_dominio ADD CONSTRAINT acoes_dominio_ck CHECK (dominio IN ('momentos', 'perfil'));
ALTER TABLE acoes_dominio ADD CONSTRAINT acoes_operacao_ck CHECK (operacao IN ('criar', 'atualizar', 'editar', 'excluir'));
ALTER TABLE jobs_relatorio ADD CONSTRAINT jobs_estado_ck
    CHECK (estado IN ('pendente', 'processando', 'concluido', 'falhou'));
ALTER TABLE mensagens_outbox ADD CONSTRAINT outbox_estado_ck CHECK (estado_publicacao IN ('pendente', 'enviada'));
