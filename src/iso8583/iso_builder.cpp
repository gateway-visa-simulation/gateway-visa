#include "iso_builder.h"

#include <chrono>
#include <cstdint>
#include <ctime>
#include <iomanip>
#include <sstream>

namespace {

// FNV-1a 64 bits: estável entre execuções (std::hash não é), para que uma retransmissão
// do mesmo pedido receba o mesmo código de autorização.
uint64_t fnv1a(const string& data) {
    uint64_t hash = 1469598103934665603ULL;
    for (unsigned char c : data) {
        hash ^= c;
        hash *= 1099511628211ULL;
    }
    return hash;
}

// DE 38: código de autorização do emissor, 6 posições.
string authorization_code_for(const IsoMessage& request) {
    const string key = request.mti + "|" + request.get_field(7) + "|" + request.get_field(11) + "|" +
                       request.get_field(41) + "|" + request.get_field(42) + "|" + request.get_field(4);
    std::ostringstream out;
    out << std::setw(6) << std::setfill('0') << (fnv1a(key) % 1000000ULL);
    return out.str();
}

// DE 37: Retrieval Reference Number, 12 posições = MMDDhh (do DE 7, ou hora UTC atual) + STAN.
string retrieval_reference_for(const IsoMessage& request, const string& stan) {
    string prefix = request.get_field(7).substr(0, 6);
    if (prefix.length() < 6) {
        std::time_t now = std::chrono::system_clock::to_time_t(std::chrono::system_clock::now());
        std::ostringstream ts;
        ts << std::put_time(std::gmtime(&now), "%m%d%H");
        prefix = ts.str();
    }
    string suffix = stan;
    if (suffix.length() < 6) {
        suffix.insert(0, 6 - suffix.length(), '0');
    }
    return prefix + suffix.substr(suffix.length() - 6);
}

} // namespace

IsoMessage IsoBuilder::build_response(const IsoMessage& request, const string& response_code) {
    IsoMessage response;

    // MTI
    if (request.mti == "0100") {
        response.mti = "0110";
    } else if (request.mti == "0200") {
        response.mti = "0210";
    } else if (request.mti == "0400") {
        response.mti = "0410";
    } else if (request.mti == "0420") {
        response.mti = "0430";
    } else {
        // Fallback genérico para outros tipos de mensagem
        response.mti = request.mti; // Mantém o MTI para mensagens não esperadas
    }

    // Ecoa os campos de correlação do pedido (PAN, valor, STAN, data/hora, terminal...), mas nunca dados sensíveis ou
    // que pertencem só ao pedido. Uma rede real não devolve PIN block, trilhas, validade, chip do pedido nem o MAC
    // dele. Devolver o PIN block (DE 52) quebrava o parse da resposta no switch: a venda era aprovada e debitada aqui,
    // o switch esperava o timeout e o lojista recebia 91 (caso do SoftPOS com senha, 06/12/2026).
    static const int kNotEchoed[] = {14, 35, 45, 52, 55, 64, 128};
    for (const auto& pair : request.fields) {
        bool echo = true;
        for (int field : kNotEchoed) {
            if (pair.first == field) {
                echo = false;
                break;
            }
        }
        if (echo) {
            response.set_field(pair.first, pair.second);
        }
    }

    // Define ou sobrescreve o código de resposta
    response.set_field(39, response_code);

    // Garante que campos essenciais para a correlação (como o STAN) estejam presentes e bem formatados
    if (request.has_field(11)) {
        string stan = request.get_field(11);
        if (stan.length() < 6) {
            stan.insert(0, 6 - stan.length(), '0'); // Garante que o STAN sempre tenha 6 dígitos (ISO 8583)
        }
        response.set_field(11, stan);
    }

    if (request.has_field(41)) {
        response.set_field(41, request.get_field(41));
    }

    // Aprovação: como na VisaNet real, a resposta traz o código de autorização (DE 38) e o
    // RRN (DE 37). O switch da adquirente repassa esses dados ao merchant-service, que recusa
    // venda aprovada sem código de autorização.
    const bool is_authorization_response = response.mti == "0110" || response.mti == "0210";
    if (is_authorization_response && response_code == "00") {
        if (!response.has_field(38)) {
            response.set_field(38, authorization_code_for(request));
        }
        if (!response.has_field(37)) {
            response.set_field(37, retrieval_reference_for(request, response.get_field(11)));
        }
    }

    return response;
}