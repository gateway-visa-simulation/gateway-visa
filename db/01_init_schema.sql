-- ==========================================
-- Banco visanet-db: estrutura e carga inicial do simulador
-- ==========================================
-- Idempotente: roda num banco novo ou num já existente sem duplicar nada.
-- A estrutura segue o banco local (alterado à mão antes deste script ser corrigido):
--   * visanet_config.id é texto, sem valor padrão (linha única 'GLOBAL');
--   * visanet_response_codes não tem description_en.
-- handler_type dos emissores: só INTERNAL (emissor local) e KAFKA (caminho assíncrono legado) têm handler.
-- Qualquer outro valor faz toda venda receber 91 (ver README.md).

CREATE SCHEMA IF NOT EXISTS visa;

-- 1. Emissores
CREATE TABLE IF NOT EXISTS visa.visanet_issuers (
    issuer_id VARCHAR(50) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    handler_type VARCHAR(20),
    endpoint_config JSONB,
    is_online BOOLEAN DEFAULT true
);

-- 2. Adquirentes
CREATE TABLE IF NOT EXISTS visa.visanet_acquirers (
    acquirer_id VARCHAR(10) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    ip_address VARCHAR(45),
    status VARCHAR(20) DEFAULT 'ACTIVE',
    created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now()
);

-- 3. Roteamento por BIN
CREATE TABLE IF NOT EXISTS visa.visanet_bin_table (
    bin_prefix VARCHAR(19) PRIMARY KEY,
    issuer_id VARCHAR(50) REFERENCES visa.visanet_issuers(issuer_id),
    card_brand VARCHAR(20) DEFAULT 'VISA',
    product_type VARCHAR(20),
    country_code VARCHAR(3) DEFAULT 'BRA',
    description VARCHAR(255)
);

-- 4. Cartões simulados
CREATE TABLE IF NOT EXISTS visa.visanet_simulated_cards (
    card_number_masked VARCHAR(19) PRIMARY KEY,
    pan VARCHAR(19) NOT NULL UNIQUE,
    bin_prefix VARCHAR(19),
    issuer_id VARCHAR(50) REFERENCES visa.visanet_issuers(issuer_id),
    balance DECIMAL(15, 2) DEFAULT 1000.00,
    daily_limit DECIMAL(15, 2) DEFAULT 5000.00,
    daily_spent DECIMAL(15, 2) DEFAULT 0.00,
    cvv_hash VARCHAR(64),
    is_active BOOLEAN DEFAULT true,
    product_type VARCHAR(20),
    force_response_code VARCHAR(3),
    simulation_delay INTEGER DEFAULT 0,
    pin_block_key VARCHAR(48) -- ZPK em hex (TDES 2-key = 32, 3-key = 48). NULL = chave de teste.
);
-- Bancos criados antes da coluna (CREATE TABLE IF NOT EXISTS não adiciona colunas novas)
ALTER TABLE visa.visanet_simulated_cards ADD COLUMN IF NOT EXISTS pin_block_key VARCHAR(48);

-- 5. Log de rede: uma linha por mensagem recebida
CREATE TABLE IF NOT EXISTS visa.visanet_network_log (
    id SERIAL PRIMARY KEY,
    stan VARCHAR(12),
    mti VARCHAR(4),
    pan_masked VARCHAR(20),
    amount NUMERIC(15, 2),
    processing_code VARCHAR(6),
    terminal_id VARCHAR(8),
    merchant_id VARCHAR(15),
    acquirer_id VARCHAR(10) REFERENCES visa.visanet_acquirers(acquirer_id),
    issuer_id VARCHAR(50) REFERENCES visa.visanet_issuers(issuer_id),
    response_code VARCHAR(20),
    status VARCHAR(50),
    raw_payload_id VARCHAR(100),
    request_timestamp TIMESTAMP WITHOUT TIME ZONE,
    processed_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now()
);

-- 6. Códigos de resposta (referência para telas e relatórios; o simulador não consulta)
CREATE TABLE IF NOT EXISTS visa.visanet_response_codes (
    code VARCHAR(3) PRIMARY KEY,
    description_pt VARCHAR(255) NOT NULL,
    is_error BOOLEAN NOT NULL
);

-- 7. Caos global: uma linha só, id 'GLOBAL'
CREATE TABLE IF NOT EXISTS visa.visanet_config (
    id VARCHAR(50) PRIMARY KEY,
    global_latency_ms INTEGER DEFAULT 0,
    simulate_network_instability BOOLEAN DEFAULT false,
    default_response_code VARCHAR(3) DEFAULT '00',
    error_probability INTEGER DEFAULT 0,
    cache_refresh_interval_sec INTEGER DEFAULT 30
);

-- ==========================================
-- Carga inicial
-- ==========================================

INSERT INTO visa.visanet_config (id, global_latency_ms, simulate_network_instability, default_response_code, error_probability, cache_refresh_interval_sec)
VALUES ('GLOBAL', 0, false, '00', 0, 30)
ON CONFLICT (id) DO NOTHING;

INSERT INTO visa.visanet_response_codes (code, description_pt, is_error) VALUES
('00', 'Transação aprovada com sucesso', false),
('01', 'Consulte o emissor', true),
('03', 'Lojista inválido', true),
('04', 'Retive o cartão (Restrito)', true),
('05', 'Transação não autorizada', true),
('06', 'Mensagem não suportada', true),
('12', 'Transação inválida', true),
('13', 'Valor inválido', true),
('14', 'Cartão inválido', true),
('30', 'Erro de formato', true),
('41', 'Cartão perdido, contate o emissor', true),
('43', 'Cartão roubado, contate o emissor', true),
('51', 'Saldo insuficiente', true),
('54', 'Cartão vencido', true),
('55', 'Senha incorreta', true),
('57', 'Transação não permitida para o cartão', true),
('58', 'Transação não permitida para o terminal', true),
('59', 'Suspeita de fraude', true),
('61', 'Excede o limite de valor', true),
('62', 'Cartão com restrição', true),
('75', 'Limite de tentativas de senha excedido', true),
('82', 'Cartão inválido ou erro de CVV', true),
('91', 'Emissor temporariamente indisponível', true),
('96', 'Falha no sistema, tente novamente', true),
('A0', 'Falha na validação do MAC', true)
ON CONFLICT (code) DO UPDATE SET description_pt = EXCLUDED.description_pt, is_error = EXCLUDED.is_error;

-- Emissores: todos com o emissor local (INTERNAL). IssuerLocal não tem handler e responderia 91.
INSERT INTO visa.visanet_issuers (issuer_id, name, handler_type, endpoint_config, is_online) VALUES
('ORION_ISS', 'Orion Issuing Local', 'INTERNAL', '{}', true),
('SIMULATOR_ISS', 'Visa Test Issuer', 'INTERNAL', '{}', true),
('ISS-001', 'OrionBank Issuer', 'INTERNAL', '{}', true)
ON CONFLICT (issuer_id) DO UPDATE SET handler_type = EXCLUDED.handler_type, is_online = true;

INSERT INTO visa.visanet_bin_table (bin_prefix, issuer_id, card_brand, product_type, country_code, description) VALUES
('435087', 'ORION_ISS', 'VISA', 'CREDIT', 'BRA', 'VISA OrionPay (cartões de teste)'),
('410749', 'ISS-001', 'VISA', 'CREDIT', 'BRA', 'VISA OrionBank'),
('411111', 'ISS-001', 'VISA', 'Classic', 'BRA', 'VISA Classic'),
('402602', 'SIMULATOR_ISS', 'VISA', 'Electron', 'BRA', 'VISA Electron'),
('422222', 'SIMULATOR_ISS', 'VISA', 'Platinum', 'BRA', 'VISA Platinum'),
('400000', 'SIMULATOR_ISS', 'VISA', 'Debit', 'BRA', 'VISA Debit'),
('444433', 'SIMULATOR_ISS', 'VISA', 'Infinite', 'BRA', 'VISA Infinite'),
('453978', 'SIMULATOR_ISS', 'VISA', 'Corporate', 'BRA', 'VISA Corporate'),
('455611', 'SIMULATOR_ISS', 'VISA', 'Purchasing', 'BRA', 'VISA Purchasing'),
('491622', 'SIMULATOR_ISS', 'VISA', 'Business', 'BRA', 'VISA Business'),
('448500', 'SIMULATOR_ISS', 'VISA', 'Gold', 'BRA', 'VISA Gold'),
('471611', 'SIMULATOR_ISS', 'VISA', 'Signature', 'BRA', 'VISA Signature')
ON CONFLICT (bin_prefix) DO UPDATE SET issuer_id = EXCLUDED.issuer_id, product_type = EXCLUDED.product_type,
                                       description = EXCLUDED.description;

-- Cartão de teste inicial. Para cenários e cargas, crie cartões por perfil (README_visanet.md).
INSERT INTO visa.visanet_simulated_cards (card_number_masked, pan, bin_prefix, issuer_id, balance, daily_limit, daily_spent, is_active)
VALUES ('435087******2776', '4350870193822776', '435087', 'ORION_ISS', 1000.00, 5000.00, 0, true)
ON CONFLICT (pan) DO UPDATE SET issuer_id = EXCLUDED.issuer_id, is_active = true, balance = EXCLUDED.balance;
