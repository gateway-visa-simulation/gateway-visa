"""Simulador do lado Visa da compensação (Base II).

Lê o arquivo de compensação que a OrionPay envia (TC 90, TC 05 com TCR 0, 1, 2 BRA e 5, TC 91, TC 92) e devolve o
arquivo de liquidação (TC 90, TC 50 por venda, TC 46 VSS-110 com o líquido do dia, TC 92) na pasta de entrada do
orionpay-interchange-visa. O layout dos dois arquivos está em LAYOUT.md e é um contrato com o interchange; as posições
foram conferidas com um sistema de compensação Visa certificado no Brasil (o que não foi está marcado lá).

A liquidação segue o calendário da Visa doméstica: cada venda é liquidada na data da compensação + 27 dias corridos
(crédito) ou no mesmo dia (débito), no próximo dia útil (calendario.py). Sai um arquivo por data de liquidação: o que
já venceu vai direto para a pasta de entrada; o que vence depois fica em <pasta de entrada>/../visa_agendada e é
entregue pelo comando "entregar" no dia. O intercâmbio segue a tabela da Visa por produto do cartão, segmento do MCC e
parcelas (intercambio.py); o produto do cartão vem da tabela de BINs do simulador (visa.visanet_bin_table).

Uso:
    python liquidacao.py <arquivo_compensacao> <pasta_entrada_interchange> [opções]
    python liquidacao.py entregar <pasta_entrada_interchange> [--data AAAA-MM-DD]

Opções de divergência (para testar a conciliação; aplicadas na ordem das vendas do arquivo):
    --omitir N           as N primeiras vendas não são liquidadas
    --alterar-valor N    as N vendas seguintes são liquidadas com R$ 1,00 a mais
    --duplicar N         as N vendas seguintes são liquidadas duas vezes
    --desconhecidas N    N liquidações extras com ARN que a OrionPay não conhece (sequência começa com 9)
    --dias-liquidacao D  ignora o prazo da Visa: tudo num arquivo só, liquidado na data do arquivo + D dias
                         (para testes ponta a ponta que não podem esperar 27 dias)
    --sem-banco          não lê a tabela de BINs (todo cartão vira Classic)
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # calendario e intercambio ao lado, mesmo com python -I
import calendario  # noqa: E402
import intercambio as tabela_intercambio  # noqa: E402

TAMANHO_LINHA = 168
BIN_VISA = "400000"
MOEDA_BRL = "986"
TCRS_POR_VENDA = 4           # TC 05: TCR 0, 1, 2 BRA e 5
PRAZO_CREDITO = "027"        # TCR 2 BRA, settlement type: Visa doméstica liquida o crédito em 27 dias
PRAZO_DEBITO = "000"         # e o débito no dia
SERVICO_LIQUIDACAO = "001"   # TC 46, settlement service identifier [confirmar]

DIAS_CREDITO, DIAS_DEBITO = int(PRAZO_CREDITO), int(PRAZO_DEBITO)
PRODUTO_PADRAO = "F"         # cartão sem BIN na tabela: Classic
DSN_PADRAO = "host=localhost port=5432 dbname=visanet-db user=postgres password=admin"  # banco local do simulador

__all__ = ["replace"]  # reexportado para os testes


@dataclass(frozen=True)
class Venda:
    """Uma venda do arquivo de compensação (TC 05: TCR 0, 1, 2 BRA e 5)."""
    conta: str                 # número da conta (mascarado pela OrionPay), 16 posições
    arn: str                   # Acquirer Reference Number, 23 dígitos
    centavos: int
    codigo_autorizacao: str
    data_compra: date
    produto: str               # DEBIT, CREDIT_A_VISTA ou CREDIT_PARCELADO (funding source do TCR 5 + parcelado do TCR 2)
    parcelas: int
    estabelecimento: str = "LOJISTA"
    cidade: str = "SAO PAULO"
    mcc: str = "5411"
    cep: str = "01310"
    uf: str = "SP"
    modo_entrada: str = "07"
    metodo_portador: str = "1"
    business_id: str = "10000001"
    cnpj: str = "12345678000195"
    terminal: str = "POS-ORIO"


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


def intercambio(v: "Venda", bruto: int, produtos_bin: dict[str, str] | None = None) -> int:
    """Intercâmbio da venda pela tabela da Visa (intercambio.py)."""
    produto_visa = (produtos_bin or {}).get(v.conta[:6], PRODUTO_PADRAO)
    plataforma = "D" if v.produto == "DEBIT" else "C"
    return tabela_intercambio.calcular(bruto, plataforma, produto_visa, v.mcc, v.parcelas, v.modo_entrada).centavos


def data_liquidacao(v: "Venda", data_compensacao: date) -> date:
    """Prazo da Visa doméstica (TCR 2 BRA): crédito em 27 dias corridos, débito no dia; no próximo dia útil."""
    return calendario.prazo(data_compensacao, DIAS_DEBITO if v.produto == "DEBIT" else DIAS_CREDITO)


_SQL_PRODUTOS = "SELECT bin_prefix, visa_product_id FROM visa.visanet_bin_table WHERE visa_product_id IS NOT NULL"


def carregar_produtos_bin(dsn: str) -> dict[str, str]:
    """BIN -> código de produto Visa, da tabela de BINs do simulador (como a tabela de BINs da Visa).

    Usa o psycopg2 se estiver instalado; senão o psql (com python -I o pacote do usuário não carrega).
    """
    try:
        import psycopg2
        with psycopg2.connect(dsn, connect_timeout=3) as conn, conn.cursor() as cur:
            cur.execute(_SQL_PRODUTOS)
            return {b.strip(): p.strip() for b, p in cur.fetchall()}
    except ImportError:
        pass
    except Exception as e:
        print(f"aviso: tabela de BINs indisponível ({e.__class__.__name__}); todo cartão vira Classic", file=sys.stderr)
        return {}
    try:
        import subprocess
        r = subprocess.run(["psql", dsn + " connect_timeout=3", "-At", "-F", ";", "-c", _SQL_PRODUTOS],
                           capture_output=True, text=True, timeout=10)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip())
        return {b.strip(): p.strip() for b, p in (l.split(";") for l in r.stdout.splitlines() if ";" in l)}
    except Exception as e:  # sem banco: segue com o padrão, avisando
        print(f"aviso: tabela de BINs indisponível ({e.__class__.__name__}); todo cartão vira Classic", file=sys.stderr)
        return {}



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
    """TC 90: BIN (3-8) e data de processamento YYDDD (9-13); o resto em branco."""
    return _linha("90" + _txt(bin_adquirente, 6) + yyddd(data_processamento))


def _debito(v: Venda) -> bool:
    return v.produto == "DEBIT"


def _parcelado(v: Venda) -> bool:
    return not _debito(v) and v.parcelas > 1


def tcr0_venda(v: Venda, data_processamento: date) -> str:
    """TCR 0. Valor no campo de origem; valor e moeda de destino e data central quem preenche é a Visa."""
    return _linha(
        "05" + "0" + "0"
        + _txt(v.conta, 16) + "000" + " " + " " + " "
        + _txt(v.arn, 23) + _txt(v.business_id, 8)
        + v.data_compra.strftime("%m%d")
        + _num(0, 12) + "   " + _num(v.centavos, 12) + MOEDA_BRL
        + _txt(v.estabelecimento, 25) + _txt(v.cidade, 13) + "BR " + _txt(v.mcc, 4)
        + _txt(v.cep, 5) + _txt(v.uf, 3)
        + " " + " " + "1" + "00" + "8" + " "
        + _txt(v.codigo_autorizacao, 6) + "5" + " " + _txt(v.metodo_portador, 1) + " "
        + _txt(v.modo_entrada, 2) + "0000" + "0")


def tcr1_venda(v: Venda) -> str:
    """TCR 1: Card Acceptor ID (81-95, CNPJ), Terminal ID (96-103) e quantidade de parcelas (131-132)."""
    return _linha(
        "05" + "0" + "1"
        + " " + "  " + " " * 9 + "000000" + " " + " " * 50 + "  " + "   " + " " + " "
        + _txt(v.cnpj, 15) + _txt(v.terminal, 8) + _num(0, 12)
        + " " + " " + _num(0, 6) + " " + " " + "0" + " " + " " + " " + " "
        + _num(v.parcelas if _parcelado(v) else 0, 2)
        + " " * 25 + _num(0, 9) + " " + " ")


def tcr2_venda(v: Venda) -> str:
    """TCR 2 BRA: prazo de liquidação (23-25), parcelado (40-41, 42-46) e CNPJ (48-62).

    Parcelado lojista: parcela + 10 e 99000 + quantidade de parcelas; a OrionPay manda a venda inteira como 1ª parcela.
    """
    prazo = PRAZO_DEBITO if _debito(v) else PRAZO_CREDITO
    parcelado = ("11" + str(99000 + v.parcelas)) if _parcelado(v) else "00" + " " * 5
    return _linha(
        "05" + "0" + "2"
        + " " * 12 + "BR " + "   " + prazo + _num(0, 10) + "0000" + parcelado + " "
        + _num(int("0" + v.cnpj), 15))


def tcr5_venda(v: Venda) -> str:
    """TCR 5: valor e moeda autorizados (20-34), resposta (35-36) e funding source (167: D débito, C crédito)."""
    return _linha(
        "05" + "0" + "5"
        + _num(0, 15) + _num(v.centavos, 12) + MOEDA_BRL + "00" + "    " + " " + " " + "  " + "00" + "01" + " "
        + _num(v.centavos, 12) + " " + " " * 14 + " " + "  " + "  " + " " * 10
        + _num(0, 15) + " " + _num(0, 8) + _num(0, 8) + _num(0, 12) + "  " + " " * 6 + " "
        + "    " + " " + _num(0, 16) + " " + ("D" if _debito(v) else "C") + " ")


def _trailer(codigo: str, bin_: str, data: date, total_centavos: int, quantidade: int, tcrs: int,
             lote_centro: str, transacoes: int) -> str:
    """TC 91/92: BIN 5-10, data 11-15, quantidade 31-42, lote 43-48, TCRs 49-60, lote do centro 67-74,
    transações 75-83 e soma no valor de origem 102-116 (o valor de destino, 16-30, fica zerado)."""
    return _linha(codigo + "0" + "0" + _txt(bin_, 6) + yyddd(data) + _num(0, 15)
                  + _num(quantidade, 12) + _num(1, 6) + _num(tcrs, 12) + _num(0, 6) + lote_centro
                  + _num(transacoes, 9) + _num(0, 18) + _num(total_centavos, 15) + _num(0, 45) + " " * 7)


def trailer_lote(bin_adquirente: str, data_processamento: date, total_centavos: int, quantidade: int,
                 tcrs_vendas: int) -> str:
    """TC 91: TCRs do lote + o próprio trailer; transações + o trailer."""
    return _trailer("91", bin_adquirente, data_processamento, total_centavos, quantidade, tcrs_vendas + 1,
                    _num(1, 8), quantidade + 1)


def trailer_arquivo(bin_: str, data: date, total_centavos: int, quantidade: int, tcrs_vendas: int) -> str:
    """TC 92: conta também o cabeçalho e o trailer de lote (TCRs) e o lote (transações)."""
    return _trailer("92", bin_, data, total_centavos, quantidade, tcrs_vendas + 3, " " * 8, quantidade + 2)


def gerar_compensacao(c: Compensacao) -> str:
    """Escreve a compensação como o interchange escreve (usado nos testes de ida e volta)."""
    linhas = [cabecalho_compensacao(c.bin_adquirente, c.data_processamento)]
    for v in c.vendas:
        linhas += [tcr0_venda(v, c.data_processamento), tcr1_venda(v), tcr2_venda(v), tcr5_venda(v)]
    total = sum(v.centavos for v in c.vendas)
    tcrs = TCRS_POR_VENDA * len(c.vendas)
    linhas.append(trailer_lote(c.bin_adquirente, c.data_processamento, total, len(c.vendas), tcrs))
    linhas.append(trailer_arquivo(c.bin_adquirente, c.data_processamento, total, len(c.vendas), tcrs))
    return "\n".join(linhas) + "\n"


def _data_juliana(yy_ddd: str) -> date:
    return datetime.strptime(yy_ddd, "%y%j").date()


def _data_compra(mmdd: str, processamento: date) -> date:
    """A data da compra só tem MMDD: o ano é o do processamento, ou o anterior se cair depois dele."""
    d = date(processamento.year, int(mmdd[:2]), int(mmdd[2:]))
    return d if d <= processamento else date(processamento.year - 1, d.month, d.day)


def _venda(tcrs: dict[str, str], processamento: date) -> Venda:
    faltando = [t for t in "0125" if t not in tcrs]
    if faltando:
        raise ValueError(f"venda sem TCR {', '.join(faltando)}")
    t0, t1, t2, t5 = tcrs["0"], tcrs["1"], tcrs["2"], tcrs["5"]
    arn = t0[26:49]
    if not arn_valido(arn):
        raise ValueError(f"ARN inválido: {arn!r}")
    parcelado = t2[39:41] not in ("00", "  ")
    if t5[166] == "D":
        produto, parcelas = "DEBIT", 1
    elif parcelado:
        produto, parcelas = "CREDIT_PARCELADO", int(t1[130:132]) or int(t2[41:46]) - 99000
    else:
        produto, parcelas = "CREDIT_A_VISTA", 1
    return Venda(
        conta=t0[4:20], arn=arn, centavos=int(t0[76:88]), codigo_autorizacao=t0[151:157].strip(),
        data_compra=_data_compra(t0[57:61], processamento), produto=produto, parcelas=parcelas,
        estabelecimento=t0[91:116].strip(), cidade=t0[116:129].strip(), mcc=t0[132:136].strip(),
        cep=t0[136:141].strip(), uf=t0[141:144].strip(), modo_entrada=t0[161:163], metodo_portador=t0[159],
        business_id=t0[49:57].strip(), cnpj=t1[80:95].strip(), terminal=t1[95:103].strip())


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
    atual: dict[str, str] | None = None
    for l in linhas[1:-1]:
        codigo = l[0:2]
        if codigo == "91":
            continue
        if codigo != "05":
            raise ValueError(f"registro inesperado na compensação: {codigo!r}")
        tcrs += 1
        tcr = l[3]
        if tcr == "0":
            if atual is not None:
                vendas.append(_venda(atual, processamento))
            atual = {"0": l}
        elif atual is None:
            raise ValueError(f"TCR {tcr} sem o TCR 0 da venda")
        elif tcr in "125" and tcr not in atual:
            atual[tcr] = l
        else:
            raise ValueError(f"TCR {tcr!r} não suportado ou repetido")
    if atual is not None:
        vendas.append(_venda(atual, processamento))

    trailer = linhas[-1]
    quantidade, tcrs_trailer, total = int(trailer[30:42]), int(trailer[48:60]), int(trailer[101:116])
    soma = sum(v.centavos for v in vendas)
    if quantidade != len(vendas) or total != soma or tcrs_trailer != tcrs + 3:
        raise ValueError(f"trailer não confere: trailer diz {quantidade} vendas / {total} centavos / {tcrs_trailer} TCRs, "
                         f"arquivo tem {len(vendas)} / {soma} / {tcrs + 3}")
    return Compensacao(bin_adquirente, processamento, vendas)


# ---------------------------------------------------------------- liquidação (Visa -> OrionPay)

def _linha_tc50(v: Venda, bruto: int, intercambio_centavos: int, data_liquidacao: date) -> str:
    return _linha("50" + "0" + "0" + _txt(v.conta, 16) + _txt(v.arn, 23)
                  + _num(bruto, 12) + MOEDA_BRL + _num(intercambio_centavos, 12)
                  + _txt(v.codigo_autorizacao, 6) + v.data_compra.strftime("%m%d")
                  + _data(data_liquidacao) + "1" + "00")


def _linhas_vss110(bin_adquirente: str, data_liquidacao: date, quantidade: int, bruto: int,
                   intercambio_total: int) -> list[str]:
    """TC 46 do relatório VSS-110: TCR 0 no layout do cabeçalho VSS e TCR 1 com os valores [simulação]."""
    tcr0 = _linha("46" + "0" + "0" + _txt(bin_adquirente, 6) + BIN_VISA + _num(int(bin_adquirente), 10)
                  + SERVICO_LIQUIDACAO + data_liquidacao.strftime("%Y%j") + " " + " " * 7 + " " * 14
                  + "V" + "2" + "110" + "  " + " " * 10 + " " * 15 + " " + " " + " " * 18 + " " * 18
                  + " " + " " * 10 + " " + " " * 4 + MOEDA_BRL + MOEDA_BRL + MOEDA_BRL + " " * 14 + "0")
    tcr1 = _linha("46" + "0" + "1" + _num(quantidade, 9) + _num(bruto, 15) + _num(intercambio_total, 15)
                  + _num(bruto - intercambio_total, 15) + "C")
    return [tcr0, tcr1]


@dataclass(frozen=True)
class Liquidacao:
    """Um arquivo de liquidação: as vendas que a Visa liquida numa data."""
    data_liquidacao: date
    data_arquivo: date
    texto: str


def _liquidacoes_da_compensacao(c: Compensacao, data_arquivo: date, div: Divergencias,
                                produtos_bin: dict[str, str] | None) -> list[tuple[Venda, int, int]]:
    """(venda, bruto, intercâmbio) de cada liquidação, com as divergências pedidas."""
    itens: list[tuple[Venda, int, int]] = []
    for i, v in enumerate(c.vendas[div.omitir:]):
        bruto = v.centavos + (100 if i < div.alterar_valor else 0)
        item = (v, bruto, intercambio(v, bruto, produtos_bin))
        itens.append(item)
        if div.alterar_valor <= i < div.alterar_valor + div.duplicar:
            itens.append(item)
    for n in range(1, div.desconhecidas + 1):
        modelo = c.vendas[0] if c.vendas else Venda("4350870000000000", "", 1000, "000000", data_arquivo,
                                                    "CREDIT_A_VISTA", 1)
        desconhecida = replace(modelo, arn=gerar_arn(c.bin_adquirente, data_arquivo, 90_000_000_000 + n))
        itens.append((desconhecida, modelo.centavos, intercambio(desconhecida, modelo.centavos, produtos_bin)))
    return itens


def _arquivo(bin_adquirente: str, data_arquivo: date, data_liq: date, itens: list[tuple[Venda, int, int]]) -> str:
    bruto_total = sum(b for _, b, _ in itens)
    intercambio_total = sum(x for _, _, x in itens)
    linhas = [_linha("90" + BIN_VISA + yyddd(data_arquivo))]
    linhas += [_linha_tc50(v, b, x, data_liq) for v, b, x in itens]
    linhas += _linhas_vss110(bin_adquirente, data_liq, len(itens), bruto_total, intercambio_total)
    # TCRs: TC 50 + os 2 do TC 46; o trailer de arquivo soma cabeçalho, lote e ele mesmo
    linhas.append(trailer_arquivo(BIN_VISA, data_arquivo, bruto_total, len(itens), len(itens) + 1))
    return "\n".join(linhas) + "\n"


def gerar_liquidacao(c: Compensacao, data_arquivo: date, div: Divergencias, dias_liquidacao: int = 1,
                     produtos_bin: dict[str, str] | None = None) -> str:
    """Tudo num arquivo só, liquidado na data do arquivo + dias_liquidacao (ignora o prazo da Visa)."""
    itens = _liquidacoes_da_compensacao(c, data_arquivo, div, produtos_bin)
    return _arquivo(c.bin_adquirente, data_arquivo, data_arquivo + timedelta(days=dias_liquidacao), itens)


def gerar_liquidacoes(c: Compensacao, data_arquivo: date, div: Divergencias,
                      produtos_bin: dict[str, str] | None = None) -> list[Liquidacao]:
    """Um arquivo por data de liquidação, no prazo da Visa (crédito D+27, débito D+0, no próximo dia útil).

    A data base é a do processamento da compensação. Liquidação que já venceu sai com a data do arquivo de hoje.
    """
    por_data: dict[date, list[tuple[Venda, int, int]]] = {}
    for item in _liquidacoes_da_compensacao(c, data_arquivo, div, produtos_bin):
        por_data.setdefault(data_liquidacao(item[0], c.data_processamento), []).append(item)
    resultado = []
    for data_liq in sorted(por_data):
        arquivo = max(data_liq, data_arquivo)
        resultado.append(Liquidacao(data_liq, arquivo, _arquivo(c.bin_adquirente, arquivo, data_liq, por_data[data_liq])))
    return resultado


def pasta_agendada(pasta_entrada: Path) -> Path:
    """Onde ficam os arquivos que a Visa ainda vai mandar (ao lado da pasta de entrada do interchange)."""
    return Path(pasta_entrada).parent / "visa_agendada"


def _gravar(pasta: Path, data: date, texto: str) -> Path:
    """Grava com extensão .tmp e renomeia: o interchange observa *.txt e não pode ler um arquivo pela metade."""
    pasta.mkdir(parents=True, exist_ok=True)
    nome = f"visa_settlement_{_data(data)}_{datetime.now().strftime('%H%M%S%f')}"
    temporario = pasta / f"{nome}.tmp"
    temporario.write_text(texto, encoding="ascii", newline="\n")
    destino = pasta / f"{nome}.txt"
    os.replace(temporario, destino)
    return destino


def processar(arquivo_compensacao: Path, pasta_entrada: Path, div: Divergencias,
              data_arquivo: date | None = None, dias_liquidacao: int | None = None,
              produtos_bin: dict[str, str] | None = None) -> list[Path]:
    """Lê a compensação e grava as liquidações: as vencidas na pasta de entrada, as futuras na pasta agendada."""
    data_arquivo = data_arquivo or date.today()
    compensacao = ler_compensacao(Path(arquivo_compensacao).read_text(encoding="ascii"))
    if dias_liquidacao is not None:
        texto = gerar_liquidacao(compensacao, data_arquivo, div, dias_liquidacao, produtos_bin)
        return [_gravar(Path(pasta_entrada), data_arquivo, texto)]
    destinos = []
    for liq in gerar_liquidacoes(compensacao, data_arquivo, div, produtos_bin):
        pasta = Path(pasta_entrada) if liq.data_arquivo <= data_arquivo else pasta_agendada(pasta_entrada)
        destinos.append(_gravar(pasta, liq.data_arquivo, liq.texto))
    return destinos


def reservar_no_batch(nome_compensacao: str, dsn: str) -> None:
    """Avisa o batch Base II do visanet-admin-backend que esta compensação foi liquidada por aqui.

    O batch recebe sozinho toda compensação nova do outbox; sem o aviso, a mesma venda seria liquidada duas vezes (o
    interchange marcaria a segunda como duplicada). Grava a compensação como IGNORED em visa.base2_clearing_file; se
    o batch já a recebeu (ACCEPTED), não liquida de novo. Sem a tabela (batch não instalado), segue normalmente.
    """
    import subprocess
    nome = nome_compensacao.replace("'", "''")
    sql = ("DO $$ BEGIN IF to_regclass('visa.base2_clearing_file') IS NOT NULL THEN "
           "INSERT INTO visa.base2_clearing_file (file_name, status, message) "
           f"VALUES ('{nome}', 'IGNORED', 'liquidado pelo liquidacao.py (teste), fora do batch') "
           "ON CONFLICT (file_name) DO NOTHING; END IF; END $$; "
           "SELECT CASE WHEN to_regclass('visa.base2_clearing_file') IS NULL THEN '' ELSE "
           f"(SELECT status || ';' || COALESCE(message, '') FROM visa.base2_clearing_file WHERE file_name = '{nome}') END")
    try:
        r = subprocess.run(["psql", dsn + " connect_timeout=3", "-At", "-c", sql], capture_output=True, text=True,
                           timeout=10)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"aviso: não foi possível avisar o batch Base II ({e.__class__.__name__})", file=sys.stderr)
        return
    if r.returncode != 0:
        print(f"aviso: não foi possível avisar o batch Base II: {r.stderr.strip()}", file=sys.stderr)
        return
    status = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    if status and not status.startswith("IGNORED;liquidado pelo liquidacao.py"):
        raise RuntimeError(f"{nome_compensacao} já foi recebida pelo batch Base II ({status.split(';')[0]}); "
                           "liquidar de novo duplicaria as vendas")


def entregar(pasta_entrada: Path, hoje: date | None = None) -> list[Path]:
    """Move para a pasta de entrada os arquivos agendados cuja data chegou (a Visa manda no dia da liquidação)."""
    hoje = hoje or date.today()
    agendada = pasta_agendada(pasta_entrada)
    entregues = []
    for arquivo in sorted(agendada.glob("visa_settlement_*.txt")) if agendada.exists() else []:
        data = datetime.strptime(arquivo.name.split("_")[2], "%Y%m%d").date()
        if data <= hoje:
            Path(pasta_entrada).mkdir(parents=True, exist_ok=True)
            destino = Path(pasta_entrada) / arquivo.name
            os.replace(arquivo, destino)
            entregues.append(destino)
    return entregues


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "entregar":
        p = argparse.ArgumentParser(description="Simulador Visa: entrega as liquidações agendadas que venceram")
        p.add_argument("pasta_entrada", type=Path)
        p.add_argument("--data", type=date.fromisoformat, default=None, help="hoje (AAAA-MM-DD), para testes")
        a = p.parse_args(argv[1:])
        entregues = entregar(a.pasta_entrada, a.data)
        for d in entregues:
            print(f"liquidação entregue: {d}")
        print(f"{len(entregues)} arquivo(s) entregue(s)")
        return 0

    p = argparse.ArgumentParser(description="Simulador Visa: compensação (TC 05) -> liquidação (TC 50 + VSS-110)")
    p.add_argument("arquivo_compensacao", type=Path)
    p.add_argument("pasta_entrada", type=Path, help="pasta observada pelo interchange (data/inbox)")
    p.add_argument("--omitir", type=int, default=0)
    p.add_argument("--alterar-valor", type=int, default=0)
    p.add_argument("--duplicar", type=int, default=0)
    p.add_argument("--desconhecidas", type=int, default=0)
    p.add_argument("--dias-liquidacao", type=int, default=None)
    p.add_argument("--sem-banco", action="store_true")
    p.add_argument("--dsn", default=os.environ.get("VISANET_DSN", DSN_PADRAO))
    a = p.parse_args(argv)

    div = Divergencias(a.omitir, a.alterar_valor, a.duplicar, a.desconhecidas)
    produtos_bin = {} if a.sem_banco else carregar_produtos_bin(a.dsn)
    if not a.sem_banco:
        try:
            reservar_no_batch(a.arquivo_compensacao.name, a.dsn)
        except RuntimeError as e:
            print(f"erro: {e}", file=sys.stderr)
            return 2
    for destino in processar(a.arquivo_compensacao, a.pasta_entrada, div, dias_liquidacao=a.dias_liquidacao,
                             produtos_bin=produtos_bin):
        detalhes = sum(1 for l in destino.read_text().splitlines() if l.startswith("50"))
        situacao = "gravada" if destino.parent == Path(a.pasta_entrada) else "agendada"
        print(f"liquidação {situacao}: {destino} ({detalhes} registros TC 50 + resumo VSS-110)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
