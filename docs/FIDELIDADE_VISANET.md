# Matriz de fidelidade: simulador × VisaNet

A OrionPay não se conecta à Visa real nesta fase: tudo é testado contra este simulador. **Um teste só prova o que o simulador reproduz com fidelidade.** Esta matriz diz, para cada comportamento da rede, como a VisaNet funciona, o que o simulador e a OrionPay fazem hoje e o que falta. Os itens `SIM-*` estão no backlog do merchant-service (`docs/BACKLOG.md`, Épico 8).

Levantamento de 05/12/2026, no código do `gateway-visa`, do `orionpay-switch-adq`, do `orionpay-merchant-service` e do `orionpay-interchange-visa`.

## Legenda

- **Fiel:** reproduz o comportamento da rede no que importa para o teste.
- **Simplificado:** existe, mas difere da rede de um jeito que pode esconder defeito.
- **Falta:** não existe.
- **Fonte:** de onde vem a descrição da rede real. A especificação técnica da Visa (VisaNet / V.I.P. Base I e Base II) só é entregue a membros; até haver acesso, as regras vêm de fontes públicas e ficam marcadas **[confirmar]** quando dependem dela. Um teste que passa porque simulador e OrionPay erram do mesmo jeito é o maior risco de um simulador escrito por nós: por isso cada linha diz a fonte.

## 1. Autorização (Base I)

| # | Comportamento | VisaNet real | Simulador hoje | OrionPay hoje | Estado | Item |
|---|---|---|---|---|---|---|
| 1.1 | Venda com cartão | **Dual message:** `0100` autoriza e reserva o valor no emissor; a cobrança acontece na compensação (Base II). O sistema certificado de referência apresenta débito e crédito no Base II: no Brasil os dois são dual message | `0100` aprovado fica `AUTHORIZED` (reserva); a apresentação na compensação o captura (`CAPTURED`, com o ARN, pelo batch Base II do visanet-admin-backend); estorno de venda capturada: `12`. `0200` continua aceito (cobrança na hora) | O switch manda `0100` (desde 08/12/2026) | Fiel, com saldo único no cartão (disponível e contábil juntos) e sem expiração da reserva | SIM-01 |
| 1.2 | Campos da venda | Código de processamento (DE 3), data/hora (DE 7, 12, 13), validade (DE 14), MCC (DE 18), modo de entrada (DE 22, n4 na Visa), condição (DE 25), terminal e estabelecimento (DE 41, 42, 43), moeda (DE 49), PIN (DE 52), chip (DE 55), dados privados Visa (DE 62, 63). Formato exato e cabeçalho da Visa: especificação Base I **[confirmar]** | O parser conhece 2-4, 7, 11-14, 18, 22 (n4), 24, 25, 32, 35, 37-39, 41-43, 49, 52, 55, 62-64, 70, 90; guarda MCC e modo de entrada no log | O switch manda 2, 3, 4, 7, 11-14, 18, 22, 25, 41, 42, 43, 49, 52 e 55 (TLV: 9F26, 9F36, 9F10, 82, 9F02, 5F2A, 9A, 9C, 9F1A); ainda sem DE 32, 62 e 63 | Simplificado (sem cabeçalho Visa nem DE 62/63) | SIM-03, SIM-05 |
| 1.3 | Campo desconhecido ou formato inválido | A rede responde com código de formato (`30`) | O parser lança exceção e **a mensagem fica sem resposta** (o switch só vê o timeout) | — | Falta | SIM-03 |
| 1.4 | Aprovação | DE 38 (código de autorização) e DE 37 (RRN) | DE 38 e 37 determinísticos para a mesma requisição | Grava NSU, código de autorização e RRN (FIN-12) | Fiel | — |
| 1.5 | Regras do emissor | Saldo/limite (`51`, `61`), cartão inválido (`14`), bloqueado (`04`, `41`, `43`, `62`), vencido (`54`), PIN (`55`, `75`), suspeita (`59`) | `14`, `04`, `51`, `61`, `55` e qualquer código forçado por cartão; atraso por cartão | Repassa o código ao lojista | Fiel para os códigos que existem; validade (`54`) e tentativas de PIN (`75`) faltam | SIM-03 |
| 1.6 | Chip (EMV) | DE 55 com o criptograma ARQC; o emissor valida e devolve o ARPC; criptograma inválido recusa | DE 55 é lido, mas ignorado | O merchant aceita criptograma vazio de conteúdo (`0000000000000000`, SEC-10); o switch não envia DE 55 | Falta | SIM-04 |
| 1.7 | PIN | PIN block cifrado com a chave de zona (ZPK) adquirente–Visa, trocada por mensagem de rede; o emissor verifica o PIN | Decripta com uma ZPK **por cartão** (ou chave de teste); não verifica o PIN, só se o bloco decripta | O switch traduz o PIN no HSM | Simplificado | SIM-06 |
| 1.8 | MAC | Integridade da mensagem com chave de MAC da zona | Valida MAC de varejo (`RETAIL_MAK_01`) se DE 64/128 vier; erro: `A0` | O switch não envia MAC | Simplificado | SIM-06 |
| 1.9 | Identificador da venda | Transaction ID (DE 62.2) gerado na autorização liga autorização, compensação e disputa **[confirmar]** | Não gera | Concilia por RRN + código de autorização | Falta | SIM-05 |
| 1.10 | Duplicidade | Retransmissão da mesma mensagem recebe a mesma resposta | Mesmo STAN + PAN em 5 min: reenvia a resposta anterior | O merchant tem idempotência própria | Fiel | — |

## 2. Estorno e avisos

| # | Comportamento | VisaNet real | Simulador hoje | OrionPay hoje | Estado | Item |
|---|---|---|---|---|---|---|
| 2.1 | Estorno (reversal) | `0400` → `0410`, com os dados da venda original (DE 90) para o emissor desfazer a reserva | `0400` casado com a venda aprovada no registro do emissor (MTI e STAN do DE 90, terminal, valor e RRN); devolve ao cartão uma vez e marca a venda (`reversed_at`); estorno repetido responde `00` sem devolver de novo; venda inexistente `25`; sem DE 90 `30` | Portal → merchant-service → switch (`RefundTransaction`, 0400 com DE 90, sem PAN) até o corte da compensação; venda REVERSED, parcelas canceladas, o que já foi pago sai do saldo (FIN-17). Depois do corte, recusa: falta o crédito TC 06 | Fiel até a compensação | SIM-02 / SIM-09 |
| 2.2 | Estorno por queda (aviso) | `0420` → `0430`, reenviado até confirmação (store-and-forward) | `0420` aceito e respondido com `0430`, pela mesma busca do 0400 (sem DE 90, usa o STAN do DE 11, caso do aviso de venda que deu timeout) | O switch monta o `0420` como cópia do 0400 (com DE 90) ou com o STAN da venda; mas o SAF não reenvia: o 0420 nunca sai do switch (SAF-01). Estorno sem resposta é recusado ao lojista e pode ser repetido com segurança | Simplificado | SIM-02 / SAF-01 |
| 2.3 | Avisos (`0120`/`0220`) | Notificação de algo já decidido (ex.: stand-in); não reautoriza | `0220` é processado como uma venda nova | — | Simplificado | SIM-07 |

## 3. Rede e disponibilidade

| # | Comportamento | VisaNet real | Simulador hoje | OrionPay hoje | Estado | Item |
|---|---|---|---|---|---|---|
| 3.1 | Gerência de rede | `0800`/`0810`: sign-on, sign-off, eco e troca de chaves | Responde `00` para os códigos `001` e `301`, `30` para os demais; não troca chaves | — | Simplificado | SIM-06 |
| 3.2 | Emissor fora (stand-in) | A Visa decide pelas regras de stand-in (STIP) do emissor e avisa o emissor depois | Circuit breaker por emissor: `91` | Repassa `91` | Falta | SIM-07 |
| 3.3 | Instabilidade | Timeout, resposta tardia (depois do timeout do adquirente), resposta duplicada, queda de link | Latência global e descarte total ou nenhum (`error_probability` é inteiro: 0 ou 100%) | O switch faz store-and-forward do `0420` | Simplificado | SIM-12 |
| 3.4 | Ciclo do dia | Limites diários reiniciam; janela de corte; dias úteis | `daily_spent` nunca volta a zero | Corte da compensação às 22h | Simplificado | SIM-08 |

## 4. Compensação e liquidação (Base II)

Layout próprio, documentado em [`tools/base2/LAYOUT.md`](../tools/base2/LAYOUT.md).

| # | Comportamento | VisaNet real | Simulador hoje | OrionPay hoje | Estado | Item |
|---|---|---|---|---|---|---|
| 4.1 | Apresentação | Arquivo diário com TC 05 (venda: TCR 0, 1, 2 BRA no Brasil, 5 e 7 com chip), TC 06 (crédito/estorno após captura), TC 07 (saque), identificados pelo ARN. Fonte: código de um sistema de compensação Visa certificado no Brasil (08/12/2026; ver `tools/base2/LAYOUT.md`) | Lê TC 90, TC 05 (TCR 0, 1, 2 BRA e 5), TC 91 e TC 92 nas posições do sistema de referência; valida ARN (Luhn), os 4 TCRs de cada venda e os trailers; tira o produto do funding source (TCR 5) e do parcelado (TCR 2 BRA) | O interchange gera o arquivo nesse layout: ARN de 23 dígitos, valor no campo de origem, settlement flag doméstico, CNPJ e terminal, prazo `027`/`000`, parcelado lojista (`11` + `99000`+N), funding source; conta mascarada, MCC por configuração, sem TID, sem TCR 7 (chip) e sem TC 06/07 | Fiel nas posições; parcelado apresentado de uma vez | SIM-09, SIM-11, SIM-15 |
| 4.2 | Captura | A compensação é o que cobra o portador (casa com a reserva da autorização) | O batch Base II casa cada venda apresentada com a autorização aberta (código, valor, BIN e final) e marca `CAPTURED`; apresentação sem autorização fica registrada e aparece no monitor | — | Fiel (saldo único no cartão: a captura só muda o status) | SIM-01 |
| 4.3 | Liquidação | Relatórios VSS (TC 46) com o líquido do dia por adquirente (bruto − intercâmbio − tarifas); cabeçalho do TC 46 conferido com o sistema de referência, valores e grupo/subgrupo do VSS-110 **[confirmar]** | TC 50 por venda pelo ARN [simulação] + TC 46 VSS-110 (TCR 0 no layout do cabeçalho VSS, TCR 1 com bruto, intercâmbio e líquido [simulação]) + TC 92 nas posições oficiais; prazo da Visa (crédito D+27, débito D+0, no próximo dia útil com feriados), um arquivo por data, os futuros agendados e entregues no dia (`liquidacao.py entregar`); intercâmbio pela tabela da linha 4.4 | Concilia cada venda pelo ARN da compensação e confere o VSS-110 contra os TC 50 (divergência não concilia nada) | Simplificado | SIM-09 |
| 4.4 | Intercâmbio | Tabela por produto do cartão, MCC, modo de entrada, região, parcelamento; débito e pré-pago com teto do BCB (Res. 246/2022). Fonte: tabelas e regra de um sistema de compensação certificado (08/12/2026) | Tabela da Visa (`tools/base2/intercambio.py`): crédito PF/PJ por produto do BIN + segmento do MCC + faixa de parcelas; débito 0,5%/0,6% com teto; pré-pago 0,7%. Produto do cartão em `visanet_bin_table.visa_product_id` | Registra o intercâmbio na liquidação; não lança no razão | Fiel (sem VbV, recorrente, BNDES, internacional) | SIM-09 |
| 4.5 | Disputa | Chargeback, reapresentação, pré-arbitragem e arbitragem, com motivos e prazos | Não existe | Tabelas vazias (FIN-18) | Falta | SIM-10 |
| 4.6 | Parcelado lojista | Campos nacionais do parcelamento na autorização; repasse da bandeira por parcela | Venda inteira de uma vez | Agenda por parcela; liberação por venda (simplificação da ADR 0004 do merchant-service) | Simplificado | SIM-11 |

## O que um teste de hoje prova

- **Prova:** as regras de aprovação e recusa do emissor, o caminho de ponta a ponta com RRN e código de autorização, a duplicidade, a compensação e a liquidação no layout próprio, a conciliação e a liberação do dinheiro só para venda conciliada (`tools/e2e/ciclo_bandeira.py` do merchant-service).
- **Não prova:** que a OrionPay fala o protocolo da Visa (campos, MTIs, dual message), segurança do chip e do PIN, estorno, stand-in, disputa, parcelado real e os números da liquidação como um banco os veria.

## Fontes

- ISO 8583:1987 (estrutura da mensagem, MTIs, numeração dos campos).
- EMV Book 2 e Book 3 (criptograma ARQC/ARPC, dados do chip no DE 55).
- Documentação pública de processadoras e do mercado sobre VisaNet (dual/single message, STIP, Base II, TC 05/06/07, Transaction ID). Tudo marcado **[confirmar]** precisa ser conferido com a especificação oficial quando houver acesso (homologação com a bandeira ou com a processadora parceira).
