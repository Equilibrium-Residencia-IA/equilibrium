-- E4/B4.1: o ponteiro do índice de referências sai do arquivo local e passa para o PostgreSQL (§2, D11).
-- Só entram aqui coleções já validadas (`ativar` roda depois de `validar`). No máximo uma `ativa` e uma
-- `anterior` (alvo da reversão); as demais ficam `inativa` para consulta.
CREATE TABLE IF NOT EXISTS indices_referencia (
    colecao text PRIMARY KEY,
    estado text NOT NULL CHECK (estado IN ('ativa', 'anterior', 'inativa')),
    ativado_em timestamptz NOT NULL DEFAULT now(),
    criado_em timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS indices_referencia_uma_ativa ON indices_referencia ((true)) WHERE estado = 'ativa';
CREATE UNIQUE INDEX IF NOT EXISTS indices_referencia_uma_anterior ON indices_referencia ((true)) WHERE estado = 'anterior';
