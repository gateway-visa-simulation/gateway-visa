#!/bin/sh
# Gera /app/config.json a partir das variáveis de ambiente (o binário lê o arquivo do diretório de trabalho).
# No container não há o host do WSL nem a máquina local: banco e portas vêm do orquestrador (ECS/Floci, docker run).
set -e
: "${DB_HOST:=localhost}" "${DB_PORT:=5432}" "${DB_NAME:=visanet-db}" "${DB_USER:=postgres}"
: "${DB_PASSWORD:?defina DB_PASSWORD}" "${SERVER_PORT:=8889}" "${CACHE_REFRESH_SEC:=30}"
export DB_HOST DB_PORT DB_NAME DB_USER DB_PASSWORD SERVER_PORT CACHE_REFRESH_SEC
envsubst < /app/config.template.json > /app/config.json
exec /app/gateway_visa "$@"
