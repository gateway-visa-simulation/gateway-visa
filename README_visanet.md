# Banco visanet-db: modelo de dados e cenários de teste

O simulador ([`README.md`](README.md)) decide cada venda pelos dados do banco Postgres **`visanet-db`**, schema `visa`. Este arquivo descreve as tabelas como estão no banco local e como montar cenários de teste.

O banco `visanet` (sem hífen) não é usado por nenhum projeto.

Quem acessa o `visanet-db`:

| Projeto | Uso |
|---|---|
| `gateway-visa` | leitura e escrita: roteamento, cartões, saldo, log de rede |
| `visanet-admin-backend` | administração de cartões, BINs e configuração |
| `orionpay-flow-monitor` | só leitura (usuário `dashboard_ro`): log de rede no dashboard |

## Tabelas

### `visanet_config`: caos global

Uma linha; o simulador usa a de maior `id`.

| Coluna | Efeito |
|---|---|
| `id` | texto, sem valor padrão (informe no `INSERT`, ex. `'default'`) |
| `global_latency_ms` | espera aplicada a toda mensagem transacional |
| `simulate_network_instability` | liga o descarte de mensagens (timeout simulado) |
| `error_probability` | inteiro; com a instabilidade ligada, `0` nunca descarta e `1` ou mais descarta tudo (veja Limitações no README) |
| `cache_refresh_interval_sec` | lido, mas o intervalo efetivo de recarga vem do `config.json` |
| `default_response_code` | não usado pelo simulador |

### `visanet_issuers`: emissores

| Coluna | Efeito |
|---|---|
| `issuer_id` | chave, referenciada por BINs e cartões |
| `handler_type` | **`INTERNAL`** para o emissor local. `KAFKA` é o caminho assíncrono legado. Qualquer outro valor faz toda venda receber `91` |
| `endpoint_config` | JSON repassado ao handler (o `INTERNAL` ignora) |
| `is_online` | não usado no roteamento |

### `visanet_bin_table`: roteamento

`bin_prefix` (6 dígitos) → `issuer_id`. BIN sem linha aqui: `12`. `card_brand`, `product_type`, `country_code` e `description` são informativos.

### `visanet_simulated_cards`: cartões

| Coluna | Efeito |
|---|---|
| `pan` | número completo (único). O BIN dele precisa estar em `visanet_bin_table` |
| `card_number_masked` | chave primária, ex. `435087******2776` |
| `issuer_id`, `bin_prefix` | emissor e BIN do cartão |
| `balance` | saldo; venda maior que o saldo: `51` |
| `daily_limit` / `daily_spent` | limite do dia e o quanto já foi gasto; estourou: `61`. `daily_limit = 0` desliga o limite |
| `is_active` | `false`: `04` |
| `force_response_code` | se preenchido, toda venda recebe esse código (ex. `05`, `59`, `91`) |
| `simulation_delay` | espera em ms antes de decidir (cartão lento) |
| `pin_block_key` | ZPK em hex (32 ou 48 caracteres) para decriptar o PIN block; `NULL` usa a chave de teste |
| `product_type`, `cvv_hash` | informativos |

**Ninguém zera o `daily_spent`.** Nem o simulador nem outro serviço reinicia o gasto do dia: um cartão usado em testes anteriores pode estar perto do limite e negar tudo com `61`. Antes de uma carga, zere-o:

```sql
UPDATE visa.visanet_simulated_cards SET daily_spent = 0;
```

### `visanet_response_codes`

Descrição dos códigos de resposta (`code`, `description_pt`, `is_error`) para telas e relatórios. O simulador não consulta esta tabela.

### `visanet_network_log`

Uma linha por mensagem recebida: `stan`, `mti`, `pan_masked`, `amount`, `processing_code`, `terminal_id` (DE 41, truncado em 8 caracteres), `merchant_id` (DE 42), `issuer_id`, `response_code`, `status`, `request_timestamp`, `processed_at`. Também serve para detectar duplicidade (mesmo STAN + PAN em 5 minutos).

### `visanet_acquirers`

Cadastro de adquirentes. O simulador não grava `acquirer_id` no log hoje.

## Cenários de teste

As alterações valem em até 30 s (intervalo de recarga do cache), sem reiniciar o simulador.

**Cartão que aprova tudo** (saldo alto, sem limite diário):

```sql
INSERT INTO visa.visanet_simulated_cards
  (card_number_masked, pan, bin_prefix, issuer_id, balance, daily_limit, daily_spent, is_active)
VALUES ('435087******0001', '4350870000000001', '435087', 'ORION_ISS', 1000000, 0, 0, true);
```

**Perfis de cliente** para testes de carga (um cartão por perfil, ou vários):

| Perfil | Como configurar | Resultado |
|---|---|---|
| Normal | saldo alto, `daily_limit = 0` | `00` |
| Saldo baixo | `balance` pequeno | `51` quando o valor passa do saldo |
| Limite diário | `daily_limit` pequeno | `61` |
| Não honrar | `force_response_code = '05'` | `05` |
| Suspeita de fraude | `force_response_code = '59'` | `59` |
| Emissor fora | `force_response_code = '91'` | `91` |
| Lento | `simulation_delay = 3000` | aprova depois de 3 s |
| Bloqueado | `is_active = false` | `04` |

**Rede instável:** `UPDATE visa.visanet_config SET simulate_network_instability = true, error_probability = 1;` faz todas as mensagens ficarem sem resposta (timeout no switch). Volte com `simulate_network_instability = false`.

**Latência de rede:** `UPDATE visa.visanet_config SET global_latency_ms = 500;`.

## Carga inicial

[`db/01_init_schema.sql`](db/01_init_schema.sql) cria o schema e carrega configuração, códigos de resposta, emissores, BINs e um cartão de teste (BIN `435087`, emissor `ORION_ISS`).

O script ainda não acompanha o banco local, que foi alterado à mão. Num banco já existente, três cargas falham:

- `visanet_config`: no banco o `id` é texto sem valor padrão; o script espera um número gerado.
- `visanet_response_codes`: o script grava `description_en`, coluna que não existe no banco.
- `visanet_bin_table`: o BIN `411111` aponta para o emissor `ISS-001`, que o script não cria, e isso derruba o comando inteiro (os 11 BINs).

Além disso, o script cadastra o `ORION_ISS` com `handler_type = 'IssuerLocal'`, que não tem handler: o cartão de teste receberia `91`. No banco local ele está como `INTERNAL`.

Enquanto o script não for corrigido, use um backup do banco ou faça a carga à mão, com o `handler_type` `INTERNAL`.
