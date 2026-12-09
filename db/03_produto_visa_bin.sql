-- Código de produto Visa por BIN (como a tabela de BINs da Visa): é o que define o intercâmbio de crédito na
-- liquidação (tools/base2/intercambio.py). F Classic, L Electron, P Gold, N Platinum, C Signature, I Infinite,
-- G Business, K Corporate, S Purchasing. BIN sem código entra como Classic.
ALTER TABLE visa.visanet_bin_table ADD COLUMN IF NOT EXISTS visa_product_id VARCHAR(2);

UPDATE visa.visanet_bin_table SET visa_product_id = v.produto
  FROM (VALUES ('411111', 'F'), ('402602', 'L'), ('422222', 'N'), ('400000', 'F'), ('444433', 'I'),
               ('453978', 'K'), ('455611', 'S'), ('491622', 'G'), ('448500', 'P'), ('471611', 'C'),
               -- cartões de teste da OrionPay: Classic, Gold e Platinum para variar o intercâmbio
               ('435087', 'F'), ('410749', 'F'), ('433487', 'P'), ('439701', 'N')) AS v(bin, produto)
 WHERE visa.visanet_bin_table.bin_prefix = v.bin
   AND visa.visanet_bin_table.visa_product_id IS NULL;
