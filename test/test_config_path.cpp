// Testes da escolha do arquivo de configuração do simulador.
// Roda com: ctest --test-dir <build> (ou ./test_config_path). Sai com código != 0 se algum caso falhar.
#include "common/config_path.h"

#include <iostream>
#include <set>
#include <string>

static int failures = 0;

static void expect_eq(const std::string& actual, const std::string& expected, const char* name) {
    if (actual != expected) {
        std::cerr << "FALHOU: " << name << "\n  esperado: " << expected << "\n  obtido:   " << actual << "\n";
        ++failures;
    } else {
        std::cout << "ok: " << name << "\n";
    }
}

int main() {
    const auto none = [](const std::string&) { return false; };
    const auto only = [](std::set<std::string> files) {
        return [files](const std::string& p) { return files.count(p) > 0; };
    };

    // A variável GATEWAY_VISA_CONFIG vence tudo (deploy, outra pasta).
    expect_eq(resolve_config_path("/etc/gateway/config.json", only({"config.json"})),
              "/etc/gateway/config.json", "usa GATEWAY_VISA_CONFIG quando definida");

    // Sem a variável: config.json da pasta atual (rodando da raiz do projeto).
    expect_eq(resolve_config_path(nullptr, only({"config.json", "../config.json"})),
              "config.json", "pasta atual primeiro");

    // Rodando de dentro da pasta de build (CLion): sobe um nível até a raiz do projeto.
    expect_eq(resolve_config_path(nullptr, only({"../config.json"})),
              "../config.json", "pasta de build cai na raiz do projeto");

    // Variável vazia conta como ausente.
    expect_eq(resolve_config_path("", only({"../config.json"})),
              "../config.json", "variável vazia conta como ausente");

    // Nada encontrado: devolve config.json para o erro citar um nome conhecido.
    expect_eq(resolve_config_path(nullptr, none), "config.json", "sem arquivo devolve config.json");

    return failures == 0 ? 0 : 1;
}
