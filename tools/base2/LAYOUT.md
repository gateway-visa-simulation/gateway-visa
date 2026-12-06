# Layout dos arquivos Base II (contrato OrionPay ⇄ simulador Visa)

Dois arquivos de texto posicional, um registro por linha, **168 caracteres** por linha (completados com espaço à direita).
Números: só dígitos, zeros à esquerda, valores em **centavos**. Texto: alinhado à esquerda, completado com espaço.
Posições começam em 1 e são inclusivas.

Quem escreve e quem lê:

| Arquivo | Escreve | Lê |
|---|---|---|
| Compensação (`visa_clearing_*.txt`) | `orionpay-interchange-visa` (`visaOutgoingClearingJob`) | `gateway-visa` (`tools/base2/liquidacao.py`) |
| Liquidação (`visa_settlement_*.txt`) | `gateway-visa` (`tools/base2/liquidacao.py`) | `orionpay-interchange-visa` (`visaSettlementJob`) |

Mudou uma posição aqui, mude os dois lados e os testes de layout dos dois repositórios.

## Compensação: OrionPay → Visa

**Cabeçalho (TCR 90)**

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `90` |
| 3-12 | 10 | id da adquirente |
| 13-20 | 8 | data do arquivo `yyyyMMdd` |

**Venda (TC 05)**, uma por venda aprovada:

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `05` |
| 3-38 | 36 | id da venda na OrionPay (UUID) |
| 39-44 | 6 | BIN do cartão |
| 45-48 | 4 | últimos 4 dígitos |
| 49-60 | 12 | valor em centavos |
| 61-66 | 6 | código de autorização (DE 38) |
| 67-78 | 12 | RRN (DE 37) |
| 79-86 | 8 | data da venda `yyyyMMdd` |
| 87-102 | 16 | produto (`DEBIT`, `CREDIT_A_VISTA`, `CREDIT_PARCELADO`) |
| 103-104 | 2 | número de parcelas |

**Trailer (TCR 92)**

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `92` |
| 3-10 | 8 | quantidade de vendas |
| 11-25 | 15 | soma dos valores em centavos |

## Liquidação: Visa → OrionPay

**Cabeçalho (TCR 90)**

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `90` |
| 3-10 | 8 | espaços |
| 11-16 | 6 | BIN de origem (Visa) |
| 17-19 | 3 | espaços |
| 20-27 | 8 | data de transmissão `yyyyMMdd` |

**Liquidação (TC 50)**, uma por venda liquidada:

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `50` |
| 3-8 | 6 | BIN do cartão |
| 9-12 | 4 | últimos 4 dígitos |
| 13-30 | 18 | espaços |
| 31-42 | 12 | valor bruto em centavos |
| 43-54 | 12 | intercâmbio em centavos |
| 55-60 | 6 | código de autorização |
| 61-72 | 12 | RRN |
| 73-74 | 2 | espaços |
| 75-82 | 8 | data de liquidação `yyyyMMdd` |
| 83-90 | 8 | data da venda `yyyyMMdd` |
| 91 | 1 | uso (`1` = primeira apresentação) |
| 92-95 | 4 | motivo (`0000`) |

**Trailer (TCR 92)**

| Posição | Tam. | Campo |
|---|---|---|
| 1-2 | 2 | `92` |
| 3-44 | 42 | espaços |
| 45-56 | 12 | soma dos valores brutos em centavos |
| 57-64 | 8 | quantidade de liquidações |

## Simplificações

- Layout próprio, inspirado no Base II; não é o layout oficial da Visa, que só é entregue a membros.
- A Visa liquida a venda inteira de uma vez (ADR 0004 do merchant-service).
- Intercâmbio simulado por produto: débito 0,50%, crédito à vista 1,20%, parcelado 1,50%, arredondado ao centavo.
