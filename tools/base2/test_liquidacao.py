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
        estabelecimento="ATACADO ORION LTDA", cidade="SAO PAULO", mcc="5411", cep="01310", uf="SP",
        modo_entrada="07", metodo_portador="2", cnpj="12345678000195", terminal="POS-ORIO")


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

    def test_tc05_tcr0_nas_posicoes_do_base_ii(self):
        v = venda(7, 15050, "CREDIT_PARCELADO", 3)
        l = lq.tcr0_venda(v, DATA)
        self.assertEqual(len(l), 168)
        self.assertEqual(l[0:4], "0500")                 # TC 05, qualificador 0, TCR 0
        self.assertEqual(l[4:20], "4350870000002776")    # conta (mascarada)
        self.assertEqual(l[20:23], "000")
        self.assertEqual(l[26:49], v.arn)                # ARN 27-49
        self.assertEqual(l[49:57], "10000001")           # Business ID 50-57
        self.assertEqual(l[57:61], "1206")               # data da compra MMDD 58-61
        self.assertEqual(l[61:76], "000000000000   ")    # valor e moeda de destino: a Visa preenche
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
        self.assertEqual(l[149], "8")                    # liquidação doméstica 150
        self.assertEqual(l[151:157], "A00007")           # autorização 152-157
        self.assertEqual(l[157], "5")                    # terminal lê chip 158
        self.assertEqual(l[159], "2")                    # portador identificado por senha 160
        self.assertEqual(l[161:163], "07")               # aproximação 162-163
        self.assertEqual(l[163:167], "0000")             # data central: a Visa preenche

    def test_tcr1_tcr2_bra_e_tcr5_do_parcelado(self):
        v = venda(7, 15050, "CREDIT_PARCELADO", 3)
        t1, t2, t5 = lq.tcr1_venda(v), lq.tcr2_venda(v), lq.tcr5_venda(v)
        self.assertTrue(all(len(t) == 168 for t in (t1, t2, t5)))
        self.assertEqual(t1[0:4], "0501")
        self.assertEqual(t1[80:95], "12345678000195 ")  # Card Acceptor ID 81-95
        self.assertEqual(t1[95:103], "POS-ORIO")         # Terminal ID 96-103
        self.assertEqual(t1[130:132], "03")              # parcelas 131-132
        self.assertEqual(t2[0:4], "0502")
        self.assertEqual(t2[16:19], "BR ")               # país 17-19
        self.assertEqual(t2[22:25], "027")               # prazo do crédito 23-25
        self.assertEqual(t2[39:41], "11")                # parcelado lojista, 1ª parcela 40-41
        self.assertEqual(t2[41:46], "99003")             # 99000 + parcelas 42-46
        self.assertEqual(t2[47:62], "012345678000195")   # CNPJ 48-62
        self.assertEqual(t5[0:4], "0505")
        self.assertEqual(t5[19:31], "000000015050")      # valor autorizado 20-31
        self.assertEqual(t5[34:36], "00")                # resposta 35-36
        self.assertEqual(t5[166], "C")                   # funding source 167

    def test_debito_liquida_no_dia_e_sai_como_d(self):
        v = venda(8, 1000, "DEBIT")
        self.assertEqual(lq.tcr2_venda(v)[22:25], "000")
        self.assertEqual(lq.tcr2_venda(v)[39:46], "00     ")
        self.assertEqual(lq.tcr1_venda(v)[130:132], "00")
        self.assertEqual(lq.tcr5_venda(v)[166], "D")

    def test_cabecalho_e_trailers(self):
        linhas = lq.gerar_compensacao(compensacao([venda(1, 1000), venda(2, 2550)])).splitlines()
        self.assertEqual(linhas[0][0:13], "90" + BIN_ADQ + "26341")
        tc91, tc92 = linhas[-2], linhas[-1]
        for t, codigo in ((tc91, "91"), (tc92, "92")):
            self.assertEqual(t[0:4], codigo + "00")
            self.assertEqual(t[4:15], BIN_ADQ + "26341")     # BIN 5-10, data 11-15
            self.assertEqual(t[15:30], "0" * 15)              # valor de destino
            self.assertEqual(t[30:42], "000000000002")        # vendas 31-42
            self.assertEqual(t[42:48], "000001")              # lote 43-48
            self.assertEqual(t[101:116], "000000000003550")   # soma 102-116
        self.assertEqual(tc91[48:60], "000000000009")         # 8 TCRs + o trailer
        self.assertEqual(tc91[66:83], "00000001" + "000000003")
        self.assertEqual(tc92[48:60], "000000000011")         # + cabeçalho e trailer de lote
        self.assertEqual(tc92[66:83], " " * 8 + "000000004")
        self.assertEqual(len(linhas), 1 + 4 * 2 + 2)
        self.assertTrue(all(len(l) == 168 for l in linhas))

    def test_le_o_que_escreve(self):
        vendas = [venda(1, 1000), venda(2, 2550, "DEBIT"), venda(3, 9000, "CREDIT_PARCELADO", 6)]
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
        trailer_errado = linhas[-1][:101] + "000000000000999" + linhas[-1][116:]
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

        vss0, vss1 = [l for l in linhas if l.startswith("46")]
        self.assertEqual(vss0[0:4], "4600")
        self.assertEqual(vss0[4:10], BIN_ADQ)               # destino 5-10
        self.assertEqual(vss0[10:16], lq.BIN_VISA)          # origem 11-16
        self.assertEqual(vss0[29:36], "2026342")            # data do relatório CCYYDDD 30-36 (08/12)
        self.assertEqual(vss0[58:63], "V2110")              # grupo, subgrupo e número do relatório 59-63
        self.assertEqual(vss0[144:147], "986")              # moeda de liquidação 145-147
        self.assertEqual(vss1[0:4], "4601")
        self.assertEqual(vss1[4:13], "000000003")
        self.assertEqual(vss1[13:28], "000000000030000")   # bruto
        self.assertEqual(vss1[28:43], "000000000000320")   # intercâmbio
        self.assertEqual(vss1[43:58], "000000000029680")   # líquido
        self.assertEqual(vss1[58], "C")

        trailer = linhas[-1]
        self.assertEqual(trailer[0:4], "9200")
        self.assertEqual(trailer[30:42], "000000000003")
        self.assertEqual(trailer[48:60], "000000000007")   # cabeçalho + 3 TC 50 + 2 TC 46 + trailer
        self.assertEqual(trailer[101:116], "000000000030000")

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
