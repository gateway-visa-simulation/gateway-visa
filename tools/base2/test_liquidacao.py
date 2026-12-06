"""Testes do simulador de liquidação Base II (layout em LAYOUT.md).

Rodar: python -m unittest discover -s tools/base2 -v
"""
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

import liquidacao as lq

DATA = date(2026, 12, 5)


def venda(n, centavos, produto="CREDIT_A_VISTA", parcelas=1):
    return lq.Venda(
        id_venda=f"00000000-0000-0000-0000-{n:012d}",
        bin="435087", final="2776", centavos=centavos,
        codigo_autorizacao=f"A{n:05d}", rrn=f"{120500000000 + n:012d}",
        data_venda=DATA, produto=produto, parcelas=parcelas)


def arquivo_compensacao(vendas, total=None, quantidade=None):
    linhas = [lq.cabecalho_compensacao("ORIONPAY01", DATA)]
    linhas += [lq.linha_venda(v) for v in vendas]
    linhas.append(lq.trailer_compensacao(
        len(vendas) if quantidade is None else quantidade,
        sum(v.centavos for v in vendas) if total is None else total))
    return "\n".join(linhas) + "\n"


class LayoutCompensacao(unittest.TestCase):

    def test_linha_de_venda_ocupa_as_posicoes_do_contrato(self):
        linha = lq.linha_venda(venda(7, 15050, "CREDIT_PARCELADO", 3))
        self.assertEqual(len(linha), 168)
        self.assertEqual(linha[0:2], "05")
        self.assertEqual(linha[2:38], "00000000-0000-0000-0000-000000000007")
        self.assertEqual(linha[38:44], "435087")
        self.assertEqual(linha[44:48], "2776")
        self.assertEqual(linha[48:60], "000000015050")
        self.assertEqual(linha[60:66], "A00007")
        self.assertEqual(linha[66:78], "120500000007")
        self.assertEqual(linha[78:86], "20261205")
        self.assertEqual(linha[86:102].rstrip(), "CREDIT_PARCELADO")
        self.assertEqual(linha[102:104], "03")

    def test_le_o_que_escreve(self):
        vendas = [venda(1, 1000), venda(2, 2550, "DEBIT")]
        lidas = lq.ler_compensacao(arquivo_compensacao(vendas))
        self.assertEqual(lidas, vendas)

    def test_recusa_arquivo_com_trailer_divergente(self):
        with self.assertRaisesRegex(ValueError, "trailer"):
            lq.ler_compensacao(arquivo_compensacao([venda(1, 1000)], total=999))
        with self.assertRaisesRegex(ValueError, "trailer"):
            lq.ler_compensacao(arquivo_compensacao([venda(1, 1000)], quantidade=2))

    def test_recusa_arquivo_sem_cabecalho(self):
        with self.assertRaisesRegex(ValueError, "cabeçalho"):
            lq.ler_compensacao(lq.linha_venda(venda(1, 1000)) + "\n")


class Liquidacao(unittest.TestCase):

    def test_uma_liquidacao_por_venda_com_intercambio_por_produto(self):
        vendas = [venda(1, 10000, "DEBIT"), venda(2, 10000, "CREDIT_A_VISTA"),
                  venda(3, 10000, "CREDIT_PARCELADO", 6)]
        texto = lq.gerar_liquidacao(vendas, DATA, lq.Divergencias())
        linhas = texto.splitlines()

        self.assertEqual(linhas[0][0:2], "90")
        self.assertEqual(linhas[0][19:27], "20261205")
        detalhes = [l for l in linhas if l.startswith("50")]
        self.assertEqual(len(detalhes), 3)
        for l in linhas:
            self.assertEqual(len(l), 168)
        # intercâmbio: débito 0,50%, crédito 1,20%, parcelado 1,50% de R$ 100,00
        self.assertEqual([d[42:54] for d in detalhes], ["000000000050", "000000000120", "000000000150"])
        primeira = detalhes[0]
        self.assertEqual(primeira[2:8], "435087")
        self.assertEqual(primeira[8:12], "2776")
        self.assertEqual(primeira[30:42], "000000010000")
        self.assertEqual(primeira[54:60], "A00001")
        self.assertEqual(primeira[60:72], "120500000001")
        self.assertEqual(primeira[74:82], "20261206")  # D+1
        self.assertEqual(primeira[82:90], "20261205")
        self.assertEqual(primeira[90:95], "10000")
        # trailer compatível com o ReadVisaTrailerTasklet do interchange
        trailer = linhas[-1]
        self.assertEqual(trailer[0:2], "92")
        self.assertEqual(trailer[44:56], "000000030000")
        self.assertEqual(trailer[56:64], "00000003")

    def test_intercambio_arredonda_meio_centavo_para_cima(self):
        self.assertEqual(lq.intercambio(125, "DEBIT"), 1)        # 0,625 centavo
        self.assertEqual(lq.intercambio(15050, "CREDIT_A_VISTA"), 181)  # 180,6

    def test_divergencias_injetadas(self):
        vendas = [venda(n, 1000) for n in range(1, 6)]
        div = lq.Divergencias(omitir=1, alterar_valor=1, desconhecidas=1, duplicar=1)
        detalhes = [l for l in lq.gerar_liquidacao(vendas, DATA, div).splitlines() if l.startswith("50")]
        rrns = [d[60:72] for d in detalhes]

        self.assertNotIn("120500000001", rrns)                     # omitida
        alterada = next(d for d in detalhes if d[60:72] == "120500000002")
        self.assertEqual(alterada[30:42], "000000001100")          # + R$ 1,00
        self.assertEqual(rrns.count("120500000003"), 2)            # duplicada
        self.assertEqual(sum(1 for r in rrns if r.startswith("9")), 1)  # desconhecida
        self.assertEqual(len(detalhes), 4 - 0 + 1 + 1 - 0)         # 4 restantes + 1 duplicada + 1 desconhecida

    def test_processa_arquivo_e_grava_na_entrada_sem_extensao_temporaria(self):
        with tempfile.TemporaryDirectory() as tmp:
            origem = Path(tmp, "visa_clearing_20261205_220000.txt")
            origem.write_text(arquivo_compensacao([venda(1, 1000)]), encoding="ascii")
            entrada = Path(tmp, "inbox")

            destino = lq.processar(origem, entrada, lq.Divergencias(), DATA)

            self.assertEqual(destino.parent, entrada)
            self.assertTrue(destino.name.startswith("visa_settlement_20261205"))
            self.assertTrue(destino.name.endswith(".txt"))
            self.assertEqual(list(entrada.glob("*.tmp")), [])
            self.assertEqual(sum(1 for l in destino.read_text().splitlines() if l.startswith("50")), 1)

    def test_valor_em_reais_vira_centavos_sem_erro_de_ponto_flutuante(self):
        self.assertEqual(lq.centavos(Decimal("0.29")), 29)


if __name__ == "__main__":
    unittest.main()
