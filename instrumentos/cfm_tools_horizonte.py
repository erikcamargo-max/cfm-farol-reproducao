#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_tools_horizonte.py — A ARITMÉTICA MUDA EM PRAZO LONGO?
════════════════════════════════════════════════════════════════════

 POR QUE ESTA PERGUNTA, E POR QUE SÓ AGORA

 Tudo que o CFM mediu até aqui foi SCALP — 15m, 30m, 1h. E o
 resultado, com 2.965 sinais, foi:

     borda bruta   +0,036% por sinal
     piso de custo +0,040%   (maker-maker, zero slippage)

 A borda ficou exatamente no piso do custo. Mas o custo é FIXO por
 ida-e-volta, e o movimento CRESCE com o prazo. A mesma borda que
 morre no scalp pode sobreviver no swing:

     custo 0,10% contra movimento de 0,3% em 1h   →  33% do alvo
     custo 0,10% contra movimento de 8% em 21d    →   1,2% do alvo

 ⚠ ISSO NÃO É ARGUMENTO A FAVOR DE PRAZO LONGO. É a constatação de
   que o teste nunca foi feito. Diluir custo não cria borda — só
   deixa de escondê-la, SE ela existir. Se a borda for zero, prazo
   longo entrega zero com variância maior.

────────────────────────────────────────────────────────────────────
 O QUE É TESTADO
────────────────────────────────────────────────────────────────────

 O sinal mais documentado de toda a literatura de finanças, e por
 isso o primeiro lugar honesto para procurar: MOMENTO.

   TEMPORAL      o retorno passado de H dias prevê o próximo H?
                 (compra quem subiu, vende quem caiu — custo 0,10%)

   TRANSVERSAL   ordenando os 26 tokens pelo retorno passado, o
                 terço de cima rende mais que o de baixo no próximo
                 período? (long-short, neutro de mercado, custo 0,20%)

 O transversal é o mais interessante aqui: ele não precisa que o
 mercado suba, precisa só que a ORDEM se mantenha. É a mesma
 estrutura do delta-zero que o Autor já pensava sozinho.

────────────────────────────────────────────────────────────────────
 O NULO, E A TRAVA QUE ELE IMPÕE
────────────────────────────────────────────────────────────────────

 Em cada horizonte, o sinal real é comparado com 2.000 versões de
 si mesmo com os rótulos embaralhados. Se o real não passar do p95
 do embaralhado, NÃO HÁ EFEITO — e o relatório recusa a promover
 qualquer horizonte, mesmo que a mediana esteja positiva.

 ⚠ Testar 6 horizontes é testar 6 hipóteses. O melhor de 6 se
   destaca por acaso com probabilidade ~26% a 5%. Por isso o
   veredito exige o nulo E declara quantos foram testados.

────────────────────────────────────────────────────────────────────
 ⛔ O QUE ESTE TESTE NÃO PODE CONSERTAR — LEIA ANTES DO RESULTADO
────────────────────────────────────────────────────────────────────

 A lista de tokens foi montada ao longo do tempo por critério
 pessoal, e tokens que "não andavam" (ATR baixo) foram REMOVIDOS.

 Isso é seleção sobre o comportamento observado. Consequência: os
 sobreviventes estão condicionados a terem se movido no passado, e
 num teste de MOMENTO isso empurra o resultado para cima de graça.

 ⚑ Nenhuma estatística conserta isso. O que dá para fazer é
   DECLARAR, e ler qualquer resultado positivo como TETO — o
   número verdadeiro, num universo não selecionado, seria menor.

 SOMENTE LEITURA.

   python cfm_tools_horizonte.py --dias 120
   python cfm_tools_horizonte.py --dias 120 --custo 0.10

 Autor: o Autor, em colaboração com IA — 02/08/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import math
import os
import random
import sys
from datetime import datetime, timezone

try:
    import cfm_tools_censo as censo
except ImportError:
    print("[ERRO] cfm_tools_censo.py precisa estar na MESMA pasta.")
    sys.exit(1)

L = "─" * 70
L2 = "═" * 70
N_NULO = 2000
HORIZONTES_H = [4, 12, 24, 72, 168, 336, 720]     # horas: 4h .. 30d


def pctl(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def med(xs):
    return pctl(xs, 0.5)


def base(s):
    return str(s).split("/")[0].split(":")[0].upper()


def rotulo(h):
    if h < 24:
        return f"{h}h"
    d = h / 24
    return f"{d:.0f}d"


def main():
    ap = argparse.ArgumentParser(description="a aritmética muda em prazo longo?")
    ap.add_argument("--db")
    ap.add_argument("--dias", type=float, default=120.0)
    ap.add_argument("--custo", type=float, default=0.10,
                    help="custo ida-e-volta de UMA perna, em %% (padrão 0,10)")
    ap.add_argument("--saida", default="CFM_HORIZONTE.txt")
    args = ap.parse_args()

    caminho = censo.achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db.")
        sys.exit(1)
    rel = censo.Relatorio(args.saida)
    con = censo.conectar_ro(caminho)
    agora = datetime.now(timezone.utc).timestamp()
    corte = agora - args.dias * 86400

    rel.p(L2)
    rel.p("  CFM — A ARITMÉTICA MUDA EM PRAZO LONGO?")
    rel.p(L2)
    rel.p(f"  Rodado em: {datetime.now():%d/%m/%Y %H:%M}")
    rel.p(f"  Janela   : últimos {args.dias:g} dias")
    rel.p(f"  Custo    : {args.custo:.3f}% por perna (ida e volta)")
    rel.p(f"""
  ⛔ AVISO DE SELEÇÃO, ANTES DE QUALQUER NÚMERO:
     a lista de tokens foi construída ao longo do tempo, removendo
     os que "não andavam". Num teste de MOMENTO isso favorece o
     resultado de graça. Leia qualquer positivo como TETO.""")

    try:
        # ── preço por token, grade de 1h ──
        PASSO = 3600.0
        px = {}
        for sym, ts, p in con.execute(
                "SELECT symbol, ts, avg_price FROM cycles WHERE ts >= ? "
                "AND avg_price IS NOT NULL ORDER BY ts", (corte,)):
            if p and float(p) > 0:
                px.setdefault(base(sym), {})[int(float(ts) // PASSO)] = float(p)
        if not px:
            rel.p("\n  ⛔ sem série na janela.")
            return
        toks = sorted(px)
        h0 = min(min(d) for d in px.values())
        h1 = max(max(d) for d in px.values())
        rel.p(f"""
  tokens : {len(toks)}
  grade  : {h1-h0+1:,} horas ({(h1-h0+1)/24:.0f} dias)""")

        # ═══ 1. O MOVIMENTO CRESCE COM O PRAZO? ═══
        rel.p(f"\n{L2}\n  1. QUANTO O CUSTO PESA EM CADA PRAZO\n{L2}")
        rel.p(f"""
  O custo é FIXO por operação; o movimento cresce com o prazo. Esta
  tabela mostra o custo como fração do movimento típico — é ela que
  diz se a pergunta faz sentido antes de qualquer teste de sinal.""")
        rel.p(f"\n  {'PRAZO':<8}{'|RET| p50':>11}{'|RET| p90':>11}"
              f"{'CUSTO/MOV':>12}   LEITURA")
        rel.p(f"  {'-'*8}{'-'*11}{'-'*11}{'-'*12}   {'-'*22}")
        for H in HORIZONTES_H:
            movs = []
            for t in toks:
                d = px[t]
                for a in range(h0, h1 - H, max(1, H // 2)):
                    if a in d and (a + H) in d:
                        movs.append(abs(math.log(d[a + H] / d[a])) * 100)
            if len(movs) < 30:
                rel.p(f"  {rotulo(H):<8}{'—':>11}{'—':>11}{'—':>12}"
                      f"   sem amostra")
                continue
            m50, m90 = med(movs), pctl(movs, 0.90)
            razao = args.custo / max(m50, 1e-9)
            leitura = ("⛔ custo domina" if razao > 0.5 else
                       "~ custo pesa" if razao > 0.2 else
                       "✔ custo diluído")
            rel.p(f"  {rotulo(H):<8}{m50:>11.3f}{m90:>11.3f}"
                  f"{100*razao:>11.1f}%   {leitura}")

        # ═══ 2. MOMENTO TRANSVERSAL ═══
        rel.p(f"\n{L2}\n  2. ⭐ MOMENTO TRANSVERSAL — A ORDEM PERSISTE?\n{L2}")
        rel.p(f"""
  Em cada instante t: ordena os tokens pelo retorno dos últimos H.
  Compra o terço de cima, vende o terço de baixo, segura H.
  Neutro de mercado — não precisa que o mercado suba.
  Desconta {2*args.custo:.2f}% (duas pernas, ida e volta).

  ⚠ JANELAS NÃO SOBREPOSTAS: cada período entra uma vez só. Com
    entradas a cada hora, 2.800 "observações" seriam a mesma
    observação repetida, e a mediana pareceria precisa sem ser.""")
        rel.p(f"\n  {'PRAZO':<8}{'JANELAS':>9}{'SPREAD BRUTO':>14}"
              f"{'LÍQUIDO':>10}{'p NULO':>9}   VEREDITO")
        rel.p(f"  {'-'*8}{'-'*9}{'-'*14}{'-'*10}{'-'*9}   {'-'*20}")

        resultados = {}
        for H in HORIZONTES_H:
            obs, janelas = [], []
            # ⚠ passo = H → janelas independentes, sem sobreposição
            for a in range(h0 + H, h1 - H, H):
                antes, depois = {}, {}
                for t in toks:
                    d = px[t]
                    if (a - H) in d and a in d and (a + H) in d:
                        antes[t] = math.log(d[a] / d[a - H])
                        depois[t] = math.log(d[a + H] / d[a]) * 100
                if len(antes) < 6:
                    continue
                ordem = sorted(antes, key=lambda t: antes[t])
                k = max(1, len(ordem) // 3)
                baixo, alto = ordem[:k], ordem[-k:]
                spread = (sum(depois[t] for t in alto) / len(alto)
                          - sum(depois[t] for t in baixo) / len(baixo))
                obs.append(spread)
                janelas.append((list(depois.values()), k))
            if len(obs) < 5:
                rel.p(f"  {rotulo(H):<8}{len(obs):>9}{'—':>14}{'—':>10}"
                      f"{'—':>9}   ⚠ poucas janelas")
                continue
            bruto = med(obs)
            liq = bruto - 2 * args.custo

            # ⛔ O NULO DA v1 ERA FRACO E MEDIA OUTRA COISA.
            #   Ele trocava o SINAL de cada spread ao acaso, o que
            #   testa "a mediana é diferente de zero" — não "a
            #   ORDENAÇÃO carrega informação". Um mercado que
            #   simplesmente disperse muito passaria por lá sem que o
            #   retorno passado previsse coisa alguma.
            #
            # ⚑ CONTROLE PAREADO, do jeito da casa: manter TUDO igual
            #   — mesmas janelas, mesmos retornos futuros, mesmo
            #   tamanho de terço — e trocar apenas COMO os tokens são
            #   escolhidos: por retorno passado (real) versus por
            #   sorteio (controle). A diferença entre os dois é,
            #   exatamente, o que o sinal agrega.
            rnd = random.Random(17)
            nulos = []
            for _ in range(N_NULO):
                sp = []
                for vals, k in janelas:
                    v = vals[:]
                    rnd.shuffle(v)
                    sp.append(sum(v[-k:]) / k - sum(v[:k]) / k)
                nulos.append(med(sp))
            p95 = pctl(nulos, 0.95)
            pval = (sum(1 for x in nulos if x >= bruto) + 1) / (len(nulos) + 1)
            passou = bruto > p95 and liq > 0
            v = ("✔ passa nulo E custo" if passou else
                 "~ passa nulo, não o custo" if bruto > p95 else
                 "⛔ não passa o nulo")
            resultados[H] = (bruto, liq, pval, len(obs), passou)
            rel.p(f"  {rotulo(H):<8}{len(obs):>9}{bruto:>+14.4f}"
                  f"{liq:>+10.4f}{pval:>9.4f}   {v}")

        rel.p(f"""
  SPREAD BRUTO = terço de cima menos terço de baixo, em % no
  período. LÍQUIDO já desconta {2*args.custo:.2f}%. p NULO = fração de
  {N_NULO:,} embaralhamentos que igualam ou superam o real.""")

        # ═══ 3. VEREDITO ═══
        rel.p(f"\n{L2}\n  VEREDITO\n{L2}")
        if not resultados:
            rel.p("\n  ⛔ nenhum horizonte com amostra suficiente.")
            return
        n_test = len(resultados)
        vencedores = [h for h, r in resultados.items() if r[4]]
        # ⚠ MÚLTIPLA COMPARAÇÃO: testar n horizontes e escolher o
        #   melhor infla o acaso. Com n=7 a 5%, a chance de pelo menos
        #   um falso positivo é 1-(0.95^7) ≈ 30%.
        p_fam = 1 - (0.95 ** n_test)
        rel.p(f"""
  horizontes testados        : {n_test}
  chance de ao menos 1 falso : {100*p_fam:.0f}%  (a 5%, sem correção)
  limiar corrigido (Bonf.)   : p < {0.05/n_test:.4f}""")
        estritos = [h for h, r in resultados.items()
                    if r[4] and r[2] < 0.05 / n_test]
        if estritos:
            h = max(estritos, key=lambda x: resultados[x][1])
            b, lq, pv, n_, _ = resultados[h]
            rel.p(f"""
  ✔ SOBREVIVE: {rotulo(h)}
     spread bruto {b:+.4f}% · líquido {lq:+.4f}% · p={pv:.4f}
     em {n_} janelas independentes, com Bonferroni.

  ⚠ E MESMO ASSIM ISSO NÃO É SINAL VERDE:
     · a lista de tokens é selecionada (leia como TETO)
     · {n_} janelas independentes é pouco para falar de regime
     · falta slippage, profundidade de livro e o custo de shortear
       exótico, que às vezes nem é possível
     Próximo passo obrigatório: repetir numa janela que NÃO foi
     usada para escolher este horizonte. É a R13.""")
        elif vencedores:
            rel.p(f"""
  ~ PASSA SEM CORREÇÃO, NÃO PASSA COM ELA.
     {len(vencedores)} horizonte(s) superam nulo e custo, mas nenhum
     resiste ao Bonferroni de {n_test} testes.

     Isto é o retrato do falso positivo por múltipla comparação —
     e é exatamente o que aconteceu com o SOL, que passou numa
     época e virou nada na seguinte.
     Não promova. Colete mais e refaça.""")
        else:
            melhor = max(resultados, key=lambda h: resultados[h][1])
            b, lq, pv, n_, _ = resultados[melhor]
            rel.p(f"""
  ⛔ NENHUM HORIZONTE SOBREVIVE.
     O melhor foi {rotulo(melhor)}: bruto {b:+.4f}%, líquido {lq:+.4f}%,
     p = {pv:.4f} contra o nulo.

     Diluir o custo em prazo mais longo NÃO revelou borda alguma.
     A hipótese de que o scalp morria só por causa do custo fica
     ELIMINADA: em prazo longo o custo pesa pouco e continua não
     havendo o que colher.

  ⚑ Isto é um resultado, e é forte. Ele fecha a última porta
    aberta pelo argumento do custo — e fecha com nulo, não com
    ausência de tentativa.""")
    finally:
        rel.salvar()
        con.close()


if __name__ == "__main__":
    main()
