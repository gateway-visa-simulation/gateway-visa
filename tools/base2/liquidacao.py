"""Simulador do lado Visa da compensação (Base II).

Lê o arquivo de compensação que a OrionPay envia (TC 05, uma venda por linha) e devolve o arquivo de
liquidação (TC 50) na pasta de entrada do orionpay-interchange-visa. O layout dos dois arquivos está em
LAYOUT.md e é um contrato com o interchange.

Uso:
    python liquidacao.py <arquivo_compensacao> <pasta_entrada_interchange> [opções]

Opções de divergência (para testar a conciliação; aplicadas na ordem das vendas do arquivo):
    --omitir N           as N primeiras vendas não são liquidadas
    --alterar-valor N    as N vendas seguintes são liquidadas com R$ 1,00 a mais
    --duplicar N         as N vendas seguintes são liquidadas duas vezes
    --desconhecidas N    N liquidações extras com RRN que a OrionPay não conhece (começa com 9)
    --dias-liquidacao D  data de liquidação = data do arquivo + D dias (padrão 1)
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

TAMANHO_LINHA = 168
BIN_VISA = "400000"

# Intercâmbio simulado por produto (LAYOUT.md, "Simplificações")
TAXA_INTERCAMBIO = {
    "DEBIT": Decimal("0.0050"),
    "CREDIT_A_VISTA": Decimal("0.0120"),
    "CREDIT_PARCELADO": Decimal("0.0150"),
}


@dataclass(frozen=True)
class Venda:
    id_venda: str
    bin: str
    final: str
    centavos: int
    codigo_autorizacao: str
    rrn: str
    data_venda: date
    produto: str
    parcelas: int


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


def centavos(reais: Decimal) -> int:
    return int((reais * 100).to_integral_value(rounding=ROUND_HALF_UP))


def intercambio(valor_centavos: int, produto: str) -> int:
    taxa = TAXA_INTERCAMBIO.get(produto, TAXA_INTERCAMBIO["CREDIT_A_VISTA"])
    return int((Decimal(valor_centavos) * taxa).to_integral_value(rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------- compensação (OrionPay -> Visa)

def cabecalho_compensacao(adquirente: str, data_arquivo: date) -> str:
    return _linha("90" + _txt(adquirente, 10) + _data(data_arquivo))


def linha_venda(v: Venda) -> str:
    return _linha("05" + _txt(v.id_venda, 36) + _txt(v.bin, 6) + _txt(v.final, 4)
                  + _num(v.centavos, 12) + _txt(v.codigo_autorizacao, 6) + _txt(v.rrn, 12)
                  + _data(v.data_venda) + _txt(v.produto, 16) + _num(v.parcelas, 2))


def trailer_compensacao(quantidade: int, total_centavos: int) -> str:
    return _linha("92" + _num(quantidade, 8) + _num(total_centavos, 15))


def ler_compensacao(texto: str) -> list[Venda]:
    linhas = [l for l in texto.splitlines() if l.strip()]
    if not linhas or not linhas[0].startswith("90"):
        raise ValueError("arquivo de compensação sem cabeçalho (TCR 90)")
    if not linhas[-1].startswith("92"):
        raise ValueError("arquivo de compensação sem trailer (TCR 92)")

    vendas = []
    for l in linhas[1:-1]:
        if not l.startswith("05"):
            raise ValueError(f"registro inesperado na compensação: {l[:2]!r}")
        l = l.ljust(TAMANHO_LINHA)
        vendas.append(Venda(
            id_venda=l[2:38].strip(), bin=l[38:44].strip(), final=l[44:48].strip(),
            centavos=int(l[48:60]), codigo_autorizacao=l[60:66].strip(), rrn=l[66:78].strip(),
            data_venda=datetime.strptime(l[78:86], "%Y%m%d").date(), produto=l[86:102].strip(),
            parcelas=int(l[102:104])))

    trailer = linhas[-1].ljust(TAMANHO_LINHA)
    quantidade, total = int(trailer[2:10]), int(trailer[10:25])
    if quantidade != len(vendas) or total != sum(v.centavos for v in vendas):
        raise ValueError(f"trailer não confere: trailer diz {quantidade} vendas / {total} centavos, "
                         f"arquivo tem {len(vendas)} / {sum(v.centavos for v in vendas)}")
    return vendas


# ---------------------------------------------------------------- liquidação (Visa -> OrionPay)

def _linha_liquidacao(v: Venda, bruto: int, rrn: str, data_liquidacao: date) -> str:
    return _linha("50" + _txt(v.bin, 6) + _txt(v.final, 4) + " " * 18
                  + _num(bruto, 12) + _num(intercambio(bruto, v.produto), 12)
                  + _txt(v.codigo_autorizacao, 6) + _txt(rrn, 12) + "  "
                  + _data(data_liquidacao) + _data(v.data_venda) + "1" + "0000")


def gerar_liquidacao(vendas: list[Venda], data_arquivo: date, div: Divergencias,
                     dias_liquidacao: int = 1) -> str:
    data_liquidacao = data_arquivo + timedelta(days=dias_liquidacao)
    detalhes: list[tuple[str, int]] = []

    restantes = vendas[div.omitir:]
    for i, v in enumerate(restantes):
        bruto = v.centavos + (100 if i < div.alterar_valor else 0)
        linha = _linha_liquidacao(v, bruto, v.rrn, data_liquidacao)
        detalhes.append((linha, bruto))
        if div.alterar_valor <= i < div.alterar_valor + div.duplicar:
            detalhes.append((linha, bruto))

    for n in range(1, div.desconhecidas + 1):
        modelo = vendas[0] if vendas else Venda("", "435087", "0000", 1000, "000000", "", data_arquivo,
                                                "CREDIT_A_VISTA", 1)
        rrn = "9" + _num(n, 11)
        detalhes.append((_linha_liquidacao(modelo, modelo.centavos, rrn, data_liquidacao), modelo.centavos))

    cabecalho = _linha("90" + " " * 8 + BIN_VISA + " " * 3 + _data(data_arquivo))
    trailer = _linha("92" + " " * 42 + _num(sum(b for _, b in detalhes), 12) + _num(len(detalhes), 8))
    return "\n".join([cabecalho] + [l for l, _ in detalhes] + [trailer]) + "\n"


def processar(arquivo_compensacao: Path, pasta_entrada: Path, div: Divergencias,
              data_arquivo: date | None = None, dias_liquidacao: int = 1) -> Path:
    """Lê a compensação e grava a liquidação na pasta de entrada do interchange.

    Grava primeiro com extensão .tmp e renomeia: o interchange observa *.txt e não pode ler um arquivo pela metade.
    """
    data_arquivo = data_arquivo or date.today()
    vendas = ler_compensacao(Path(arquivo_compensacao).read_text(encoding="ascii"))
    texto = gerar_liquidacao(vendas, data_arquivo, div, dias_liquidacao)

    pasta_entrada = Path(pasta_entrada)
    pasta_entrada.mkdir(parents=True, exist_ok=True)
    nome = f"visa_settlement_{_data(data_arquivo)}_{datetime.now().strftime('%H%M%S%f')}"
    temporario = pasta_entrada / f"{nome}.tmp"
    temporario.write_text(texto, encoding="ascii", newline="\n")
    destino = pasta_entrada / f"{nome}.txt"
    os.replace(temporario, destino)
    return destino


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Simulador Visa: compensação (TC 05) -> liquidação (TC 50)")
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
    print(f"liquidação gravada: {destino} ({detalhes} registros TC 50)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
