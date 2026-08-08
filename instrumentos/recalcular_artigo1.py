#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
  RECALCULAR O ARTIGO 1 — com a regra declarada ANTES
════════════════════════════════════════════════════════════════════

  Os quatro números publicados (2.965 · 802 · 1.090 · 1.073) não se
  reconstroem de nenhuma cópia do banco. Vieram de um estado
  anterior do `signal_journal`, que não existe mais.

  ⚑ A REGRA DE INCLUSÃO, DECLARADA ANTES DE OLHAR O RESULTADO:

        origem   = REAL
        resolved = 1
        desfecho = todos (TP1, TP2, SL, EXPIRADO)

    Sem recorte de data. Sem recorte de símbolo. Sem descarte de
    sinal executado. Os SOMBRA ficam fora porque não foram
    executados — misturá-los compararia coisas diferentes.

  ⛔ POR QUE A ORDEM IMPORTA
    Escolher a regra depois de ver qual dá o número bonito é
    seleção, mesmo quando o número é honesto. A regra acima foi
    escrita neste cabeçalho antes da primeira execução.

  USO
    python recalcular_artigo1.py --db C:\\cfm_farol\\db\\cfm_data.db

  Licença: MIT
════════════════════════════════════════════════════════════════════
"""

import argparse
import math
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ⚑ custos de ida e volta, em % do notional (Artigo 1)
CUSTO = {"taker–taker": 0.100, "maker–maker": 0.040}

GANHO = {"TP1", "TP2"}
PERDA = {"SL"}
EXPIR = {"EXPIRADO", "EXPIRED"}


def classe(st):
    st = (st or "").upper()
    return "W" if st in GANHO else "L" if st in PERDA else \
           "E" if st in EXPIR else "?"


def med(xs):
    xs = sorted(xs)
    n = len(xs)
    return None if not n else (
        xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0)


def dia(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%d/%m/%Y")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    a = ap.parse_args()

    p = Path(a.db).resolve()
    con = sqlite3.connect(f"{p.as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    linhas = [dict(r) for r in con.execute(
        "SELECT * FROM signal_journal WHERE origem='REAL' AND resolved=1")]
    con.close()

    n = len(linhas)
    if not n:
        print("⛔ nenhum sinal com origem=REAL e resolved=1.")
        return 1

    c = Counter(classe(r["status"]) for r in linhas)
    W, L, E, X = c["W"], c["L"], c["E"], c["?"]
    resolv = W + L

    print("═" * 68)
    print("  RECÁLCULO DO ARTIGO 1")
    print("═" * 68)
    print(f"  banco : {p}")
    print(f"  regra : origem=REAL · resolved=1 · todos os desfechos")

    ts = sorted(r["ts"] for r in linhas if r.get("ts"))
    if ts:
        print(f"  janela: {dia(ts[0])} → {dia(ts[-1])}"
              f"  ({(ts[-1]-ts[0])/86400:.0f} dias)")
    syms = {str(r["symbol"]).split("/")[0].upper() for r in linhas}
    print(f"  ativos: {len(syms)}")

    # ── 1 · contagem ──────────────────────────────────────────────
    print("\n" + "─" * 68)
    print("  1 · CONTAGEM")
    print("─" * 68)
    print(f"  total registrados : {n:,}")
    print(f"  ganhos (TP1+TP2)  : {W:,}")
    print(f"  perdas (SL)       : {L:,}")
    print(f"  expirados         : {E:,}")
    if X:
        print(f"  ⚠ status não classificado: {X:,}")
    print(f"\n  {W:,} + {L:,} + {E:,} = {W+L+E:,}"
          f"  {'✔' if W+L+E == n else '⛔ NÃO FECHA'}")

    print(f"\n  aproveitamento sobre TODOS      "
          f"{100*W/n:6.2f}%   ({W:,} / {n:,})")
    print(f"  aproveitamento sobre RESOLVIDOS "
          f"{100*W/resolv:6.2f}%   ({W:,} / {resolv:,})")

    # ── 2 · borda bruta ───────────────────────────────────────────
    print("\n" + "─" * 68)
    print("  2 · BORDA BRUTA POR SINAL")
    print("─" * 68)
    pnl = [float(r["pnl_pct"]) for r in linhas
           if r.get("pnl_pct") is not None]
    if not pnl:
        print("  ⛔ pnl_pct ausente. Não dá para medir a borda.")
    else:
        m = sum(pnl) / len(pnl)
        dp = math.sqrt(sum((x - m) ** 2 for x in pnl) / (len(pnl) - 1))
        ep = dp / math.sqrt(len(pnl))
        print(f"  n com pnl_pct     : {len(pnl):,}")
        print(f"  média por sinal   : {m:+.4f}%")
        print(f"  mediana           : {med(pnl):+.4f}%")
        print(f"  erro padrão       : ±{ep:.4f}%")
        print(f"\n  ⚑ ALGARISMOS SIGNIFICATIVOS: o erro padrão é ±{ep:.4f}%.")
        if abs(m) < 2 * ep:
            print(f"     A média ({m:+.4f}%) NÃO se distingue de zero.")
        else:
            print(f"     A média está a {abs(m)/ep:.1f} erros padrão de zero.")

        print("\n  ── contra o custo ──")
        print(f"  {'cenário':<14} {'custo':>7}  {'por sinal':>10}  {'acumulado':>11}")
        print("  " + "─" * 46)
        print(f"  {'bruto':<14} {'—':>7}  {m:>+9.4f}%  {n*m:>+10.1f}%")
        for nome, cst in CUSTO.items():
            liq = m - cst
            print(f"  {nome:<14} {cst:>6.3f}%  {liq:>+9.4f}%  {n*liq:>+10.1f}%")

    # ── 3 · o score inverte? ──────────────────────────────────────
    print("\n" + "─" * 68)
    print("  3 · O SCORE ORDENA O DESFECHO?")
    print("─" * 68)
    porscore = defaultdict(lambda: {"n": 0, "W": 0, "pnl": []})
    for r in linhas:
        s = r.get("score")
        if s is None:
            continue
        d = porscore[int(s)]
        d["n"] += 1
        if classe(r["status"]) == "W":
            d["W"] += 1
        if r.get("pnl_pct") is not None:
            d["pnl"].append(float(r["pnl_pct"]))
    if not porscore:
        print("  ⛔ score ausente.")
    else:
        print(f"  {'score':>5} {'n':>7} {'W':>6} {'aprov.':>8} {'pnl médio':>11}")
        print("  " + "─" * 42)
        for s in sorted(porscore):
            d = porscore[s]
            ap_ = 100 * d["W"] / d["n"] if d["n"] else 0
            mp = sum(d["pnl"]) / len(d["pnl"]) if d["pnl"] else float("nan")
            print(f"  {s:>5} {d['n']:>7,} {d['W']:>6,} {ap_:>7.2f}% {mp:>+10.4f}%")
        # correlação de posto entre score e aproveitamento
        ss = sorted(porscore)
        aps = [100 * porscore[s]["W"] / porscore[s]["n"] for s in ss]
        if len(ss) >= 3:
            k = len(ss)
            rs = sorted(range(k), key=lambda i: aps[i])
            posto = [0] * k
            for j, i in enumerate(rs):
                posto[i] = j + 1
            d2 = sum((i + 1 - posto[i]) ** 2 for i in range(k))
            rho = 1 - 6 * d2 / (k * (k * k - 1))
            print(f"\n  Spearman(score, aproveitamento) = {rho:+.3f}"
                  f"   sobre {k} faixas")
            print("  ⚠ Com poucas faixas isto é descritivo, não teste.")

    # ── 4 · o custo em R ──────────────────────────────────────────
    print("\n" + "─" * 68)
    print("  4 · O CUSTO NÃO MORA NA TAXA, MORA NO STOP")
    print("─" * 68)
    dsl = []
    for r in linhas:
        e, s = r.get("entry"), r.get("sl")
        if e and s and e > 0:
            dsl.append(abs(e - s) / e * 100.0)
    if not dsl:
        print("  ⛔ entry/sl ausentes.")
    else:
        d50 = med(dsl)
        print(f"  distância mediana do stop : {d50:.3f}% do preço")
        print(f"\n  {'cenário':<14} {'custo':>7}  {'custo em R':>11}")
        print("  " + "─" * 36)
        for nome, cst in CUSTO.items():
            print(f"  {nome:<14} {cst:>6.3f}%  {cst/d50:>10.3f} R")

    print("\n" + "═" * 68)
    print("""  ⚑ ESTES SÃO OS NÚMEROS QUE VÃO PARA O LIVRO.
    A regra que os produziu está no cabeçalho deste arquivo, foi
    escrita antes da primeira execução, e vai declarada no texto.
""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
