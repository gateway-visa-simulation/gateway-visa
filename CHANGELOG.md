# Changelog

## Unreleased (2026-12-05)

- The config file is no longer a hard-coded absolute path (`/mnt/c/Users/chico/CLionProjects/gateway-visa/config.json`). Order: `GATEWAY_VISA_CONFIG` env var, then `config.json` in the current directory, then `../config.json` (running from the CMake build folder, as CLion does). The chosen path is logged at startup.
- Why: the project moved to `Github/projects/oriopay-projects/backend/gateway-visa` and the simulator stopped starting.
- Tests: `test_config_path` (ctest).

## Unreleased (2026-12-03)

- Authorization responses (0110/0210) with response code `00` now carry DE 38 (authorization code, 6 digits) and DE 37 (RRN, 12 digits = MMDDhh from DE 7 + STAN) when the request does not bring them, as the real VisaNet does.
- Both values are deterministic for the same request (FNV-1a over MTI, DE 7, DE 11, DE 41, DE 42, DE 4), so a retransmission gets the same authorization code.
- Why: the acquirer switch (orionpay-switch-adq) forwards DE 38 as the authorization code and the merchant-service now declines approvals without it. Before this change every simulated sale was approved without DE 38.

## Unreleased (2026-07-16)

- Removed Kafka integration and related source files (src/kafka/*).
- Updated CMakeLists to remove librdkafka dependency and excluded kafka sources from build.
- Removed Kafka services from docker-compose.yml and kafka block from config.json.
- DB seed updated: removed KAFKA issuers from db/01_init_schema.sql.
- Updated README(s) with Lock-Free configuration and usage instructions.

Notes: The gateway now processes issuer requests locally (Lock‑Free path). To integrate a specific lock-free queue implementation, provide the interface/signature and it will be added.
