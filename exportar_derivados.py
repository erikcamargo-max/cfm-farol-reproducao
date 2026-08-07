#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
  EXPORTAR DERIVADOS — as tabelas que sustentam o livro
════════════════════════════════════════════════════════════════════

  Lê o banco de coleta em SOMENTE LEITURA e escreve os CSV de
  `dados_derivados/`, em PRECISÃO TOTAL.

  ⚑ POR QUE PRECISÃO TOTAL AQUI E MENOS CASAS NO LIVRO
    São duas precisões diferentes. A de CÁLCULO é sempre total;
    a de REPORTE vai até onde a medida sustenta. O livro publica a
    segunda; estes arquivos guardam a primeira, para quem quiser
    refazer a conta.

  ⛔ O QUE ESTE SCRIPT NÃO EXPORTA
    Nada que revele como o score é calculado. Ele copia o score
    JÁ GRAVADO e o desfecho — o par (score, resultado), que é o
    que o livro usa. As categorias internas da decisão, o
    `btc_score` e o `ls_long` ficam de fora.

  USO
    python exportar_derivados.py --db C:\\cfm_farol\\db\\cfm_data.db
    python exportar_derivados.py --db ... --dias 153
    python exportar_derivados.py --db ... --so sinais

  Licença: MIT
════════════════════════════════════════════════════════════════════
"""

import argparse
import csv
import math
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

AQUI = Path(__file__).resolve().parent
SAIDA = AQUI / "dados_derivados"


# ══════════════════════════════════════════════════════════════════
#  INFRA
# ══════════════════════════════════════════════════════════════════

def conectar_ro(caminho):
    p = Path(caminho).resolve()
    if not p.exists():
        print(f"⛔ banco não encontrado: {p}")
        raise SystemExit(1)
    # ⚑ as_uri() e não f-string: um "#" no caminho abre um fragmento
    #   e o sqlite recebe um endereço truncado sem avisar.
    return sqlite3.connect(f"{p.as_uri()}?mode=ro", uri=True)


def tabelas(con):
    return {r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}


def colunas(con, t):
    return [r[1] for r in con.execute(f"PRAGMA table_info({t})")]


def med(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    k = min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))
    return xs[k]


def pearson(a, b):
    n = len(a)
    if n < 30:
        return None
    ma, mb = sum(a) / n, sum(b) / n
    sa = sb = sab = 0.0
    for x, y in zip(a, b):
        dx, dy = x - ma, y - mb
        sa += dx * dx
        sb += dy * dy
        sab += dx * dy
    if sa <= 0 or sb <= 0:
        return None
    return sab / math.sqrt(sa * sb)


def escrever(nome, cabec, linhas):
    SAIDA.mkdir(exist_ok=True)
    p = SAIDA / nome
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cabec)
        w.writerows(linhas)
    print(f"     ✔ {nome:<28} {len(linhas):>7,} linhas")
    return p


# ══════════════════════════════════════════════════════════════════
#  SÉRIES — base comum de preço por balde
# ══════════════════════════════════════════════════════════════════

def carregar_baldes(con, dias, balde_s=900.0):
    """último preço de cada balde, por símbolo. devolve {sym: {b: px}}"""
    t0 = time.time() - dias * 86400
    serie = defaultdict(dict)
    for ts, sym, px in con.execute(
            "SELECT ts, symbol, avg_price FROM cycles "
            "WHERE ts >= ? AND avg_price IS NOT NULL AND avg_price > 0 "
            "ORDER BY ts", (t0,)):
        serie[str(sym).split("/")[0].upper()][int(ts // balde_s)] = float(px)
    return serie


def retornos(baldes):
    """log-retorno entre baldes CONSECUTIVOS apenas

    ⛔ pular um buraco e chamar o salto de "retorno de um balde"
      infla a volatilidade e contamina a correlação.
    """
    bs = sorted(baldes)
    out = {}
    for a, b in zip(bs, bs[1:]):
        if b == a + 1 and baldes[a] > 0 and baldes[b] > 0:
            out[b] = math.log(baldes[b] / baldes[a])
    return out


# ══════════════════════════════════════════════════════════════════
#  1 · CORRELAÇÃO
# ══════════════════════════════════════════════════════════════════

def exportar_correlacao(con, dias):
    print("\n  ── correlacao_matriz.csv")
    serie = carregar_baldes(con, dias)
    rets = {s: retornos(b) for s, b in serie.items() if len(b) > 60}
    if "BTC" not in rets:
        print("     ⛔ BTC ausente na janela. Nada a correlacionar.")
        return
    syms = sorted(rets)
    linhas = []
    for i, a in enumerate(syms):
        for b in syms[i + 1:]:
            comum = sorted(set(rets[a]) & set(rets[b]))
            if len(comum) < 30:
                continue
            r = pearson([rets[a][k] for k in comum],
                        [rets[b][k] for k in comum])
            if r is None:
                continue
            linhas.append([a, b, repr(r), len(comum),
                           1 if "BTC" in (a, b) else 0])
    escrever("correlacao_matriz.csv",
             ["simbolo_a", "simbolo_b", "rho", "n_baldes_comuns",
              "eh_par_com_btc"], linhas)
    print("     ⚑ n_baldes_comuns é a INTERSEÇÃO das duas vidas —")
    print("       símbolo que nasceu depois não conta o que não viveu.")


# ══════════════════════════════════════════════════════════════════
#  2 · COBERTURA POR HORA
# ══════════════════════════════════════════════════════════════════

def exportar_cobertura(con, dias, fuso=-3.0, balde_s=900.0):
    print("\n  ── cobertura_por_hora.csv")
    serie = carregar_baldes(con, dias, balde_s)
    if "BTC" not in serie:
        print("     ⛔ BTC ausente. O viés não é calculável.")
        return
    btc = serie["BTC"]
    if not btc:
        return
    b0, b1 = min(btc), max(btc)
    desloc = fuso * 3600.0
    vistos = defaultdict(int)
    total = defaultdict(int)
    for b in range(b0, b1 + 1):
        h = int(((b * balde_s + desloc) % 86400) // 3600)
        total[h] += 1
        if b in btc:
            vistos[h] += 1
    ret = retornos(btc)
    mov = defaultdict(list)
    for b, r in ret.items():
        mov[int(((b * balde_s + desloc) % 86400) // 3600)].append(abs(r))
    linhas = []
    for h in range(24):
        cob = vistos[h] / total[h] if total[h] else 0.0
        m = med(mov[h])
        linhas.append([h, total[h], vistos[h], repr(cob),
                       repr(m) if m is not None else "",
                       len(mov[h])])
    escrever("cobertura_por_hora.csv",
             ["hora_local", "baldes_esperados", "baldes_com_dado",
              "cobertura", "abs_ret_btc_mediana", "n_retornos"], linhas)

    # ⚑ Esta conta é ARITMÉTICA, não inferência: compara dois números
    #   observados por uma regra fixa. Não precisa de calibração.
    if all(vistos[h] / total[h] >= 0.02 for h in range(24) if total[h]):
        peso = sum(vistos[h] / total[h] for h in range(24))
        ms = {h: med(mov[h]) for h in range(24)}
        if all(ms[h] is not None for h in range(24)) and peso > 0:
            real = sum(ms[h] * (vistos[h] / total[h])
                       for h in range(24)) / peso
            unif = sum(ms[h] for h in range(24)) / 24.0
            print(f"     viés de amostragem = {(real/unif - 1)*100:+.2f}%")


# ══════════════════════════════════════════════════════════════════
#  3 · LIQUIDEZ POR TOKEN
# ══════════════════════════════════════════════════════════════════

def exportar_liquidez(con, dias, balde_s=900.0):
    print("\n  ── liquidez_tokens.csv")
    serie = carregar_baldes(con, dias, balde_s)
    btc_r = retornos(serie.get("BTC", {}))
    linhas = []
    for sym in sorted(serie):
        r = retornos(serie[sym])
        if len(r) < 30:
            continue
        vals = list(r.values())
        zeros = sum(1 for v in vals if v == 0.0)
        # maior corrida de baldes sem movimento
        maior = atual = 0
        for k in sorted(r):
            atual = atual + 1 if r[k] == 0.0 else 0
            maior = max(maior, atual)
        comum = sorted(set(r) & set(btc_r))
        rho_t = pearson([r[k] for k in comum],
                        [btc_r[k] for k in comum]) if comum else None
        ativ = [k for k in comum if r[k] != 0.0 and btc_r[k] != 0.0]
        rho_a = pearson([r[k] for k in ativ],
                        [btc_r[k] for k in ativ]) if len(ativ) >= 30 else None
        linhas.append([
            sym, len(vals), repr(zeros / len(vals)),
            repr(len(set(vals)) / len(vals)), maior,
            repr(pct([abs(v) for v in vals], 0.50)),
            repr(pct([abs(v) for v in vals], 0.90)),
            repr(rho_t) if rho_t is not None else "",
            repr(rho_a) if rho_a is not None else "",
            len(ativ)])
    escrever("liquidez_tokens.csv",
             ["simbolo", "n_retornos", "frac_zeros", "frac_distintos",
              "maior_corrida_parada", "abs_ret_p50", "abs_ret_p90",
              "rho_btc_todas", "rho_btc_ativas", "n_ativas"], linhas)
    print("     ⚑ rho_btc_ativas usa só barras em que os DOIS se moveram.")
    print("       Se ela for MUITO maior que rho_btc_todas, o ρ baixo era")
    print("       atenuação por preço parado, não independência.")


# ══════════════════════════════════════════════════════════════════
#  4 · FUNDING POR PRAÇA
# ══════════════════════════════════════════════════════════════════

def exportar_funding(con, dias):
    print("\n  ── funding_por_praca.csv")
    tabs = tabelas(con)
    if "funding_liquidado" in tabs:
        fonte, q = "funding_liquidado", (
            "SELECT exchange, symbol, funding_ts, taxa FROM funding_liquidado "
            "WHERE funding_ts >= ?")
        escala = 100.0        # guarda fração
    elif "funding_history" in tabs:
        fonte, q = "funding_history", (
            "SELECT exchange, symbol, ts, funding FROM funding_history "
            "WHERE ts >= ?")
        escala = 1.0          # guarda percentual
    else:
        print("     ⛔ nenhuma tabela de funding neste banco.")
        return

    t0 = time.time() - dias * 86400
    marcas = defaultdict(set)
    taxas = defaultdict(list)
    for ex, sym, ts, tx in con.execute(q, (t0,)):
        if tx is None:
            continue
        k = (str(ex).lower(), str(sym).split("/")[0].upper())
        marcas[k].add(int(ts))
        taxas[k].append(float(tx) * escala)

    linhas = []
    for k in sorted(marcas):
        ts = sorted(marcas[k])
        gaps = [(b - a) / 3600.0 for a, b in zip(ts, ts[1:]) if b > a]
        m = med(gaps)
        iv = ""
        if m and m > 0.4:
            # ⛔ O INTERVALO É DO PAR (praça, símbolo), NUNCA DA PRAÇA
            #   SOZINHA. Misturar símbolos colapsa a mediana para o
            #   menor intervalo e infla a taxa diária por até 8×.
            canon = min((1.0, 2.0, 4.0, 8.0), key=lambda c: abs(c - m))
            if abs(canon - m) <= 0.35 * canon:
                iv = canon
        t = taxas[k]
        por_dia = ""
        if iv:
            por_dia = repr(med(t) * (24.0 / iv))
        linhas.append([k[0], k[1], len(t), iv,
                       repr(med(t)), repr(pct(t, 0.10)), repr(pct(t, 0.90)),
                       por_dia])
    escrever("funding_por_praca.csv",
             ["corretora", "simbolo", "n_liquidacoes", "intervalo_h",
              "taxa_p50_pct", "taxa_p10_pct", "taxa_p90_pct",
              "taxa_por_dia_pct"], linhas)
    print(f"     fonte: {fonte}")
    print("     ⚠ intervalo_h VAZIO = não foi possível medir com")
    print("       confiança. Não normalize esses; eles não entram em conta.")


# ══════════════════════════════════════════════════════════════════
#  5 · SINAIS
# ══════════════════════════════════════════════════════════════════

def exportar_sinais(con, incluir_distancias=True):
    print("\n  ── sinais.csv")
    if "signal_journal" not in tabelas(con):
        print("     ⛔ signal_journal não existe neste banco.")
        return
    cols = set(colunas(con, "signal_journal"))
    prec = ["ts", "symbol", "side", "score", "nivel", "status",
            "resolved", "pnl_pct", "mins_to_res", "origem"]
    falta = [c for c in prec if c not in cols]
    if falta:
        print(f"     ⚠ colunas ausentes, serão vazias: {', '.join(falta)}")

    sel = ", ".join(c if c in cols else "NULL" for c in prec)
    extra = ""
    if incluir_distancias and {"entry", "sl", "tp1"} <= cols:
        extra = ", entry, sl, tp1"

    linhas = []
    cont = defaultdict(int)
    for row in con.execute(
            f"SELECT {sel}{extra} FROM signal_journal ORDER BY ts"):
        base = list(row[:len(prec)])
        d_sl = d_tp = ""
        if extra:
            e, s, t1 = row[len(prec):len(prec) + 3]
            if e and s and e > 0:
                d_sl = repr(abs(e - s) / e * 100.0)
            if e and t1 and e > 0:
                d_tp = repr(abs(t1 - e) / e * 100.0)
        base = [("" if v is None else v) for v in base]
        linhas.append(base + [d_sl, d_tp])
        cont[(str(base[9]), str(base[5]), str(base[6]))] += 1

    escrever("sinais.csv",
             prec + ["dist_sl_pct", "dist_tp1_pct"], linhas)

    # ⚑ O LIVRO FALA EM 2.965 SINAIS E ESTA TABELA TEM MAIS.
    #   Existe uma regra de inclusão entre os dois números, e ela
    #   PRECISA ser declarada — não adivinhada. O quadro abaixo
    #   mostra as combinações para que a regra seja escolhida
    #   olhando o dado, e depois escrita por extenso.
    print("\n     ┌─ COMBINAÇÕES (origem · status · resolved) ─────────")
    for k in sorted(cont, key=lambda x: -cont[x])[:25]:
        o, s, r = k
        print(f"     │ {o[:18]:<18} {s[:14]:<14} resolved={r:<5} {cont[k]:>6,}")
    print(f"     └─ total {sum(cont.values()):,} linhas")
    print("\n     ⚠ Escolha a regra de inclusão OLHANDO este quadro, e")
    print("       depois escreva-a por extenso no livro. Uma regra")
    print("       escolhida DEPOIS de ver qual dá o número bonito é")
    print("       seleção — mesmo quando o número é honesto.")


# ══════════════════════════════════════════════════════════════════

TAREFAS = {
    "correlacao": exportar_correlacao,
    "cobertura": exportar_cobertura,
    "liquidez": exportar_liquidez,
    "funding": exportar_funding,
    "sinais": None,      # assinatura diferente
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--dias", type=float, default=153.0)
    ap.add_argument("--so", choices=sorted(TAREFAS))
    ap.add_argument("--sem-distancias", action="store_true",
                    help="não exportar dist_sl_pct e dist_tp1_pct")
    a = ap.parse_args()

    con = conectar_ro(a.db)
    print("═" * 68)
    print("  EXPORTAR DERIVADOS — precisão total, somente leitura")
    print("═" * 68)
    print(f"  banco  : {Path(a.db).resolve()}")
    print(f"  janela : últimos {a.dias:g} dias")
    print(f"  saída  : {SAIDA}")
    print(f"  tabelas: {len(tabelas(con))}")

    alvos = [a.so] if a.so else list(TAREFAS)
    for t in alvos:
        try:
            if t == "sinais":
                exportar_sinais(con, not a.sem_distancias)
            elif t in ("correlacao", "cobertura", "liquidez"):
                TAREFAS[t](con, a.dias)
            else:
                TAREFAS[t](con, a.dias)
        except Exception as e:
            # ⛔ falhar em silêncio aqui produziria um CSV faltando
            #   sem que ninguém percebesse — o defeito do Artigo 6.
            print(f"     ⛔ {t} FALHOU: {type(e).__name__}: {e}")

    con.close()
    print("\n" + "═" * 68)
    print("""  PRÓXIMO PASSO

     confira os CSV, escreva a regra de inclusão dos sinais, e só
     então rode `python gerar_hashes.py` — por último, sempre.
""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
