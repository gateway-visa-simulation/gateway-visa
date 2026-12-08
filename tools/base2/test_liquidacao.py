"""Testes do simulador de liquidação Base II (layout em LAYOUT.md).

Rodar: python -m unittest discover -s tools/base2 -v
"""
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

import liquidacao as lq

DATA = date(2026, 12, 7)        # processamento: YYDDD 26341, YDDD 6341
BIN_ADQ = "498765"


def venda(n, centavos, produto="CREDIT_A_VISTA", parcelas=1):
    return lq.Venda(
        conta="4350870000002776", arn=lq.gerar_arn(BIN_ADQ, DATA, n), centavos=centavos,
        codigo_autorizacao=f"A{n:05d}", data_compra=date(2026, 12, 6), produto=produto, parcelas=parcelas,
        rrn=f"{120600000000 + n:012d}", estabelecimento="ATACADO ORION LTDA", cidade="SAO PAULO", mcc="5411",
        cep="01310", uf="SP", modo_entrada="07", metodo_portador="2")


def compensacao(vendas):
    return lq.Compensacao(BIN_ADQ, DATA, vendas)


class Arn(unittest.TestCase):

    def test_arn_tem_23_digitos_com_bin_data_juliana_e_luhn(self):
        arn = lq.gerar_arn(BIN_ADQ, DATA, 42)
        self.assertEqual(len(arn), 23)
        self.assertEqual(arn[0], "2")
        self.assertEqual(arn[1:7], BIN_ADQ)
        self.assertEqual(arn[7:11], "6341")
        self.assertEqual(arn[11:22], "00000000042")
        self.assertTrue(lq.arn_valido(arn))
        self.assertFalse(lq.arn_valido(arn[:22] + str((int(arn[22]) + 1) % 10)))


class LayoutCompensacao(unittest.TestCase):

    def test_tc05_tcr0_nas_posicoes_publicas_do_base_ii(self):
        v = venda(7, 15050, "CREDIT_PARCELADO", 3)
        l = lq.tcr0_venda(v, DATA)
        self.assertEqual(len(l), 168)
        self.assertEqual(l[0:4], "0500")                 # TC 05, qualificador 0, TCR 0
        self.assertEqual(l[4:20], "4350870000002776")    # conta (mascarada)
        self.assertEqual(l[20:23], "000")
        self.assertEqual(l[26:49], v.arn)                # ARN 27-49
        self.assertEqual(l[49:57], "10000001")           # Business ID 50-57
        self.assertEqual(l[57:61], "1206")               # data da compra MMDD 58-61
        self.assertEqual(l[61:73], "000000015050")       # valor de destino 62-73
        self.assertEqual(l[73:76], "986")
        self.assertEqual(l[76:88], "000000015050")       # valor de origem 77-88
        self.assertEqual(l[88:91], "986")
        self.assertEqual(l[91:116].rstrip(), "ATACADO ORION LTDA")
        self.assertEqual(l[116:129].rstrip(), "SAO PAULO")
        self.assertEqual(l[129:132], "BR ")
        self.assertEqual(l[132:136], "5411")             # MCC 133-136
        self.assertEqual(l[136:141], "01310")
        self.assertEqual(l[141:144], "SP ")
        self.assertEqual(l[146], "1")                    # uso 147
        self.assertEqual(l[147:149], "00")               # motivo 148-149
        self.assertEqual(l[151:157], "A00007")           # autorização 152-157
        self.assertEqual(l[159], "2")                    # portador identificado por senha 160
        self.assertEqual(l[161:163], "07")               # aproximação 162-163
        self.assertEqual(l[163:167], "6341")             # data central de processamento YDDD 164-167

    def test_tcr1_leva_parcelas_produto_e_rrn(self):
        l = lq.tcr1_venda(venda(7, 15050, "CREDIT_PARCELADO", 3))
        self.assertEqual(len(l), 168)
        self.assertEqual(l[0:4], "0501")
        self.assertEqual(l[4:6], "03")
        self.assertEqual(l[6:22].rstrip(), "CREDIT_PARCELADO")
        self.assertEqual(l[22:34], "120600000007")

    def test_cabecalho_e_trailers(self):
        linhas = lq.gerar_compensacao(compensacao([venda(1, 1000), venda(2, 2550)])).splitlines()
        self.assertEqual(linhas[0][0:13], "90" + BIN_ADQ + "26341")
        tc91, tc92 = linhas[-2], linhas[-1]
        for t, codigo in ((tc91, "91"), (tc92, "92")):
            self.assertEqual(t[0:2], codigo)
            self.assertEqual(t[2:13], BIN_ADQ + "26341")
            self.assertEqual(t[13:28], "000000000003550")   # soma
            self.assertEqual(t[28:40], "000000000002")      # vendas
            self.assertEqual(t[40:46], "000001")            # lote
            self.assertEqual(t[46:58], "000000000004")      # TCRs (2 por venda)
        self.assertTrue(all(len(l) == 168 for l in linhas))

    def test_le_o_que_escreve(self):
        vendas = [venda(1, 1000), venda(2, 2550, "DEBIT")]
        lida = lq.ler_compensacao(lq.gerar_compensacao(compensacao(vendas)))
        self.assertEqual(lida.bin_adquirente, BIN_ADQ)
        self.assertEqual(lida.data_processamento, DATA)
        self.assertEqual(lida.vendas, vendas)

    def test_data_da_compra_de_dezembro_lida_em_janeiro_fica_no_ano_anterior(self):
        v = lq.replace(venda(1, 1000), data_compra=date(2026, 12, 31))
        texto = lq.gerar_compensacao(lq.Compensacao(BIN_ADQ, date(2027, 1, 2), [v]))
        self.assertEqual(lq.ler_compensacao(texto).vendas[0].data_compra, date(2026, 12, 31))

    def test_recusa_trailer_divergente_arn_invalido_e_falta_de_cabecalho(self):
        texto = lq.gerar_compensacao(compensacao([venda(1, 1000)]))
        linhas = texto.splitlines()
        trailer_errado = linhas[-1][:13] + "000000000000999" + linhas[-1][28:]
        with self.assertRaisesRegex(ValueError, "trailer"):
            lq.ler_compensacao("\n".join(linhas[:-1] + [trailer_errado]))
        arn_errado = linhas[1][:48] + str((int(linhas[1][48]) + 1) % 10) + linhas[1][49:]
        with self.assertRaisesRegex(ValueError, "ARN"):
            lq.ler_compensacao("\n".join([linhas[0], arn_errado] + linhas[2:]))
        with self.assertRaisesRegex(ValueError, "cabeçalho"):
            lq.ler_compensacao("\n".join(linhas[1:]))


class Liquidacao(unittest.TestCase):

    def test_tc50_por_venda_pelo_arn_e_resumo_vss110(self):
        vendas = [venda(1, 10000, "DEBIT"), venda(2, 10000, "CREDIT_A_VISTA"), venda(3, 10000, "CREDIT_PARCELADO", 6)]
        linhas = lq.gerar_liquidacao(compensacao(vendas), DATA, lq.Divergencias()).splitlines()
        self.assertTrue(all(len(l) == 168 for l in linhas))
        self.assertEqual(linhas[0][0:13], "90" + lq.BIN_VISA + "26341")

        detalhes = [l for l in linhas if l.startswith("50")]
        self.assertEqual(len(detalhes), 3)
        # intercâmbio: débito 0,50%, crédito 1,20%, parcelado 1,50% de R$ 100,00
        self.assertEqual([d[58:70] for d in detalhes], ["000000000050", "000000000120", "000000000150"])
        d = detalhes[0]
        self.assertEqual(d[0:4], "5000")
        self.assertEqual(d[4:20], "4350870000002776")
        self.assertEqual(d[20:43], vendas[0].arn)
        self.assertEqual(d[43:55], "000000010000")
        self.assertEqual(d[55:58], "986")
        self.assertEqual(d[70:76], "A00001")
        self.assertEqual(d[76:80], "1206")
        self.assertEqual(d[80:88], "20261208")          # D+1
        self.assertEqual(d[88:91], "100")

        vss = next(l for l in linhas if l.startswith("46"))
        self.assertEqual(vss[4:10], BIN_ADQ)
        self.assertEqual(vss[10:17], "VSS-110")
        self.assertEqual(vss[17:25], "20261208")
        self.assertEqual(vss[28:37], "000000003")
        self.assertEqual(vss[37:52], "000000000030000")   # bruto
        self.assertEqual(vss[52:67], "000000000000320")   # intercâmbio
        self.assertEqual(vss[67:82], "000000000029680")   # líquido
        self.assertEqual(vss[82], "C")

        trailer = linhas[-1]
        self.assertEqual(trailer[0:2], "92")
        self.assertEqual(trailer[13:28], "000000000030000")
        self.assertEqual(trailer[28:40], "000000000003")
        self.assertEqual(trailer[46:58], "000000000004")   # 3 TC 50 + 1 TC 46

    def test_intercambio_arredonda_meio_centavo_para_cima(self):
        self.assertEqual(lq.intercambio(125, "DEBIT"), 1)        # 0,625 centavo
        self.assertEqual(lq.intercambio(15050, "CREDIT_A_VISTA"), 181)  # 180,6

    def test_divergencias_injetadas(self):
        vendas = [venda(n, 1000) for n in range(1, 6)]
        div = lq.Divergencias(omitir=1, alterar_valor=1, desconhecidas=1, duplicar=1)
        detalhes = [l for l in lq.gerar_liquidacao(compensacao(vendas), DATA, div).splitlines() if l.startswith("50")]
        arns = [d[20:43] for d in detalhes]

        self.assertNotIn(vendas[0].arn, arns)                       # omitida
        alterada = next(d for d in detalhes if d[20:43] == vendas[1].arn)
        self.assertEqual(alterada[43:55], "000000001100")           # + R$ 1,00
        self.assertEqual(arns.count(vendas[2].arn), 2)              # duplicada
        desconhecidas = [a for a in arns if a not in {v.arn for v in vendas}]
        self.assertEqual(len(desconhecidas), 1)
        self.assertTrue(lq.arn_valido(desconhecidas[0]))
        self.assertEqual(len(detalhes), 4 + 1 + 1)                  # 4 restantes + 1 duplicada + 1 desconhecida

    def test_processa_arquivo_e_grava_na_entrada_sem_extensao_temporaria(self):
        with tempfile.TemporaryDirectory() as tmp:
            origem = Path(tmp, "visa_clearing_20261207_220000.txt")
            origem.write_text(lq.gerar_compensacao(compensacao([venda(1, 1000)])), encoding="ascii")
            entrada = Path(tmp, "inbox")

            destino = lq.processar(origem, entrada, lq.Divergencias(), DATA)

            self.assertEqual(destino.parent, entrada)
            self.assertTrue(destino.name.startswith("visa_settlement_20261207"))
            self.assertTrue(destino.name.endswith(".txt"))
            self.assertEqual(list(entrada.glob("*.tmp")), [])
            self.assertEqual(sum(1 for l in destino.read_text().splitlines() if l.startswith("50")), 1)

    def test_valor_em_reais_vira_centavos_sem_erro_de_ponto_flutuante(self):
        self.assertEqual(lq.centavos(Decimal("0.29")), 29)


if __name__ == "__main__":
    unittest.main()
