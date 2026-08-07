#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 CFM FAROL v8 — CENSO DE EXCURSÃO (Fase 1)
════════════════════════════════════════════════════════════════════

 A PERGUNTA
   "O mercado OFERECE um movimento que paga o pedágio?"

   Esta é a pergunta do TERRENO (Q1 do CFM_v8_NORTE.md). Ela vem ANTES
   da pergunta do MOTOR. Aqui não há score, não há confluência, não há
   Alpha BTC, não há ls_ratio. Só preço.

   TODA entrada aqui é ALEATÓRIA — pontos amostrados no tempo, sem
   sinal nenhum. Isso é de propósito: o resultado deste censo é a
   HIPÓTESE NULA da v8. Qualquer coisa que o Motor produzir depois
   (Fase 4) tem que BATER estes números na mesma geometria, senão o
   Motor não descobriu nada — só pegou carona no terreno.

 O QUE MEDE

   1. MAPA DE EXCURSÃO — para cada ponto de entrada e cada horizonte:
        MFE = máxima excursão favorável   (o quanto andou a favor)
        MAE = máxima excursão adversa     (o quanto andou contra)
      Reportado em % e em múltiplos de ATR, por distribuição
      (p10/p50/p90) — nunca só a média (R4 do NORTE).

   2. GRADE DE GEOMETRIAS — simulação de barreiras PATH-DEPENDENT:
      para cada par (TP, SL) em múltiplos de ATR e cada horizonte,
      quem foi tocado PRIMEIRO. MFE/MAE sozinhos não respondem isso —
      um trade que subiu 3% depois de cair 1% pode ter estopado antes.

   3. EXPECTÂNCIA EM R, LÍQUIDA:
        R = distância do stop
        custo_R = custo_roundtrip% ÷ SL%
        expectância_líquida = média(payoff_R) − custo_R

      A GRADE FOI RECALIBRADA com o ATR real do banco (mediana 0,31%
      do preço). Com maker 0,07% round-trip:
          SL  1× ATR = 0,31% → custo 0,226 R   ⛔
          SL  3× ATR = 0,93% → custo 0,075 R   ~
          SL  8× ATR = 2,48% → custo 0,028 R   ✔
      Por isso a grade vai até 12× ATR: abaixo de ~5× ATR o pedágio
      come o trade antes de o mercado ter chance.

 REGRAS OBEDECIDAS (CFM_v8_NORTE.md §5 e §6)
   T1 · SQL nomeia explicitamente cada coluna. Nenhuma coluna de SINAL
        é lida. Confira você mesmo na função carregar_serie().
   T2 · Todo resultado sai partido em pré-fix / pós-fix. Nunca somados.
   R4 · Distribuição, não média.
   R5 · Critério de morte impresso ANTES dos resultados.

 SOMENTE LEITURA. Não escreve no banco. Gera relatório .txt + .csv.

 USO
   python cfm_v8_censo.py
   python cfm_v8_censo.py --passo-min 15        # entradas mais densas
   python cfm_v8_censo.py --custo taker
   python cfm_v8_censo.py --simbolo SOL/USDT    # um token só
   python cfm_v8_censo.py --autoteste           # valida o instrumento

 ⚠ RODE --autoteste PRIMEIRO. Ele mede um passeio aleatório puro, onde
   a resposta é conhecida (expectância bruta ≈ 0, líquida ≈ −custo).
   Se o instrumento errar aí, erra em tudo. (R6)

 Autor: o Autor, em colaboração com IA — 24/07/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import calendar
import csv
import math
import os
import random
import sqlite3
import sys
import time
from datetime import datetime, timezone

DIVISOR_PADRAO = "2026-07-18 21:45:00"

# Grade recalibrada com o ATR real (mediana 0,31% do preço)
TP_MULTS = [2, 3, 5, 8, 12, 20]        # alvo, em múltiplos de ATR
SL_MULTS = [2, 3, 5, 8, 12]            # stop, em múltiplos de ATR
HORIZONTES_H = [1, 4, 12, 24, 72]      # horas

CUSTOS = {"maker": 0.0007, "taker": 0.0013}   # round-trip, fração

GAP_MAX_S = 3600          # buraco >1h invalida a janela
LINHA = "─" * 70
LINHA2 = "═" * 70


# ───────────────────────────────────────────────────────────────────
# INFRA
# ───────────────────────────────────────────────────────────────────

# ⛔ NO WINDOWS, `print("⛔")` LEVANTA UnicodeEncodeError.
#   O console usa a página de código ANSI (cp1252 no Brasil), que
#   não tem ⛔ ✔ ⚠ ⚑ φ ρ Δ — e os relatórios inteiros são feitos
#   desses símbolos. Pior: quando a saída é CAPTURADA por outro
#   programa, o Python nem tenta o console, cai direto no cp1252.
#
# ⚑ Por isso o conserto é aqui e não em cada instrumento: todos
#   passam por este `p`. `errors="replace"` garante que nenhum
#   caractere exótico futuro derrube uma medição — a linha sai com
#   um "?" no lugar, e a medição continua.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


class Relatorio:
    def __init__(self, caminho=None):
        self.buf, self.caminho = [], caminho

    def p(self, txt=""):
        print(txt)
        self.buf.append(txt)

    def salvar(self):
        if not self.caminho:
            return
        try:
            with open(self.caminho, "w", encoding="utf-8") as f:
                f.write("\n".join(self.buf) + "\n")
            print(f"\n[ok] Relatório salvo em: {self.caminho}")
        except Exception as e:
            print(f"\n[aviso] não salvei o relatório: {e}")


def achar_db(cli_db):
    if cli_db:
        return cli_db
    try:
        sys.path.insert(0, os.getcwd())
        from cfm_config import DB_PATH  # type: ignore
        return str(DB_PATH)
    except Exception:
        pass
    for t in (os.path.join("db", "cfm_data.db"),
              os.path.join("..", "db", "cfm_data.db"), "cfm_data.db"):
        if os.path.exists(t):
            return os.path.abspath(t)
    return None


def conectar_ro(caminho):
    uri = f"file:{caminho.replace('?', '%3f').replace('#', '%23')}?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=60)
        con.execute("SELECT 1").fetchone()
        return con
    except sqlite3.OperationalError as e:
        print(f"\n[ERRO] não abri o banco em modo leitura: {e}")
        sys.exit(1)


def mediana(xs):
    if not xs:
        return None
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def pct(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def erro_padrao(xs):
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    return math.sqrt(var / n)


# ───────────────────────────────────────────────────────────────────
# CARGA — T1: cada coluna nomeada, nenhuma coluna de SINAL
# ───────────────────────────────────────────────────────────────────

def carregar_serie(con, simbolo):
    """
    ⚠ TRAVA T1 — esta é a ÚNICA query que lê o banco neste script.
    Colunas lidas: ts, avg_price, avg_atr.  Nada mais.
    Nenhuma coluna de SINAL (ls_*, score, confluência, btc_score,
    verdict, cat_*) é tocada. Confira a olho nu; é para isso que ela
    está escrita assim, explícita, em vez de SELECT *.
    """
    q = ("SELECT ts, avg_price, avg_atr "
         "FROM cycles "
         "WHERE symbol = ? "
         "  AND ts IS NOT NULL "
         "  AND avg_price IS NOT NULL AND avg_price > 0 "
         "  AND avg_atr   IS NOT NULL AND avg_atr   > 0 "
         "ORDER BY ts")
    ts, px, atr = [], [], []
    for a, b, c in con.execute(q, (simbolo,)):
        ts.append(float(a))
        px.append(float(b))
        atr.append(float(c))
    return ts, px, atr


def listar_simbolos(con):
    return [r[0] for r in con.execute(
        "SELECT DISTINCT symbol FROM cycles WHERE symbol IS NOT NULL "
        "ORDER BY symbol")]


# ───────────────────────────────────────────────────────────────────
# O MOTOR DO CENSO — uma caminhada para frente resolve tudo
# ───────────────────────────────────────────────────────────────────

def caminhar(ts, px, i0, atr_rel, mults_ord, horizontes_s, h_max_s):
    """
    A partir da barra i0, caminha para frente UMA vez e devolve:

      · primeiro instante em que o preço cruzou cada nível ACIMA
      · primeiro instante em que cruzou cada nível ABAIXO
      · MFE/MAE em cada horizonte
      · retorno final em cada horizonte (saída a mercado)

    Os níveis vêm ORDENADOS, então basta um ponteiro por direção —
    quando o preço cruza o nível k, cruzou todos os menores. Custo
    amortizado O(1) por barra, não O(níveis).

    Devolve None se a janela tiver buraco de coleta >GAP_MAX_S — uma
    janela furada é ficção, não dado.
    """
    n = len(ts)
    entrada = px[i0]
    t0 = ts[i0]

    lv_up = [entrada * (1.0 + m * atr_rel) for m in mults_ord]
    lv_dn = [entrada * (1.0 - m * atr_rel) for m in mults_ord]
    t_up = [None] * len(mults_ord)
    t_dn = [None] * len(mults_ord)
    # PREÇO REAL no rompimento — não o nível nominal. Ver nota em
    # resolver_celula(): supor preenchimento exato no stop é a mentira
    # mais comum de backtest, e infla a expectância.
    p_up = [None] * len(mults_ord)
    p_dn = [None] * len(mults_ord)
    k_up = k_dn = 0

    mfe = mae = 0.0
    r_ult = 0.0                   # retorno da última barra DENTRO da janela
    snap = {}                     # horizonte_s -> (mfe, mae, ret_final)
    ih = 0
    prev_t = t0
    j = i0

    while j + 1 < n:
        j += 1
        if ts[j] - prev_t > GAP_MAX_S:
            # BURACO DE COLETA. Versão anterior: `return None` — descartava
            # a entrada INTEIRA. Isso destruiu o primeiro censo real: um
            # furo na hora 50 apagava também as medições de 1h e 4h, que
            # estavam perfeitas. Sobraram 491 entradas de ~24.700, e as
            # sobreviventes eram justamente os trechos sem furo — amostra
            # ENVIESADA, não pequena. Agora: TRUNCA. Fica valendo tudo que
            # fechou ANTES do furo; os horizontes mais longos simplesmente
            # não existem para esta entrada.
            break
        prev_t = ts[j]
        dt = ts[j] - t0

        # Fecha os horizontes que ESTA barra já ultrapassou, com o estado
        # das barras ANTERIORES. A barra em dt > H está fora da janela H —
        # incluí-la seria espiar o futuro (look-ahead de uma barra).
        while ih < len(horizontes_s) and dt > horizontes_s[ih]:
            snap[horizontes_s[ih]] = (mfe, mae, r_ult)
            ih += 1
        if ih >= len(horizontes_s):
            break                 # todos os horizontes fechados

        p = px[j]
        r = (p - entrada) / entrada
        r_ult = r
        if r > mfe:
            mfe = r
        if r < mae:
            mae = r

        while k_up < len(mults_ord) and p >= lv_up[k_up]:
            t_up[k_up] = dt
            p_up[k_up] = p            # preço REAL, com o rompimento
            k_up += 1
        while k_dn < len(mults_ord) and p <= lv_dn[k_dn]:
            t_dn[k_dn] = dt
            p_dn[k_dn] = p
            k_dn += 1

    # Horizontes que a série nunca alcançou NÃO são inventados —
    # ficam de fora, e a célula correspondente perde essa entrada.
    if not snap:
        return None
    return {"t_up": t_up, "t_dn": t_dn, "p_up": p_up, "p_dn": p_dn,
            "snap": snap, "entrada": entrada}


def resolver_celula(cam, idx_tp, idx_sl, horizonte_s, lado):
    """
    Dada uma caminhada, resolve a célula (TP, SL) no horizonte dado.
    Devolve (t_tp, t_sl, preco_do_stop) — ou None.

    DUAS HIPÓTESES CONSERVADORAS, ambas deliberadas:

    1. EMPATE NA MESMA BARRA CONTA COMO STOP. Dentro de uma barra não
       se sabe a ordem dos toques; supor o melhor é como backtest mente.

    2. O STOP PREENCHE NO PREÇO REAL DO ROMPIMENTO, não no nível
       nominal. Isto importa mais do que parece: o autoteste com
       martingala pura acusou +0,036 R de edge FANTASMA na célula
       TP=5/SL=3 justamente porque eu premiava −1,000 R quando a perda
       real tinha sido −1,1 R. Como o stop é tocado com mais frequência
       que o alvo em geometrias TP>SL, esse arredondamento a favor
       viraria "edge" — num passeio aleatório, onde edge não existe.
       O alvo (TP) continua no nível nominal porque é ordem LIMITE:
       ali o preenchimento no preço é realista.
    """
    if horizonte_s not in cam["snap"]:
        return None
    if lado == "LONG":
        t_tp, t_sl = cam["t_up"][idx_tp], cam["t_dn"][idx_sl]
        p_sl = cam["p_dn"][idx_sl]
    else:
        t_tp, t_sl = cam["t_dn"][idx_tp], cam["t_up"][idx_sl]
        p_sl = cam["p_up"][idx_sl]

    # só conta toque dentro do horizonte
    if t_tp is not None and t_tp > horizonte_s:
        t_tp = None
    if t_sl is not None and t_sl > horizonte_s:
        t_sl, p_sl = None, None
    return (t_tp, t_sl, p_sl)


# ───────────────────────────────────────────────────────────────────
# EXECUÇÃO DO CENSO
# ───────────────────────────────────────────────────────────────────

def censo_simbolo(ts, px, atr, div, passo_s, mults_ord, horizontes_s,
                  progresso=None):
    """
    Varre a série amostrando entradas a cada passo_s segundos.
    Devolve lista de registros crus — um por entrada aproveitada.
    """
    h_max_s = max(horizontes_s)
    regs = []
    n = len(ts)
    if n < 20:
        return regs

    prox = ts[0]
    for i in range(n):
        if ts[i] < prox:
            continue
        prox = ts[i] + passo_s
        # Basta caber o MENOR horizonte. Exigir o maior (72h) descartava
        # todas as entradas dos últimos 3 dias — que é exatamente onde
        # mora a amostra pós-fix. Foi por isso que o primeiro censo real
        # devolveu PÓS = 0 em todos os 13 tokens.
        if ts[i] + horizontes_s[0] > ts[-1]:
            break
        atr_rel = atr[i] / px[i]
        if not (0.0001 < atr_rel < 0.20):
            continue                     # ATR implausível → fora
        cam = caminhar(ts, px, i, atr_rel, mults_ord, horizontes_s, h_max_s)
        if cam is None:
            continue
        regs.append({
            "ts": ts[i], "epoca": "pos" if ts[i] >= div else "pre",
            "atr_rel": atr_rel, "cam": cam,
        })
        if progresso and len(regs) % 500 == 0:
            progresso(len(regs))
    return regs


def agregar_grade(regs, mults_ord, horizontes_s, custo_frac, passo_s=1800,
                  n_simbolos=1):
    """
    Para cada (lado, horizonte, TP, SL): expectância bruta em R,
    custo em R, expectância líquida, win rate, N.

    ⚠ CORREÇÃO DE SOBREPOSIÇÃO — sem ela este censo mente com confiança.

    As entradas são amostradas a cada `passo_s` (30 min por padrão), mas
    cada janela dura `horizonte_s` (até 72h). Num horizonte de 24h com
    passo de 30 min, 48 janelas consecutivas cobrem quase o mesmo trecho
    de mercado — elas NÃO são 48 observações independentes, são ~1.

    Tratar N=928 como 928 amostras independentes encolhe o erro-padrão
    por um fator sqrt(48) ≈ 7 e transforma ruído em "achado estatístico".
    Foi exatamente o que aconteceu no teste sintético: 6 dias de dados
    produziram um "+0,199 R positivo além do ruído" que era só a semana
    ter caído.

    Aqui:  n_efetivo = N ÷ (horizonte ÷ passo)
           EP_corrigido = EP_ingênuo × sqrt(horizonte ÷ passo)

    RESSALVA que a correção NÃO cobre: os 13 tokens andam correlacionados
    (~0,8 entre si em cripto). O n_efetivo real é ainda menor que este.
    Ou seja, mesmo depois desta correção, o erro-padrão continua sendo um
    PISO otimista. Leia com essa margem.
    """
    idx = {m: k for k, m in enumerate(mults_ord)}
    out = {}
    for lado in ("LONG", "SHORT"):
        for H in horizontes_s:
            for tp in TP_MULTS:
                for sl in SL_MULTS:
                    payoffs, ganhos = [], 0
                    custos_R = []
                    for r in regs:
                        res = resolver_celula(r["cam"], idx[tp], idx[sl],
                                              H, lado)
                        if res is None:
                            continue
                        t_tp, t_sl, p_sl = res
                        snap = r["cam"]["snap"][H]
                        if t_sl is not None and (t_tp is None or t_sl <= t_tp):
                            # stop (empate = stop), preenchido no preço REAL
                            entrada = r["cam"]["entrada"]
                            dist = sl * r["atr_rel"]
                            if p_sl is not None and entrada > 0:
                                perda = ((p_sl - entrada) / entrada
                                         if lado == "LONG"
                                         else (entrada - p_sl) / entrada)
                                pay = perda / dist        # ≤ −1, com o gap
                            else:
                                pay = -1.0
                        elif t_tp is not None:
                            pay = float(tp) / float(sl)   # alvo
                            ganhos += 1
                        else:
                            ret = snap[2]
                            if lado == "SHORT":
                                ret = -ret
                            pay = ret / (sl * r["atr_rel"])
                            if pay > 0:
                                ganhos += 1
                        payoffs.append(pay)
                        custos_R.append(custo_frac / (sl * r["atr_rel"]))
                    if len(payoffs) < 20:
                        continue
                    bruto = sum(payoffs) / len(payoffs)
                    custo_R = sum(custos_R) / len(custos_R)

                    # correção de sobreposição (ver docstring)
                    fator = max(1.0, float(H) / float(passo_s))
                    ep_ing = erro_padrao(payoffs)
                    ep_corr = (ep_ing * math.sqrt(fator)) if ep_ing else None
                    n_eff = len(payoffs) / fator

                    out[(lado, H, tp, sl)] = {
                        "n": len(payoffs), "n_eff": n_eff,
                        "bruto": bruto, "custo": custo_R,
                        "liq": bruto - custo_R,
                        "wr": 100.0 * ganhos / len(payoffs),
                        "ep": ep_corr, "ep_ingenuo": ep_ing,
                    }
    return out


# ───────────────────────────────────────────────────────────────────
# AUTOTESTE — o instrumento antes da medição (R6)
# ───────────────────────────────────────────────────────────────────

def autoteste(rel, custo_frac):
    rel.p(LINHA2)
    rel.p(" AUTOTESTE DO INSTRUMENTO — antes de medir o mercado")
    rel.p(LINHA2)
    rel.p("""
  Meço um PASSEIO ALEATÓRIO PURO — série sem tendência nenhuma, gerada
  aqui mesmo. A resposta é conhecida por construção:

      expectância BRUTA  ≈  0      (não há edge num passeio aleatório)
      expectância LÍQUIDA ≈ −custo (o pedágio é a única coisa certa)

  Se o Censo devolver edge positivo aqui, ele tem viés e NADA do que
  ele disser sobre o mercado real vale. Este teste é o que separa
  "medir" de "achar padrão em ruído".""")

    random.seed(20260724)
    dt = 168.0                       # 2,8 min entre barras
    n = 400000
    ts = [i * dt for i in range(n)]
    px, p = [], 100.0
    sig = 0.0009
    # MARTINGALA VERDADEIRA: o termo −σ²/2 remove o drift geométrico de
    # exp(N(0,σ)). Sem ele a série sobe sozinha ~0,02% em 24h e o teste
    # perde o fio — e um censo que mede drift de verdade acusaria isso
    # como "edge", que é justamente o que não queremos deixar passar.
    ajuste = sig * sig / 2.0
    for _ in range(n):
        p *= math.exp(random.gauss(0, sig) - ajuste)
        px.append(p)
    atr = [x * 0.0031 for x in px]   # ATR = 0,31% do preço (o real)

    mults_ord = sorted(set(TP_MULTS + SL_MULTS))
    horizontes_s = [h * 3600 for h in (4, 24)]
    regs = censo_simbolo(ts, px, atr, div=0, passo_s=1800,
                         mults_ord=mults_ord, horizontes_s=horizontes_s)
    rel.p(f"\n  Série sintética: {n:,} barras · {n*dt/86400:.0f} dias · "
          f"{len(regs):,} entradas aproveitadas")

    grade = agregar_grade(regs, mults_ord, horizontes_s, custo_frac,
                          passo_s=1800)
    if not grade:
        rel.p("  [!] autoteste não produziu células — instrumento quebrado.")
        return False

    rel.p("""
  CRITÉRIO — e por que ele é UNILATERAL:

    Edge POSITIVO aqui = o instrumento fabrica lucro do nada. Fatal.
    Edge NEGATIVO aqui = o instrumento é pessimista. Aceitável, e
    esperado por construção: o stop preenche no preço REAL do
    rompimento (com o gap), enquanto o alvo preenche no nível nominal
    por ser ordem limite. Num passeio aleatório essa assimetria gera
    um desconto conhecido — maior no SHORT, porque em série geométrica
    o rompimento para cima estoura mais em % do que o para baixo.

    Reprovo só o lado positivo. E meço o desconto, para você ler os
    resultados de mercado como PISO, não como teto.""")

    rel.p(f"\n  {'LADO':<6}{'H':>4}{'TP':>4}{'SL':>4}{'N':>8}"
          f"{'BRUTO R':>10}{'CUSTO R':>10}{'LÍQUIDO R':>11}   VEREDITO")
    rel.p(f"  {'-'*6}{'-'*4}{'-'*4}{'-'*4}{'-'*8}{'-'*10}{'-'*10}"
          f"{'-'*11}   {'-'*8}")

    falhas, descontos = [], []
    for (lado, H, tp, sl), v in sorted(grade.items()):
        if (tp, sl) not in ((3, 3), (5, 5), (8, 8), (5, 3), (12, 8)):
            continue
        tol = max(3.5 * (v["ep"] or 0.02), 0.02)
        if v["bruto"] > tol:
            marca = "⛔ FABRICA EDGE"
            falhas.append((lado, H, tp, sl))
        elif v["bruto"] < -tol:
            marca = "~ conservador"
            descontos.append(v["bruto"])
        else:
            marca = "✔ ≈0"
        rel.p(f"  {lado:<6}{H//3600:>4}{tp:>4}{sl:>4}{v['n']:>8,}"
              f"{v['bruto']:>10.4f}{v['custo']:>10.4f}{v['liq']:>11.4f}"
              f"   {marca}")

    rel.p(f"\n  {LINHA}")
    if falhas:
        rel.p(f"  ⛔ AUTOTESTE FALHOU: {len(falhas)} célula(s) com edge")
        rel.p("     POSITIVO num passeio aleatório. O instrumento fabrica")
        rel.p("     lucro. NÃO usar os resultados de mercado.")
        for f in falhas:
            rel.p(f"       · {f}")
        return False

    rel.p("  ✔ AUTOTESTE PASSOU: nenhuma célula produziu edge positivo")
    rel.p("    num passeio aleatório. O instrumento não fabrica lucro.")
    if descontos:
        d = mediana(descontos)
        rel.p(f"\n    Desconto conservador medido: {d:+.4f} R (mediana das")
        rel.p("    células pessimistas), vindo do preenchimento realista do")
        rel.p("    stop. LEITURA: os números de mercado a seguir são PISO —")
        rel.p(f"    a expectância real tende a ser até ~{abs(d):.3f} R melhor.")
        rel.p("    Se mesmo assim nada ficar positivo, o veredito é sólido.")
        rel.p("    Se algo ficar positivo, é positivo de verdade.")
    return True


# ───────────────────────────────────────────────────────────────────
# RELATÓRIO
# ───────────────────────────────────────────────────────────────────

def mapa_excursao(rel, dados, horizontes_s):
    rel.p(f"\n{LINHA2}")
    rel.p(" 1. MAPA DE EXCURSÃO — o que o mercado ofereceu, de fato")
    rel.p(LINHA2)
    rel.p("""
  MFE = quanto o preço andou A FAVOR antes do horizonte acabar
  MAE = quanto andou CONTRA
  Ambos a partir de entradas ALEATÓRIAS. Em % do preço e em ATR.

  Leia a coluna p90 do MFE: é o teto realista do que dá para pedir.
  Se o p90 de um horizonte for menor que ~3× o custo (0,21% no maker),
  aquele horizonte não tem espaço para pagar geometria nenhuma.""")

    for epoca in ("pre", "pos"):
        regs = [r for r in dados if r["epoca"] == epoca]
        if len(regs) < 30:
            rel.p(f"\n  ► ÉPOCA {epoca.upper()}: amostra insuficiente "
                  f"({len(regs)}) — pulada.")
            continue
        rotulo = ("PRÉ-FIX (Motor cego — mas PREÇO é limpo, §5)"
                  if epoca == "pre" else "PÓS-FIX (Motor completo)")
        rel.p(f"\n  ► ÉPOCA {rotulo}   ·   {len(regs):,} entradas")
        rel.p(f"    {'HORIZ':>6}{'N':>8}"
              f"{'MFE p50':>10}{'MFE p90':>10}{'MFE p50':>10}{'MFE p90':>10}"
              f"{'MAE p50':>10}")
        rel.p(f"    {'':>6}{'':>8}{'(%)':>10}{'(%)':>10}"
              f"{'(ATR)':>10}{'(ATR)':>10}{'(%)':>10}")
        rel.p(f"    {'-'*6}{'-'*8}{'-'*10}{'-'*10}{'-'*10}{'-'*10}{'-'*10}")
        for H in horizontes_s:
            mfe_p, mae_p, mfe_a = [], [], []
            for r in regs:
                if H not in r["cam"]["snap"]:
                    continue
                f, a, _ = r["cam"]["snap"][H]
                mfe_p.append(100.0 * f)
                mae_p.append(100.0 * abs(a))
                mfe_a.append(f / r["atr_rel"])
            if len(mfe_p) < 20:
                continue
            rel.p(f"    {H//3600:>5}h{len(mfe_p):>8,}"
                  f"{mediana(mfe_p):>10.3f}{pct(mfe_p,0.9):>10.3f}"
                  f"{mediana(mfe_a):>10.2f}{pct(mfe_a,0.9):>10.2f}"
                  f"{mediana(mae_p):>10.3f}")


def tabela_grade(rel, grade, titulo, custo_nome, top=18):
    rel.p(f"\n  ► {titulo}")
    if not grade:
        rel.p("    (sem células com amostra suficiente)")
        return None
    ordenado = sorted(grade.items(), key=lambda x: -x[1]["liq"])
    rel.p(f"    {'LADO':<6}{'H':>4}{'TP':>4}{'SL':>4}{'N':>7}{'N_EF':>7}"
          f"{'WR%':>7}{'BRUTO R':>10}{'CUSTO R':>9}{'LÍQ R':>9}"
          f"{'±EP':>8}   ")
    rel.p(f"    {'-'*6}{'-'*4}{'-'*4}{'-'*4}{'-'*7}{'-'*7}{'-'*7}{'-'*10}"
          f"{'-'*9}{'-'*9}{'-'*8}")
    def marcar(v):
        if v["liq"] <= 0:
            return ""
        if v["ep"] and v["liq"] < 2 * v["ep"]:
            return "~ positivo, mas dentro do ruído"
        return "✔ POSITIVO ALÉM DO RUÍDO"

    for (lado, H, tp, sl), v in ordenado[:top]:
        rel.p(f"    {lado:<6}{H//3600:>4}{tp:>4}{sl:>4}{v['n']:>7,}"
              f"{v['n_eff']:>7.0f}"
              f"{v['wr']:>7.1f}{v['bruto']:>10.4f}{v['custo']:>9.4f}"
              f"{v['liq']:>9.4f}{(v['ep'] or 0):>8.4f}   {marcar(v)}")

    # O ranking global tende a ser dominado pelo SL mais largo (menor
    # custo), o que esconde a pergunta "e em cada horizonte?". Esta
    # segunda tabela responde isso — é a que mais informa a decisão.
    horizs = sorted({k[1] for k in grade})
    rel.p(f"\n    MELHOR CÉLULA DE CADA HORIZONTE")
    rel.p(f"    {'H':>4}{'LADO':>7}{'TP':>4}{'SL':>4}{'N':>7}{'N_EF':>7}"
          f"{'WR%':>7}{'BRUTO R':>10}{'CUSTO R':>9}{'LÍQ R':>9}"
          f"{'±EP':>8}   ")
    rel.p(f"    {'-'*4}{'-'*7}{'-'*4}{'-'*4}{'-'*7}{'-'*7}{'-'*7}{'-'*10}"
          f"{'-'*9}{'-'*9}{'-'*8}")
    for H in horizs:
        celulas = [(k, v) for k, v in grade.items() if k[1] == H]
        if not celulas:
            continue
        (lado, _, tp, sl), v = max(celulas, key=lambda x: x[1]["liq"])
        rel.p(f"    {H//3600:>3}h{lado:>7}{tp:>4}{sl:>4}{v['n']:>7,}"
              f"{v['n_eff']:>7.0f}"
              f"{v['wr']:>7.1f}{v['bruto']:>10.4f}{v['custo']:>9.4f}"
              f"{v['liq']:>9.4f}{(v['ep'] or 0):>8.4f}   {marcar(v)}")
    return ordenado[0]


# ───────────────────────────────────────────────────────────────────
# MAIN
# ───────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="CFM v8 — Censo de Excursão")
    ap.add_argument("--db")
    ap.add_argument("--divisor", default=DIVISOR_PADRAO)
    ap.add_argument("--passo-min", type=float, default=30.0,
                    help="minutos entre pontos de entrada (padrão 30)")
    ap.add_argument("--custo", choices=("maker", "taker"), default="maker")
    ap.add_argument("--simbolo", action="append",
                    help="limitar a um ou mais símbolos")
    ap.add_argument("--horizontes", default="1,4,12,24,72",
                    help="horas, separadas por vírgula")
    ap.add_argument("--autoteste", action="store_true",
                    help="roda só o autoteste do instrumento e sai")
    ap.add_argument("--saida", default="cfm_v8_censo_relatorio.txt")
    ap.add_argument("--csv", default="cfm_v8_censo_grade.csv")
    args = ap.parse_args()

    custo_frac = CUSTOS[args.custo]
    rel = Relatorio(args.saida)
    horizontes_s = sorted(int(float(h) * 3600)
                          for h in args.horizontes.split(","))
    mults_ord = sorted(set(TP_MULTS + SL_MULTS))

    rel.p(LINHA2)
    rel.p(" CFM FAROL v8 — CENSO DE EXCURSÃO (Fase 1)")
    rel.p(LINHA2)
    rel.p(f"  Rodado em:   {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    rel.p(f"  Custo:       {args.custo} — {custo_frac*100:.2f}% round-trip")
    rel.p(f"  Entradas:    ALEATÓRIAS, a cada {args.passo_min:.0f} min")
    rel.p(f"  Horizontes:  {', '.join(str(h//3600)+'h' for h in horizontes_s)}")
    rel.p(f"  Grade:       TP {TP_MULTS} × SL {SL_MULTS}  (múltiplos de ATR)")

    rel.p(f"\n{LINHA}")
    rel.p("  CRITÉRIO DE MORTE — escrito ANTES de ver o resultado (R5)")
    rel.p(LINHA)
    rel.p("""
  Se NENHUMA célula da grade tiver expectância líquida positiva por
  mais de 2 erros-padrão, com entrada aleatória, então:

    → a H1 (alvo maior, incondicional) está MORTA.
    → NÃO se ajusta parâmetro até passar. NÃO se roda de novo com
      grade diferente esperando sorte. Isso é overfitting.
    → Pula-se direto para a Fase 3 (H4 — capturar o destrave), que
      é a hipótese de que o edge vive em MOMENTOS, não em geometria.

  Se ALGUMA célula for positiva além do ruído, ela vira a geometria
  candidata — e ainda precisa sobreviver à Fase 2 (regimes) e à
  Fase 4 (o Motor bater este mesmo número).""")

    if args.autoteste:
        ok = autoteste(rel, custo_frac)
        rel.salvar()
        sys.exit(0 if ok else 2)

    caminho = achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db.")
        sys.exit(1)

    div = float(calendar.timegm(
        datetime.strptime(args.divisor, "%Y-%m-%d %H:%M:%S").timetuple()))
    con = conectar_ro(caminho)

    try:
        ok = autoteste(rel, custo_frac)
        if not ok:
            rel.p("\n  Interrompido: instrumento não passou no autoteste.")
            return

        simbolos = args.simbolo or listar_simbolos(con)
        rel.p(f"\n{LINHA2}")
        rel.p(" 0. COLETA DAS SÉRIES")
        rel.p(LINHA2)
        rel.p(f"\n  {'SÍMBOLO':<14}{'BARRAS':>10}{'ENTRADAS':>11}"
              f"{'PRÉ':>9}{'PÓS':>9}   ")
        rel.p(f"  {'-'*14}{'-'*10}{'-'*11}{'-'*9}{'-'*9}")

        todos = []
        por_simbolo = {}
        t_ini = time.time()
        for s in simbolos:
            ts, px, atr = carregar_serie(con, s)
            regs = censo_simbolo(ts, px, atr, div,
                                 args.passo_min * 60, mults_ord, horizontes_s)
            for r in regs:
                r["simbolo"] = s
            n_pre = sum(1 for r in regs if r["epoca"] == "pre")
            n_pos = len(regs) - n_pre
            por_simbolo[s] = regs
            todos.extend(regs)
            aviso = "  ⚠ amostra fina" if len(regs) < 200 else ""
            rel.p(f"  {s:<14}{len(ts):>10,}{len(regs):>11,}"
                  f"{n_pre:>9,}{n_pos:>9,}{aviso}")

        rel.p(f"\n  TOTAL: {len(todos):,} entradas  ·  "
              f"{time.time()-t_ini:.0f}s")

        # Cobertura POR HORIZONTE. Cada entrada só serve aos horizontes
        # que ela conseguiu fechar antes de um buraco ou do fim da série,
        # então o N cai conforme o horizonte cresce. Esta tabela é o
        # aviso honesto de até onde dá para ler o resultado.
        rel.p(f"\n  AMOSTRA POR HORIZONTE (o que sobrevive a buracos)")
        rel.p(f"  {'HORIZ':>6}{'N PRÉ':>10}{'N PÓS':>10}"
              f"{'N_EF PRÉ':>11}{'N_EF PÓS':>11}   LEITURA")
        rel.p(f"  {'-'*6}{'-'*10}{'-'*10}{'-'*11}{'-'*11}   {'-'*7}")
        for H in horizontes_s:
            npre = sum(1 for r in todos
                       if r["epoca"] == "pre" and H in r["cam"]["snap"])
            npos = sum(1 for r in todos
                       if r["epoca"] == "pos" and H in r["cam"]["snap"])
            fator = max(1.0, float(H) / float(args.passo_min * 60))
            efp, efs = npre / fator, npos / fator
            if efp >= 30:
                leitura = "✔ interpretável"
            elif efp >= 10:
                leitura = "⚠ frágil"
            else:
                leitura = "⛔ NÃO interpretar"
            rel.p(f"  {H//3600:>5}h{npre:>10,}{npos:>10,}"
                  f"{efp:>11.0f}{efs:>11.0f}   {leitura}")
        if len(todos) < 200:
            rel.p("\n  [!] amostra global insuficiente. Aumente --passo-min")
            rel.p("      ou espere mais coleta. Não vou fingir resultado.")
            return

        mapa_excursao(rel, todos, horizontes_s)

        # ── grade, partida por época (T2) ──
        rel.p(f"\n{LINHA2}")
        rel.p(" 2. GRADE DE GEOMETRIAS — expectância líquida em R")
        rel.p(LINHA2)
        rel.p("""
  Entrada ALEATÓRIA. Barreiras path-dependent (quem tocou primeiro).
  Empate na mesma barra conta como STOP — hipótese conservadora.
  N    = janelas medidas.
  N_EF = janelas EFETIVAS, depois de descontar a sobreposição. É este
         que vale: 900 janelas de 24h tiradas a cada 30 min cobrem os
         mesmos ~19 dias de mercado, não 900 eventos independentes.
  EP   = erro-padrão JÁ CORRIGIDO pela sobreposição. Positivo dentro
         de 2×EP é ruído, não achado. E como os 13 tokens andam
         correlacionados, mesmo este EP ainda é um piso otimista.""")

        melhores = {}
        for epoca in ("pre", "pos"):
            regs = [r for r in todos if r["epoca"] == epoca]
            if len(regs) < 100:
                rel.p(f"\n  ► ÉPOCA {epoca.upper()}: {len(regs)} entradas — "
                      f"amostra insuficiente para a grade.")
                continue
            g = agregar_grade(regs, mults_ord, horizontes_s, custo_frac,
                              passo_s=args.passo_min * 60,
                              n_simbolos=len(simbolos))
            nome = ("PRÉ-FIX — 150 dias de terreno"
                    if epoca == "pre" else "PÓS-FIX — Motor completo")
            melhores[epoca] = tabela_grade(
                rel, g, f"ÉPOCA {nome}  ({len(regs):,} entradas)",
                args.custo)
            if epoca == "pre":
                grade_pre = g
            else:
                grade_pos = g

        # ── veredito ──
        rel.p(f"\n{LINHA2}")
        rel.p(" 3. VEREDITO — contra o critério de morte escrito antes")
        rel.p(LINHA2)

        for epoca, rotulo in (("pre", "PRÉ-FIX"), ("pos", "PÓS-FIX")):
            m = melhores.get(epoca)
            if not m:
                continue
            (lado, H, tp, sl), v = m
            ruido = 2 * (v["ep"] or 0)
            rel.p(f"\n  ► {rotulo} — melhor célula: {lado} "
                  f"H={H//3600}h TP={tp}×ATR SL={sl}×ATR")
            rel.p(f"    líquido {v['liq']:+.4f} R  ·  ruído (2×EP) "
                  f"{ruido:.4f} R  ·  N={v['n']:,}  ·  N_EF={v['n_eff']:.0f}"
                  f"  ·  WR {v['wr']:.1f}%")

            # ⚠ A distinção que mais importa: "medi e não achei nada" é
            # MUITO diferente de "não consegui medir". Só a primeira
            # autoriza aplicar o critério de morte.
            if v["n_eff"] < 30:
                rel.p("    ⛔ AMOSTRA INSUFICIENTE — N_EF abaixo de 30.")
                rel.p("       Isto NÃO é resultado. O critério de morte NÃO")
                rel.p("       se aplica: não houve medição, houve tentativa.")
                rel.p("       Reduza --passo-min, corte os horizontes longos,")
                rel.p("       ou espere mais coleta. Não conclua nada daqui.")
            elif v["liq"] > ruido:
                rel.p("    ✔ POSITIVO ALÉM DO RUÍDO — geometria candidata.")
            elif v["liq"] > 0:
                rel.p("    ~ positivo mas DENTRO do ruído. Não é achado;")
                rel.p("      é o que sobra quando se olha muita célula.")
            else:
                rel.p("    ⛔ NEGATIVO. Nenhuma geometria paga o custo aqui.")

        if "pre" in melhores and "pos" in melhores:
            rel.p(f"\n  {LINHA}")
            rel.p("  CONCORDÂNCIA ENTRE ÉPOCAS (trava T2)")
            rel.p(LINHA)
            a, b = melhores["pre"][0], melhores["pos"][0]
            if a[0] == b[0] and a[2] == b[2] and a[3] == b[3]:
                rel.p("  ✔ As duas épocas elegeram a MESMA célula. Forte.")
            else:
                rel.p(f"  ⚠ Épocas discordam: pré={a}  ·  pós={b}")
                rel.p("    Com pós-fix pequeno e mais calmo, discordância é")
                rel.p("    esperada. Vale o PRÉ como terreno e o PÓS como")
                rel.p("    conferência — nunca a soma dos dois.")

        # ── csv ──
        try:
            with open(args.csv, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["epoca", "lado", "horizonte_h", "tp_atr",
                            "sl_atr", "n", "n_efetivo", "win_rate",
                            "bruto_R", "custo_R", "liquido_R",
                            "erro_padrao_corrigido", "erro_padrao_ingenuo"])
                for epoca, g in (("pre", locals().get("grade_pre")),
                                 ("pos", locals().get("grade_pos"))):
                    if not g:
                        continue
                    for (lado, H, tp, sl), v in sorted(g.items()):
                        w.writerow([epoca, lado, H // 3600, tp, sl, v["n"],
                                    f"{v['n_eff']:.1f}",
                                    f"{v['wr']:.2f}", f"{v['bruto']:.5f}",
                                    f"{v['custo']:.5f}", f"{v['liq']:.5f}",
                                    f"{v['ep'] or 0:.5f}",
                                    f"{v['ep_ingenuo'] or 0:.5f}"])
            rel.p(f"\n  [ok] grade completa em CSV: {args.csv}")
        except Exception as e:
            rel.p(f"\n  [aviso] não salvei o CSV: {e}")

        rel.p(f"\n{LINHA2}")
        rel.p(" PRÓXIMO PASSO")
        rel.p(LINHA2)
        rel.p("""
  Me manda o relatório + o CSV. A partir deles:

   · se houver geometria candidata → Fase 2 (condicionar por regime:
     Alpha BTC, percentil de ATR, funding, sessão) e ver se o edge
     concentra em algum estado do mercado;

   · se nada passar → Fase 3 direto (H4, o destrave), sem girar
     parâmetro. O critério de morte foi escrito antes justamente
     para essa hora.""")
        rel.p(LINHA2)
    finally:
        con.close()
        rel.salvar()


if __name__ == "__main__":
    main()
