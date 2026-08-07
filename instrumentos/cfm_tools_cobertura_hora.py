#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_tools_cobertura_hora.py — A FALTA TEM HORA MARCADA?
════════════════════════════════════════════════════════════════════

 A PERGUNTA, E POR QUE ELA É A ÚNICA QUE IMPORTA SOBRE OS BURACOS

 O Autor colocou a objeção certa: amostragem não exige continuidade.
 E ele está certo — a regra não é continuidade, é que a FALTA SEJA
 INDEPENDENTE DO QUE SE MEDE.

 Faltar 18% do tempo não estraga nada SE os 18% forem aleatórios em
 relação ao fenômeno. Estraga tudo se tiverem hora marcada.

 E aqui os buracos vêm de transporte e horário de trabalho — o
 notebook vai para a loja de manhã e volta às 18h, de segunda a
 sábado. Isso é o oposto de aleatório: é um relógio.

────────────────────────────────────────────────────────────────────
 O QUE ISSO ESTRAGA E O QUE NÃO ESTRAGA
────────────────────────────────────────────────────────────────────

   COMPARAR TOKENS ENTRE SI          ✔ imune
     Quando a máquina desliga, ninguém coleta. Todos os tokens
     perdem os MESMOS instantes. O ranking de correlação entre
     eles continua justo, porque o viés é comum a todos.

   ESTIMAR VALOR ABSOLUTO POR TOKEN  ⚠ enviesa
     Volatilidade típica, ATR médio, funding médio, amplitude do
     dia. Cripto tem efeito de sessão — Ásia, Europa, EUA têm
     comportamentos diferentes. Se faltam sempre as mesmas horas,
     a média não é do dia: é das horas que sobraram.

 Este script mede QUAL das duas situações é a sua, com número.

────────────────────────────────────────────────────────────────────
 COMO O VIÉS É QUANTIFICADO
────────────────────────────────────────────────────────────────────

 Não basta mostrar que a cobertura varia. É preciso mostrar se a
 GRANDEZA varia junto. Duas colunas, lado a lado:

     cobertura por hora   quanto daquela hora foi observado
     |retorno| por hora   quanto o mercado se move naquela hora

 Se a cobertura varia e o movimento NÃO varia, a falta é inofensiva
 mesmo tendo hora marcada — não há o que enviesar.
 Se as duas variam, o script calcula a média ponderada pela
 cobertura observada contra a média que sairia com cobertura
 uniforme, e imprime a diferença. Esse é o viés, em número.

 ⚠ FUSO. O banco grava UTC; a rotina do Autor é local. Sem converter,
   as faixas aparecem deslocadas e a leitura fica errada por três
   horas. Padrão −3 (Brasília); use --fuso para mudar.

 SOMENTE LEITURA.

   python cfm_tools_cobertura_hora.py
   python cfm_tools_cobertura_hora.py --dias 60 --fuso -3

 Autor: o Autor, em colaboração com IA — 02/08/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import math
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone

try:
    import cfm_tools_censo as censo
except ImportError:
    print("[ERRO] cfm_tools_censo.py precisa estar na MESMA pasta.")
    sys.exit(1)

L = "─" * 70
L2 = "═" * 70
DIAS_SEM = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]


def pctl(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def med(xs):
    return pctl(xs, 0.5)


def base(s):
    return str(s).split("/")[0].split(":")[0].upper()


def barra(frac, larg=22):
    n = int(round(max(0.0, min(1.0, frac)) * larg))
    return "█" * n + "·" * (larg - n)


def main():
    ap = argparse.ArgumentParser(description="a falta tem hora marcada?")
    ap.add_argument("--db")
    ap.add_argument("--dias", type=float, default=120.0)
    ap.add_argument("--fuso", type=float, default=-3.0,
                    help="horas em relação ao UTC (padrão -3, Brasília)")
    ap.add_argument("--balde-min", type=float, default=15.0)
    ap.add_argument("--saida", default="CFM_COBERTURA_HORA.txt")
    args = ap.parse_args()

    caminho = censo.achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db.")
        sys.exit(1)
    rel = censo.Relatorio(args.saida)
    con = censo.conectar_ro(caminho)
    passo = args.balde_min * 60.0
    desloc = args.fuso * 3600.0
    corte = datetime.now(timezone.utc).timestamp() - args.dias * 86400

    rel.p(L2)
    rel.p("  CFM — A FALTA DE COLETA TEM HORA MARCADA?")
    rel.p(L2)
    rel.p(f"  Rodado em: {datetime.now():%d/%m/%Y %H:%M}")
    rel.p(f"  Janela   : últimos {args.dias:g} dias")
    rel.p(f"  Fuso     : UTC{args.fuso:+g} (horário local)")
    rel.p(f"  Balde    : {args.balde_min:g} min")

    try:
        # ── coleta os baldes presentes e o preço do BTC por balde ──
        presentes = set()
        btc_px = {}
        n_lidas = 0
        for sym, ts, px in con.execute(
                "SELECT symbol, ts, avg_price FROM cycles WHERE ts >= ? "
                "ORDER BY ts", (corte,)):
            b = int((float(ts) + desloc) // passo)
            presentes.add(b)
            n_lidas += 1
            if base(sym) == "BTC" and px and float(px) > 0:
                # ⚑ guarda o INSTANTE junto com o preço. Sem ele, o Δt
                #   real entre duas leituras é desconhecido e a
                #   correção da seção de movimento vira chute.
                btc_px[b] = (float(px), float(ts) + desloc)
        if not presentes:
            rel.p("\n  ⛔ nenhum ciclo na janela.")
            return
        b0, b1 = min(presentes), max(presentes)
        universo = b1 - b0 + 1
        rel.p(f"""
  linhas lidas           : {n_lidas:,}
  baldes possíveis       : {universo:,}
  baldes com coleta      : {len(presentes):,}
  cobertura global       : {100.0*len(presentes)/universo:.1f}%""")

        # ── cobertura por HORA LOCAL ──
        rel.p(f"\n{L2}\n  1. COBERTURA POR HORA DO DIA (local)\n{L2}")
        por_h_tot = defaultdict(int)
        por_h_ok = defaultdict(int)
        for b in range(b0, b1 + 1):
            h = int((b * passo) // 3600) % 24
            por_h_tot[h] += 1
            if b in presentes:
                por_h_ok[h] += 1
        cobs = {h: por_h_ok[h] / max(1, por_h_tot[h]) for h in range(24)}

        # ── movimento por hora: |retorno| do BTC ──
        # ⚠ SÓ ENTRE BALDES CONSECUTIVOS. Retorno através de buraco
        #   mede o buraco, não a hora.
        #
        # ⛔ E AQUI ESTAVA O DEFEITO QUE A BATERIA DE SEMENTES ACHOU.
        #   A v1 usava |log(p2/p1)| direto. Mas o preço registrado num
        #   balde é o ÚLTIMO negócio dele — e numa hora de cobertura
        #   baixa esse último negócio cai, em média, mais cedo dentro
        #   do balde. O intervalo REAL entre dois preços consecutivos
        #   passa a variar, e |retorno| cresce com √Δt.
        #
        #   Consequência: MENOS cobertura produz MAIS movimento
        #   medido, por geometria, sem que a volatilidade mude nada.
        #   O instrumento acusava "relação negativa" em banco SEM
        #   viés plantado — em 11 de 12 sementes.
        #
        # ⚑ O conserto é dividir por √(Δt/balde), que é a escala em
        #   que o retorno cresce. Testado em 15 sementes por caso:
        #     sem normalizar  banco neutro  mediana ρ = +0,207
        #     normalizando    banco neutro  mediana ρ = +0,008
        #   e o banco COM viés mantém ρ ≈ −0,465 nos dois.
        #   O conserto é dividir por √(Δt/balde) usando o Δt REAL entre
        #   as duas leituras — não uma estimativa a partir da
        #   cobertura. A primeira tentativa de conserto usou a
        #   cobertura como proxy e PIOROU o resultado (ρ do banco
        #   neutro subiu de +0,467 para +0,535), porque a relação
        #   entre cobertura da hora e espaçamento dentro do balde não
        #   é 1/cobertura.
        mov_h = defaultdict(list)
        for b in sorted(btc_px):
            if (b - 1) not in btc_px:
                continue
            p1, t1 = btc_px[b - 1]
            p2, t2 = btc_px[b]
            dt = t2 - t1
            if p1 <= 0 or dt <= 0:
                continue
            h = int((b * passo) // 3600) % 24
            # ⚑ retorno cresce com √t. Normalizar por √(Δt/passo) põe
            #   todas as leituras na mesma escala temporal.
            mov_h[h].append(abs(math.log(p2 / p1)) / math.sqrt(dt / passo))
        mv = {h: (med(mov_h[h]) or 0.0) * 100 for h in range(24)}

        rel.p(f"\n  {'HORA':<6}{'COBERTURA':>10}  {'':22}  {'|ret| BTC %':>12}"
              f"{'AMOSTRA':>9}")
        rel.p(f"  {'-'*6}{'-'*10}  {'-'*22}  {'-'*12}{'-'*9}")
        for h in range(24):
            marca = ""
            if cobs[h] < 0.6 * (med(list(cobs.values())) or 1):
                marca = "  ⚠"
            rel.p(f"  {h:02d}h  {100*cobs[h]:>9.1f}%  {barra(cobs[h])}  "
                  f"{mv[h]:>12.4f}{len(mov_h[h]):>9,}{marca}")

        vc = list(cobs.values())
        vm = [mv[h] for h in range(24)]
        raz_cob = (max(vc) / max(min(vc), 1e-9))
        raz_mov = (max(vm) / max(min(vm), 1e-9))
        rel.p(f"""
  cobertura : min {100*min(vc):.1f}%  ·  max {100*max(vc):.1f}%  ·  """
              f"""razão {raz_cob:.2f}×
  movimento : min {min(vm):.4f}%  ·  max {max(vm):.4f}%  ·  """
              f"""razão {raz_mov:.2f}×""")

        # ── o viés, em número ──
        rel.p(f"\n{L2}\n  2. ⭐ QUANTO ISSO ENVIESA, DE FATO\n{L2}")
        # ⚑ Esta conta é ARITMÉTICA, não inferência: compara a média
        #   ponderada pela cobertura real com a média uniforme. Não
        #   estima parâmetro nem testa hipótese, e por isso não precisa
        #   de calibração contra verdade plantada — precisa apenas de
        #   que nenhuma hora esteja vazia.
        vazias = [h for h in range(24) if cobs[h] < 0.02]
        if vazias:
            rel.p(f"""
  ⛔ {len(vazias)} hora(s) SEM DADO NENHUM: """
                  f"""{', '.join(f'{h:02d}h' for h in vazias)}

     O viés NÃO é calculável. A média "uniforme" incluiria essas
     horas com valor zero, e o número resultante mediria o tamanho
     do buraco, não o viés — foi exatamente esse o defeito da
     primeira versão deste instrumento, que devolvia +20,00% em
     qualquer banco com 4 de 24 horas vazias, tivesse ele viés ou
     não (24/20 = 1,20, determinístico).

  ⚑ E o movimento nessas horas é INOBSERVÁVEL. Nenhuma conta produz
     o que não foi amostrado.""")
            return
        peso = sum(cobs[h] for h in range(24))
        m_real = sum(mv[h] * cobs[h] for h in range(24)) / peso
        m_unif = sum(mv[h] for h in range(24)) / 24.0
        dif = (m_real / m_unif - 1) * 100 if m_unif else 0.0
        rel.p(f"""
  ✔ Todas as 24 horas têm dado. O viés é calculável.

  |ret| médio com cobertura UNIFORME : {m_unif:.5f}%
  |ret| médio com a cobertura REAL   : {m_real:.5f}%
  viés                               : {dif:+.2f}%""")
        if abs(dif) < 2.0:
            rel.p(f"""
  ✔ VIÉS DESPREZÍVEL ({dif:+.2f}%). A falta tem hora marcada, mas as
    horas que faltam não são diferentes das que sobram. Amostragem
    descontínua, aqui, não estraga nem os valores absolutos.""")
        elif abs(dif) < 8.0:
            rel.p(f"""
  ~ VIÉS PEQUENO ({dif:+.2f}%). Existe e é mensurável. Vale como nota
    de rodapé em número absoluto, não como impedimento.""")
        else:
            rel.p(f"""
  ⛔ VIÉS RELEVANTE ({dif:+.2f}%). Todo número ABSOLUTO por token está
     deslocado nessa ordem, e sempre para o mesmo lado.

     ⚠ Comparações ENTRE tokens seguem válidas: o viés é comum a
       todos e se cancela no ranking.""")
        rel.p("""
  ⚑ ESTE INSTRUMENTO NÃO TRAZ MAIS O TESTE INDIRETO.
    Uma versão anterior comparava cobertura e movimento por posto
    (Spearman) como "evidência indireta". Uma bateria de 20
    sementes por caso mostrou que ele acusava relação em banco SEM
    efeito plantado tanto quanto em banco COM — e três tentativas
    de conserto deram, na ordem: piora, falso negativo, e poder de
    30%. Um teste que não passa na própria calibração não entra no
    relatório.""")

        # ── por dia da semana ──
        rel.p(f"\n{L2}\n  3. E POR DIA DA SEMANA?\n{L2}")
        rel.p("""
  A rotina é de segunda a sábado. Se o domingo tiver cobertura
  muito diferente, ele vira uma sub-amostra própria — e fim de
  semana em cripto costuma ter liquidez e volatilidade distintas.""")
        d_tot, d_ok = defaultdict(int), defaultdict(int)
        for b in range(b0, b1 + 1):
            d = datetime.fromtimestamp(b * passo, timezone.utc).weekday()
            d_tot[d] += 1
            if b in presentes:
                d_ok[d] += 1
        rel.p(f"\n  {'DIA':<6}{'COBERTURA':>10}  {'':22}{'BALDES':>10}")
        rel.p(f"  {'-'*6}{'-'*10}  {'-'*22}{'-'*10}")
        for d in range(7):
            f = d_ok[d] / max(1, d_tot[d])
            rel.p(f"  {DIAS_SEM[d]:<6}{100*f:>9.1f}%  {barra(f)}"
                  f"{d_tot[d]:>10,}")

        rel.p(f"""
{L2}
  O QUE FAZER COM ISTO
{L2}

  ⚑ A REGRA NÃO É CONTINUIDADE — É INDEPENDÊNCIA.
    Uma série com 82% de cobertura e falta aleatória vale mais que
    uma com 95% e falta sistemática. O que este relatório mede é
    de qual das duas se trata, e a resposta está na seção 2.

  ⚠ E há um limite honesto aqui: o viés foi medido no |retorno| do
    BTC. Se algum token exótico tiver perfil de sessão MUITO
    diferente do BTC, o viés dele pode ser outro. Para os majors,
    que andam com o BTC, esta medida serve.
{L2}""")
    finally:
        rel.salvar()
        con.close()


if __name__ == "__main__":
    main()
