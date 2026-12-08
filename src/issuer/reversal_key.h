#pragma once

#include "../iso8583/iso_message.h"

#include <optional>
#include <string>

// Chave da venda original de um estorno (0400) ou aviso de desfazimento (0420).
//
// DE 90 (Original Data Elements, n42): MTI original (4) + STAN original (6) + data/hora de transmissão original (10)
// + instituição adquirente (11) + instituição repassadora (11). O emissor usa o MTI e o STAN para achar a venda no
// próprio registro; terminal, valor e RRN (quando vierem) estreitam a busca, porque o STAN tem 6 dígitos e se repete.
//
// O 0420 que o switch gera sozinho quando a venda dá timeout (SAF) não tem DE 90: traz o STAN da própria venda no
// DE 11. Nesse caso a venda original é a do DE 11.
struct OriginalSaleKey {
    std::string mti;                 // "0100" ou "0200"
    std::string stan;                // 6 dígitos, com zeros à esquerda
    std::string terminal_id;         // DE 41 (vazio = não filtra)
    std::optional<double> amount;    // DE 4 em reais (vazio = não filtra)
    std::string rrn;                 // DE 37 (vazio = não filtra)
};

// Monta a chave. Devolve vazio quando não há como identificar a venda (sem DE 90 válido e sem STAN).
std::optional<OriginalSaleKey> original_sale_key(const IsoMessage& reversal);
