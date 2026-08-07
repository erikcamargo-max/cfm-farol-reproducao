#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_tools_diagnostico.py — DUAS PERGUNTAS DESCRITIVAS
════════════════════════════════════════════════════════════════════

 ⚠ ISTO NÃO É UM TESTE DE HIPÓTESE. Não há critério de morte, não há
   p-valor, não há condição sendo julgada. São duas MEDIÇÕES que o
   relatório do portão deixou em aberto, e medir não fere o
   pré-registro — mudar o predicado depois de ver o resultado é que
   feriria.

────────────────────────────────────────────────────────────────────
 PERGUNTA 1 — POR QUE TRÊS SÍMBOLOS DERAM ZERO?
────────────────────────────────────────────────────────────────────

 O CFM_PORTAO.txt trouxe:

     AVAX   1.093 entradas   A1↑ = 0
     BNB    1.063 entradas   A1↑ = 0
     XRP    1.045 entradas   A1↑ = 0

 enquanto LINK deu 268 e NEAR 301. Três zeros EXATOS, em símbolos
 líquidos, num período de 152 dias.

 Pode ser real — a unanimidade de 4 de 4 é estrita, e um único
 timeframe LATERAL já reprova. Mas zero absoluto em três ativos
 diferentes cheira a defeito de dado. As causas possíveis, e o
 bloco 2 separa uma da outra:

   (a) um timeframe nunca é preenchido para esses símbolos
       → o A1 nunca pode fechar, por construção
   (b) `ema_trend` guarda outro vocabulário nesses símbolos
       ("BULL" em vez de "ALTA", por exemplo)
   (c) é real: aqueles ativos passaram 152 dias sem alinhar

 O FUNIL do bloco 2 mostra onde a conta morre. Se um timeframe
 aparece com 0% de ALTA e os outros três com 30%, é (a) ou (b).
 Se todos os quatro têm taxa parecida e o produto é que zera, é (c).

────────────────────────────────────────────────────────────────────
 PERGUNTA 2 — A GEOMETRIA E A RESISTÊNCIA SÃO COMPATÍVEIS?
────────────────────────────────────────────────────────────────────

 O filtro de folga esvaziou a amostra:

     folga  5×ATR →   10 entradas
     folga  8×ATR →    0
     folga 12×ATR →    0

 A explicação provável é que a resistência de pivô fractal mora
 PERTO — muito mais perto que os alvos de 5 a 12×ATR. Se for isso,
 o alvo e o filtro são estruturalmente incompatíveis: ou os alvos
 são irrealistas, ou o pivô não é a régua certa para eles.

 Este bloco mede a distribuição de

     dist_res = (sr_resistance − preço) / preço ÷ atr_rel

 em múltiplos de ATR, por símbolo e por timeframe, mais a fração de
 casos com CÉU ABERTO (sr_resistance nulo — preço acima de tudo).

 ⚠ SOBRE REPORTAR OS QUATRO TIMEFRAMES: o portão congelou 1h ANTES
   de ver qualquer resultado, e continua congelado. Se o 1d
   aparecer com resistências naturalmente a 8×ATR, isso é um fato
   sobre o instrumento, não um convite. Rodar o portão em 1d seria
   um PRÉ-REGISTRO NOVO, contado como teste novo — nunca uma
   correção do antigo.

 SOMENTE LEITURA.

   python cfm_tools_diagnostico.py

 Autor: o Autor, em colaboração com IA — 28/07/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import os
import sys
from collections import defaultdict
from datetime import datetime

try:
    import cfm_tools_censo as censo
except ImportError:
    print("[ERRO] cfm_tools_censo.py precisa estar na MESMA pasta.")
    sys.exit(1)

L = "─" * 70
L2 = "═" * 70
TFS = ("15m", "30m", "1h", "1d")
EXCHANGE_REF = "Binance"
MAX_ATRASO_S = 1800
TP_GEOM = (5, 8, 12)          # a geometria congelada, para comparação


def pctl(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def med(xs):
    return pctl(xs, 0.5)


def main():
    ap = argparse.ArgumentParser(
        description="duas perguntas descritivas deixadas pelo portão")
    ap.add_argument("--db")
    ap.add_argument("--exchange", default=EXCHANGE_REF)
    ap.add_argument("--passo-min", type=float, default=30.0)
    ap.add_argument("--saida", default="CFM_DIAGNOSTICO.txt")
    args = ap.parse_args()

    caminho = censo.achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db.")
        sys.exit(1)
    rel = censo.Relatorio(args.saida)
    con = censo.conectar_ro(caminho)
    passo_s = args.passo_min * 60.0

    rel.p(L2)
    rel.p("  CFM — DIAGNÓSTICO: OS DOIS BURACOS DO RELATÓRIO DO PORTÃO")
    rel.p(L2)
    rel.p(f"  Rodado em: {datetime.now():%d/%m/%Y %H:%M}")
    rel.p(f"  Exchange de referência: {args.exchange}")
    rel.p("""
  ⚠ Isto é DESCRIÇÃO, não teste. Sem critério de morte, sem p.
    Medir o que ficou obscuro não fere o pré-registro; trocar o
    predicado depois de ver o resultado é que feriria.""")

    try:
        simbolos = censo.listar_simbolos(con)
        try:
            import cfm_config as cfg
            simbolos = [s for s in simbolos if cfg.pode_operar(s)]
        except Exception:
            pass

        # ═══ 1. O VOCABULÁRIO DO ema_trend ═══
        rel.p(f"\n{L2}\n  1. QUE VALORES O ema_trend ASSUME?\n{L2}")
        rel.p("""
  Se algum símbolo guardar palavras diferentes, o teste `"ALTA" in
  ema_trend` falha silenciosamente — sem erro, sem aviso, só zero.""")
        vocab = defaultdict(int)
        for v, n in con.execute(
                "SELECT ema_trend, COUNT(*) FROM indicators "
                "WHERE exchange = ? GROUP BY ema_trend ORDER BY 2 DESC",
                (args.exchange,)):
            vocab[("(NULL)" if v is None else str(v))] += n
        tot = sum(vocab.values()) or 1
        rel.p(f"\n  {'VALOR':<20}{'LINHAS':>14}{'%':>8}   CONTA COMO")
        rel.p(f"  {'-'*20}{'-'*14}{'-'*8}   {'-'*10}")
        for v, n in sorted(vocab.items(), key=lambda t: -t[1])[:15]:
            conta = ("ALTA" if "ALTA" in v.upper() else
                     "BAIXA" if "BAIXA" in v.upper() else "nenhum")
            rel.p(f"  {v[:20]:<20}{n:>14,}{100.0*n/tot:>7.1f}%   {conta}")

        # ═══ 2. COBERTURA POR SÍMBOLO × TIMEFRAME ═══
        rel.p(f"\n{L2}\n  2. CADA SÍMBOLO TEM OS QUATRO TIMEFRAMES?\n{L2}")
        rel.p("""
  Linhas com ema_trend NÃO NULO, por símbolo × timeframe. Um zero
  aqui explica o A1 zerado sem mais nenhuma investigação: o portão
  exige unanimidade de 4 de 4, e um timeframe ausente reprova
  sempre.""")
        cob = defaultdict(dict)
        for sym, tf, n in con.execute(
                "SELECT symbol, tf, COUNT(*) FROM indicators "
                "WHERE exchange = ? AND ema_trend IS NOT NULL "
                "GROUP BY symbol, tf", (args.exchange,)):
            cob[str(sym)][str(tf)] = n
        rel.p(f"\n  {'SÍMBOLO':<10}" + "".join(f"{tf:>10}" for tf in TFS)
              + "   FALTA")
        rel.p(f"  {'-'*10}" + "-" * (10 * len(TFS)) + "   " + "-" * 6)
        for s in simbolos:
            d = cob.get(s, {})
            falta = [tf for tf in TFS if not d.get(tf)]
            rel.p(f"  {s.replace('/USDT',''):<10}"
                  + "".join(f"{d.get(tf, 0):>10,}" for tf in TFS)
                  + ("   " + ",".join(falta) if falta else "   —"))

        # ═══ 3. O FUNIL DO A1 + DISTÂNCIA DA RESISTÊNCIA ═══
        rel.p(f"\n{L2}\n  3. O FUNIL DO A1 — onde a conta morre\n{L2}")
        rel.p("""
  Nos MESMOS instantes que o portão amostrou. Cada coluna é a fração
  daquele timeframe em ALTA; a última é a unanimidade dos quatro.""")
        rel.p(f"\n  {'SÍMBOLO':<10}{'INSTANTES':>11}"
              + "".join(f"{tf:>9}" for tf in TFS) + f"{'4 de 4':>9}")
        rel.p(f"  {'-'*10}{'-'*11}" + "-" * (9 * len(TFS)) + "-" * 9)

        dist_por_tf = {tf: defaultdict(list) for tf in TFS}
        ceu_por_tf = {tf: defaultdict(lambda: [0, 0]) for tf in TFS}

        for s in simbolos:
            ts, px, atr = censo.carregar_serie(con, s)
            if len(ts) < 200:
                continue
            por_tf = {}
            for tf in TFS:
                d = {"ts": [], "tr": [], "res": []}
                for a, b, c in con.execute(
                        "SELECT ts, ema_trend, sr_resistance FROM indicators "
                        "WHERE symbol = ? AND exchange = ? AND tf = ? "
                        "AND ts IS NOT NULL ORDER BY ts",
                        (s, args.exchange, tf)):
                    d["ts"].append(float(a))
                    d["tr"].append("" if b is None else str(b).upper())
                    d["res"].append(None if c is None else float(c))
                por_tf[tf] = d

            pont = {tf: 0 for tf in TFS}
            alta_n = {tf: 0 for tf in TFS}
            usados = 0
            todos4 = 0
            prox = ts[0]
            for i in range(len(ts)):
                if ts[i] < prox:
                    continue
                prox = ts[i] + passo_s
                if px[i] <= 0 or atr[i] <= 0:
                    continue
                ar = atr[i] / px[i]
                if not (0.0001 < ar < 0.20):
                    continue
                ok = True
                marca = {}
                for tf in TFS:
                    d = por_tf[tf]
                    if not d["ts"]:
                        ok = False
                        break
                    k = pont[tf]
                    while k + 1 < len(d["ts"]) and d["ts"][k + 1] <= ts[i]:
                        k += 1
                    pont[tf] = k
                    if d["ts"][k] > ts[i] or (ts[i] - d["ts"][k]) > MAX_ATRASO_S:
                        ok = False
                        break
                    marca[tf] = "ALTA" in d["tr"][k]
                    r = d["res"][k]
                    cel = ceu_por_tf[tf][s]
                    if r is None:
                        cel[0] += 1                     # céu aberto
                    else:
                        cel[1] += 1
                        if r > px[i]:
                            dist_por_tf[tf][s].append(
                                ((r - px[i]) / px[i]) / ar)
                if not ok:
                    continue
                usados += 1
                for tf in TFS:
                    if marca[tf]:
                        alta_n[tf] += 1
                if all(marca.values()):
                    todos4 += 1
            if not usados:
                rel.p(f"  {s.replace('/USDT',''):<10}{0:>11,}"
                      + "".join(f"{'—':>9}" for _ in TFS) + f"{'—':>9}")
                continue
            rel.p(f"  {s.replace('/USDT',''):<10}{usados:>11,}"
                  + "".join(f"{100.0*alta_n[tf]/usados:>8.1f}%"
                            for tf in TFS)
                  + f"{100.0*todos4/usados:>8.1f}%")

        rel.p("""
  ⚑ COMO LER: se um timeframe está em 0,0% e os outros em 20-40%, a
    causa é dado (ausente ou com outro vocabulário) — ver blocos 1 e
    2. Se os quatro têm taxa parecida e mesmo assim o 4-de-4 zera, é
    real: as altas não coincidem no tempo.""")

        # ═══ 4. A DISTÂNCIA DA RESISTÊNCIA ═══
        rel.p(f"\n{L2}\n  4. A RESISTÊNCIA MORA A QUANTOS ATR?\n{L2}")
        rel.p(f"""
  dist_res = (sr_resistance − preço) / preço ÷ atr_rel, em MÚLTIPLOS
  DE ATR. É a régua certa: 1% é largo num ativo de ATR 0,2% e
  apertado num de 1,5%.

  Comparar com a geometria congelada: TP ∈ {list(TP_GEOM)} × ATR.
  Se a mediana ficar muito abaixo do menor alvo, o filtro de folga
  não tinha como passar — e o alvo não tinha como ser alcançado sem
  atravessar resistência.""")
        for tf in TFS:
            todos = []
            for s in dist_por_tf[tf]:
                todos.extend(dist_por_tf[tf][s])
            ca = sum(v[0] for v in ceu_por_tf[tf].values())
            cf = sum(v[1] for v in ceu_por_tf[tf].values())
            tot2 = ca + cf
            if not todos:
                rel.p(f"\n  ── {tf}: sem dados")
                continue
            rel.p(f"""
  ── {tf} ──  céu aberto (sr nulo): {ca:,} de {tot2:,} """
                  f"""({100.0*ca/max(tot2,1):.1f}%)""")
            rel.p(f"     p10 {pctl(todos,0.10):>6.2f}×ATR   "
                  f"p50 {med(todos):>6.2f}×ATR   "
                  f"p90 {pctl(todos,0.90):>6.2f}×ATR   "
                  f"p99 {pctl(todos,0.99):>6.2f}×ATR")
            for alvo in TP_GEOM:
                pas = sum(1 for v in todos if v >= alvo)
                # céu aberto TAMBÉM passa o filtro de folga
                frac = 100.0 * (pas + ca) / max(tot2, 1)
                rel.p(f"     folga ≥ {alvo:>2}×ATR passaria em "
                      f"{frac:>5.1f}% dos instantes  "
                      f"({pas:,} por distância + {ca:,} por céu aberto)")

        rel.p(f"""
{L2}
  A LEITURA
{L2}

  Este bloco NÃO decide nada. Ele responde duas perguntas que
  ficaram obscuras e devolve dois números que vão para o adendo:

    · onde o funil do A1 morre, e se é dado ou é mercado
    · a que distância, em ATR, a resistência de pivô realmente mora

  ⚠ Se o 1d mostrar resistências naturalmente longe enquanto o 1h as
    mostra coladas, a conclusão CORRETA é "o pivô de 1h e um alvo de
    8×ATR são incompatíveis" — e não "vamos rodar o portão em 1d".
    Aquele teste seria um pré-registro NOVO, contado como teste
    novo, com critério de morte próprio escrito antes.
{L2}""")
    finally:
        rel.salvar()
        con.close()


if __name__ == "__main__":
    main()
