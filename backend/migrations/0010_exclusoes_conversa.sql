-- Adendo A: índice mínimo de exclusões de conversa (§6). Sem nenhum conteúdo: só ids, motivo, contagem e
-- a chave de idempotência da conclusão. Serve a duas coisas: repetir a conclusão com a mesma chave devolve o
-- mesmo resultado, e uma restauração de backup reaplica o apagamento antes de reabrir o tráfego.

CREATE TABLE IF NOT EXISTS exclusoes_conversa (
    conversa_id uuid PRIMARY KEY REFERENCES conversas(id) ON DELETE CASCADE,
    usuario_id uuid NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    motivo text NOT NULL CHECK (motivo IN ('concluida', 'substituida')),
    chave_idempotencia text,
    mensagens_apagadas integer NOT NULL DEFAULT 0,
    registrada_em timestamptz NOT NULL DEFAULT now()
);
