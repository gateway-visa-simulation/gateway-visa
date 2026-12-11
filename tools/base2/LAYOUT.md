# Layout dos arquivos Base II (contrato OrionPay ⇄ simulador Visa)

Dois arquivos de texto posicional, um registro (TCR) por linha, **168 caracteres** por linha, como no Base II.
Números: só dígitos, zeros à esquerda, valores em **centavos**. Texto: alinhado à esquerda, completado com espaço.
Posições começam em 1 e são inclusivas.

| Arquivo | Escreve | Lê |
|---|---|---|
| Compensação (`visa_clearing_*.txt`) | `orionpay-interchange-visa` (`visaOutgoingClearingJob`, `ClearingLayout`) | `gateway-visa` (`tools/base2/liquidacao.py`) |
| Liquidação (`visa_settlement_*.txt`) | `gateway-visa` (`tools/base2/liquidacao.py`) | `orionpay-interchange-visa` (`visaSettlementJob`) |

Mudou uma posição aqui, mude os dois lados e os testes de layout dos dois repositórios.

## De onde vêm as posições

A especificação oficial (*Base II Clearing Interchange Formats*) é confidencial: a Visa só entrega a membros
credenciados. Em 08/12/2026 as posições e os valores deste layout foram conferidos com o código de um **sistema de
compensação Visa certificado no Brasil** (repositório privado `interchange_model_guide`, uso autorizado pelo dono): TC 90,
TC 05 (TCR 0, 1, 2 BRA e 5), TC 91/92, TC 46 (TCR 0), ARN e as regras do parcelado nacional que a Visa passou a esse
sistema durante a certificação. Marcas que sobraram:

- **[confirmar]**: posição conhecida, mas o valor que a OrionPay põe não foi confirmado; conferir na certificação.
- **[simulação]**: não existe assim no Base II; está aqui porque o simulador ou a conciliação da OrionPay precisa.
- Campo em branco: existe no Base II, mas a OrionPay ainda não tem o dado; vai em espaços (ou zeros, se numérico).

A certificação com a Visa continua obrigatória antes da rede real (SIM-15 no backlog do merchant-service).

## Convenções

- **Data juliana YDDD**: último dígito do ano + dia do ano (ex.: 07/12/2026 = `6341`). **YYDDD**: dois dígitos do
  ano + dia do ano (`26341`). **CCYYDDD**: ano com 4 dígitos + dia do ano (`2026341`).
- **ARN (Acquirer Reference Number), 23 dígitos**: `2` (venda; `7` no cancelamento) + identificação da adquirente (6) +
  data juliana YDDD do processamento (4) + sequência (11) + dígito verificador (Luhn sobre os 22 anteriores). É a chave
  da venda entre compensação, liquidação e disputa. Gerado pelo interchange e gravado em `visa_clearing_sent.arn`.
- **Número da conta**: o Base II leva o PAN. A OrionPay não guarda o PAN (escopo PCI), então vai **mascarado**: BIN (6) +
  zeros + últimos 4, com 16 posições. O sistema de referência também apresenta a conta mascarada; a decisão sobre o PAN
  completo fica no SEC-11 do backlog.
- **Valor**: vai no campo de **origem**. Os campos de **destino** (valor, moeda) e a data central de processamento são
  preenchidos pela Visa; a OrionPay manda zeros/espaços.

## Compensação: OrionPay → Visa

### Cabeçalho do arquivo (TC 90)

| Posição | Tam. | Campo | Valor na OrionPay |
|---|---|---|---|
| 1-2 | 2 | código | `90` |
| 3-8 | 6 | BIN de processamento | BIN da adquirente (`acquirer-bin`) |
| 9-13 | 5 | data de processamento YYDDD | data do arquivo |
| 14-19 | 6 | reservado | espaços |
| 20-24 | 5 | data de liquidação | espaços (a Visa define) |
| 25-26 | 2 | reservado | espaços |
| 27-29 | 3 | release number | espaços |
| 30-33 | 4 | test option | espaços (em certificação a Visa informa o valor) [confirmar] |
| 34-62 | 29 | reservado | espaços |
| 63-70 | 8 | security code | espaços [confirmar] |
| 71-76 | 6 | reservado | espaços |
| 77-79 | 3 | identificação do arquivo | espaços [confirmar] |
| 80-168 | 89 | reservado | espaços |

### Venda (TC 05): quatro registros por venda

#### TCR 0: dados da venda

| Posição | Tam. | Campo | Valor na OrionPay |
|---|---|---|---|
| 1-2 | 2 | código da transação | `05` (venda) |
| 3 | 1 | qualificador | `0` |
| 4 | 1 | sequência do componente (TCR) | `0` |
| 5-20 | 16 | número da conta | mascarado (ver Convenções) |
| 21-23 | 3 | extensão do número da conta | `000` |
| 24 | 1 | indicador de floor limit | espaço |
| 25 | 1 | indicador CRB / arquivo de exceção | espaço |
| 26 | 1 | indicador PCAS | espaço |
| 27-49 | 23 | ARN | ver Convenções |
| 50-57 | 8 | Business ID da adquirente | configuração (`business-id`) |
| 58-61 | 4 | data da compra MMDD | data da venda |
| 62-73 | 12 | valor de destino | zeros (a Visa preenche) |
| 74-76 | 3 | moeda de destino | espaços (a Visa preenche) |
| 77-88 | 12 | valor de origem | valor da venda (centavos) |
| 89-91 | 3 | moeda de origem | `986` (BRL) |
| 92-116 | 25 | nome do estabelecimento | razão social (`core.merchant.legal_name`) |
| 117-129 | 13 | cidade do estabelecimento | `core.merchant_address.city` |
| 130-132 | 3 | país do estabelecimento | `BR ` (alfa-2) |
| 133-136 | 4 | MCC | configuração (`default-mcc`): a OrionPay ainda não guarda MCC por lojista (DB-19) |
| 137-141 | 5 | CEP do estabelecimento | 5 primeiros dígitos do CEP |
| 142-144 | 3 | estado do estabelecimento | UF |
| 145 | 1 | serviço de pagamento solicitado | espaço |
| 146 | 1 | número de formas de pagamento | espaço |
| 147 | 1 | código de uso | `1` (primeira apresentação; `9` na reapresentação) |
| 148-149 | 2 | código de motivo | `00` |
| 150 | 1 | indicador de liquidação (settlement flag) | `8` (doméstica) |
| 151 | 1 | ACI (Authorization Characteristics Indicator) | espaço |
| 152-157 | 6 | código de autorização | DE 38 da venda |
| 158 | 1 | capacidade do terminal | `5` (lê chip) |
| 159 | 1 | reservado | espaço |
| 160 | 1 | método de identificação do portador | `2` com senha [confirmar], `4` digitada, `1` nos demais |
| 161 | 1 | indicador só cobrança | espaço |
| 162-163 | 2 | modo de entrada (POS entry mode) | `07` aproximação, `05` chip, `90` tarja, `01` digitada |
| 164-167 | 4 | data central de processamento | `0000` (a Visa preenche) |
| 168 | 1 | atributo de reembolso | `0` |

#### TCR 1: estabelecimento, terminal e parcelas

| Posição | Tam. | Campo | Valor na OrionPay |
|---|---|---|---|
| 1-4 | 4 | código, qualificador, TCR | `05` `0` `1` |
| 5 | 1 | business format code | espaço |
| 6-7 | 2 | token assurance level | espaços |
| 8-16 | 9 | reservado | espaços |
| 17-22 | 6 | referência de chargeback | `000000` |
| 23 | 1 | indicador de documentação | espaço |
| 24-73 | 50 | mensagem do membro | espaços |
| 74-75 | 2 | indicadores de condição especial | espaços |
| 76-78 | 3 | fee program indicator | espaços |
| 79 | 1 | issuer charge | espaço |
| 80 | 1 | reservado | espaço |
| 81-95 | 15 | Card Acceptor ID | CNPJ do lojista (`core.merchant.document`, só dígitos) |
| 96-103 | 8 | Terminal ID | terminal da venda (DE 41: 8 primeiras posições do serial) |
| 104-115 | 12 | tarifa de reembolso nacional | zeros |
| 116 | 1 | indicador de venda a distância / e-commerce | espaço |
| 117 | 1 | indicador especial de chargeback | espaço |
| 118-123 | 6 | interface trace number | zeros |
| 124 | 1 | acceptance terminal indicator | espaço |
| 125 | 1 | indicador de cartão pré-pago | espaço |
| 126 | 1 | service development field | `0` |
| 127 | 1 | resposta AVS | espaço |
| 128 | 1 | authorization source code | espaço |
| 129 | 1 | formato do purchase identifier | espaço |
| 130 | 1 | seleção de conta | espaço |
| 131-132 | 2 | quantidade de parcelas | parcelas no parcelado; `00` à vista e débito |
| 133-157 | 25 | purchase identifier | espaços |
| 158-166 | 9 | cashback | zeros |
| 167 | 1 | chip condition code | espaço |
| 168 | 1 | POS environment | espaço |

#### TCR 2 BRA: dados nacionais (Brasil)

| Posição | Tam. | Campo | Valor na OrionPay |
|---|---|---|---|
| 1-4 | 4 | código, qualificador, TCR | `05` `0` `2` |
| 5-16 | 12 | reservado | espaços |
| 17-19 | 3 | país | `BR ` |
| 20-22 | 3 | reservado | espaços |
| 23-25 | 3 | settlement type (prazo de liquidação em dias) | `027` crédito, `000` débito |
| 26-35 | 10 | tarifa de reembolso nacional | zeros |
| 36-39 | 4 | national net CPD of original | `0000` |
| 40-41 | 2 | parcelado | `00` à vista; parcelado lojista: nº da parcela + 10; parcelado emissor: parcelas + 50 |
| 42-46 | 5 | special merchant identifier | parcelado lojista: `99000` + quantidade de parcelas; senão espaços |
| 47 | 1 | special purchase identifier | espaço |
| 48-62 | 15 | CNPJ do estabelecimento | CNPJ com zero à esquerda |
| 63-168 | 106 | reservado | espaços |

**Parcelado.** No sistema de referência cada parcela do parcelado lojista é apresentada no seu mês, com o próprio
valor e o código *parcela + 10* (1ª = `11`, 2ª = `12`...). A OrionPay apresenta a venda inteira uma vez, como 1ª
parcela (`11` + `99000`+N), e a Visa simulada liquida tudo de uma vez [simulação]: apresentação por parcela é o SIM-11.

#### TCR 5: autorização

| Posição | Tam. | Campo | Valor na OrionPay |
|---|---|---|---|
| 1-4 | 4 | código, qualificador, TCR | `05` `0` `5` |
| 5-19 | 15 | Transaction Identifier (TID) | zeros (a OrionPay não recebe o TID da Visa na autorização) |
| 20-31 | 12 | valor autorizado | valor da venda |
| 32-34 | 3 | moeda da autorização | `986` |
| 35-36 | 2 | código de resposta da autorização | `00` |
| 37-40 | 4 | validation code | espaços |
| 41 | 1 | motivo de exclusão do TID | espaço |
| 42 | 1 | CRS processing code | espaço |
| 43-44 | 2 | reservado | espaços |
| 45-46 | 2 | multiple clearing sequence number | `00` |
| 47-48 | 2 | multiple clearing sequence count | `01` |
| 49 | 1 | market-specific authorization data | espaço |
| 50-61 | 12 | valor total autorizado | valor da venda |
| 62 | 1 | information indicator | espaço |
| 63-76 | 14 | telefone do estabelecimento | espaços |
| 77 | 1 | additional data indicator | espaço |
| 78-79 | 2 | merchant volume indicator | espaços |
| 80-81 | 2 | e-commerce goods indicator | espaços |
| 82-91 | 10 | merchant verification value | espaços |
| 92-106 | 15 | valor do intercâmbio | zeros (a Visa calcula) |
| 107 | 1 | sinal do intercâmbio | espaço |
| 108-115 | 8 | câmbio origem → base | zeros |
| 116-123 | 8 | câmbio base → destino | zeros |
| 124-135 | 12 | optional issuer ISA amount | zeros |
| 136-137 | 2 | product ID | espaços |
| 138-143 | 6 | program ID | espaços |
| 144 | 1 | indicador de DCC | espaço |
| 145-148 | 4 | account type identification | espaços |
| 149 | 1 | spend qualified indicator | espaço |
| 150-165 | 16 | PAN token | zeros |
| 166 | 1 | reservado | espaço |
| 167 | 1 | account funding source | `D` débito, `C` crédito |
| 168 | 1 | resultado do CVV2 | espaço |

O simulador tira o produto da venda daqui e do TCR 2 BRA: `D` → débito; `C` com parcelado `00` → crédito à vista;
`C` com parcelado → crédito parcelado.

### Trailers (TC 91 do lote e TC 92 do arquivo)

Um lote por arquivo.

| Posição | Tam. | Campo | TC 91 (lote) | TC 92 (arquivo) |
|---|---|---|---|---|
| 1-2 | 2 | código | `91` | `92` |
| 3 | 1 | qualificador | `0` | `0` |
| 4 | 1 | sequência do componente | `0` | `0` |
| 5-10 | 6 | BIN | BIN da adquirente | BIN da adquirente |
| 11-15 | 5 | data de processamento YYDDD | data do arquivo | data do arquivo |
| 16-30 | 15 | valor de destino | zeros | zeros |
| 31-42 | 12 | quantidade de transações monetárias | vendas | vendas |
| 43-48 | 6 | número do lote | `000001` | `000001` (quantidade de lotes) |
| 49-60 | 12 | quantidade de TCRs | TCRs das vendas + 1 (o trailer) | TCRs das vendas + 3 (cabeçalho, TC 91, TC 92) |
| 61-66 | 6 | reservado | zeros | zeros |
| 67-74 | 8 | center batch ID | `00000001` | espaços |
| 75-83 | 9 | quantidade de transações | vendas + 1 | vendas + 2 |
| 84-101 | 18 | reservado | zeros | zeros |
| 102-116 | 15 | valor de origem | soma das vendas (centavos) | soma das vendas (centavos) |
| 117-161 | 45 | reservado | zeros | zeros |
| 162-168 | 7 | reservado | espaços | espaços |

## Liquidação: Visa → OrionPay

Na Visa real a liquidação chega nos relatórios do VSS (Visa Settlement Service) como TC 46, com os totais do dia. A
conciliação venda a venda da OrionPay (ADR 0004) precisa saber quais vendas a Visa liquidou: para isso o simulador
também manda um registro por venda, pelo ARN [simulação]. Na Visa o detalhe por venda chega no incoming do lado
emissor e nos relatórios; não existe um TC 50 assim.

### Cabeçalho (TC 90)

Mesmo layout do cabeçalho da compensação, com o BIN da Visa (`400000` no simulador) em 3-8.

### Venda liquidada (TC 50) [simulação]

No Base II o TC 50 é outro registro (mensagem de texto / dados do estabelecimento). Aqui o código é reaproveitado para
o detalhe por venda que a conciliação precisa.

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `50` |
| 3 | 1 | `0` |
| 4 | 1 | `0` |
| 5-20 | 16 | número da conta (como veio na compensação) |
| 21-43 | 23 | ARN da venda (como veio na compensação) |
| 44-55 | 12 | valor bruto (centavos) |
| 56-58 | 3 | moeda (`986`) |
| 59-70 | 12 | intercâmbio (centavos) |
| 71-76 | 6 | código de autorização |
| 77-80 | 4 | data da compra MMDD |
| 81-88 | 8 | data de liquidação `yyyyMMdd` |
| 89 | 1 | código de uso (`1`) |
| 90-91 | 2 | código de motivo (`00`) |
| 92-168 | 77 | espaços |

### Resumo da liquidação (TC 46, relatório VSS-110)

Um por data de liquidação: o líquido que a Visa paga à adquirente. Dois registros.

**TCR 0: cabeçalho do relatório VSS**

| Posição | Tam. | Campo | Valor no simulador |
|---|---|---|---|
| 1-4 | 4 | código, qualificador, TCR | `46` `0` `0` |
| 5-10 | 6 | destino | BIN da adquirente |
| 11-16 | 6 | origem | BIN da Visa |
| 17-26 | 10 | SRE que recebe o relatório | BIN da adquirente com zeros à esquerda |
| 27-29 | 3 | settlement service identifier | `001` [confirmar] |
| 30-36 | 7 | data do relatório CCYYDDD | data de liquidação |
| 37 | 1 | nível do SRE | espaço |
| 38-44 | 7 | data da última alteração | espaços |
| 45-58 | 14 | reservado | espaços |
| 59 | 1 | grupo do relatório | `V` [confirmar] |
| 60 | 1 | subgrupo do relatório | `2` [confirmar] |
| 61-63 | 3 | número do relatório | `110` |
| 64-65 | 2 | sufixo do relatório | espaços |
| 66-144 | 79 | SRE subordinado, entidades de compensação, processador, rede | espaços |
| 145-147 | 3 | moeda de liquidação | `986` |
| 148-150 | 3 | moeda da transação (adquirente) | `986` |
| 151-153 | 3 | moeda da transação (emissor) | `986` |
| 154-167 | 14 | reservado | espaços |
| 168 | 1 | atributo de reembolso | `0` |

**TCR 1: valores [simulação]** (no VSS real os valores vêm em registros de valores próprios de cada relatório)

| Posição | Tam. | Campo |
|---|---|---|
| 1-4 | 4 | `46` `0` `1` |
| 5-13 | 9 | quantidade de vendas |
| 14-28 | 15 | valor bruto (centavos) |
| 29-43 | 15 | intercâmbio (centavos) |
| 44-58 | 15 | líquido a pagar à adquirente (centavos) = bruto − intercâmbio |
| 59 | 1 | sinal do líquido (`C` crédito à adquirente) |
| 60-168 | 109 | espaços |

### Trailer (TC 92)

Mesmo layout do TC 92 da compensação, com o BIN da Visa: 31-42 quantidade de TC 50, 102-116 soma dos brutos dos TC 50,
49-60 quantidade de registros (cabeçalho + TC 50 + 2 do TC 46 + trailer).

## Prazo de liquidação

A Visa doméstica liquida cada venda na **data da compensação + N dias corridos**, no próximo dia útil (sem sábado,
domingo e feriado nacional bancário: `calendario.py`). N é o settlement type do TCR 2 BRA: **27 no crédito** (à vista
ou parcelado) e **0 no débito**. Mesma regra do sistema de referência.

**No ambiente, quem faz isso é o batch Base II do `visanet-admin-backend`** (Spring Batch, mesma regra em Java,
conferida byte a byte com este simulador): recebe a compensação do outbox a cada 5 minutos, agenda cada venda e entrega
**um arquivo por data de liquidação** às 06:00 (e na subida). Monitor no console VisaNet > Liquidação Base II.

O `liquidacao.py` continua como ferramenta de teste (divergências injetadas, `--dias-liquidacao N` para liquidar tudo
em D+N num arquivo só, usado pelo teste ponta a ponta). Antes de liquidar, ele marca a compensação como `IGNORED` na
tabela do batch, para a venda não ser liquidada duas vezes, e recusa a compensação que o batch já recebeu. Sem
`--dias-liquidacao`, grava as liquidações futuras em `<pasta de entrada>/../visa_agendada` (entregues por
`python liquidacao.py entregar <pasta de entrada>`). Cada arquivo tem o seu VSS-110 (o líquido daquela data).

## Intercâmbio

Tabela e regra do sistema de referência (`intercambio.py`), com os tetos da Resolução BCB 246/2022 no débito e no
pré-pago. A Visa decide pela plataforma do cartão (funding source do TCR 5) e pelo **código de produto do BIN**, que o
simulador guarda em `visa.visanet_bin_table.visa_product_id` (`db/03_produto_visa_bin.sql`; BIN sem código = Classic).
O **segmento** sai do MCC do TCR 0 (`mcc_programa_visa.csv`, 1.015 MCCs; fora da tabela = "demais").

| Regra | Cartão | Taxa |
|---|---|---|
| RULE_1 | crédito pessoa física | base do produto (Classic 1,17%, Gold 1,34%, Platinum 1,73%, Signature 1,79%, Infinite 1,83%) + segmento (supermercado −0,27, posto/farmácia/loja de departamento −0,08, hotel/joalheria/locadora/turismo +0,26, mercado emergente 1 −0,65, emergente 3 0, demais +0,13) + parcelas (2 a 6x: Classic +0,35, Gold +0,25, demais +0,15; 7 a 12x: Classic +1,00, Gold +0,75, demais +0,40) |
| RULE_2 | crédito empresarial (Business, Corporate, Purchasing...) | base do produto (1,78% a 1,97%) + segmento + parcelas (2 a 6x +0,15; 7 a 12x +0,40) |
| RULE_3/4 | débito | 0,50%; segmento "demais" com cartão presente 0,60%; mercado emergente 3 com teto de R$ 0,35 |
| RULE_5 | pré-pago | 0,70% |
| RULE_D | produto desconhecido | 1,17% |

Exemplo: Classic, supermercado, crédito à vista: 1,17 − 0,27 = **0,90%**; em 3x: **1,25%**. Arredondamento ao centavo
(meio centavo para cima). Fora do modelo: e-commerce autenticado (VbV, +0,15), recorrente, BNDES, CTA, internacional.

## Simplificações

- A Visa liquida a venda inteira de uma vez (ADR 0004 do merchant-service); o parcelado lojista com apresentação e
  repasse por parcela é o SIM-11.
- As tabelas de intercâmbio e o calendário são os do sistema de referência e da regulação vigente em 2026; a Visa muda
  as taxas periodicamente (confirmar na certificação, SIM-15).
- Sem TC 06 (crédito ao portador, estorno depois da compensação) nem TC 07: SIM-09. O ARN do cancelamento começa com `7`.
- Sem TCR 7 (dados do chip): o sistema de referência manda nas vendas com chip; a OrionPay ainda não guarda o
  criptograma e os dados EMV para a compensação.

## Cadastro de lojistas (AMMF, TC 50)

A Visa liquida com a adquirente, mas precisa conhecer cada lojista (intercâmbio, risco, disputas): a adquirente manda o
cadastro no **AMMF** (Acquirer Merchant Master File), serviço `AMMF03`. Layout conferido com o sistema de referência.
Quem escreve: `orionpay-interchange-visa` (`AmmfRegistrationService`, todo dia às 21h ou
`POST :8097/jobs/launch/merchant-registration`), em `outbox/AMMF_A<BIN>_D<yyyyMMdd>_S<seq>.txt`. Quem lê: o batch
Base II do `visanet-admin-backend`, que devolve `data/inbox/visa_ammf_return_*.txt`.

Arquivo: TC 90, cinco registros TC 50 por lojista e TC 91/92 (31-42: quantidade de lojistas).

| TCR | Posições |
|---|---|
| 0 | 5-10 destino (BIN Visa), 11-16 origem (BIN da adquirente), 17-22 `AMMF03`, 47-52 CIB, 53-60 Business ID, 61-90 código do lojista na adquirente (CNPJ) |
| 1 | 5-79 nome fantasia, 80-154 razão social, 155-168 CNPJ/CPF |
| 2 | 5-64 endereço, 65-124 complemento, 125-153 cidade, 154-155 UF, 156-165 CEP, 166-168 país (`076`) |
| 3 | 5-8 MCC 1 (até 10 MCCs em 5-44), 46-104 agregador e nome Base II (80-104), 105 tipo de pessoa (`0` jurídica, `1` física), 161-168 data de credenciamento `yyyyMMdd` |
| 4 | 5-10 BIN, 11-25 Card Acceptor ID (CNPJ, igual ao DE 42 e ao TC 05 TCR 1); até 7 pares |

Retorno, um registro por lojista: 47-48 tipo (`ID` aceito, `RJ` recusado), 49-54 CIB, 55-62 Business ID, 63-92
código do lojista. **ID**: 93-107 código AMMF atribuído pela Visa. **RJ**: 93-113 os 21 indicadores de recusa
(`1` = erro: CIB, BID, MID, nome fantasia, razão social, CNPJ/CPF, endereço, cidade, UF, CEP, país, MCC, BIN, Card
Acceptor ID, agregador ID/nome/tipo, nome Base II, tipo de pessoa, nome corporativo, data de credenciamento) e 114-153
a mensagem. O simulador confere o dígito do CNPJ/CPF, a UF, o CEP de 8 dígitos e o MCC na tabela da Visa.

A compensação marca cada venda como de lojista cadastrado ou não (`base2_settlement.merchant_registered`); a venda
de lojista sem cadastro aparece no monitor (na Visa real fica sujeita a sanção do programa de lojistas).
