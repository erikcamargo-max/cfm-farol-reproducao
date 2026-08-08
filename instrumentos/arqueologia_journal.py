#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
  ARQUEOLOGIA DO JOURNAL — quando cada linha foi INSERIDA?
════════════════════════════════════════════════════════════════════

  O livro registrou 2.965 linhas. Hoje há 6.163. E o sinal mais
  recente é de 26/07 — não entrou sinal novo depois disso.

  Só há uma explicação possível: **linhas com data antiga foram
  inseridas depois**. E isso deixa rastro.

  ⚑ O `id` É AUTOINCREMENTO — ELE GUARDA A ORDEM DE INSERÇÃO.
    Num log ao vivo, id e ts crescem juntos. Num preenchimento
    retroativo, aparece um bloco de id ALTO com ts VELHO.

  ⛔ E A DISTINÇÃO IMPORTA MAIS QUE O NÚMERO.
    Sinal registrado ao vivo é registro. Sinal inserido depois,
    varrendo o histórico, é backtest. Misturar os dois num só
    número e chamar de "log de operações" seria grave — e é
    exatamente o tipo de coisa que este livro acusa.

  O QUE ESTE SCRIPT FAZ
    1. mede se id e ts crescem juntos
    2. encontra os blocos de inserção
    3. testa se os PRIMEIROS N por id reproduzem os 2.965
    4. mostra o que muda entre o bloco antigo e o novo

  USO
    python arqueologia_journal.py --db C:\\cfm_farol\\db\\cfm_data.db

  Licença: MIT
════════════════════════════════════════════════════════════════════
"""

import argparse
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ALVO = (2965, 802, 1090, 1073)
GANHO, PERDA, EXPIR = {"TP1", "TP2"}, {"SL"}, {"EXPIRADO", "EXPIRED"}


def classe(st):
    st = (st or "").upper()
    return "W" if st in GANHO else "L" if st in PERDA else \
           "E" if st in EXPIR else "?"


def conta(rs):
    c = Counter(classe(r["status"]) for r in rs)
    return (len(rs), c["W"], c["L"], c["E"])


def dh(ts):
    if not ts:
        return "—"
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%d/%m/%Y %H:%M")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    a = ap.parse_args()

    p = Path(a.db).resolve()
    con = sqlite3.connect(f"{p.as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rs = [dict(r) for r in con.execute(
        "SELECT * FROM signal_journal ORDER BY id")]
    con.close()
    n = len(rs)

    print("═" * 68)
    print("  ARQUEOLOGIA DO JOURNAL")
    print("═" * 68)
    print(f"  banco : {p}")
    print(f"  linhas: {n:,}")

    # ── 1 · id e ts crescem juntos? ───────────────────────────────
    print("\n" + "─" * 68)
    print("  1 · O id ACOMPANHA O ts?")
    print("─" * 68)
    quebras = [i for i in range(1, n)
               if rs[i]["ts"] and rs[i-1]["ts"] and rs[i]["ts"] < rs[i-1]["ts"]]
    print(f"  {len(quebras):,} pontos onde o ts ANDA PARA TRÁS com id crescente")
    if not quebras:
        print("  ✔ ordem de inserção = ordem cronológica. Log ao vivo.")
    else:
        print("  ⛔ há inserção fora de ordem — algo foi gravado depois.")
        print("\n  as maiores quebras:")
        piores = sorted(quebras,
                        key=lambda i: rs[i-1]["ts"] - rs[i]["ts"],
                        reverse=True)[:8]
        print(f"  {'id':>8} {'ts anterior':>18} {'ts desta':>18} {'salto':>10}")
        print("  " + "─" * 58)
        for i in sorted(piores):
            d = (rs[i-1]["ts"] - rs[i]["ts"]) / 86400
            print(f"  {rs[i]['id']:>8} {dh(rs[i-1]['ts']):>18} "
                  f"{dh(rs[i]['ts']):>18} {d:>8.1f} d")

    # ── 2 · os primeiros N por id ─────────────────────────────────
    print("\n" + "─" * 68)
    print("  2 · OS PRIMEIROS N POR id REPRODUZEM OS 2.965?")
    print("─" * 68)
    achou = []
    acum = []
    for r in rs:
        acum.append(r)
        if len(acum) > ALVO[0] + 5:
            break
        if conta(acum) == ALVO:
            achou.append(("primeiros por id", r["id"], conta(acum)))
    # e por prefixo dentro de origem=REAL
    reais = [r for r in rs if str(r.get("origem")) == "REAL"]
    acum = []
    for r in reais:
        acum.append(r)
        if len(acum) > ALVO[0] + 5:
            break
        if conta(acum) == ALVO:
            achou.append(("primeiros por id, só REAL", r["id"], conta(acum)))

    if achou:
        print(f"  ✔ SIM — {len(achou)} corte(s):")
        for nome, ident, t in achou:
            print(f"\n     {nome}")
            print(f"     até id = {ident:,}")
            print(f"     → {t[0]:,} · W {t[1]} · L {t[2]} · E {t[3]}")
    else:
        c = conta(rs[:ALVO[0]])
        print(f"  ⛔ não. Os primeiros {ALVO[0]:,} por id dão:")
        print(f"     {c[0]:,} · W {c[1]} · L {c[2]} · E {c[3]}")
        print(f"     alvo: {ALVO[0]:,} · W {ALVO[1]} · L {ALVO[2]} · E {ALVO[3]}")

    # ── 3 · blocos de inserção ────────────────────────────────────
    print("\n" + "─" * 68)
    print("  3 · BLOCOS DE INSERÇÃO")
    print("─" * 68)
    cortes = [0] + [i for i in quebras] + [n]
    blocos = []
    for a_, b_ in zip(cortes, cortes[1:]):
        if b_ - a_ < 5:
            continue
        seg = rs[a_:b_]
        ts = [r["ts"] for r in seg if r["ts"]]
        blocos.append((seg[0]["id"], seg[-1]["id"], len(seg),
                       min(ts) if ts else None, max(ts) if ts else None,
                       Counter(str(r.get("origem")) for r in seg)))
    if len(blocos) <= 1:
        print("  um único bloco contínuo.")
    else:
        print(f"  {len(blocos)} blocos com 5+ linhas\n")
        print(f"  {'id de':>8} {'id até':>8} {'n':>7} {'data mín':>18} "
              f"{'data máx':>18}  origem")
        print("  " + "─" * 76)
        for i0, i1, k, t0, t1, og in blocos[:20]:
            o = " ".join(f"{a}={b}" for a, b in og.most_common())
            print(f"  {i0:>8} {i1:>8} {k:>7,} {dh(t0):>18} {dh(t1):>18}  {o}")
        if len(blocos) > 20:
            print(f"  … mais {len(blocos)-20} blocos")

    # ── 4 · quando foram RESOLVIDOS ───────────────────────────────
    print("\n" + "─" * 68)
    print("  4 · QUANDO FORAM RESOLVIDOS (checked_ts)")
    print("─" * 68)
    ch = [r["checked_ts"] for r in rs if r.get("checked_ts")]
    if not ch:
        print("  checked_ts vazio.")
    else:
        por_dia = Counter(datetime.fromtimestamp(t, timezone.utc)
                          .strftime("%d/%m/%Y") for t in ch)
        print(f"  {len(ch):,} linhas com checked_ts, em "
              f"{len(por_dia)} dia(s) distintos\n")
        print(f"  {'dia da resolução':>18} {'quantas':>10}")
        print("  " + "─" * 30)
        for d, k in sorted(por_dia.items(),
                           key=lambda x: -x[1])[:12]:
            print(f"  {d:>18} {k:>10,}")
        print("""
  ⚑ COMO LER ISTO. Resolução espalhada por muitos dias é o coletor
    conferindo os sinais dia a dia, ao vivo. Resolução concentrada
    num punhado de dias é varredura retroativa — e o que ela produz
    é backtest, não registro.""")

    print("\n" + "═" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
