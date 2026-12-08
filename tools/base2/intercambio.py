"""Intercâmbio doméstico Visa (Brasil) cobrado da adquirente na liquidação.

Tabelas e regra de cálculo conferidas com um sistema de compensação Visa certificado no Brasil (interchange_model_guide,
08/12/2026), já com os tetos do débito e do pré-pago da Resolução BCB 246/2022. Detalhes em LAYOUT.md ("Intercâmbio").

Regras (a Visa escolhe pela plataforma do cartão e pelo código de produto do BIN):
- RULE_1 crédito pessoa física: base do produto + ajuste do segmento do MCC + ajuste da faixa de parcelas;
- RULE_2 crédito empresarial: idem, faixa de parcelas sem distinção de produto;
- RULE_3/RULE_4 débito: taxa do segmento (cartão presente ou não), com teto em reais no mercado emergente 3;
- RULE_5 pré-pago: taxa única;
- RULE_D: produto desconhecido.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

# Base do crédito por código de produto Visa (% do valor)
BASE_CREDITO_PF = {"F": Decimal("1.17"), "P": Decimal("1.34"), "N": Decimal("1.73"), "C": Decimal("1.79"),
                   "I": Decimal("1.83")}
BASE_CREDITO_PJ = {"G": Decimal("1.78"), "G1": Decimal("1.97"), "G3": Decimal("1.90"), "G4": Decimal("1.97"),
                   "S": Decimal("1.90"), "S1": Decimal("1.90"), "S2": Decimal("1.90"), "K": Decimal("1.97"),
                   "K1": Decimal("1.97")}
BASE_DESCONHECIDO = Decimal("1.17")

# Ajuste do crédito pelo segmento do MCC (programa Visa)
AJUSTE_SEGMENTO_CREDITO = {"1": Decimal("-0.27"), "2": Decimal("-0.08"), "3": Decimal("0.26"), "4": Decimal("-0.65"),
                           "5": Decimal("0"), "9": Decimal("0.13")}

# Ajuste do crédito pela faixa de parcelas: faixa 1 = 2 a 6, faixa 2 = 7 a 12
AJUSTE_PARCELAS_PF = {1: {"F": Decimal("0.35"), "P": Decimal("0.25"), "N": Decimal("0.15"), "C": Decimal("0.15"),
                          "I": Decimal("0.15")},
                      2: {"F": Decimal("1.00"), "P": Decimal("0.75"), "N": Decimal("0.40"), "C": Decimal("0.40"),
                          "I": Decimal("0.40")}}
AJUSTE_PARCELAS_PJ = {1: Decimal("0.15"), 2: Decimal("0.40")}

# Débito (BCB 246/2022): 0,5%; segmento "demais" com cartão presente 0,6%; mercado emergente 3 com teto de R$ 0,35
DEBITO = Decimal("0.50")
DEBITO_DEMAIS_PRESENTE = Decimal("0.60")
TETO_DEBITO_CENTAVOS = {"5": 35}
PRE_PAGO = Decimal("0.70")

# Modos de entrada com cartão presente
CARTAO_PRESENTE = {"02", "03", "05", "07", "90", "91", "95"}

_MCC_CSV = Path(__file__).with_name("mcc_programa_visa.csv")
_programas: dict[str, str] | None = None


@dataclass(frozen=True)
class Intercambio:
    centavos: int
    taxa: Decimal        # % aplicado (o teto em reais, quando atua, já está em centavos)
    regra: str


def programa_do_mcc(mcc: str) -> str:
    """Segmento Visa do MCC (1, 2, 3, 4, 5 ou 9); MCC fora da tabela é "demais" (9)."""
    global _programas
    if _programas is None:
        _programas = {}
        for linha in _MCC_CSV.read_text(encoding="utf-8").splitlines():
            if linha and not linha.startswith("#"):
                m, p = linha.split(";")
                _programas[m] = p
    return _programas.get((mcc or "").strip(), "9")


def faixa_parcelas(parcelas: int) -> int:
    """0 à vista, 1 de 2 a 6, 2 de 7 a 12."""
    if parcelas <= 1:
        return 0
    return 1 if parcelas <= 6 else 2


def _aplicar(centavos: int, taxa: Decimal) -> int:
    return int((Decimal(centavos) * taxa / 100).to_integral_value(rounding=ROUND_HALF_UP))


def calcular(centavos: int, plataforma: str, produto_visa: str, mcc: str, parcelas: int,
             modo_entrada: str) -> Intercambio:
    """Intercâmbio da venda.

    plataforma: "C" crédito, "D" débito, "P" pré-pago (funding source do TCR 5);
    produto_visa: código de produto do BIN (F Classic, P Gold, N Platinum, C Signature, I Infinite, G Business...).
    """
    programa = programa_do_mcc(mcc)
    produto = (produto_visa or "").strip()

    if plataforma == "P":
        return Intercambio(_aplicar(centavos, PRE_PAGO), PRE_PAGO, "RULE_5")

    if plataforma == "D":
        presente = modo_entrada in CARTAO_PRESENTE
        taxa = DEBITO_DEMAIS_PRESENTE if (programa == "9" and presente) else DEBITO
        valor = _aplicar(centavos, taxa)
        teto = TETO_DEBITO_CENTAVOS.get(programa)
        if teto is not None and valor > teto:
            valor = teto
        regra = "RULE_4" if produto in BASE_CREDITO_PJ else "RULE_3"
        return Intercambio(valor, taxa, regra)

    faixa = faixa_parcelas(parcelas)
    if produto in BASE_CREDITO_PJ:
        taxa = BASE_CREDITO_PJ[produto] + AJUSTE_SEGMENTO_CREDITO[programa] + AJUSTE_PARCELAS_PJ.get(faixa, Decimal(0))
        return Intercambio(_aplicar(centavos, taxa), taxa, "RULE_2")
    if produto in BASE_CREDITO_PF:
        ajuste = AJUSTE_PARCELAS_PF[faixa][produto] if faixa else Decimal(0)
        taxa = BASE_CREDITO_PF[produto] + AJUSTE_SEGMENTO_CREDITO[programa] + ajuste
        return Intercambio(_aplicar(centavos, taxa), taxa, "RULE_1")
    return Intercambio(_aplicar(centavos, BASE_DESCONHECIDO), BASE_DESCONHECIDO, "RULE_D")
