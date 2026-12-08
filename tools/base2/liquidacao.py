"""Simulador do lado Visa da compensação (Base II).

Lê o arquivo de compensação que a OrionPay envia (TC 90, TC 05 com TCR 0 e TCR 1, TC 91, TC 92) e devolve o arquivo de
liquidação (TC 90, TC 50 por venda, TC 46 VSS-110 com o líquido do dia, TC 92) na pasta de entrada do
orionpay-interchange-visa. O layout dos dois arquivos está em LAYOUT.md e é um contrato com o interchange; as posições
do Base II vêm de fontes públicas (marcadas [confirmar] lá).

Uso:
    python liquidacao.py <arquivo_compensacao> <pasta_entrada_interchange> [opções]

Opções de divergência (para testar a conciliação; aplicadas na ordem das vendas do arquivo):
    --omitir N           as N primeiras vendas não são liquidadas
    --alterar-valor N    as N vendas seguintes são liquidadas com R$ 1,00 a mais
    --duplicar N         as N vendas seguintes são liquidadas duas vezes
    --desconhecidas N    N liquidações extras com ARN que a OrionPay não conhece (sequência começa com 9)
    --dias-liquidacao D  data de liquidação = data do arquivo + D dias (padrão 1)
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

TAMANHO_LINHA = 168
BIN_VISA = "400000"
MOEDA_BRL = "986"

# Intercâmbio simulado por produto (LAYOUT.md, "Simplificações")
TAXA_INTERCAMBIO = {
    "DEBIT": Decimal("0.0050"),
    "CREDIT_A_VISTA": Decimal("0.0120"),
    "CREDIT_PARCELADO": Decimal("0.0150"),
}

__all__ = ["replace"]  # reexportado para os testes


@dataclass(frozen=True)
class Venda:
    """Uma venda do arquivo de compensação (TC 05: TCR 0 + TCR 1)."""
    conta: str                 # número da conta (mascarado pela OrionPay), 16 posições
    arn: str                   # Acquirer Reference Number, 23 dígitos
    centavos: int
    codigo_autorizacao: str
    data_compra: date
    produto: str
    parcelas: int
    rrn: str
    estabelecimento: str = "LOJISTA"
    cidade: str = "SAO PAULO"
    mcc: str = "5411"
    cep: str = "01310"
    uf: str = "SP"
    modo_entrada: str = "07"
    metodo_portador: str = "4"
    business_id: str = "10000001"


@dataclass(frozen=True)
class Compensacao:
    bin_adquirente: str
    data_processamento: date
    vendas: list[Venda]


@dataclass(frozen=True)
class Divergencias:
    omitir: int = 0
    alterar_valor: int = 0
    duplicar: int = 0
    desconhecidas: int = 0


# ---------------------------------------------------------------- formatação

def _linha(conteudo: str) -> str:
    if len(conteudo) > TAMANHO_LINHA:
        raise ValueError(f"linha com {len(conteudo)} caracteres, máximo {TAMANHO_LINHA}")
    return conteudo.ljust(TAMANHO_LINHA)


def _num(valor: int, tamanho: int) -> str:
    texto = str(valor)
    if valor < 0 or len(texto) > tamanho:
        raise ValueError(f"valor {valor} não cabe em {tamanho} dígitos")
    return texto.zfill(tamanho)


def _txt(valor: str, tamanho: int) -> str:
    return (valor or "")[:tamanho].ljust(tamanho)


def _data(d: date) -> str:
    return d.strftime("%Y%m%d")


def yyddd(d: date) -> str:
    return d.strftime("%y") + d.strftime("%j")


def yddd(d: date) -> str:
    return d.strftime("%y")[-1] + d.strftime("%j")


def centavos(reais: Decimal) -> int:
    return int((reais * 100).to_integral_value(rounding=ROUND_HALF_UP))


def intercambio(valor_centavos: int, produto: str) -> int:
    taxa = TAXA_INTERCAMBIO.get(produto, TAXA_INTERCAMBIO["CREDIT_A_VISTA"])
    return int((Decimal(valor_centavos) * taxa).to_integral_value(rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------- ARN

def digito_luhn(numero: str) -> str:
    """Dígito verificador de Luhn para os dígitos informados."""
    soma = 0
    for i, d in enumerate(reversed(numero)):
        n = int(d)
        if i % 2 == 0:
            n *= 2
            n -= 9 if n > 9 else 0
        soma += n
    return str((10 - soma % 10) % 10)


def gerar_arn(bin_adquirente: str, data_processamento: date, sequencia: int) -> str:
    """'2' + BIN (6) + YDDD (4) + sequência (11) + Luhn (LAYOUT.md, Convenções)."""
    base = "2" + bin_adquirente + yddd(data_processamento) + _num(sequencia, 11)
    return base + digito_luhn(base)


def arn_valido(arn: str) -> bool:
    return len(arn) == 23 and arn.isdigit() and digito_luhn(arn[:22]) == arn[22]


# ---------------------------------------------------------------- compensação (OrionPay -> Visa)

def cabecalho_compensacao(bin_adquirente: str, data_processamento: date) -> str:
    return _linha("90" + _txt(bin_adquirente, 6) + yyddd(data_processamento))


def tcr0_venda(v: Venda, data_processamento: date) -> str:
    return _linha(
        "05" + "0" + "0"
        + _txt(v.conta, 16) + "000" + " " + " " + " "
        + _txt(v.arn, 23) + _txt(v.business_id, 8)
        + v.data_compra.strftime("%m%d")
        + _num(v.centavos, 12) + MOEDA_BRL + _num(v.centavos, 12) + MOEDA_BRL
        + _txt(v.estabelecimento, 25) + _txt(v.cidade, 13) + "BR " + _txt(v.mcc, 4)
        + _txt(v.cep, 5) + _txt(v.uf, 3)
        + " " + " " + "1" + "00" + " " + " "
        + _txt(v.codigo_autorizacao, 6) + "5" + " " + _txt(v.metodo_portador, 1) + " "
        + _txt(v.modo_entrada, 2) + yddd(data_processamento) + "0")


def tcr1_venda(v: Venda) -> str:
    return _linha("05" + "0" + "1" + _num(v.parcelas, 2) + _txt(v.produto, 16) + _txt(v.rrn, 12))


def trailer_compensacao(codigo: str, bin_adquirente: str, data_processamento: date,
                        total_centavos: int, quantidade: int, tcrs: int) -> str:
    return _linha(codigo + _txt(bin_adquirente, 6) + yyddd(data_processamento) + _num(total_centavos, 15)
                  + _num(quantidade, 12) + "000001" + _num(tcrs, 12))


def gerar_compensacao(c: Compensacao) -> str:
    """Escreve a compensação como o interchange escreve (usado nos testes de ida e volta)."""
    linhas = [cabecalho_compensacao(c.bin_adquirente, c.data_processamento)]
    for v in c.vendas:
        linhas += [tcr0_venda(v, c.data_processamento), tcr1_venda(v)]
    total = sum(v.centavos for v in c.vendas)
    tcrs = 2 * len(c.vendas)
    for codigo in ("91", "92"):
        linhas.append(trailer_compensacao(codigo, c.bin_adquirente, c.data_processamento, total, len(c.vendas), tcrs))
    return "\n".join(linhas) + "\n"


def _data_juliana(yy_ddd: str) -> date:
    return datetime.strptime(yy_ddd, "%y%j").date()


def _data_compra(mmdd: str, processamento: date) -> date:
    """A data da compra só tem MMDD: o ano é o do processamento, ou o anterior se cair depois dele."""
    d = date(processamento.year, int(mmdd[:2]), int(mmdd[2:]))
    return d if d <= processamento else date(processamento.year - 1, d.month, d.day)


def ler_compensacao(texto: str) -> Compensacao:
    linhas = [l.ljust(TAMANHO_LINHA) for l in texto.splitlines() if l.strip()]
    if not linhas or not linhas[0].startswith("90"):
        raise ValueError("arquivo de compensação sem cabeçalho (TC 90)")
    if not linhas[-1].startswith("92"):
        raise ValueError("arquivo de compensação sem trailer de arquivo (TC 92)")

    cab = linhas[0]
    bin_adquirente, processamento = cab[2:8].strip(), _data_juliana(cab[8:13])

    vendas: list[Venda] = []
    tcrs = 0
    pendente: dict | None = None
    for l in linhas[1:-1]:
        codigo = l[0:2]
        if codigo == "91":
            continue
        if codigo != "05":
            raise ValueError(f"registro inesperado na compensação: {codigo!r}")
        tcrs += 1
        if l[3] == "0":
            if pendente:
                raise ValueError(f"venda {pendente['arn']} sem TCR 1")
            arn = l[26:49]
            if not arn_valido(arn):
                raise ValueError(f"ARN inválido: {arn!r}")
            pendente = dict(
                conta=l[4:20], arn=arn, business_id=l[49:57].strip(),
                data_compra=_data_compra(l[57:61], processamento), centavos=int(l[61:73]),
                estabelecimento=l[91:116].strip(), cidade=l[116:129].strip(), mcc=l[132:136].strip(),
                cep=l[136:141].strip(), uf=l[141:144].strip(), codigo_autorizacao=l[151:157].strip(),
                metodo_portador=l[159], modo_entrada=l[161:163])
        elif l[3] == "1":
            if not pendente:
                raise ValueError("TCR 1 sem o TCR 0 da venda")
            vendas.append(Venda(**pendente, parcelas=int(l[4:6]), produto=l[6:22].strip(), rrn=l[22:34].strip()))
            pendente = None
        else:
            raise ValueError(f"TCR {l[3]!r} não suportado")
    if pendente:
        raise ValueError(f"venda {pendente['arn']} sem TCR 1")

    trailer = linhas[-1]
    total, quantidade, tcrs_trailer = int(trailer[13:28]), int(trailer[28:40]), int(trailer[46:58])
    soma = sum(v.centavos for v in vendas)
    if quantidade != len(vendas) or total != soma or tcrs_trailer != tcrs:
        raise ValueError(f"trailer não confere: trailer diz {quantidade} vendas / {total} centavos / {tcrs_trailer} TCRs, "
                         f"arquivo tem {len(vendas)} / {soma} / {tcrs}")
    return Compensacao(bin_adquirente, processamento, vendas)


# ---------------------------------------------------------------- liquidação (Visa -> OrionPay)

def _linha_tc50(v: Venda, bruto: int, data_liquidacao: date) -> str:
    return _linha("50" + "0" + "0" + _txt(v.conta, 16) + _txt(v.arn, 23)
                  + _num(bruto, 12) + MOEDA_BRL + _num(intercambio(bruto, v.produto), 12)
                  + _txt(v.codigo_autorizacao, 6) + v.data_compra.strftime("%m%d")
                  + _data(data_liquidacao) + "1" + "00")


def _linha_vss110(bin_adquirente: str, data_liquidacao: date, quantidade: int, bruto: int, intercambio_total: int) -> str:
    return _linha("46" + "0" + "0" + _txt(bin_adquirente, 6) + "VSS-110" + _data(data_liquidacao) + MOEDA_BRL
                  + _num(quantidade, 9) + _num(bruto, 15) + _num(intercambio_total, 15)
                  + _num(bruto - intercambio_total, 15) + "C")


def gerar_liquidacao(c: Compensacao, data_arquivo: date, div: Divergencias, dias_liquidacao: int = 1) -> str:
    data_liquidacao = data_arquivo + timedelta(days=dias_liquidacao)
    detalhes: list[tuple[str, Venda, int]] = []

    restantes = c.vendas[div.omitir:]
    for i, v in enumerate(restantes):
        bruto = v.centavos + (100 if i < div.alterar_valor else 0)
        linha = _linha_tc50(v, bruto, data_liquidacao)
        detalhes.append((linha, v, bruto))
        if div.alterar_valor <= i < div.alterar_valor + div.duplicar:
            detalhes.append((linha, v, bruto))

    for n in range(1, div.desconhecidas + 1):
        modelo = c.vendas[0] if c.vendas else Venda("4350870000000000", "", 1000, "000000", data_arquivo,
                                                    "CREDIT_A_VISTA", 1, "")
        desconhecida = replace(modelo, arn=gerar_arn(c.bin_adquirente, data_arquivo, 90_000_000_000 + n))
        detalhes.append((_linha_tc50(desconhecida, modelo.centavos, data_liquidacao), desconhecida, modelo.centavos))

    bruto_total = sum(b for _, _, b in detalhes)
    intercambio_total = sum(intercambio(b, v.produto) for _, v, b in detalhes)
    linhas = [_linha("90" + BIN_VISA + yyddd(data_arquivo))]
    linhas += [l for l, _, _ in detalhes]
    linhas.append(_linha_vss110(c.bin_adquirente, data_liquidacao, len(detalhes), bruto_total, intercambio_total))
    linhas.append(_linha("92" + BIN_VISA + yyddd(data_arquivo) + _num(bruto_total, 15) + _num(len(detalhes), 12)
                         + "000001" + _num(len(detalhes) + 1, 12)))
    return "\n".join(linhas) + "\n"


def processar(arquivo_compensacao: Path, pasta_entrada: Path, div: Divergencias,
              data_arquivo: date | None = None, dias_liquidacao: int = 1) -> Path:
    """Lê a compensação e grava a liquidação na pasta de entrada do interchange.

    Grava primeiro com extensão .tmp e renomeia: o interchange observa *.txt e não pode ler um arquivo pela metade.
    """
    data_arquivo = data_arquivo or date.today()
    compensacao = ler_compensacao(Path(arquivo_compensacao).read_text(encoding="ascii"))
    texto = gerar_liquidacao(compensacao, data_arquivo, div, dias_liquidacao)

    pasta_entrada = Path(pasta_entrada)
    pasta_entrada.mkdir(parents=True, exist_ok=True)
    nome = f"visa_settlement_{_data(data_arquivo)}_{datetime.now().strftime('%H%M%S%f')}"
    temporario = pasta_entrada / f"{nome}.tmp"
    temporario.write_text(texto, encoding="ascii", newline="\n")
    destino = pasta_entrada / f"{nome}.txt"
    os.replace(temporario, destino)
    return destino


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Simulador Visa: compensação (TC 05) -> liquidação (TC 50 + VSS-110)")
    p.add_argument("arquivo_compensacao", type=Path)
    p.add_argument("pasta_entrada", type=Path, help="pasta observada pelo interchange (data/inbox)")
    p.add_argument("--omitir", type=int, default=0)
    p.add_argument("--alterar-valor", type=int, default=0)
    p.add_argument("--duplicar", type=int, default=0)
    p.add_argument("--desconhecidas", type=int, default=0)
    p.add_argument("--dias-liquidacao", type=int, default=1)
    a = p.parse_args(argv)

    div = Divergencias(a.omitir, a.alterar_valor, a.duplicar, a.desconhecidas)
    destino = processar(a.arquivo_compensacao, a.pasta_entrada, div, dias_liquidacao=a.dias_liquidacao)
    detalhes = sum(1 for l in destino.read_text().splitlines() if l.startswith("50"))
    print(f"liquidação gravada: {destino} ({detalhes} registros TC 50 + resumo VSS-110)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
