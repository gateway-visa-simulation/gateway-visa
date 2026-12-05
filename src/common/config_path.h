#pragma once

#include <functional>
#include <string>

// Escolhe o arquivo de configuração do simulador, sem caminho absoluto no código
// (o projeto muda de pasta; antes estava fixo em /mnt/c/Users/chico/CLionProjects/gateway-visa).
//
// Ordem:
// 1. GATEWAY_VISA_CONFIG, quando definida e não vazia;
// 2. config.json na pasta atual (rodando da raiz do projeto);
// 3. ../config.json (rodando de dentro da pasta de build, como faz o CLion);
// 4. senão, "config.json", para o erro de leitura citar um nome conhecido.
inline std::string resolve_config_path(const char* env_value,
                                       const std::function<bool(const std::string&)>& exists) {
    if (env_value != nullptr && env_value[0] != '\0') {
        return env_value;
    }
    for (const char* candidate : {"config.json", "../config.json"}) {
        if (exists(candidate)) {
            return candidate;
        }
    }
    return "config.json";
}
