#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_tools_liquidez.py — ρ = 0,002 É INDEPENDÊNCIA OU PREÇO PARADO?
════════════════════════════════════════════════════════════════════

 A CRÍTICA QUE ESTE INSTRUMENTO EXISTE PARA RESPONDER

 O Artigo 7 mediu correlação de retorno com o BTC e encontrou dois
 regimes nítidos:

     SOL 0,793 · LINK 0,766 · BNB 0,723    o farol ilumina
     KAITO 0,002 · EPIC 0,003 · RIF 0,010  aqui não chega

 E concluiu que os exóticos carregam MAIS informação independente
 que as majors — 7,6 ativos efetivos contra 2,6.

 ⛔ UMA LEITURA EXTERNA APONTOU A RACHADURA:

   "se os exóticos descolados forem apenas ativos com preço
    travado, o achado sobre ativos efetivos colapsa."

 Está correto, e é a única crítica recebida que ameaça uma conclusão
 publicada.

────────────────────────────────────────────────────────────────────
 O FENÔMENO TEM NOME, E É ANTIGO
────────────────────────────────────────────────────────────────────

 Chama-se **viés de negociação não-sincronizada** (Scholes &
 Williams, 1977; Dimson, 1979).

 Se um ativo não negocia durante um intervalo, o preço registrado é
 o do último negócio — e o retorno daquele intervalo é ZERO. Não
 porque o ativo ficou parado em relação ao mercado, mas porque
 ninguém o negociou.

 Zeros artificiais **atenuam a correlação medida em direção a
 zero**, mecanicamente. Um ativo com beta 1,0 e 90% de barras
 paradas pode medir ρ = 0,1 sem que nada nele seja independente.

 ⚑ Ou seja: ρ baixo tem DUAS causas possíveis, e elas têm
   consequências opostas para uma carteira.

     independência real   → diversifica de verdade
     preço travado        → não diversifica NADA, e ainda é
                            impossível de executar no tamanho

────────────────────────────────────────────────────────────────────
 O TESTE DECISIVO
────────────────────────────────────────────────────────────────────

 Comparar a correlação medida de duas formas:

   ρ_todas    sobre TODAS as barras — o que o Artigo 7 reportou
   ρ_ativas   apenas nas barras em que os DOIS ativos se moveram

 Se ρ_ativas ≫ ρ_todas, o ρ baixo era ATENUAÇÃO por barra parada.
 Se ρ_ativas ≈ ρ_todas ≈ 0, a independência é REAL.

 ⚠ E há uma armadilha no próprio teste: condicionar em "os dois se
   moveram" é seleção. Num par de séries independentes isso não
   cria correlação — mas reduz a amostra, e amostra pequena tem ρ
   ruidoso. Por isso o instrumento exige mínimo de barras ativas e
   informa quantas sobraram.

────────────────────────────────────────────────────────────────────
 AS QUATRO MEDIDAS DE "PREÇO PARADO"
────────────────────────────────────────────────────────────────────

   zeros%        fração de retornos EXATAMENTE zero
   distintos%    preços distintos ÷ barras (1,0 = nunca repete)
   maior trava   maior sequência de preço idêntico consecutivo
   amplitude     |retorno| p50 e p90 entre as barras ATIVAS

 Um ativo líquido tem zeros baixo, distintos alto, trava curta.
 Um ativo travado tem o oposto — e a amplitude dele, quando se
 move, costuma ser GRANDE, porque acumula o movimento de várias
 barras num salto só.

 SOMENTE LEITURA.

   python cfm_tools_liquidez.py --dias 7
   python cfm_tools_liquidez.py --dias 7 --balde-min 15

 Autor: o Autor, em colaboração com IA — 03/08/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import math
import os
import sys
from datetime import datetime, timezone

try:
    import cfm_tools_censo as censo
except ImportError:
    print("[ERRO] cfm_tools_censo.py precisa estar na MESMA pasta.")
    sys.exit(1)

L = "─" * 70
L2 = "═" * 70
MIN_ATIVAS = 40          # mínimo de barras ativas para ρ_ativas valer


def pctl(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def med(xs):
    return pctl(xs, 0.5)


def base(s):
    return str(s).split("/")[0].split(":")[0].upper()


def pearson(x, y):
    n = len(x)
    if n < 8:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def main():
    ap = argparse.ArgumentParser(
        description="rho baixo: independencia ou preco parado?")
    ap.add_argument("--db")
    ap.add_argument("--dias", type=float, default=7.0)
    ap.add_argument("--balde-min", type=float, default=15.0)
    ap.add_argument("--saida", default="CFM_LIQUIDEZ.txt")
    args = ap.parse_args()

    caminho = censo.achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db.")
        sys.exit(1)
    rel = censo.Relatorio(args.saida)
    con = censo.conectar_ro(caminho)
    passo = args.balde_min * 60.0
    agora = datetime.now(timezone.utc).timestamp()
    t0 = agora - args.dias * 86400

    rel.p(L2)
    rel.p("  CFM — ρ BAIXO É INDEPENDÊNCIA OU PREÇO PARADO?")
    rel.p(L2)
    rel.p(f"  Rodado em: {datetime.now():%d/%m/%Y %H:%M}")
    rel.p(f"  Janela   : últimos {args.dias:g} dias")
    rel.p(f"  Balde    : {args.balde_min:g} min")
    rel.p("""
  ⚑ Viés de negociação não-sincronizada (Scholes-Williams 1977;
    Dimson 1979): preço que não negocia registra retorno ZERO, e
    zeros artificiais atenuam a correlação medida em direção a
    zero — mecanicamente, sem que nada no ativo seja independente.""")

    try:
        # ── preço por token, grade comum ──
        px = {}
        for sym, ts, p in con.execute(
                "SELECT symbol, ts, avg_price FROM cycles WHERE ts >= ? "
                "AND avg_price IS NOT NULL ORDER BY ts", (t0,)):
            if p and float(p) > 0:
                px.setdefault(base(sym), {})[int(float(ts) // passo)] = float(p)
        if "BTC" not in px:
            rel.p("\n  ⛔ BTC ausente na janela. Nada a comparar.")
            return
        b0 = max(min(d) for d in px.values())
        b1 = min(max(d) for d in px.values())
        grade = list(range(b0, b1 + 1))
        rel.p(f"""
  tokens : {len(px)}
  grade comum : {len(grade):,} baldes"""
              f""" ({datetime.fromtimestamp(b0*passo, timezone.utc):%d/%m %H:%M}"""
              f""" → {datetime.fromtimestamp(b1*passo, timezone.utc):%d/%m %H:%M})""")

        # ── retornos por token ──
        def rets(d):
            out = []
            for k in range(1, len(grade)):
                a, b = grade[k - 1], grade[k]
                pa, pb = d.get(a), d.get(b)
                out.append(math.log(pb / pa) if (pa and pb and pa > 0)
                           else None)
            return out

        R = {t: rets(px[t]) for t in px}
        toks = sorted(t for t in R if t != "BTC")
        btc = R["BTC"]

        # ═══ 1. O PREÇO SE MEXE? ═══
        rel.p(f"\n{L2}\n  1. AS QUATRO MEDIDAS DE PREÇO PARADO\n{L2}")
        rel.p(f"""
  zeros%      retornos EXATAMENTE zero (preço repetiu)
  distint%    preços distintos ÷ barras válidas
  trava       maior sequência de preço idêntico consecutivo
  |ret| p50   amplitude típica ENTRE AS BARRAS ATIVAS

  ⚠ Ativo travado tem zeros alto, distintos baixo, trava longa — e
    amplitude GRANDE quando se move, porque acumula o movimento de
    várias barras num salto só.""")
        rel.p(f"\n  {'TOKEN':<8}{'BARRAS':>8}{'ZEROS%':>9}{'DISTINT%':>10}"
              f"{'TRAVA':>7}{'|ret| p50':>11}{'p90':>10}")
        rel.p(f"  {'-'*8}{'-'*8}{'-'*9}{'-'*10}{'-'*7}{'-'*11}{'-'*10}")
        est = {}
        for t in sorted(toks, key=lambda x: -sum(
                1 for v in R[x] if v is not None and v == 0.0)):
            v = [x for x in R[t] if x is not None]
            if len(v) < 20:
                continue
            zeros = sum(1 for x in v if x == 0.0)
            frac0 = zeros / len(v)
            precos = [px[t][b] for b in grade if b in px[t]]
            distint = len(set(precos)) / max(1, len(precos))
            # maior sequência de preço idêntico
            trava, cur = 1, 1
            for a, b in zip(precos, precos[1:]):
                cur = cur + 1 if a == b else 1
                trava = max(trava, cur)
            ativos = [abs(x) for x in v if x != 0.0]
            m50 = med(ativos) or 0.0
            m90 = pctl(ativos, 0.90) or 0.0
            est[t] = (frac0, distint, trava, m50, len(v))
            rel.p(f"  {t:<8}{len(v):>8,}{100*frac0:>8.1f}%{100*distint:>9.1f}%"
                  f"{trava:>7}{100*m50:>10.4f}%{100*m90:>9.4f}%")

        # ═══ 2. ⭐ ρ TODAS vs ρ ATIVAS ═══
        rel.p(f"\n{L2}\n  2. ⭐ O TESTE: ρ EM TODAS AS BARRAS vs SÓ NAS ATIVAS"
              f"\n{L2}")
        rel.p(f"""
  ρ_todas    sobre TODAS as barras — o que o Artigo 7 reportou
  ρ_ativas   apenas onde os DOIS ativos se moveram

  ρ_ativas ≫ ρ_todas   →  o ρ baixo era ATENUAÇÃO por barra parada
  ρ_ativas ≈ ρ_todas   →  a independência é REAL

  ⚠ Condicionar em "os dois se moveram" é seleção. Em séries
    independentes isso NÃO cria correlação, mas reduz a amostra —
    por isso o mínimo de {MIN_ATIVAS} barras ativas, e a contagem
    impressa ao lado.""")
        rel.p(f"\n  {'TOKEN':<8}{'ρ_TODAS':>9}{'ρ_ATIVAS':>10}{'Δ':>9}"
              f"{'N_ATIVAS':>10}   LEITURA")
        rel.p(f"  {'-'*8}{'-'*9}{'-'*10}{'-'*9}{'-'*10}   {'-'*24}")
        linhas = []
        for t in toks:
            par = [(a, b) for a, b in zip(R[t], btc)
                   if a is not None and b is not None]
            if len(par) < 20:
                continue
            r_todas = pearson([a for a, _ in par], [b for _, b in par])
            ativ = [(a, b) for a, b in par if a != 0.0 and b != 0.0]
            r_ativ = (pearson([a for a, _ in ativ], [b for _, b in ativ])
                      if len(ativ) >= MIN_ATIVAS else None)
            linhas.append((t, r_todas, r_ativ, len(ativ)))
        # ⛔ LIMIAR ABSOLUTO ERRA AQUI, E A CALIBRAÇÃO MOSTROU.
        #   A v1 exigia `ra < 0,15 e rv > 0,35` para chamar de
        #   atenuação. No banco com beta REAL de 0,80 escondido por
        #   preço travado, o token saiu 0,261 → 0,366 — atenuação
        #   inequívoca, 40% de aumento — e recebeu "✔ estável",
        #   porque a base não era baixa o bastante para o limiar.
        #
        # ⚑ Atenuação por não-sincronismo é MULTIPLICATIVA, não
        #   aditiva: ela encolhe ρ por um fator. Então a medida é a
        #   RAZÃO ρ_ativas/ρ_todas, e ela precisa ser lida JUNTO com
        #   a fração de barras paradas — porque razão alta sem trava
        #   é ruído, e trava sem razão alta é outra coisa.
        for t, ra, rv, n in sorted(linhas, key=lambda x: (x[1] or 0)):
            frac0 = est.get(t, (0,))[0]
            if rv is None:
                rel.p(f"  {t:<8}{(ra or 0):>9.3f}{'—':>10}{'—':>9}{n:>10,}"
                      f"   ⚠ poucas barras ativas")
                continue
            d = rv - ra
            razao = (rv / ra) if abs(ra) > 0.02 else None
            if frac0 < 0.10:
                leitura = ("✔ sem trava — ρ é o que é" if abs(ra) >= 0.20
                           else "✔ independência REAL")
            elif razao is not None and razao > 1.25 and d > 0.05:
                leitura = f"⛔ ATENUAÇÃO ({razao:.2f}× · {100*frac0:.0f}% parado)"
            elif abs(rv) < 0.20:
                leitura = f"~ independe, mas {100*frac0:.0f}% parado"
            else:
                leitura = f"~ {100*frac0:.0f}% parado, ρ não muda"
            rel.p(f"  {t:<8}{ra:>9.3f}{rv:>10.3f}{d:>+9.3f}{n:>10,}"
                  f"   {leitura}")

        # ═══ 3. O VEREDITO SOBRE O ARTIGO 7 ═══
        rel.p(f"\n{L2}\n  3. O ACHADO DE ATIVOS EFETIVOS SOBREVIVE?\n{L2}")
        baixos = [(t, ra, rv, n) for t, ra, rv, n in linhas
                  if ra is not None and abs(ra) < 0.20]
        if not baixos:
            rel.p("\n  ~ nenhum token com ρ baixo nesta janela. Nada a testar.")
            return
        com_rv = [(t, ra, rv, n) for t, ra, rv, n in baixos if rv is not None]
        rel.p(f"""
  tokens com ρ_todas < 0,20 : {len(baixos)}
  destes, com barras ativas suficientes : {len(com_rv)}""")
        if not com_rv:
            rel.p(f"""
  ⛔ NENHUM tem {MIN_ATIVAS} barras ativas em comum com o BTC.

     Isso JÁ É a resposta: um ativo que não tem 40 barras em que
     ele e o BTC se moveram na mesma janela não é um ativo
     descorrelacionado. É um ativo que não negocia.

  ⚑ CONSEQUÊNCIA PARA O ARTIGO 7: o achado de ativos efetivos
     (m ≈ 7,6 para os exóticos) NÃO se sustenta. A correlação baixa
     era atenuação por preço parado, e preço parado não diversifica
     — não dá nem para montar posição no tamanho.""")
            return
        # ⚠ mesmo critério RELATIVO da seção 2 — não absoluto
        subiram = [x for x in com_rv
                   if abs(x[1]) > 0.02 and (x[2] / x[1]) > 1.25
                   and (x[2] - x[1]) > 0.05]
        zeros_medio = med([est[t][0] for t, *_ in com_rv if t in est]) or 0
        rel.p(f"""
  zeros% mediano nesses tokens : {100*zeros_medio:.1f}%
  quantos sobem ρ em mais de 25% ao condicionar : {len(subiram)} de {len(com_rv)}""")
        if len(subiram) > len(com_rv) / 2:
            rel.p(f"""
  ⛔ O ACHADO NÃO SOBREVIVE. A maioria dos tokens de ρ baixo sobe
     de correlação quando se olha apenas as barras em que ambos se
     moveram. O ρ ≈ 0 era atenuação por preço parado, não
     independência.

  ⚑ CONSEQUÊNCIA: refazer a tabela de ativos efetivos do Artigo 7
     com ρ_ativas. O `m ≈ 7,6` dos exóticos cai, e a conclusão de
     que eles carregam mais informação independente que as majors
     precisa ser retirada ou reescrita.""")
        elif zeros_medio > 0.5:
            rel.p(f"""
  ⚠ AMBÍGUO. A correlação não sobe muito ao condicionar, MAS os
    tokens têm {100*zeros_medio:.0f}% de barras paradas.

    Independência estatística e inexecutabilidade prática são
    coisas diferentes, e aqui as duas coexistem: mesmo que o ρ
    baixo seja real, uma carteira desses ativos não é montável no
    tamanho, e `m` alto não vira benefício.""")
        else:
            rel.p(f"""
  ✔ O ACHADO SOBREVIVE. Os tokens de ρ baixo mantêm ρ baixo mesmo
    quando se olha só as barras ativas, e a fração de barras
    paradas é moderada ({100*zeros_medio:.0f}%).

    A independência é real, não artefato de preço travado. O
    achado do Artigo 7 fica blindado contra a crítica mais forte
    que ele recebeu.

  ⚠ Isso NÃO responde sobre execução: independência estatística
    não garante profundidade de livro para montar posição.""")

        rel.p(f"""
{L2}
  ⚑ O QUE ESTE TESTE NÃO RESOLVE

  Ele mede se o PREÇO se mexe, não se há LIQUIDEZ para operar. Um
  ativo pode ter preço variando e livro raso demais para qualquer
  tamanho relevante. Isso exige dados de profundidade, que não
  existem nesta base.
{L2}""")
    finally:
        rel.salvar()
        con.close()


if __name__ == "__main__":
    main()
