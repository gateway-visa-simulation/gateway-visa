#include "reversal_key.h"

#include <algorithm>
#include <cctype>
#include <locale>
#include <sstream>

namespace {

bool all_digits(const std::string& s) {
    return !s.empty() && std::all_of(s.begin(), s.end(), [](unsigned char c) { return std::isdigit(c); });
}

std::string pad_stan(std::string stan) {
    if (stan.size() < 6) stan.insert(0, 6 - stan.size(), '0');
    return stan.substr(stan.size() - 6);
}

std::string trim(const std::string& s) {
    auto begin = s.find_first_not_of(' ');
    if (begin == std::string::npos) return "";
    auto end = s.find_last_not_of(' ');
    return s.substr(begin, end - begin + 1);
}

} // namespace

std::optional<OriginalSaleKey> original_sale_key(const IsoMessage& reversal) {
    OriginalSaleKey key;

    const std::string de90 = reversal.get_field(90);
    if (de90.size() >= 10 && all_digits(de90.substr(0, 10))) {
        key.mti = de90.substr(0, 4);
        key.stan = de90.substr(4, 6);
    } else if (reversal.mti == "0420" && all_digits(reversal.get_field(11))) {
        // Aviso do SAF do switch: o DE 11 é o STAN da própria venda que deu timeout
        key.mti = "0200";
        key.stan = pad_stan(reversal.get_field(11));
    } else {
        return std::nullopt;
    }

    if (key.mti != "0100" && key.mti != "0200") return std::nullopt;

    key.terminal_id = trim(reversal.get_field(41));
    key.rrn = trim(reversal.get_field(37));

    const std::string de4 = reversal.get_field(4);
    if (all_digits(de4)) {
        std::istringstream in(de4);
        in.imbue(std::locale::classic());
        double cents = 0;
        in >> cents;
        key.amount = cents / 100.0;
    }
    return key;
}
