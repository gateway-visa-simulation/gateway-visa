# Layout dos arquivos Base II (contrato OrionPay ⇄ simulador Visa)

Dois arquivos de texto posicional, um registro (TCR) por linha, **168 caracteres** por linha, como no Base II.
Números: só dígitos, zeros à esquerda, valores em **centavos**. Texto: alinhado à esquerda, completado com espaço.
Posições começam em 1 e são inclusivas.

| Arquivo | Escreve | Lê |
|---|---|---|
| Compensação (`visa_clearing_*.txt`) | `orionpay-interchange-visa` (`visaOutgoingClearingJob`) | `gateway-visa` (`tools/base2/liquidacao.py`) |
| Liquidação (`visa_settlement_*.txt`) | `gateway-visa` (`tools/base2/liquidacao.py`) | `orionpay-interchange-visa` (`visaSettlementJob`) |

Mudou uma posição aqui, mude os dois lados e os testes de layout dos dois repositórios.

## De onde vêm as posições

A especificação oficial (*Base II Clearing Interchange Formats*) é confidencial: a Visa só entrega a membros
credenciados. Este layout segue a **estrutura pública** do Base II (registros de 168 posições, TC 05 com TCR 0,
cabeçalho TC 90, trailers TC 91/92, ARN de 23 dígitos, relatórios de liquidação VSS) e as posições do TC 05 TCR 0
que circulam em fontes públicas. Marcas usadas nas tabelas:

- **[confirmar]**: posição ou valor tirado de fonte pública; conferir contra a especificação oficial antes da
  certificação com a Visa.
- **[simulação]**: não existe assim no Base II; está aqui porque o simulador ou a conciliação da OrionPay precisa.
- Campo em branco: existe no Base II, mas a OrionPay ainda não tem o dado ou o valor certo; vai em espaços.

Até a OrionPay ser credenciada e receber a especificação oficial, **este arquivo não é aceito pela rede real**.

## Convenções

- **Data juliana YDDD**: último dígito do ano + dia do ano (ex.: 07/12/2026 = `6341`). **YYDDD**: dois dígitos do
  ano + dia do ano (`26341`).
- **ARN (Acquirer Reference Number), 23 dígitos** [confirmar]: `2` (formato) + BIN da adquirente (6) + data juliana
  YDDD do processamento (4) + sequência (11) + dígito verificador (Luhn sobre os 22 anteriores). É a chave da venda
  entre compensação, liquidação e disputa. Gerado pelo interchange e gravado em `visa_clearing_sent.arn`.
- **Número da conta**: o Base II leva o PAN completo. A OrionPay não guarda o PAN (escopo PCI), então vai
  **mascarado**: BIN (6) + zeros + últimos 4, com 16 posições. Antes da certificação é preciso guardar o PAN cifrado ou
  tokenizado para a compensação (decisão de 08/12/2026, registrada no backlog).

## Compensação: OrionPay → Visa

### Cabeçalho do arquivo (TC 90)

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `90` |
| 3-8 | 6 | BIN da adquirente (processador) [confirmar] |
| 9-13 | 5 | data de processamento YYDDD [confirmar] |
| 14-168 | 155 | espaços |

### Venda (TC 05, TCR 0)

Uma por venda. Posições do TC 05 TCR 0 conforme fontes públicas [confirmar].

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
| 62-73 | 12 | valor de destino | valor da venda (centavos) |
| 74-76 | 3 | moeda de destino | `986` (BRL) |
| 77-88 | 12 | valor de origem | valor da venda (centavos) |
| 89-91 | 3 | moeda de origem | `986` |
| 92-116 | 25 | nome do estabelecimento | razão social (`core.merchant.legal_name`) |
| 117-129 | 13 | cidade do estabelecimento | `core.merchant_address.city` |
| 130-132 | 3 | país do estabelecimento | `BR ` [confirmar: código alfabético] |
| 133-136 | 4 | MCC | configuração (`default-mcc`): a OrionPay ainda não guarda MCC por lojista |
| 137-141 | 5 | CEP do estabelecimento | 5 primeiros dígitos do CEP |
| 142-144 | 3 | estado do estabelecimento | UF |
| 145 | 1 | serviço de pagamento solicitado | espaço |
| 146 | 1 | número de formas de pagamento | espaço |
| 147 | 1 | código de uso | `1` (primeira apresentação) |
| 148-149 | 2 | código de motivo | `00` |
| 150 | 1 | indicador de liquidação | espaço |
| 151 | 1 | ACI (Authorization Characteristics Indicator) | espaço |
| 152-157 | 6 | código de autorização | DE 38 da venda |
| 158 | 1 | capacidade do terminal | `5` (lê chip) [confirmar] |
| 159 | 1 | indicador de tarifa internacional | espaço |
| 160 | 1 | método de identificação do portador | `2` com senha, `4` sem [confirmar] |
| 161 | 1 | indicador só cobrança | espaço |
| 162-163 | 2 | modo de entrada (POS entry mode) | `07` aproximação, `05` chip, `90` tarja, `01` digitado [confirmar] |
| 164-167 | 4 | data central de processamento YDDD | data do arquivo |
| 168 | 1 | atributo de reembolso | `0` [confirmar] |

### Dados adicionais da venda (TC 05, TCR 1) [simulação]

O parcelado brasileiro e o produto viajam em campos próprios do Base II que não estão em fonte pública. Até a
especificação oficial, a OrionPay manda um TCR 1 só com o que o simulador e a conciliação precisam.

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `05` |
| 3 | 1 | `0` |
| 4 | 1 | `1` (TCR 1) |
| 5-6 | 2 | número de parcelas |
| 7-22 | 16 | produto (`DEBIT`, `CREDIT_A_VISTA`, `CREDIT_PARCELADO`) |
| 23-34 | 12 | RRN (DE 37) da venda |
| 35-168 | 134 | espaços |

### Trailers (TC 91 do lote e TC 92 do arquivo)

Mesmo formato para os dois [confirmar]. Um lote por arquivo.

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `91` (lote) ou `92` (arquivo) |
| 3-8 | 6 | BIN da adquirente |
| 9-13 | 5 | data de processamento YYDDD |
| 14-28 | 15 | soma dos valores de destino (centavos) |
| 29-40 | 12 | quantidade de transações monetárias (TC 05) |
| 41-46 | 6 | número do lote (`000001`) |
| 47-58 | 12 | quantidade de TCRs no lote/arquivo, sem cabeçalho e trailers |
| 59-168 | 110 | espaços |

## Liquidação: Visa → OrionPay

Na Visa real a liquidação chega nos relatórios do VSS (Visa Settlement Service) como TC 46, com os totais do dia
[confirmar]. A conciliação venda a venda da OrionPay (ADR 0004) precisa saber quais vendas a Visa liquidou: para isso o
simulador também manda um registro por venda, pelo ARN [simulação].

### Cabeçalho (TC 90)

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `90` |
| 3-8 | 6 | BIN da Visa (origem) |
| 9-13 | 5 | data de processamento YYDDD |
| 14-168 | 155 | espaços |

### Venda liquidada (TC 50) [simulação]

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

### Resumo da liquidação (TC 46, relatório VSS-110) [confirmar]

Um por data de liquidação: o líquido que a Visa paga à adquirente.

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `46` |
| 3 | 1 | `0` |
| 4 | 1 | `0` |
| 5-10 | 6 | BIN da adquirente (destino) |
| 11-17 | 7 | relatório (`VSS-110`) |
| 18-25 | 8 | data de liquidação `yyyyMMdd` |
| 26-28 | 3 | moeda (`986`) |
| 29-37 | 9 | quantidade de vendas |
| 38-52 | 15 | valor bruto (centavos) |
| 53-67 | 15 | intercâmbio (centavos) |
| 68-82 | 15 | líquido a pagar à adquirente (centavos) = bruto − intercâmbio |
| 83 | 1 | sinal do líquido (`C` crédito à adquirente) |
| 84-168 | 85 | espaços |

### Trailer (TC 92)

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `92` |
| 3-8 | 6 | BIN da Visa |
| 9-13 | 5 | data de processamento YYDDD |
| 14-28 | 15 | soma dos valores brutos dos TC 50 (centavos) |
| 29-40 | 12 | quantidade de TC 50 |
| 41-46 | 6 | número do lote (`000001`) |
| 47-58 | 12 | quantidade de registros (TC 50 + TC 46) |
| 59-168 | 110 | espaços |

## Simplificações

- A Visa liquida a venda inteira de uma vez (ADR 0004 do merchant-service); o parcelado lojista com repasse por parcela
  é o SIM-11.
- Intercâmbio simulado por produto: débito 0,50%, crédito à vista 1,20%, parcelado 1,50%, arredondado ao centavo (a
  tabela real depende de produto, MCC, modo de entrada e parcelas: SIM-09).
- Sem TC 06 (crédito ao portador, estorno depois da compensação) nem TC 07: SIM-09.
