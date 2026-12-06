# gateway-visa: simulador da rede VisaNet

Simulador em C++17 da rede Visa para homologar a adquirência OrionPay. Recebe mensagens ISO 8583 por TCP, roteia pelo BIN do cartão para um emissor simulado e responde aprovando ou negando conforme os dados do banco `visanet-db`.

Na plataforma OrionPay ele fica no fim da cadeia de uma venda:

```
orionpay-merchant-service ──gRPC──► orionpay-switch-adq ──ISO 8583/TCP 8889──► gateway-visa ──► Postgres visanet-db
```

O switch não acessa o `visanet-db`; só o simulador. Também leem esse banco o `visanet-admin-backend` (administração dos cartões e da configuração) e o `orionpay-flow-monitor` (dashboard, só leitura).

O modelo de dados e como configurar cartões e cenários de teste estão em [`README_visanet.md`](README_visanet.md).

**Fidelidade:** a OrionPay é testada só contra este simulador, então o que ele reproduz da VisaNet define o que os testes provam. A [matriz de fidelidade](docs/FIDELIDADE_VISANET.md) lista, comportamento por comportamento, o que é fiel, o que é simplificado e o que falta (itens `SIM-*` no backlog do merchant-service).

## Como uma mensagem é processada

Cada conexão TCP é uma sessão (`src/network/session.cpp`). Cada mensagem vem com um cabeçalho de 2 bytes (tamanho, big endian) e é processada num pool de 4 threads de trabalho. As threads de I/O são uma por núcleo.

1. **MTI.** Aceita `0100`, `0200`, `0220` e `0400` (estorno). `0800` é gerência de rede: responde `0810` com `00` para os códigos `001` e `301`, e `30` para os demais. Qualquer outro MTI recebe `06`.
2. **MAC.** Se a mensagem tem DE 64 ou DE 128 (e não é `0400`), valida o MAC de varejo com a chave `RETAIL_MAK_01`. Falhou: `A0`.
3. **PIN.** Se a mensagem tem DE 52, decripta o PIN block ISO-0 com a ZPK do cartão (`pin_block_key`). Sem ZPK no cartão, usa a chave de teste `0123456789ABCDEFFEDCBA9876543210`. Falhou: `55`.
4. **Duplicidade.** Se a mesma combinação STAN + PAN chegou nos últimos 5 minutos (consulta em `visanet_network_log`), reenvia a resposta anterior sem reprocessar.
5. **Caos global** (`visanet_config`). Aplica a latência `global_latency_ms`. Com `simulate_network_instability` ligado, a mensagem pode ser descartada sem resposta, simulando timeout (grava `91` / `FAILED_CHAOS` no log).
6. **Roteamento** (`src/switch/router.cpp`). Os 6 primeiros dígitos do PAN são buscados em `visanet_bin_table`; sem rota: `12`. Um circuit breaker por emissor devolve `91` quando o emissor acumula falhas.
7. **Emissor.** O `handler_type` do emissor em `visanet_issuers` escolhe quem decide:
   - `INTERNAL`: emissor local, síncrono (`src/issuer/issuer_service.cpp`). É o usado nos testes da OrionPay.
   - `KAFKA`: nome legado. O Kafka foi removido; esse caminho debita o saldo e responde de forma assíncrona por uma fila lock-free interna (`src/lockfree/`).
   - Qualquer outro valor (inclusive `IssuerLocal`) não tem handler registrado e toda venda recebe `91`.
8. **Resposta.** Monta `0110`/`0210`/`0410` com o DE 39. Aprovações (`00`) levam DE 38 (código de autorização) e DE 37 (RRN), determinísticos para a mesma requisição. Toda mensagem é gravada em `visanet_network_log`.

### Regras do emissor `INTERNAL`

Na ordem em que são avaliadas:

| Situação | Código |
|---|---|
| Cartão não cadastrado em `visanet_simulated_cards` | `14` |
| Cartão com `is_active = false` | `04` |
| Cartão com `force_response_code` preenchido | o código forçado |
| `simulation_delay` > 0 | espera esse tempo (ms) e segue |
| Valor estoura `daily_limit` (`daily_spent + valor`) | `61` |
| Saldo (`balance`) menor que o valor | `51` |
| Caso contrário | `00`, debitando `balance` e somando em `daily_spent` |

O estorno (`0400`) devolve o valor ao `balance` e o subtrai de `daily_spent`.

### Cache

Configuração, BINs e emissores ficam em memória e são recarregados do banco a cada `cache.refresh_interval_sec` do `config.json` (30 s por padrão). Cartões são lidos sob demanda e guardados em cache; o cache de um cartão é invalidado quando o saldo muda e o cache inteiro é limpo a cada recarga. Ou seja, **uma alteração feita direto no banco vale em até 30 s**, sem reiniciar.

## Configuração

`config.json` na raiz:

```json
{
  "database": { "connection_string": "host=172.17.64.1 port=5432 dbname=visanet-db user=postgres password=..." },
  "cache": { "refresh_interval_sec": 30 },
  "server": { "port": 8889 },
  "development": { "enable_network_bypass": false }
}
```

- O arquivo é procurado nesta ordem: variável `GATEWAY_VISA_CONFIG`, `config.json` na pasta atual, `../config.json` (rodando da pasta de build, como o CLion faz). O caminho usado aparece no log da subida.
- No WSL, `172.17.64.1` é o Windows, onde roda o Postgres.
- O endereço do SoftHSM (`127.0.0.1:8000`) é fixo em `src/security/hsm.h`. O aviso de conexão com o SoftHSM na subida só importa para MAC e PIN.

## Compilar e rodar (WSL)

Dependências do sistema: compilador C++17, CMake 3.17+, OpenSSL, Boost e a biblioteca do PostgreSQL (`libpq`). spdlog, Asio, nlohmann/json e libpqxx vêm pelo `FetchContent` do CMake.

```bash
sudo apt install build-essential cmake ninja-build libssl-dev libboost-dev libpq-dev
cmake -S . -B cmake-build-wsl -G Ninja
cmake --build cmake-build-wsl -j"$(nproc)"
./cmake-build-wsl/gateway_visa          # escuta na 8889
```

O `CMakeCache.txt` guarda o caminho absoluto do projeto: se a pasta mudar de lugar, apague `cmake-build-wsl/` e configure de novo.

**Banco:** o `visanet-db` precisa existir com o schema `visa`. Veja [`README_visanet.md`](README_visanet.md).

**Testes:** `ctest --test-dir cmake-build-wsl` (hoje só o `test_config_path`, da resolução do `config.json`).

**Clientes de exemplo:** `client_test.py` e `adquirer_client_example.py` montam mensagens ISO 8583 e enviam para a 8889. Para o teste ponta a ponta da OrionPay, a venda sai do merchant-service e passa pelo switch (veja o `AGENTS.md` do `orionpay-merchant-service`).

## Compensação e liquidação (Base II)

A autorização acima é a parte online (Base I). A parte em arquivo é simulada por [`tools/base2/liquidacao.py`](tools/base2/liquidacao.py): lê o arquivo de compensação que o `orionpay-interchange-visa` gera (uma venda por linha) e grava o arquivo de liquidação (TC 50) na pasta de entrada do interchange, com o intercâmbio por produto e a data de liquidação.

```bash
python3 tools/base2/liquidacao.py <interchange>/outbox/visa_clearing_AAAAMMDD_HHMMSS.txt <interchange>/data/inbox
python3 tools/base2/liquidacao.py ... --omitir 1 --alterar-valor 1 --desconhecidas 1   # divergências
python3 -m unittest discover -s tools/base2 -v                                        # testes
```

O layout dos dois arquivos é um contrato com o interchange: [`tools/base2/LAYOUT.md`](tools/base2/LAYOUT.md).

## Observabilidade

- Logs com spdlog. O PAN aparece mascarado (`435087******2776`) nas mensagens de negócio. O payload bruto de entrada é logado em hexadecimal (`[RAW IN]`).
- A cada 10 s o log mostra uma linha `METRICS` em JSON com o total de transações, a latência média e a contagem por código de resposta, acumulados desde a subida (`src/metrics/`).
- `visanet_network_log` tem uma linha por mensagem: STAN, MTI, PAN mascarado, valor, terminal (DE 41, 8 caracteres), estabelecimento (DE 42), emissor, código e status (`APPROVED`, `DENIED`, `INVALID_PIN`, `MAC_ERROR`, `FAILED_CHAOS`, `NETWORK_MSG`, `UNSUPPORTED_MTI`...).

## Estrutura

```
src/
├── main.cpp          subida: config, banco, HSM, handlers dos emissores, threads
├── network/          servidor TCP (Asio), sessão por conexão, registro de sessões assíncronas
├── iso8583/          parser e builder ISO 8583 (bitmap 64/128, FIXED/LLVAR/LLLVAR, ASCII/BCD)
├── switch/           roteamento por BIN, circuit breaker por emissor, controle de duplicidade
├── issuer/           emissor local (regras de aprovação e estorno)
├── database/         DatabaseManager: conexão com o visanet-db, cache, log de rede
├── security/         MAC de varejo, PIN block ISO-0, cliente do SoftHSM, tokenização
├── lockfree/         fila lock-free (Boost) do caminho assíncrono
├── mapper/           conversão ISO 8583 ⇄ JSON
├── metrics/          total de transações, latência média e códigos de resposta
├── config/, common/  leitura do config.json, logger, thread pool
└── persistence/      repositório de transações
db/01_init_schema.sql  schema e carga inicial do visanet-db
test/                  testes (ctest)
```

## Limitações conhecidas

- **`error_probability` só funciona como liga/desliga.** O código compara com um número entre 0 e 1, mas a coluna é inteira: `0` nunca falha e `1` ou mais descarta toda mensagem quando `simulate_network_instability` está ligado.
- **`routes.json` e `docker-compose.yml` não são usados.** O roteamento vem do banco; o compose sobe um Postgres com outro nome de banco e um Zookeeper que sobrou da época do Kafka.
- **`enable_network_bypass`** é lido do `config.json`, mas nenhum fluxo depende dele hoje.
- O `config.json` versionado tem a senha do Postgres local (ambiente de desenvolvimento).

## Próximos passos

- Ler o endereço do SoftHSM do `config.json` em vez de deixá-lo fixo no código.
- Tratar `error_probability` como percentual (0 a 100) ou mudar a coluna para decimal.
- Remover os restos do Kafka (`KAFKA` como nome de handler, Zookeeper no compose, `routes.json`).
- Mais testes automatizados: hoje só a resolução do `config.json` tem teste.
