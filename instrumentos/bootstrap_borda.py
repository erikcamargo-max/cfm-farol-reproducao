#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
  BOOTSTRAP DA BORDA — a média aguenta a assimetria?
════════════════════════════════════════════════════════════════════

  A borda bruta deu +0,0543% por sinal, com erro padrão de ±0,0133%
  — "4,1 desvios de zero". Mas a MEDIANA é −0,0785%.

  ⛔ MÉDIA E MEDIANA COM SINAIS OPOSTOS É ASSIMETRIA FORTE.
    O erro padrão paramétrico supõe distribuição aproximadamente
    normal. Com cauda pesada, ele SUBESTIMA a incerteza, e os "4,1
    desvios" viram um número bonito sem lastro.

  ⚑ DUAS REAMOSTRAGENS, E A DIFERENÇA ENTRE ELAS É O ACHADO:

    i.i.d.   sorteia SINAIS com reposição.
             Supõe que cada sinal é uma observação independente.

    por DIA  sorteia DIAS inteiros com reposição.
             Sinais do mesmo dia, em símbolos diferentes, respondem
             ao mesmo mercado — não são independentes. Reamostrar
             o dia inteiro preserva essa dependência.

    Se o intervalo por dia for MUITO mais largo, a amostra efetiva
    é bem menor que 5.626, e qualquer conta feita como se os sinais
    fossem independentes está inflada.

  ⚑ O PISO DE CUSTO NÃO É ESCOLHIDO — É MEDIDO.
    maker–maker supõe as duas pernas passivas. Mas saída no stop é
    ordem a mercado por construção, e expiração também. O piso real
    sai da MISTURA DE SAÍDAS que o sistema de fato produziu.

  DECLARADO ANTES DE RODAR
    reamostragens : 10.000
    semente       : 20260806
    intervalo     : percentil 2,5% – 97,5%
    taxas         : maker 0,020%  ·  taker 0,050%  (por perna)

  USO
    python bootstrap_borda.py --db C:\\cfm_farol\\db\\cfm_data.db

  Licença: MIT
════════════════════════════════════════════════════════════════════
"""

import argparse
import math
import random
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

B = 10000
SEMENTE = 20260806
MAKER, TAKER = 0.020, 0.050

GANHO, PERDA, EXPIR = {"TP1", "TP2"}, {"SL"}, {"EXPIRADO", "EXPIRED"}


def classe(st):
    st = (st or "").upper()
    return "W" if st in GANHO else "L" if st in PERDA else \
           "E" if st in EXPIR else "?"


def med(xs):
    xs = sorted(xs)
    n = len(xs)
    return None if not n else (
        xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0)


def pct(xs, q):
    xs = sorted(xs)
    k = min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))
    return xs[k]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--b", type=int, default=B)
    a = ap.parse_args()

    p = Path(a.db).resolve()
    con = sqlite3.connect(f"{p.as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rs = [dict(r) for r in con.execute(
        "SELECT ts, status, pnl_pct FROM signal_journal "
        "WHERE origem='REAL' AND resolved=1 AND pnl_pct IS NOT NULL")]
    con.close()

    x = [float(r["pnl_pct"]) for r in rs]
    n = len(x)
    m = sum(x) / n

    print("═" * 68)
    print("  BOOTSTRAP DA BORDA BRUTA")
    print("═" * 68)
    print(f"  banco        : {p}")
    print(f"  regra        : origem=REAL · resolved=1")
    print(f"  n            : {n:,}")
    print(f"  reamostragens: {a.b:,}   semente {SEMENTE}")

    # ── 1 · a forma da distribuição ───────────────────────────────
    print("\n" + "─" * 68)
    print("  1 · A FORMA DA DISTRIBUIÇÃO")
    print("─" * 68)
    dp = math.sqrt(sum((v - m) ** 2 for v in x) / (n - 1))
    g1 = (sum((v - m) ** 3 for v in x) / n) / dp ** 3
    g2 = (sum((v - m) ** 4 for v in x) / n) / dp ** 4 - 3
    neg = sum(1 for v in x if v < 0)
    print(f"  média        {m:+.4f}%")
    print(f"  mediana      {med(x):+.4f}%")
    print(f"  desvio       {dp:.4f}%")
    print(f"  assimetria   {g1:+.2f}")
    print(f"  curtose      {g2:+.2f}   (0 = normal)")
    print(f"  p10 / p90    {pct(x,0.10):+.4f}%  /  {pct(x,0.90):+.4f}%")
    print(f"  sinais < 0   {neg:,} de {n:,}  ({100*neg/n:.1f}%)")
    if g1 > 1 or g2 > 3:
        print("\n  ⛔ cauda pesada. O erro padrão paramétrico não vale aqui.")

    # ── 2 · o piso de custo, medido ───────────────────────────────
    print("\n" + "─" * 68)
    print("  2 · O PISO DE CUSTO, MEDIDO PELA MISTURA DE SAÍDAS")
    print("─" * 68)
    c = Counter(classe(r["status"]) for r in rs)
    saida_taker = c["L"] + c["E"]
    frac_t = saida_taker / n
    piso_real = MAKER + frac_t * TAKER + (1 - frac_t) * MAKER
    print(f"  {'saída':<26} {'n':>7} {'ordem':>8} {'taxa':>8}")
    print("  " + "─" * 52)
    print(f"  {'no alvo (TP1/TP2)':<26} {c['W']:>7,} {'maker':>8} {MAKER:>7.3f}%")
    print(f"  {'no stop (SL)':<26} {c['L']:>7,} {'mercado':>8} {TAKER:>7.3f}%")
    print(f"  {'por expiração':<26} {c['E']:>7,} {'mercado':>8} {TAKER:>7.3f}%")
    print(f"\n  {100*frac_t:.1f}% das saídas são a mercado — não há como")
    print("  colocar ordem passiva num stop nem numa expiração.\n")
    print(f"  {'cenário':<28} {'piso':>9}")
    print("  " + "─" * 40)
    print(f"  {'maker–maker (impossível)':<28} {2*MAKER:>8.4f}%")
    print(f"  {'taker–taker':<28} {2*TAKER:>8.4f}%")
    print(f"  {'MEDIDO (entrada maker +':<28}")
    print(f"  {'  mistura real de saída)':<28} {piso_real:>8.4f}%")

    # ── 3 · bootstrap ─────────────────────────────────────────────
    print("\n" + "─" * 68)
    print("  3 · INTERVALOS DE CONFIANÇA DE 95%")
    print("─" * 68)
    rnd = random.Random(SEMENTE)

    # i.i.d.
    med_iid = []
    for _ in range(a.b):
        s = 0.0
        for _ in range(n):
            s += x[rnd.randrange(n)]
        med_iid.append(s / n)

    # por dia
    por_dia = defaultdict(list)
    for r in rs:
        por_dia[int((r["ts"] or 0) // 86400)].append(float(r["pnl_pct"]))
    dias = list(por_dia.values())
    nd = len(dias)
    med_dia = []
    for _ in range(a.b):
        s = 0.0
        k = 0
        for _ in range(nd):
            d = dias[rnd.randrange(nd)]
            s += sum(d)
            k += len(d)
        med_dia.append(s / k if k else 0.0)

    par_lo, par_hi = m - 1.96 * dp / math.sqrt(n), m + 1.96 * dp / math.sqrt(n)
    linhas = [
        ("paramétrico (supõe normal)", par_lo, par_hi),
        (f"bootstrap i.i.d. ({n:,} sinais)",
         pct(med_iid, 0.025), pct(med_iid, 0.975)),
        (f"bootstrap por DIA ({nd} dias)",
         pct(med_dia, 0.025), pct(med_dia, 0.975)),
    ]
    print(f"  {'método':<32} {'IC 95% da média':>26}")
    print("  " + "─" * 60)
    for nome, lo, hi in linhas:
        marca = "  ⛔ cruza zero" if lo <= 0 <= hi else ""
        print(f"  {nome:<32} [{lo:+.4f}% , {hi:+.4f}%]{marca}")

    larg_iid = pct(med_iid, .975) - pct(med_iid, .025)
    larg_dia = pct(med_dia, .975) - pct(med_dia, .025)
    print(f"\n  o intervalo por DIA é {larg_dia/larg_iid:.2f}× mais largo"
          f" que o i.i.d.")
    n_ef = n / (larg_dia / larg_iid) ** 2
    print(f"  ⚑ amostra efetiva ≈ {n_ef:,.0f} sinais, não {n:,}.")
    print("    Sinais do mesmo dia respondem ao mesmo mercado.")

    # ── 4 · a borda cobre o piso? ─────────────────────────────────
    print("\n" + "─" * 68)
    print("  4 · A BORDA COBRE O PISO MEDIDO?")
    print("─" * 68)
    for nome, amostras in (("i.i.d.", med_iid), ("por DIA", med_dia)):
        liq = [v - piso_real for v in amostras]
        lo, hi = pct(liq, 0.025), pct(liq, 0.975)
        prop = sum(1 for v in liq if v > 0) / len(liq)
        print(f"\n  ── bootstrap {nome}")
        print(f"     borda − piso : {m - piso_real:+.4f}% por sinal")
        print(f"     IC 95%       : [{lo:+.4f}% , {hi:+.4f}%]")
        print(f"     P(borda > piso) = {100*prop:.1f}%")
        if lo <= 0 <= hi:
            print("     ⛔ o intervalo cruza zero: NÃO se pode afirmar que paga.")
        elif hi < 0:
            print("     ⛔ o intervalo está inteiro abaixo de zero: NÃO paga.")
        else:
            print("     ✔ o intervalo está inteiro acima de zero.")

    print("\n" + "═" * 68)
    print("""  ⚑ O QUE REPORTAR NO LIVRO
    O intervalo do bootstrap POR DIA, não o paramétrico e não o
    i.i.d. Ele é o único dos três que não supõe independência entre
    sinais que o próprio sistema emitiu no mesmo dia, sobre o mesmo
    mercado.
""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
