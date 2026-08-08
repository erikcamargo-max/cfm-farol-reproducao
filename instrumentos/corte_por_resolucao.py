#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
  CORTE POR RESOLUÇÃO — a dimensão que faltava
════════════════════════════════════════════════════════════════════

  O journal é log ao vivo: id e ts andam juntos, bloco único, zero
  inserção retroativa. Mas a RESOLUÇÃO foi em lote — 2.694 sinais
  conferidos num único dia.

  ⚑ ENTÃO O CORTE DO LIVRO PROVAVELMENTE NÃO É POR DATA DO SINAL.
    É por `checked_ts`: "todos os sinais JÁ RESOLVIDOS naquele
    instante". Um sinal existia no journal mas ainda não contava,
    porque não tinha desfecho.

  ⛔ ESTA DIMENSÃO NÃO TINHA SIDO VARRIDA. Os dois diagnósticos
    anteriores testaram prefixo por data do sinal e prefixo por id.
    Nenhum testou prefixo por data da RESOLUÇÃO — e é a única em
    que o conjunto cresce em saltos, que é o que o padrão de lote
    produz.

  Varre prefixos em TRÊS ordenações, cada uma com e sem o filtro
  origem=REAL, e reporta todos os cortes que reproduzem os quatro
  números.

  USO
    python corte_por_resolucao.py --db C:\\cfm_farol\\db\\cfm_data.db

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


def dh(ts):
    return "—" if not ts else datetime.fromtimestamp(
        ts, timezone.utc).strftime("%d/%m/%Y %H:%M:%S")


def varrer(rs, chave, nome):
    """acumula na ordem de `chave` e procura o alvo em cada passo"""
    ok = [r for r in rs if r.get(chave) is not None]
    ok.sort(key=lambda r: r[chave])
    n = W = L = E = 0
    achados = []
    perto = []
    for r in ok:
        c = classe(r["status"])
        n += 1
        W += c == "W"
        L += c == "L"
        E += c == "E"
        if n > ALVO[0] + 200:
            break
        t = (n, W, L, E)
        if t == ALVO:
            achados.append((nome, r[chave], t))
        elif n == ALVO[0]:
            d = abs(W-ALVO[1]) + abs(L-ALVO[2]) + abs(E-ALVO[3])
            perto.append((nome, r[chave], t, d))
    return achados, perto


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    a = ap.parse_args()

    p = Path(a.db).resolve()
    con = sqlite3.connect(f"{p.as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rs = [dict(r) for r in con.execute("SELECT * FROM signal_journal")]
    con.close()

    print("═" * 68)
    print("  CORTE POR RESOLUÇÃO")
    print("═" * 68)
    print(f"  banco : {p}")
    print(f"  linhas: {len(rs):,}")
    print(f"  alvo  : {ALVO[0]:,} · W {ALVO[1]} · L {ALVO[2]} · E {ALVO[3]}")

    reais = [r for r in rs if str(r.get("origem")) == "REAL"]
    conjuntos = [("tudo", rs), ("só origem=REAL", reais)]
    chaves = [("checked_ts", "por RESOLUÇÃO"),
              ("ts", "por data do sinal"),
              ("id", "por id")]

    todos, quase = [], []
    for cn, cs in conjuntos:
        for ch, chn in chaves:
            if ch not in (rs[0] if rs else {}):
                continue
            ac, pt = varrer(cs, ch, f"{chn} · {cn}")
            todos += ac
            quase += pt

    print("\n" + "─" * 68)
    if todos:
        print(f"  ✔ {len(todos)} CORTE(S) REPRODUZEM OS QUATRO NÚMEROS")
        print("─" * 68)
        for nome, val, t in todos:
            v = dh(val) if isinstance(val, float) else val
            print(f"\n  ── {nome}")
            print(f"     corte em: {v}")
            print(f"     → {t[0]:,} · W {t[1]} · L {t[2]} · E {t[3]}")
        print("""
  ⚑ ESCREVER A REGRA POR EXTENSO NO ARTIGO 1, com o instante do
    corte. "Os sinais resolvidos até <data>" é reconstruível;
    "2.965 sinais" não é.""")
    else:
        print("  ⛔ NENHUM CORTE POR PREFIXO REPRODUZ OS QUATRO NÚMEROS")
        print("─" * 68)
        print("\n  o mais perto que se chegou, em cada ordenação:\n")
        print(f"  {'ordenação':<32} {'W':>5} {'L':>5} {'E':>5} {'erro':>6}")
        print("  " + "─" * 60)
        for nome, val, t, d in sorted(quase, key=lambda x: x[3]):
            print(f"  {nome:<32} {t[1]:>5} {t[2]:>5} {t[3]:>5} {d:>6}")
        print(f"""
  alvo{'':<28} {ALVO[1]:>5} {ALVO[2]:>5} {ALVO[3]:>5}

  ⚑ COMO LER O "erro": é a soma dos desvios absolutos nas três
    classes. Erro 20 significa vinte sinais classificados de outro
    jeito — não um banco diferente, e sim o MESMO conjunto num
    instante diferente, com alguns sinais ainda em aberto.

  ⛔ E ISSO NÃO AUTORIZA ARREDONDAR. Chegar perto não é reproduzir.
    Se nenhum corte fecha, os quatro números do livro descrevem um
    estado que não foi preservado, e o caminho é recalcular com
    regra declarada.""")

    print("\n" + "═" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
