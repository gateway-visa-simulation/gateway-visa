// Testes da resposta ISO 8583 montada pelo simulador (IsoBuilder::build_response).
// Roda com: ctest --test-dir <build> (ou ./test_iso_response). Sai com código != 0 se algum caso falhar.
//
// Caso real (06/12/2026, SoftPOS com cartão físico e senha): o simulador aprovou a venda, mas devolveu na resposta o
// PIN block (DE 52) que recebeu; o switch não conseguiu ler a resposta ("Buffer overflow while parsing field 52"),
// esperou o timeout e respondeu 91, com o cartão já debitado. Uma rede real nunca devolve dados sensíveis do pedido.
#include "iso8583/iso_builder.h"

#include <iostream>
#include <string>

static int failures = 0;

static void expect(bool ok, const char* name) {
    if (!ok) {
        std::cerr << "FALHOU: " << name << "\n";
        ++failures;
    } else {
        std::cout << "ok: " << name << "\n";
    }
}

static IsoMessage venda_com_cartao_e_pin(const std::string& mti) {
    IsoMessage req;
    req.mti = mti;
    req.set_field(2, "4350870193822776");
    req.set_field(3, "003000");
    req.set_field(4, "000000058000");
    req.set_field(7, "1206233743");
    req.set_field(11, "4041");
    req.set_field(14, "2912");
    req.set_field(22, "071");
    req.set_field(35, "4350870193822776D26122060000097100000F");
    req.set_field(41, "POS-ATAC");
    req.set_field(42, "ORIONPAY0000001");
    req.set_field(49, "986");
    req.set_field(52, std::string("\x04\x12\x3C\x8F\xE6\xC7\xDD\x88", 8));
    req.set_field(55, "9F2608...");
    req.set_field(64, "MACMACMA");
    return req;
}

int main() {
    for (const std::string mti : {"0100", "0200"}) {
        IsoMessage res = IsoBuilder::build_response(venda_com_cartao_e_pin(mti), "00");
        const std::string p = "[" + mti + "] ";

        // Dados sensíveis do pedido nunca voltam
        expect(!res.has_field(52), (p + "resposta não devolve o PIN block (DE 52)").c_str());
        expect(!res.has_field(35), (p + "resposta não devolve a trilha 2 (DE 35)").c_str());
        expect(!res.has_field(14), (p + "resposta não devolve a validade (DE 14)").c_str());
        expect(!res.has_field(55), (p + "resposta não devolve os dados de chip do pedido (DE 55)").c_str());
        expect(!res.has_field(64), (p + "resposta não devolve o MAC do pedido (DE 64)").c_str());

        // O que a adquirente precisa para correlacionar e aprovar continua lá
        expect(res.mti == (mti == "0100" ? "0110" : "0210"), (p + "MTI de resposta").c_str());
        expect(res.get_field(39) == "00", (p + "código de resposta (DE 39)").c_str());
        expect(res.get_field(11) == "004041", (p + "STAN com 6 dígitos (DE 11)").c_str());
        expect(res.get_field(41) == "POS-ATAC", (p + "terminal (DE 41)").c_str());
        expect(res.get_field(4) == "000000058000", (p + "valor (DE 4)").c_str());
        expect(res.get_field(2) == "4350870193822776", (p + "PAN (DE 2), usado pelo switch para correlacionar").c_str());
        expect(res.get_field(38).size() == 6, (p + "código de autorização (DE 38)").c_str());
        expect(res.get_field(37).size() == 12, (p + "RRN (DE 37)").c_str());
    }

    if (failures) {
        std::cerr << failures << " caso(s) falharam\n";
        return 1;
    }
    std::cout << "todos os casos passaram\n";
    return 0;
}
