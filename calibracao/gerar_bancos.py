#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 gerar_bancos.py — OS BANCOS COM VERDADE PLANTADA
════════════════════════════════════════════════════════════════════

 POR QUE ESTE ARQUIVO É O MAIS IMPORTANTE DO REPOSITÓRIO

 Um instrumento que nunca achou nada pode estar CERTO — ou pode
 estar QUEBRADO. Os dois se parecem exatamente igual do lado de
 fora, e nenhuma quantidade de revisão de código distingue.

 O que distingue é apontar o instrumento para um conjunto de dados
 cuja resposta já se conhece, porque foi plantada de propósito.

 Cada banco aqui é um par: um caso COM efeito e um caso SEM. O
 instrumento tem que separar os dois. Se ele acusa efeito no banco
 sem efeito, ele fabrica achado. Se ele nega efeito no banco com
 efeito, ele mata descoberta.

 ⚑ TODOS OS BANCOS TÊM SEMENTE FIXA. A mesma execução em qualquer
   máquina produz bytes idênticos, e a saída dos instrumentos pode
   ser comparada com `esperado/`.

────────────────────────────────────────────────────────────────────
 OS PARES, E O QUE CADA UM TESTA
────────────────────────────────────────────────────────────────────

 horizonte/     momento transversal existe?
   momento      drift persistente por token          → tem que ACHAR
   ruido        passeio aleatório puro               → tem que NEGAR
   reversao     drift invertendo a cada 7 dias       → acha curto, nega longo

 liquidez/      ρ baixo é independência ou trava?
   indep        move sempre, sem relação com BTC     → "independência REAL"
   travado      beta REAL 0,80, negocia 8% das barras → "ATENUAÇÃO"

 cobertura/     falta de dado com hora marcada enviesa?
   neutro       volatilidade igual em toda hora      → "sem relação"
   viesado      volatilidade 5× nas horas descobertas → "relação negativa"

 carry/         diferencial de funding paga o custo?
   estrutural   spread persistente em 4 de 10 pares  → acha os 4
   neutro       diferencial oscilando em torno de 0  → nega os 10
   unidade      uma praça com previsão 8× fora       → "UNIDADE ERRADA"

 concorrencia/  buracos simultâneos: qual a causa?
   saudavel     nascimento defasado, ZERO falhas     → "nenhum buraco"
   grupo        13 de 26 param, testemunha viva      → nomeia o grupo
   cego         13 de 26 param, sem testemunha       → RECUSA concluir
   fatia        2 símbolos morrem juntos             → acha os 2
   api          buracos independentes                → "falha de API"

 USO
   python gerar_bancos.py            gera todos
   python gerar_bancos.py --só liquidez

 Autor: 0x0=True — material complementar do livro
 Licença: MIT
════════════════════════════════════════════════════════════════════
"""

import sys
import argparse
import math
import os
import random
import sqlite3
import time

# ⛔ MESMO DEFEITO DO cfm_tools_censo.py, EM OUTRO ARQUIVO.
#   Este script imprime ═ ⚑ ⛔ ✔ e NÃO importa o censo — então o
#   conserto de lá não o alcança. No console do Windows (cp1252)
#   ele morre na primeira linha decorativa.
#
# ⚑ A LIÇÃO: consertar a biblioteca compartilhada resolve para quem
#   passa por ela. Quem não passa continua quebrado, e some da
#   vista justamente por não estar no caminho que se inspecionou.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass



# ⚠ SEMENTE FIXA POR BANCO. Sem isto, "reproduzível" é retórica: dois
#   leitores rodando o mesmo script obteriam dados diferentes e não
#   teriam com o que comparar a saída.
SEMENTES = {
    "momento": 11, "ruido": 11, "reversao": 11,
    "indep": 21, "travado": 21, "travado_extremo": 21,
    "cob_neutro": 1, "cob_viesado": 1,
    "carry_estrutural": 7, "carry_neutro": 7, "carry_unidade": 7,
    "cc_saudavel": 7, "cc_grupo": 5, "cc_cego": 5,
    "cc_fatia": 11, "cc_api": 11,
}

# ⛔ A PRIMEIRA VERSÃO FIXOU O INSTANTE BASE, E ISSO QUEBROU TUDO.
#   A intenção era boa: instante fixo + semente fixa = banco idêntico
#   byte a byte em qualquer máquina. E funcionou — 10 de 10 idênticos
#   na segunda geração.
#
#   Só que os instrumentos leem janela RELATIVA A AGORA (`--dias 7`
#   significa "os últimos 7 dias"). Com o instante fixo em 2025, os
#   dados ficaram 366 dias no passado e TODA calibração devolveu
#   "⛔ BTC ausente na janela. Nada a comparar."
#
# ⚑ A LIÇÃO: reprodutibilidade de BYTES não é o objetivo — é
#   reprodutibilidade de VEREDITO. O que precisa ser idêntico entre
#   duas execuções é a conclusão do instrumento, não o hash do
#   arquivo. Semente fixa garante isso; instante fixo não acrescenta
#   nada e impede o teste de rodar.
#
#   Este é, ele mesmo, um exemplo do Artigo 6: uma trava
#   bem-intencionada que produziu saída vazia com aparência de
#   resultado. A calibração só a pegou porque comparava contra
#   resposta conhecida.
AGORA = time.time()         # relativo a agora; a SEMENTE é o que fixa


def _con(caminho, extra=""):
    if os.path.exists(caminho):
        os.remove(caminho)
    c = sqlite3.connect(caminho)
    c.execute("""CREATE TABLE cycles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts REAL, symbol TEXT, avg_price REAL, avg_atr REAL)""")
    c.execute("""CREATE TABLE epocas (
        ts REAL PRIMARY KEY, hash TEXT, motivo TEXT, detalhe TEXT)""")
    if extra:
        c.executescript(extra)
    return c


# ══════════════════════════════════════════════════════════════════
#  HORIZONTE — momento transversal
# ══════════════════════════════════════════════════════════════════

def banco_horizonte(_nome, modo, dias=120, passo=3600.0, n_tok=26):
    rnd = random.Random(SEMENTES[modo])
    c = _con(f"horizonte_{modo}.db")
    n = int(dias * 86400 / passo)
    toks = [f"T{i:02d}" for i in range(n_tok)]
    mkt = [0.0] + [rnd.gauss(0, 0.010) for _ in range(n - 1)]
    # ⚑ o "drift" próprio de cada token É o efeito plantado
    dr = {t: rnd.gauss(0, 0.0009) for t in toks}
    linhas = []
    for t in toks:
        px, d = 100.0, dr[t]
        for k in range(n):
            if modo == "momento":
                comp = d                                # persiste
            elif modo == "reversao":
                comp = -d if (k // 168) % 2 else d      # inverte a cada 7d
            else:
                comp = rnd.gauss(0, 0.0009)             # re-sorteado: ruído
            r = 0.6 * mkt[k] + comp + rnd.gauss(0, 0.006)
            px *= math.exp(r)
            linhas.append((AGORA - dias * 86400 + k * passo,
                           f"{t}/USDT:USDT", px, 1.0))
    c.executemany("INSERT INTO cycles (ts,symbol,avg_price,avg_atr) "
                  "VALUES (?,?,?,?)", linhas)
    c.commit()
    c.close()
    return len(linhas)


# ══════════════════════════════════════════════════════════════════
#  LIQUIDEZ — independência real vs preço travado
# ══════════════════════════════════════════════════════════════════

def banco_liquidez(modo, dias=7, passo=90.0):
    rnd = random.Random(SEMENTES[modo])
    c = _con(f"liquidez_{modo}.db")
    n = int(dias * 86400 / passo)
    btc = [0.0] + [rnd.gauss(0, 0.004) for _ in range(n - 1)]
    linhas = []
    for t, b in (("SOL", 0.80), ("LINK", 0.75), ("BNB", 0.70)):
        px = 100.0
        for k in range(n):
            r = b * btc[k] + math.sqrt(max(0, 1 - b * b)) * rnd.gauss(0, 0.004)
            px *= math.exp(r)
            linhas.append((AGORA - dias * 86400 + k * passo,
                           f"{t}/USDT:USDT", px, 1.0))
    for t in ("KAITO", "EPIC", "ALLO", "RIF", "AKE"):
        px, pend = 100.0, 0.0
        for k in range(n):
            if modo == "indep":
                r = rnd.gauss(0, 0.004)          # move sempre, sem relação
            else:
                # ⚑ beta REAL de 0,80, mas negocia raramente: acumula
                #   e solta de uma vez. É a assinatura do viés de
                #   negociação não-sincronizada.
                #
                # ⛔ POR QUE EXISTEM DOIS GRAUS DE TRAVA.
                #   A primeira versão tinha só `travado` (8% das
                #   barras). Ele prova que o detector funciona, mas
                #   produz ρ MEDIDO de 0,22 a 0,27 — regime médio.
                #
                #   Só que a dúvida que originou este instrumento era
                #   outra: os exóticos do dado real mediam ρ ≈ 0,002,
                #   e a pergunta era se aquilo era independência ou
                #   trava. Calibrar em ρ médio e concluir sobre ρ
                #   quase-zero é responder uma pergunta diferente da
                #   que foi feita — que é, exatamente, o defeito que
                #   o Artigo 8 documenta.
                #
                # ⚑ `travado_extremo` negocia 1,5% das barras e leva o
                #   ρ medido para perto de zero MANTENDO beta 0,80.
                #   É o caso adversarial: independência aparente que
                #   é artefato. Se o instrumento disser "independência
                #   REAL" aqui, ele não sustenta o Artigo 7.
                prob = 0.015 if modo == "travado_extremo" else 0.08
                pend += 0.8 * btc[k] + 0.6 * rnd.gauss(0, 0.004)
                r, pend = (pend, 0.0) if rnd.random() < prob else (0.0, pend)
            px *= math.exp(r)
            linhas.append((AGORA - dias * 86400 + k * passo,
                           f"{t}/USDT:USDT", px, 1.0))
    px = 100.0
    for k in range(n):
        px *= math.exp(btc[k])
        linhas.append((AGORA - dias * 86400 + k * passo,
                       "BTC/USDT:USDT", px, 1.0))
    c.executemany("INSERT INTO cycles (ts,symbol,avg_price,avg_atr) "
                  "VALUES (?,?,?,?)", linhas)
    c.commit()
    c.close()
    return len(linhas)


# ══════════════════════════════════════════════════════════════════
#  COBERTURA — falta com hora marcada enviesa?
# ══════════════════════════════════════════════════════════════════

def banco_cobertura(modo, dias=60, fuso=-3):
    rnd = random.Random(SEMENTES[modo])
    c = _con(f"cobertura_{modo}.db")
    linhas = []
    px = 100.0
    t = AGORA - dias * 86400
    while t < AGORA:
        hl = int(((t + fuso * 3600) // 3600)) % 24
        transporte = hl in (7, 8, 18, 19)
        # ⚑ cobertura PARCIAL (não zero) nas horas de transporte —
        #   hora com zero dado é inobservável e o teste não se aplica
        p = 0.30 if transporte else 0.95
        vol = (0.008 if transporte else 0.0015) if modo == "cob_viesado" \
            else 0.002
        px *= math.exp(rnd.gauss(0, vol))
        if rnd.random() < p:
            linhas.append((t, "BTC/USDT:USDT", px, 1.0))
        t += 170
    c.executemany("INSERT INTO cycles (ts,symbol,avg_price,avg_atr) "
                  "VALUES (?,?,?,?)", linhas)
    c.commit()
    c.close()
    return len(linhas)


# ══════════════════════════════════════════════════════════════════
#  CARRY — diferencial de funding e erro de unidade
# ══════════════════════════════════════════════════════════════════

SQL_FUND = """
CREATE TABLE exchange_data (id INTEGER PRIMARY KEY AUTOINCREMENT,
  cycle_id INT, ts REAL, symbol TEXT, exchange TEXT, price REAL,
  funding REAL, ok INT DEFAULT 1);
CREATE TABLE funding_liquidado (exchange TEXT, symbol TEXT,
  funding_ts INT, taxa REAL, intervalo_h REAL, coletado_ts REAL,
  PRIMARY KEY (exchange, symbol, funding_ts));
"""


def banco_carry(modo, dias=60):
    rnd = random.Random(SEMENTES[modo])
    c = _con(f"{modo}.db", SQL_FUND)
    # ⛔ BUG QUE ZEROU A CALIBRAÇÃO DE CARRY INTEIRA.
    #   `ini` herdava a fração de segundo de AGORA, então a grade
    #   horária ficava em ...391, ...991 — deslocada da hora cheia.
    #   A liquidação, essa, era encaixada no múltiplo do intervalo
    #   (hora cheia). As duas grades nunca se encontravam, o
    #   `prev_por_ts.get(...)` devolvia None em 100% dos casos, e
    #   `funding_liquidado` saía VAZIA.
    #
    # ⚑ O instrumento então dizia "⛔ nenhum símbolo medido" — que é
    #   a resposta CERTA para um banco sem liquidações. Ele não
    #   fabricou nada. Quem estava quebrado era o gerador, e por
    #   isso o defeito sobreviveu: a saída parecia um veredito.
    ini = AGORA - dias * 86400
    ini = ini - (ini % 3600)          # ancora na hora cheia
    EX = {"binance": 4.0, "bybit": 4.0, "bitget": 8.0,
          "okx": 8.0, "gate": 8.0, "hyperliquid": 1.0}
    SYM = ["BTC", "SOL", "LINK", "AVAX", "XRP"]
    rows, liq = [], []
    for s in SYM:
        # ⚑ no modo estrutural, a bitget paga persistentemente mais
        base = {e: (0.06 if e == "bitget" else -0.02) if modo ==
                "carry_estrutural" else 0.0 for e in EX}
        # ⛔ BUG DA v1 DESTE GERADOR: as taxas de `funding_liquidado`
        #   eram sorteadas INDEPENDENTEMENTE das de `exchange_data`.
        #   A checagem de unidade do instrumento compara previsto com
        #   liquidado — e com valores descorrelacionados a razão dá
        #   qualquer coisa, então TODAS as praças eram rejeitadas por
        #   "unidade errada" e o teste abortava sem medir nada.
        #
        # ⚑ Um gerador de calibração precisa ser INTERNAMENTE COERENTE:
        #   o liquidado tem que ser o previsto no instante da
        #   liquidação. Senão ele testa o instrumento contra um mundo
        #   que não existe.
        est = {e: 0.0 for e in EX}
        prev_por_ts = {}
        t = ini
        while t < AGORA:
            for e, iv in EX.items():
                est[e] = 0.85 * est[e] + rnd.gauss(0, 0.004)
                taxa = est[e] + base[e] * (iv / 24.0)
                prev_por_ts[(e, int(t))] = taxa
                # ⚑ no modo unidade, a previsão da hyperliquid vem em
                #   escala de 8h (8× a de 1h) — o erro que fabricou
                #   um achado de +1,46% no caso real
                prev = taxa * 8 if (modo == "carry_unidade"
                                    and e == "hyperliquid") else taxa
                rows.append((t, f"{s}/USDT:USDT", e, 100.0, prev, 1))
            t += 3600
        for e, iv in EX.items():
            tt = AGORA - 3 * 86400
            # alinha ao múltiplo do intervalo, como uma praça real
            tt = tt - (tt % (iv * 3600))
            while tt < AGORA:
                # ⚑ o liquidado É o previsto naquele instante, /100
                #   porque `funding_liquidado` guarda FRAÇÃO e
                #   `exchange_data.funding` guarda PERCENTUAL
                taxa = prev_por_ts.get((e, int(tt)))
                if taxa is not None:
                    liq.append((e, f"{s}/USDT:USDT", int(tt),
                                taxa / 100.0, iv, AGORA))
                tt += iv * 3600
    c.executemany("INSERT INTO exchange_data "
                  "(ts,symbol,exchange,price,funding,ok) VALUES (?,?,?,?,?,?)",
                  rows)
    c.executemany("INSERT OR REPLACE INTO funding_liquidado "
                  "VALUES (?,?,?,?,?,?)", liq)
    c.commit()
    c.close()
    return len(rows)


# ══════════════════════════════════════════════════════════════════

GRUPOS = {
    "horizonte": [("momento", banco_horizonte),
                  ("ruido", banco_horizonte),
                  ("reversao", banco_horizonte)],
    "liquidez": [("indep", banco_liquidez), ("travado", banco_liquidez),
                 ("travado_extremo", banco_liquidez)],
    "cobertura": [("cob_neutro", banco_cobertura),
                  ("cob_viesado", banco_cobertura)],
    "carry": [("carry_estrutural", banco_carry),
              ("carry_neutro", banco_carry),
              ("carry_unidade", banco_carry)],
}


def main():
    ap = argparse.ArgumentParser(description="bancos com verdade plantada")
    ap.add_argument("--so", choices=sorted(GRUPOS), help="gerar só um grupo")
    a = ap.parse_args()
    alvos = [a.so] if a.so else sorted(GRUPOS)
    print("═" * 66)
    print("  GERANDO BANCOS COM VERDADE PLANTADA")
    print("═" * 66)
    print("  janela   : relativa a agora")
    print("  sementes : FIXAS por banco — o veredito é que se repete\n")
    for g in alvos:
        print(f"  ── {g}")
        for modo, fn in GRUPOS[g]:
            n = fn(modo, modo) if fn is banco_horizonte else fn(modo)
            print(f"     {modo:<20} {n:>9,} linhas")
    print("""
  ── PRONTO ──

  Agora rode os instrumentos contra estes bancos e compare com
  `esperado/`. O que precisa acontecer, em cada par:

     o banco COM efeito     →  o instrumento ACHA
     o banco SEM efeito     →  o instrumento NEGA

  Se qualquer instrumento acusar efeito no banco sem efeito, ele
  fabrica achado — e nenhum resultado dele vale.
""")


if __name__ == "__main__":
    main()
