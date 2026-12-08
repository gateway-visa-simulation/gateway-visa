-- Estorno casado com a venda original (FIN-17 / SIM-02, matriz 2.1 e 2.2).
-- Antes o 0400 devolvia saldo só pelo PAN e pelo valor, sem conferir se a venda existia, nem se já tinha sido
-- estornada: um estorno repetido devolvia o dinheiro duas vezes. Agora o emissor procura a venda aprovada no próprio
-- log (STAN original do DE 90, terminal e valor), devolve uma vez e marca a venda como estornada.
ALTER TABLE visa.visanet_network_log
    ADD COLUMN IF NOT EXISTS rrn           varchar(12),
    ADD COLUMN IF NOT EXISTS auth_code     varchar(6),
    ADD COLUMN IF NOT EXISTS reversed_at   timestamp,
    ADD COLUMN IF NOT EXISTS reversal_stan varchar(12);

CREATE INDEX IF NOT EXISTS ix_network_log_original_sale
    ON visa.visanet_network_log (stan, terminal_id)
    WHERE mti IN ('0100', '0200') AND response_code = '00';
