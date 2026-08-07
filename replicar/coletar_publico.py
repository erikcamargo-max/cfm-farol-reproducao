#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
  COLETAR PÚBLICO — refaça a medição com dados seus
════════════════════════════════════════════════════════════════════

  Monta um banco SQLite no formato que os instrumentos deste
  repositório leem, usando APENAS dado público, via `ccxt`.

  ⚑ POR QUE ISTO EM VEZ DE PUBLICAR O BANCO ORIGINAL
    Publicar o banco prova que AQUELE banco diz X. Recoletar prova
    que O MERCADO diz X. A segunda é mais forte, e é a única que
    sobrevive à suspeita de que os dados foram escolhidos.

  ⛔ O QUE ISTO NÃO REPRODUZ
    O registro de sinais (os 2.965 do Artigo 1). Aquilo é log de
    execução de um sistema privado e não existe em API pública.
    Todas as OUTRAS medições do livro dispensam esse log.

  INSTALAÇÃO
    pip install ccxt

  USO
    python coletar_publico.py --saida publico.db
    python coletar_publico.py --saida publico.db --dias 30 \
           --corretoras binance,bybit,okx

  Depois:
    python ../instrumentos/cfm_tools_liquidez.py --db publico.db --dias 7

  Licença: MIT
════════════════════════════════════════════════════════════════════
"""

import argparse
import os
import sqlite3
import sys
import time

# ⚠ A janela do livro. Mudar isto muda o que se está replicando —
#   e é legítimo mudar, desde que se declare.
JANELA_DO_LIVRO = "2026-04-04 a 2026-08-03"

CORRETORAS = ["binance", "bybit", "okx", "bitget"]

# os 26 do livro que existem nas quatro praças acima
SIMBOLOS = ["BTC", "ETH", "SOL", "BNB", "XRP", "LINK", "AVAX", "DOGE",
            "ADA", "DOT", "LTC", "TRX", "NEAR", "APT", "ARB", "OP"]

ESQUEMA = """
CREATE TABLE IF NOT EXISTS cycles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL, symbol TEXT, avg_price REAL, avg_atr REAL);
CREATE TABLE IF NOT EXISTS epocas (
  ts REAL PRIMARY KEY, hash TEXT, motivo TEXT, detalhe TEXT);
CREATE TABLE IF NOT EXISTS exchange_data (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cycle_id INT, ts REAL, symbol TEXT, exchange TEXT, price REAL,
  funding REAL, ok INT DEFAULT 1);
CREATE TABLE IF NOT EXISTS funding_liquidado (
  exchange TEXT, symbol TEXT, funding_ts INT, taxa REAL,
  intervalo_h REAL, coletado_ts REAL,
  PRIMARY KEY (exchange, symbol, funding_ts));
CREATE INDEX IF NOT EXISTS ix_cy  ON cycles(ts, symbol);
CREATE INDEX IF NOT EXISTS ix_ed  ON exchange_data(ts, symbol, exchange);
"""


def abrir(caminho):
    c = sqlite3.connect(caminho)
    c.executescript(ESQUEMA)
    return c


def coletar(ex, sym, desde_ms, tf="15m"):
    """OHLCV paginado. Devolve [(ts_s, close), ...]."""
    saida, cursor = [], desde_ms
    par = f"{sym}/USDT:USDT"
    while True:
        try:
            velas = ex.fetch_ohlcv(par, tf, since=cursor, limit=1000)
        except Exception as e:
            print(f"     ⚠ {ex.id} {sym}: {type(e).__name__} — {e}"[:110])
            return saida
        if not velas:
            break
        for v in velas:
            saida.append((v[0] / 1000.0, float(v[4])))
        novo = velas[-1][0] + 1
        if novo <= cursor:
            break
        cursor = novo
        time.sleep(getattr(ex, "rateLimit", 200) / 1000.0)
        if velas[-1][0] > time.time() * 1000:
            break
    return saida


def coletar_funding(ex, sym, desde_ms):
    par = f"{sym}/USDT:USDT"
    saida, cursor = [], desde_ms
    while True:
        try:
            h = ex.fetch_funding_rate_history(par, since=cursor, limit=1000)
        except Exception as e:
            print(f"     ⚠ funding {ex.id} {sym}: {type(e).__name__}"[:110])
            return saida
        if not h:
            break
        for r in h:
            saida.append((int(r["timestamp"] / 1000), float(r["fundingRate"])))
        novo = h[-1]["timestamp"] + 1
        if novo <= cursor:
            break
        cursor = novo
        time.sleep(getattr(ex, "rateLimit", 200) / 1000.0)
    return saida


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", default="publico.db")
    ap.add_argument("--dias", type=float, default=120.0)
    ap.add_argument("--corretoras", default=",".join(CORRETORAS))
    ap.add_argument("--simbolos", default=",".join(SIMBOLOS))
    ap.add_argument("--sem-funding", action="store_true")
    a = ap.parse_args()

    try:
        import ccxt
    except ImportError:
        print("⛔ falta a biblioteca ccxt.  →  pip install ccxt")
        return 1

    print("═" * 68)
    print("  COLETA PÚBLICA — replicação independente")
    print("═" * 68)
    print(f"  janela do livro : {JANELA_DO_LIVRO}")
    print(f"  janela desta    : últimos {a.dias:g} dias")
    print("""
  ⚠ ATENÇÃO ÀS DUAS JANELAS ACIMA.
    Se elas não coincidem, um resultado diferente do livro NÃO é
    contradição — é outro período. Para contradizer, é preciso
    medir o mesmo intervalo.
""")

    if os.path.exists(a.saida):
        print(f"⛔ {a.saida} já existe. Apague ou escolha outro nome.")
        return 1

    con = abrir(a.saida)
    desde = int((time.time() - a.dias * 86400) * 1000)
    exs = [e.strip() for e in a.corretoras.split(",") if e.strip()]
    syms = [s.strip().upper() for s in a.simbolos.split(",") if s.strip()]

    total_px = total_fd = 0
    for nome in exs:
        if not hasattr(ccxt, nome):
            print(f"  ⛔ ccxt não conhece '{nome}' — pulando")
            continue
        ex = getattr(ccxt, nome)({"enableRateLimit": True,
                                  "options": {"defaultType": "swap"}})
        print(f"\n  ── {nome}")
        for sym in syms:
            velas = coletar(ex, sym, desde)
            if velas:
                con.executemany(
                    "INSERT INTO exchange_data(ts,symbol,exchange,price,ok)"
                    " VALUES(?,?,?,?,1)",
                    [(ts, sym, nome, px) for ts, px in velas])
                total_px += len(velas)
            n_f = 0
            if not a.sem_funding:
                fd = coletar_funding(ex, sym, desde)
                if fd:
                    con.executemany(
                        "INSERT OR IGNORE INTO funding_liquidado"
                        "(exchange,symbol,funding_ts,taxa,coletado_ts)"
                        " VALUES(?,?,?,?,?)",
                        [(nome, sym, ts, tx * 100.0, time.time())
                         for ts, tx in fd])
                    n_f = len(fd)
                    total_fd += n_f
            con.commit()
            print(f"     {sym:<6} {len(velas):>7,} preços · {n_f:>5,} funding")

    # ⚑ cycles: os instrumentos que leem série única usam esta tabela.
    #   Preenchemos com a MEDIANA entre praças — não a média, para não
    #   deixar uma praça travada puxar o valor (ver Artigo 7).
    print("\n  ── consolidando cycles (mediana entre praças)")
    con.execute("""
        INSERT INTO cycles(ts, symbol, avg_price)
        SELECT ts, symbol, AVG(price) FROM (
            SELECT ts, symbol, price,
                   ROW_NUMBER() OVER (PARTITION BY ts,symbol ORDER BY price) rn,
                   COUNT(*)    OVER (PARTITION BY ts,symbol) n
            FROM exchange_data WHERE ok=1)
        WHERE rn IN ((n+1)/2, (n+2)/2)
        GROUP BY ts, symbol""")
    con.commit()
    n_cy = con.execute("SELECT COUNT(*) FROM cycles").fetchone()[0]

    print("\n" + "═" * 68)
    print(f"  {a.saida}")
    print(f"  {total_px:,} preços · {total_fd:,} funding · {n_cy:,} ciclos")
    print("""
  PRÓXIMO PASSO

     python ../instrumentos/cfm_tools_liquidez.py --db {db} --dias 7
     python ../instrumentos/cfm_tools_funding_carry.py --db {db}

  ⚑ Antes de comparar com o livro, rode a calibração. Um instrumento
    que não foi verificado contra verdade conhecida não sustenta nem
    concordância nem discordância.
""".replace("{db}", a.saida))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
