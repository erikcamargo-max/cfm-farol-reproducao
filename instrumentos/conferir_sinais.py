#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
  CONFERIR SINAIS — de onde vieram os 2.965?
════════════════════════════════════════════════════════════════════

  O livro publica 2.965 sinais com o desfecho 802 / 1.090 / 1.073.
  O `signal_journal` tem 6.163 linhas. Existe uma regra de inclusão
  entre os dois números.

  ⚑ ESTE SCRIPT NÃO ESCOLHE A REGRA. Ele PROCURA quais filtros
    reproduzem exatamente os quatro números, e mostra todos os que
    reproduzem. Se mais de um reproduzir, isso também é resposta:
    significa que o número publicado não identifica a regra
    sozinho, e ela precisa ser declarada por extenso.

  ⛔ E se NENHUM reproduzir, o número do livro não é reconstruível
    a partir do log — o que precisa ser resolvido ANTES de publicar,
    não depois.

  USO
    python conferir_sinais.py --db C:\\cfm_farol\\db\\cfm_data.db

  Licença: MIT
════════════════════════════════════════════════════════════════════
"""

import argparse
import itertools
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# os quatro números impressos no livro
ALVO_TOTAL = 2965
ALVO_W = 802
ALVO_L = 1090
ALVO_EXP = 1073

GANHO = {"TP1", "TP2"}
PERDA = {"SL"}
EXPIR = {"EXPIRADO", "EXPIRED"}


def dia(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")


def classe(st):
    st = (st or "").upper()
    if st in GANHO:
        return "W"
    if st in PERDA:
        return "L"
    if st in EXPIR:
        return "E"
    return "?"


def conta(linhas):
    c = Counter(classe(r["status"]) for r in linhas)
    return len(linhas), c["W"], c["L"], c["E"]


def bate(t):
    return t == (ALVO_TOTAL, ALVO_W, ALVO_L, ALVO_EXP)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    a = ap.parse_args()

    p = Path(a.db).resolve()
    con = sqlite3.connect(f"{p.as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    cols = [r[1] for r in con.execute("PRAGMA table_info(signal_journal)")]
    linhas = [dict(r) for r in con.execute("SELECT * FROM signal_journal")]
    con.close()

    print("═" * 68)
    print("  CONFERIR SINAIS — reconstruir a regra de inclusão")
    print("═" * 68)
    print(f"  banco  : {p}")
    print(f"  linhas : {len(linhas):,}")
    print(f"  colunas: {', '.join(cols)}")
    print("\n  procurando o filtro que dá exatamente:")
    print(f"     total {ALVO_TOTAL:,} · W {ALVO_W} · L {ALVO_L} · E {ALVO_EXP}")

    # ── 1 · o que existe em cada coluna categórica ────────────────
    print("\n" + "─" * 68)
    print("  1 · VALORES DISTINTOS NAS COLUNAS DE CORTE")
    print("─" * 68)
    cats = {}
    for c in ("origem", "status", "side", "nivel", "resolved", "symbol"):
        if c not in cols:
            continue
        v = Counter(str(r.get(c)) for r in linhas)
        cats[c] = v
        top = ", ".join(f"{k}={n:,}" for k, n in v.most_common(8))
        mais = f" (+{len(v)-8} outros)" if len(v) > 8 else ""
        print(f"  {c:<10} {len(v):>3} valores · {top}{mais}")

    ts = sorted(r["ts"] for r in linhas if r.get("ts"))
    if ts:
        print(f"\n  período : {dia(ts[0])} → {dia(ts[-1])}"
              f"  ({(ts[-1]-ts[0])/86400:.0f} dias)")

    achados = []

    # ── 2 · combinações de categorias ─────────────────────────────
    print("\n" + "─" * 68)
    print("  2 · COMBINAÇÕES DE CATEGORIAS")
    print("─" * 68)
    dims = [c for c in ("origem", "side", "nivel", "resolved")
            if c in cats and 1 < len(cats[c]) <= 12]
    testes = 0
    for k in range(0, len(dims) + 1):
        for combo in itertools.combinations(dims, k):
            opcoes = [list(cats[c]) for c in combo]
            for valores in (itertools.product(*opcoes) if combo else [()]):
                sel = [r for r in linhas
                       if all(str(r.get(c)) == v
                              for c, v in zip(combo, valores))]
                testes += 1
                t = conta(sel)
                if bate(t):
                    achados.append(("categoria",
                                    dict(zip(combo, valores)), t))
    print(f"  {testes:,} filtros testados")

    # ── 3 · janelas de data ───────────────────────────────────────
    print("\n" + "─" * 68)
    print("  3 · JANELAS DE DATA (varrendo início e fim por dia)")
    print("─" * 68)
    porto = defaultdict(list)
    for r in linhas:
        if r.get("ts"):
            porto[int(r["ts"] // 86400)].append(r)
    dias_unicos = sorted(porto)
    testes = 0
    for i, d0 in enumerate(dias_unicos):
        acc = []
        for d1 in dias_unicos[i:]:
            acc.extend(porto[d1])
            testes += 1
            if len(acc) > ALVO_TOTAL:
                break
            t = conta(acc)
            if bate(t):
                achados.append(("janela",
                                {"de": dia(d0 * 86400),
                                 "ate": dia(d1 * 86400)}, t))
    print(f"  {testes:,} janelas testadas")

    # ── 4 · janela × origem ───────────────────────────────────────
    if "origem" in cats:
        print("\n" + "─" * 68)
        print("  4 · JANELA DE DATA **DENTRO** DE CADA ORIGEM")
        print("─" * 68)
        testes = 0
        for og in cats["origem"]:
            sub = defaultdict(list)
            for r in linhas:
                if str(r.get("origem")) == og and r.get("ts"):
                    sub[int(r["ts"] // 86400)].append(r)
            ds = sorted(sub)
            for i, d0 in enumerate(ds):
                acc = []
                for d1 in ds[i:]:
                    acc.extend(sub[d1])
                    testes += 1
                    if len(acc) > ALVO_TOTAL:
                        break
                    t = conta(acc)
                    if bate(t):
                        achados.append(("origem+janela",
                                        {"origem": og,
                                         "de": dia(d0 * 86400),
                                         "ate": dia(d1 * 86400)}, t))
        print(f"  {testes:,} combinações testadas")

    # ── 5 · o mais perto que se chegou, para orientar ─────────────
    print("\n" + "─" * 68)
    print("  5 · CONTAGENS DE REFERÊNCIA")
    print("─" * 68)
    for og in sorted(cats.get("origem", {})):
        sel = [r for r in linhas if str(r.get("origem")) == og]
        t = conta(sel)
        print(f"  origem={og:<10} total {t[0]:>6,} · W {t[1]:>5} "
              f"· L {t[2]:>5} · E {t[3]:>5}")
    t = conta(linhas)
    print(f"  {'TUDO':<17} total {t[0]:>6,} · W {t[1]:>5} "
          f"· L {t[2]:>5} · E {t[3]:>5}")
    print(f"  {'ALVO DO LIVRO':<17} total {ALVO_TOTAL:>6,} · W {ALVO_W:>5} "
          f"· L {ALVO_L:>5} · E {ALVO_EXP:>5}")

    # ── VEREDITO ──────────────────────────────────────────────────
    print("\n" + "═" * 68)
    if not achados:
        print("  ⛔ NENHUM FILTRO REPRODUZ OS QUATRO NÚMEROS.")
        print("""
  Isso significa uma de três coisas, e todas exigem ação antes de
  publicar:

   1. a regra usa uma coluna que não está no signal_journal
      (por exemplo, uma carteira definida no cfm_config)

   2. os números do livro vieram de uma execução anterior, sobre
      um estado do banco que não é mais este

   3. há erro de transcrição em algum dos quatro números

  ⚑ O QUE **NÃO** FAZER: procurar um filtro que chegue perto e
    arredondar a diferença. Um número publicado que não se
    reconstrói do dado é exatamente o que este livro acusa nos
    outros.

  ⚑ O QUE FAZER: recalcular do zero com uma regra escolhida ANTES
    de olhar o resultado, declarar essa regra por extenso, e trocar
    os quatro números do livro pelos que ela produzir.
""")
    else:
        print(f"  ✔ {len(achados)} FILTRO(S) REPRODUZEM OS QUATRO NÚMEROS")
        for tipo, quais, t in achados[:20]:
            print(f"\n  ── {tipo}")
            for k, v in quais.items():
                print(f"     {k:<8} = {v}")
            print(f"     → total {t[0]:,} · W {t[1]} · L {t[2]} · E {t[3]}")
        if len(achados) > 1:
            print("""
  ⚠ MAIS DE UM FILTRO DÁ O MESMO RESULTADO.
    Os quatro números não identificam a regra sozinhos. Escolha
    qual foi a regra de fato usada, e declare-a por extenso — o
    leitor precisa poder refazer o recorte, não adivinhá-lo.
""")
    print("═" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
