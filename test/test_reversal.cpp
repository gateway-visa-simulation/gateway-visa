// Estorno casado com a venda original (FIN-17 / SIM-02, matriz 2.1 e 2.2).
// Roda com: ctest --test-dir <build> (ou ./test_reversal). Sai com código != 0 se algum caso falhar.
//
// Antes o 0400 devolvia saldo só pelo PAN e pelo valor, sem achar a venda; o 0420 era recusado com 06. Aqui fica
// provado o que não depende do banco: como o emissor identifica a venda original e que o DE 90 atravessa a mensagem.
// A busca no banco e a devolução única são conferidas no teste ponta a ponta (tools/e2e).
#include "issuer/reversal_key.h"
#include "iso8583/iso_builder.h"
#include "iso8583/iso_parser.h"

#include <cmath>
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

static IsoMessage estorno_0400() {
    IsoMessage rev;
    rev.mti = "0400";
    rev.set_field(4, "000000025840");
    rev.set_field(11, "004102");                     // STAN do próprio estorno
    rev.set_field(37, "120716004060");
    rev.set_field(38, "504026");
    rev.set_field(41, "POS-ATAC");
    rev.set_field(49, "986");
    rev.set_field(90, "0200004060" + std::string(32, '0'));  // venda original: 0200, STAN 004060
    return rev;
}

int main() {
    // 0400 com DE 90: a venda é a do MTI e STAN do DE 90, não a do DE 11
    {
        auto key = original_sale_key(estorno_0400());
        expect(key.has_value(), "0400 com DE 90 identifica a venda");
        expect(key && key->mti == "0200", "MTI original vem do DE 90");
        expect(key && key->stan == "004060", "STAN original vem do DE 90 (não o do estorno)");
        expect(key && key->terminal_id == "POS-ATAC", "terminal estreita a busca");
        expect(key && key->amount && std::fabs(*key->amount - 258.40) < 0.001, "valor em reais a partir do DE 4");
        expect(key && key->rrn == "120716004060", "RRN estreita a busca");
    }

    // 0420 do SAF do switch (timeout da venda): sem DE 90, o DE 11 é o STAN da própria venda
    {
        IsoMessage advice;
        advice.mti = "0420";
        advice.set_field(11, "4060");
        advice.set_field(39, "68");
        auto key = original_sale_key(advice);
        expect(key.has_value(), "0420 do SAF sem DE 90 usa o DE 11");
        expect(key && key->stan == "004060", "STAN do DE 11 com zeros à esquerda");
        expect(key && !key->amount, "sem DE 4: não filtra por valor");
    }

    // 0400 sem DE 90 e sem como achar a venda: não identifica (o emissor responde 30)
    {
        IsoMessage rev;
        rev.mti = "0400";
        rev.set_field(11, "004102");
        expect(!original_sale_key(rev).has_value(), "0400 sem DE 90 não identifica a venda");
    }

    // DE 90 atravessa a mensagem: monta, serializa e lê de volta
    {
        auto bytes = IsoParser::build(estorno_0400());
        auto parsed = IsoParser::parse(bytes);
        expect(parsed.get_field(90) == "0200004060" + std::string(32, '0'), "DE 90 sobrevive a serializar e ler");
        auto key = original_sale_key(parsed);
        expect(key && key->stan == "004060", "venda identificada depois do parse");
    }

    // Respostas: 0400 -> 0410 e 0420 -> 0430, com o STAN do estorno (o switch correlaciona por ele)
    {
        auto r0410 = IsoBuilder::build_response(estorno_0400(), "00");
        expect(r0410.mti == "0410", "0400 responde 0410");
        expect(r0410.get_field(11) == "004102", "0410 traz o STAN do estorno");
        IsoMessage advice;
        advice.mti = "0420";
        advice.set_field(11, "004060");
        auto r0430 = IsoBuilder::build_response(advice, "00");
        expect(r0430.mti == "0430", "0420 responde 0430 (antes: recusado com 06)");
    }

    if (failures > 0) {
        std::cerr << failures << " caso(s) falharam\n";
        return 1;
    }
    std::cout << "todos os casos passaram\n";
    return 0;
}
