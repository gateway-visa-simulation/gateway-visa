#include "issuer_service.h"
#include "reversal_key.h"
#include "../common/logger.h"
#include "../security/hsm.h"
#include "../database/database_manager.h"
#include <thread>
#include <chrono>
#include <random>
#include <sstream> // Para std::stringstream
#include <locale>  // Para std::locale::classic()

IssuerService& IssuerService::get_instance() {
    static IssuerService instance;
    return instance;
}

string IssuerService::process_transaction(const IsoMessage& req) {
    string pan = req.get_field(2);
    if (pan.empty()) {
        LOG_WARN("PAN não fornecido na transação.");
        return "14"; // Invalid card number
    }

    // Passo 3: Card Validation (Buscar na visa.visanet_simulated_cards o cartão correspondente)
    // Utiliza Lazy Loading via DatabaseManager
    auto card_opt = DatabaseManager::getInstance().lookupCard(pan);
    if (!card_opt) {
        LOG_WARN("Cartão não encontrado no banco: {}", req.mask_pan());
        return "14"; // Invalid card number
    }
    const auto& card = *card_opt;

    // Se is_active for false, responder RC '04' (Capture Card)
    if (!card.is_active) {
        LOG_WARN("Cartão inativo: {}", req.mask_pan());
        return "04";
    }

    // Se force_response_code não for nulo, ignorar o processamento e usar esse código
    if (card.force_response_code.has_value() && !card.force_response_code.value().empty()) {
        LOG_INFO("Aplicando RC forçado '{}' para o cartão {}", card.force_response_code.value(), req.mask_pan());
        return card.force_response_code.value();
    }

    // Aplicar o simulation_delay específico do cartão, se houver.
    if (card.simulation_delay_ms > 0) {
        LOG_DEBUG("Aplicando delay simulado específico de {}ms para o cartão {}", card.simulation_delay_ms, req.mask_pan());
        this_thread::sleep_for(chrono::milliseconds(card.simulation_delay_ms));
    }

    // Realizar a atualização do saldo e validar fundos
    double amount = 0.0;
    if (req.has_field(4)) {
        // CORREÇÃO LOCALE-SAFE: Usa um stringstream com o locale "classic" para garantir que '.' é o separador.
        std::stringstream ss(req.get_field(4));
        ss.imbue(std::locale::classic());
        double amount_in_cents;
        ss >> amount_in_cents;
        amount = amount_in_cents / 100.0;
    }

    if (card.daily_limit > 0 && (card.daily_spent + amount > card.daily_limit)) {
        LOG_WARN("Transação negada: Limite diário excedido para o PAN: {}", req.mask_pan());
        return "61"; // Exceeds withdrawal limit
    }

    if (!DatabaseManager::getInstance().updateCardBalance(pan, amount)) {
        LOG_WARN("Transação negada: Saldo insuficiente ou cartão inativo para o PAN: {}", req.mask_pan());
        return "51"; // Not sufficient funds
    }

    LOG_INFO("Transação processada localmente e APROVADA para PAN: {}", req.mask_pan());
    return "00"; // Approved
}

string IssuerService::process_reversal(const IsoMessage& req) {
    // Estorno (0400) e aviso de desfazimento (0420) casados com a venda original (FIN-17 / SIM-02, matriz 2.1 e 2.2).
    // Antes devolvia saldo só pelo PAN e pelo valor, sem conferir a venda: estorno repetido devolvia duas vezes.
    auto key = original_sale_key(req);
    if (!key) {
        LOG_WARN("Estorno STAN {} sem dados da venda original (DE 90). Recusado com 30.", req.get_field(11));
        return "30"; // Format error
    }

    switch (DatabaseManager::getInstance().reverseOriginalSale(*key, req.get_field(11))) {
        case DatabaseManager::ReversalOutcome::REVERSED:
            return "00";
        case DatabaseManager::ReversalOutcome::ALREADY_REVERSED:
            // Repetição (ex.: reenvio do 0420 pelo SAF): confirma sem devolver de novo
            LOG_INFO("Estorno da venda STAN {} já processado antes: confirmado sem nova devolução.", key->stan);
            return "00";
        case DatabaseManager::ReversalOutcome::ALREADY_CAPTURED:
            LOG_WARN("Estorno: venda STAN {} já foi capturada na compensação; cabe crédito (TC 06), não estorno. "
                     "Recusado com 12.", key->stan);
            return "12"; // Invalid transaction
        case DatabaseManager::ReversalOutcome::NOT_FOUND:
            LOG_WARN("Estorno: venda original STAN {} terminal '{}' não encontrada.", key->stan, key->terminal_id);
            return "25"; // Unable to locate original transaction
        case DatabaseManager::ReversalOutcome::FAILED:
        default:
            return "96";
    }
}