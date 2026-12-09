// Autorização 0100 (SIM-01): o simulador lê a mensagem exatamente como o switch manda e responde 0110 com os campos.
// Roda com: ctest --test-dir <build> (ou ./test_authorization_0100). Sai com código != 0 se algum caso falhar.
//
// SWITCH_0100_HEX são os bytes que o teste do switch (orionpay-switch-adq, test/test_authorization_wire.cpp) imprime
// em WIRE_HEX: se um dos dois dicionários mudar, este teste ou o de lá quebra. Mudou um, regenere e cole aqui.
#include "iso8583/iso_builder.h"
#include "iso8583/iso_parser.h"

#include <iostream>
#include <string>
#include <vector>

static int failures = 0;

static void expect(bool ok, const std::string& name) {
    if (!ok) {
        std::cerr << "FALHOU: " << name << "\n";
        ++failures;
    } else {
        std::cout << "ok: " << name << "\n";
    }
}

static const char* SWITCH_0100_HEX =
    "0100723C448000E082001643508700000027760030000000000150501208183000004201153000120829125411071000504F532D4154"
    "41433132333435363738303030313935204154414341444F204F52494F4E204C5444412020202020202053414F205041554C4F2020"
    "2020425239383600479F2608A1B2C3D4E5F607189F36020042820239009F02060000000150505F2A0209869A032612089C01009F1A0"
    "20076";

static std::vector<uint8_t> from_hex(const std::string& h) {
    std::vector<uint8_t> out;
    for (size_t i = 0; i + 1 < h.size(); i += 2) out.push_back(static_cast<uint8_t>(std::stoi(h.substr(i, 2), nullptr, 16)));
    return out;
}

int main() {
    IsoMessage req = IsoParser::parse(from_hex(SWITCH_0100_HEX));
    expect(req.mti == "0100", "MTI 0100");
    expect(req.get_field(2) == "4350870000002776", "DE 2 (PAN)");
    expect(req.get_field(3) == "003000", "DE 3 (compra, conta crédito)");
    expect(req.get_field(4) == "000000015050", "DE 4 (valor)");
    expect(req.get_field(7) == "1208183000", "DE 7 (data/hora de transmissão)");
    expect(req.get_field(11) == "004201", "DE 11 (STAN)");
    expect(req.get_field(14) == "2912", "DE 14 (validade)");
    expect(req.get_field(18) == "5411", "DE 18 (MCC)");
    expect(req.get_field(22) == "0710", "DE 22 n4 (aproximação, terminal aceita PIN)");
    expect(req.get_field(25) == "00", "DE 25 (condição normal)");
    expect(req.get_field(41) == "POS-ATAC", "DE 41 (terminal)");
    expect(req.get_field(42) == "12345678000195", "DE 42 (CNPJ)");
    expect(req.get_field(43).rfind("ATACADO ORION LTDA", 0) == 0 && req.get_field(43).find("SAO PAULO") == 25,
           "DE 43 (nome e cidade nas posições certas)");
    expect(req.get_field(49) == "986", "DE 49 (moeda)");
    expect(req.get_field(55).size() == 47, "DE 55 (chip): os 47 bytes do TLV (tamanho LLLVAR em BCD)");

    // A resposta 0110 ecoa os campos de correlação e a rede do switch consegue ler de volta
    IsoMessage res = IsoBuilder::build_response(req, "00");
    expect(res.mti == "0110", "resposta 0110");
    expect(!res.has_field(55) && !res.has_field(14), "não ecoa chip nem validade");
    expect(res.get_field(38).size() == 6 && res.get_field(37).size() == 12, "aprovação com DE 38 e DE 37");
    const auto res_bytes = IsoParser::build(res);
    // Bytes da 0110: o teste do switch (test_authorization_wire.cpp, SIMULATOR_0110_HEX) lê com o parser dele
    std::cout << "RESPONSE_HEX=";
    for (uint8_t b : res_bytes) std::cout << "0123456789ABCDEF"[b >> 4] << "0123456789ABCDEF"[b & 0x0F];
    std::cout << std::endl;
    IsoMessage back = IsoParser::parse(res_bytes);
    expect(back.get_field(18) == "5411" && back.get_field(22) == "0710", "DE 18 e 22 voltam inteiros na 0110");
    expect(back.get_field(43).rfind("ATACADO ORION LTDA", 0) == 0, "DE 43 volta na 0110");
    expect(back.get_field(39) == "00", "DE 39 depois do 43 não se desloca");

    if (failures) {
        std::cerr << failures << " caso(s) falharam\n";
        return 1;
    }
    std::cout << "todos os casos passaram\n";
    return 0;
}
