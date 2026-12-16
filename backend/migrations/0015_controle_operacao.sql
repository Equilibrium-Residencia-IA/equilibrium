-- B6.7: sinalizadores de operação compartilhados entre instâncias (pausa de mutações durante backup e restauração).
CREATE TABLE IF NOT EXISTS controle_operacao (
    chave text PRIMARY KEY,
    valor text NOT NULL,
    motivo text,
    atualizado_em timestamptz NOT NULL DEFAULT now()
);
INSERT INTO controle_operacao (chave, valor) VALUES ('manutencao', 'desligada'), ('restauracao', 'nenhuma')
ON CONFLICT (chave) DO NOTHING;
