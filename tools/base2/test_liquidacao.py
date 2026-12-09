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
        # intercâmbio de R$ 100,00 num supermercado (MCC 5411), cartão Classic: débito 0,50%, crédito à vista
        # 1,17 - 0,27 = 0,90%, parcelado em 6x 0,90 + 0,35 = 1,25%
        self.assertEqual([d[58:70] for d in detalhes], ["000000000050", "000000000090", "000000000125"])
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
        self.assertEqual(vss1[28:43], "000000000000265")   # intercâmbio
        self.assertEqual(vss1[43:58], "000000000029735")   # líquido
        self.assertEqual(vss1[58], "C")

        trailer = linhas[-1]
        self.assertEqual(trailer[0:4], "9200")
        self.assertEqual(trailer[30:42], "000000000003")
        self.assertEqual(trailer[48:60], "000000000007")   # cabeçalho + 3 TC 50 + 2 TC 46 + trailer
        self.assertEqual(trailer[101:116], "000000000030000")

    def test_intercambio_usa_o_produto_do_bin(self):
        v = venda(1, 10000)                                               # crédito à vista, supermercado
        self.assertEqual(lq.intercambio(v, 10000), 90)                    # sem tabela de BINs: Classic, 0,90%
        self.assertEqual(lq.intercambio(v, 10000, {"435087": "I"}), 156)  # Infinite: 1,83 - 0,27 = 1,56%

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

            [destino] = lq.processar(origem, entrada, lq.Divergencias(), DATA, dias_liquidacao=1)

            self.assertEqual(destino.parent, entrada)
            self.assertTrue(destino.name.startswith("visa_settlement_20261207"))
            self.assertTrue(destino.name.endswith(".txt"))
            self.assertEqual(list(entrada.glob("*.tmp")), [])
            self.assertEqual(sum(1 for l in destino.read_text().splitlines() if l.startswith("50")), 1)

    def test_valor_em_reais_vira_centavos_sem_erro_de_ponto_flutuante(self):
        self.assertEqual(lq.centavos(Decimal("0.29")), 29)


class PrazoDaVisa(unittest.TestCase):
    """Crédito em 27 dias corridos, débito no dia, sempre no próximo dia útil (calendario.py)."""

    def test_credito_27_dias_e_debito_no_dia(self):
        # compensação de 07/12/2026 (segunda): débito liquida no mesmo dia; crédito em 03/01/2027 (domingo), vai a 04/01
        self.assertEqual(lq.data_liquidacao(venda(1, 1000, "DEBIT"), DATA), date(2026, 12, 7))
        self.assertEqual(lq.data_liquidacao(venda(2, 1000), DATA), date(2027, 1, 4))

    def test_feriados_e_fim_de_semana(self):
        import calendario
        self.assertEqual(calendario.prazo(date(2026, 12, 25), 0), date(2026, 12, 28))   # Natal sexta, vai a segunda
        self.assertEqual(calendario.prazo(date(2027, 2, 6), 2), date(2027, 2, 10))      # Carnaval 2027 (8 e 9/2)
        self.assertEqual(calendario.prazo(date(2026, 11, 20), 0), date(2026, 11, 23))   # Consciência Negra
        self.assertTrue(calendario.dia_util(date(2026, 12, 8)))

    def test_um_arquivo_por_data_de_liquidacao(self):
        vendas = [venda(1, 1000, "DEBIT"), venda(2, 2000), venda(3, 3000, "CREDIT_PARCELADO", 3)]
        liqs = lq.gerar_liquidacoes(compensacao(vendas), date(2026, 12, 8), lq.Divergencias())
        self.assertEqual([l.data_liquidacao for l in liqs], [date(2026, 12, 7), date(2027, 1, 4)])
        debito, credito = liqs
        self.assertEqual(debito.data_arquivo, date(2026, 12, 8))   # já venceu: sai hoje
        self.assertEqual(sum(1 for l in debito.texto.splitlines() if l.startswith("50")), 1)
        self.assertEqual(credito.data_arquivo, date(2027, 1, 4))   # a Visa manda no dia
        tc50 = [l for l in credito.texto.splitlines() if l.startswith("50")]
        self.assertEqual([l[80:88] for l in tc50], ["20270104", "20270104"])
        self.assertEqual(credito.texto.splitlines()[0][2:13], lq.BIN_VISA + "27004")

    def test_agenda_o_credito_e_entrega_no_dia(self):
        with tempfile.TemporaryDirectory() as tmp:
            origem = Path(tmp, "visa_clearing_20261207_220000.txt")
            origem.write_text(lq.gerar_compensacao(compensacao([venda(1, 1000, "DEBIT"), venda(2, 2000)])),
                              encoding="ascii")
            entrada = Path(tmp, "data", "inbox")

            destinos = lq.processar(origem, entrada, lq.Divergencias(), date(2026, 12, 8))

            self.assertEqual([d.parent for d in destinos], [entrada, lq.pasta_agendada(entrada)])
            self.assertEqual(lq.entregar(entrada, date(2027, 1, 3)), [])          # ainda não venceu
            entregues = lq.entregar(entrada, date(2027, 1, 4))
            self.assertEqual([d.parent for d in entregues], [entrada])
            self.assertEqual(list(lq.pasta_agendada(entrada).glob("*.txt")), [])


class TabelaDeIntercambio(unittest.TestCase):

    def test_credito_pf_base_segmento_e_parcelas(self):
        import intercambio as ic
        self.assertEqual(ic.calcular(10000, "C", "F", "5999", 1, "07").taxa, Decimal("1.30"))   # 1,17 + 0,13
        self.assertEqual(ic.calcular(10000, "C", "P", "5411", 3, "07").taxa, Decimal("1.32"))   # 1,34 - 0,27 + 0,25
        self.assertEqual(ic.calcular(10000, "C", "N", "7011", 10, "07").taxa, Decimal("2.39"))  # 1,73 + 0,26 + 0,40
        self.assertEqual(ic.calcular(10000, "C", "I", "5411", 1, "07").regra, "RULE_1")

    def test_credito_empresarial_e_produto_desconhecido(self):
        import intercambio as ic
        r = ic.calcular(10000, "C", "G", "5999", 8, "07")
        self.assertEqual((r.taxa, r.regra), (Decimal("2.31"), "RULE_2"))                         # 1,78 + 0,13 + 0,40
        self.assertEqual(ic.calcular(10000, "C", "Z", "5999", 1, "07").regra, "RULE_D")

    def test_debito_bcb_com_teto_e_pre_pago(self):
        import intercambio as ic
        self.assertEqual(ic.calcular(10000, "D", "F", "5411", 1, "07").centavos, 50)    # 0,5%
        self.assertEqual(ic.calcular(10000, "D", "F", "5999", 1, "07").centavos, 60)    # demais, cartão presente
        self.assertEqual(ic.calcular(10000, "D", "F", "5999", 1, "01").centavos, 50)    # digitada
        csv = Path(ic.__file__).with_name("mcc_programa_visa.csv").read_text(encoding="utf-8").splitlines()
        mcc_emergente_3 = next(l.split(";")[0] for l in csv if l.endswith(";5"))
        self.assertEqual(ic.calcular(100000, "D", "F", mcc_emergente_3, 1, "07").centavos, 35)  # teto R$ 0,35
        self.assertEqual(ic.calcular(10000, "P", "F", "5411", 1, "07").centavos, 70)    # pré-pago 0,7%

    def test_mcc_fora_da_tabela_e_demais(self):
        import intercambio as ic
        self.assertEqual(ic.programa_do_mcc("0000"), "9")
        self.assertEqual(ic.programa_do_mcc("5411"), "1")


if __name__ == "__main__":
    unittest.main()
