-- SIM-01: autorização dual message. O 0100 só reserva o valor no cartão (status AUTHORIZED); a cobrança é a captura,
-- quando a venda chega na compensação (Base II): o batch do visanet-admin-backend casa a apresentação com a
-- autorização e marca CAPTURED. Também guarda o MCC (DE 18) e o modo de entrada (DE 22) que vieram na autorização.
ALTER TABLE visa.visanet_network_log
    ADD COLUMN IF NOT EXISTS mcc            varchar(4),
    ADD COLUMN IF NOT EXISTS pos_entry_mode varchar(4),
    ADD COLUMN IF NOT EXISTS captured_at    timestamp,
    ADD COLUMN IF NOT EXISTS capture_arn    varchar(23);

-- Casamento da apresentação com a autorização: código de autorização + valor
CREATE INDEX IF NOT EXISTS ix_network_log_autorizacao_aberta
    ON visa.visanet_network_log (auth_code, amount)
    WHERE mti IN ('0100', '0200') AND response_code = '00' AND captured_at IS NULL AND reversed_at IS NULL;
