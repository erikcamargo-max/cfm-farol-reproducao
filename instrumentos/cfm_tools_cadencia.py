#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_tools_cadencia.py — com que frequência CADA tabela escreve?
════════════════════════════════════════════════════════════════════

 O QUE DISPAROU ISTO

 Dois números do mesmo banco que não podem estar os dois certos:

   cfm_tools_regime.py  →  BTC aparece em 3.270 de 14.709 barras
                           de 15 min na tabela `cycles`.
                           Isso é UM registro a cada ~68 minutos.

   cfm_tools_dispersao  →  BTC com 5.557 ciclos em 7 dias na
                           `exchange_data`.
                           Isso é um ciclo a cada ~1,8 minuto.

 Trinta e sete vezes de diferença para o MESMO ativo no MESMO
 banco. Ou a `cycles` grava muito menos que a `exchange_data`, ou
 eu li o schema errado. Qualquer uma das duas importa, porque a
 `cycles` é a fonte de tudo que envolve preço agregado — Censo,
 Motor, correlação, regime. Se ela é 20× mais esparsa do que eu
 suponho, o poder de vários testes é menor do que venho calculando
 e o cronograma inteiro está otimista.

 ⚠ E EU NÃO VOU CHUTAR QUAL DAS DUAS É.
   Esta ferramenta não parte de hipótese nenhuma sobre o schema.
   Ela DESCOBRE as tabelas, descobre as colunas, e mede.

────────────────────────────────────────────────────────────────────
 A PERGUNTA QUE A MÉDIA NÃO RESPONDE
────────────────────────────────────────────────────────────────────

 "Um registro a cada 68 minutos" pode ser duas coisas
 completamente diferentes:

   (a) cadência UNIFORME de 68 min — o coletor grava devagar.
   (b) cadência de 3 min durante 5% do tempo e NADA no resto —
       o coletor grava rápido, mas fica fora do ar quase sempre.

 A média é idêntica nos dois casos. A consequência é oposta:
 em (a) você tem 153 dias de dado ralo; em (b) você tem ~8 dias
 de dado denso e 145 dias de buraco — e aí o N_EF real é uma
 fração do que qualquer conta baseada no total sugere.

 A distribuição dos INTERVALOS separa os dois, e é ela o produto
 desta ferramenta. É a R4 do projeto outra vez: distribuição,
 nunca média.

────────────────────────────────────────────────────────────────────
 BLOCOS
────────────────────────────────────────────────────────────────────

 0. Schema descoberto — que tabelas existem, quais têm tempo.
 1. Por tabela: linhas, período, taxa média, e o tamanho no disco.
 2. A MESMA JANELA, AS DUAS TABELAS — o confronto direto.
 3. Distribuição dos intervalos, por símbolo. (a) ou (b)?
 4. Linha do tempo semanal — a cadência mudou em alguma época?
 5. Consequência para a amostra efetiva.

 SOMENTE LEITURA.

   python cfm_tools_cadencia.py
   python cfm_tools_cadencia.py --dias 30

 Autor: o Autor, em colaboração com IA — 27/07/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import os
import sys
from datetime import datetime, timezone

try:
    import cfm_tools_censo as censo
except ImportError:
    print("[ERRO] cfm_tools_censo.py precisa estar na MESMA pasta.")
    sys.exit(1)

L = "─" * 70
L2 = "═" * 70


def pctl(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def med(xs):
    return pctl(xs, 0.5)


def dur(seg):
    """segundos → texto legível"""
    if seg is None:
        return "—"
    if seg < 90:
        return f"{seg:.0f}s"
    if seg < 5400:
        return f"{seg/60:.1f}min"
    if seg < 172800:
        return f"{seg/3600:.1f}h"
    return f"{seg/86400:.1f}d"


def col_tempo(cols):
    for c in cols:
        if c.lower() == "ts":
            return c
    for c in cols:
        cl = c.lower()
        if cl.endswith("_ts") or "timestamp" in cl or cl == "time":
            return c
    return None


def col_simbolo(cols):
    for c in cols:
        if c.lower() in ("symbol", "simbolo", "sym", "ticker"):
            return c
    return None


def main():
    ap = argparse.ArgumentParser(
        description="mede a cadência real de escrita de cada tabela")
    ap.add_argument("--db")
    ap.add_argument("--dias", type=int, default=7,
                    help="janela para o confronto direto (padrão 7)")
    ap.add_argument("--saida", default="CFM_CADENCIA.txt")
    args = ap.parse_args()

    caminho = censo.achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db.")
        sys.exit(1)
    rel = censo.Relatorio(args.saida)
    con = censo.conectar_ro(caminho)
    agora = datetime.now(timezone.utc).timestamp()
    corte = agora - args.dias * 86400

    rel.p(L2)
    rel.p("  CFM — COM QUE FREQUÊNCIA CADA TABELA ESCREVE?")
    rel.p(L2)
    rel.p(f"  Rodado em: {datetime.now():%d/%m/%Y %H:%M}")
    rel.p(f"  Banco    : {os.path.basename(caminho)}")
    try:
        tam = os.path.getsize(caminho) / (1024 ** 3)
        rel.p(f"  Tamanho  : {tam:.2f} GB")
    except OSError:
        pass

    try:
        # ═══ 0. SCHEMA ═══
        rel.p(f"\n{L2}\n  0. O QUE EXISTE NESTE BANCO\n{L2}")
        tabelas = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        info = {}
        rel.p(f"\n  {'TABELA':<20}{'LINHAS':>14}{'COL TEMPO':>12}"
              f"{'COL SÍMBOLO':>14}")
        rel.p(f"  {'-'*20}{'-'*14}{'-'*12}{'-'*14}")
        for t in tabelas:
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
            ct, cs = col_tempo(cols), col_simbolo(cols)
            try:
                n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            except Exception:
                n = -1
            info[t] = (n, ct, cs, cols)
            rel.p(f"  {t:<20}{n:>14,}{str(ct or '—'):>12}"
                  f"{str(cs or '—'):>14}")

        temporais = [t for t in tabelas if info[t][1] and info[t][0] > 0]
        if not temporais:
            rel.p("\n  [!] nenhuma tabela com coluna de tempo.")
            return

        # ═══ 0b. IDENTIDADE DOS SÍMBOLOS ═══
        rel.p(f"\n{L2}\n  0b. UM SÍMBOLO OU DOIS COM O MESMO NOME?\n{L2}")
        rel.p("""
  O o Autor contou uma coisa que muda a leitura de tudo: o BTC entrou
  no sistema PRIMEIRO como métrica de referência — o farol — e só
  DEPOIS como token de trade, igual aos outros.

  Se isso deixou rastro no banco, ele aparece de uma destas formas:

    (1) DUAS GRAFIAS para o mesmo ativo — 'BTC/USDT' e
        'BTC/USDT:USDT', ou 'BTCUSDT'. Aí quem lê o banco pegando
        "o primeiro que casa com BTC" pode estar lendo a série
        errada sem nunca perceber.

    (2) UMA grafia só, mas com DEGRAU de cadência na data em que
        ele virou token de trade: ralo antes, denso depois.

  ⚠ Isto não é detalhe. O cfm_tools_regime.py define frio/morno/
    quente pela volatilidade do BTC. Se ele leu a série de
    métrica, os rótulos de regime saíram de uma série degradada —
    e todo o resultado daquele relatório precisa ser refeito.""")

        def normaliza(s):
            return str(s).split("/")[0].split(":")[0].upper()

        for t in [x for x in temporais if info[x][2]]:
            _, ct, cs, _ = info[t]
            linhas = con.execute(
                f"SELECT {cs}, COUNT(DISTINCT {ct}), MIN({ct}), MAX({ct}) "
                f"FROM {t} GROUP BY {cs} ORDER BY 2 DESC").fetchall()
            if not linhas:
                continue
            grupos = {}
            for sym, n_ts, t0, t1 in linhas:
                grupos.setdefault(normaliza(sym), []).append(
                    (str(sym), n_ts, float(t0), float(t1)))
            dup = {k: v for k, v in grupos.items() if len(v) > 1}
            rel.p(f"\n  ── {t} : {len(linhas)} grafias, "
                  f"{len(grupos)} ativos distintos " + "─" * 12)
            if dup:
                rel.p(f"  ⚠ {len(dup)} ativo(s) com MAIS DE UMA GRAFIA:")
                for k, v in sorted(dup.items()):
                    rel.p(f"    {k}:")
                    for sym, n_ts, t0, t1 in sorted(v, key=lambda x: -x[1]):
                        rel.p(f"      {sym:<22}{n_ts:>10,} instantes  "
                              f"{datetime.fromtimestamp(t0, timezone.utc):%d/%m/%y}"
                              f" → "
                              f"{datetime.fromtimestamp(t1, timezone.utc):%d/%m/%y}")
                rel.p("""
    → Quem lê este banco precisa escolher a grafia EXPLICITAMENTE.
      Pegar 'o primeiro que casa' é sorteio, não leitura.""")
            else:
                rel.p("  ✔ nenhuma duplicidade de grafia.")

            # degrau de cadência: primeira metade × segunda metade da vida
            rel.p(f"\n  {'SÍMBOLO':<20}{'INSTANTES':>11}{'DESDE':>10}"
                  f"{'1ª METADE':>11}{'2ª METADE':>11}   DEGRAU")
            rel.p(f"  {'-'*20}{'-'*11}{'-'*10}{'-'*11}{'-'*11}   {'-'*6}")
            for sym, n_ts, t0, t1 in linhas[:30]:
                if n_ts < 20 or t1 <= t0:
                    continue
                meio = (float(t0) + float(t1)) / 2.0
                a = con.execute(
                    f"SELECT COUNT(DISTINCT {ct}) FROM {t} WHERE {cs} = ? "
                    f"AND {ct} < ?", (sym, meio)).fetchone()[0]
                b = n_ts - a
                dias_m = (meio - float(t0)) / 86400.0
                ra = a / dias_m if dias_m > 0 else 0
                rb2 = b / dias_m if dias_m > 0 else 0
                if ra > 0 and rb2 > 0:
                    g = max(ra, rb2) / min(ra, rb2)
                    marca = ("—" if g < 1.5 else
                             f"{g:.1f}× {'↑' if rb2 > ra else '↓'}")
                else:
                    marca = "só metade do período"
                d_ini = datetime.fromtimestamp(float(t0), timezone.utc)
                rel.p(f"  {str(sym)[:20]:<20}{n_ts:>11,}"
                      f"{d_ini.strftime('%d/%m/%y'):>10}"
                      f"{ra:>11,.0f}{rb2:>11,.0f}   {marca}")
            rel.p("""
    ⚑ 1ª e 2ª metade são da VIDA DAQUELE SÍMBOLO, não do banco —
      senão um token listado ontem apareceria como 'degrau' só por
      ter nascido tarde. Colunas em linhas/dia.""")

        # ═══ 1. TAXA MÉDIA POR TABELA ═══
        rel.p(f"\n{L2}\n  1. PERÍODO E TAXA MÉDIA DE CADA TABELA\n{L2}")
        rel.p(f"\n  {'TABELA':<18}{'INÍCIO':>12}{'FIM':>12}{'DIAS':>8}"
              f"{'LINHAS/DIA':>13}{'SÍMB':>7}")
        rel.p(f"  {'-'*18}{'-'*12}{'-'*12}{'-'*8}{'-'*13}{'-'*7}")
        resumo = {}
        for t in temporais:
            n, ct, cs, _ = info[t]
            r = con.execute(
                f"SELECT MIN({ct}), MAX({ct}) FROM {t}").fetchone()
            if not r or r[0] is None:
                continue
            t0, t1 = float(r[0]), float(r[1])
            dias = max((t1 - t0) / 86400.0, 1e-9)
            ns = 0
            if cs:
                ns = con.execute(
                    f"SELECT COUNT(DISTINCT {cs}) FROM {t}").fetchone()[0]
            resumo[t] = (t0, t1, dias, n, ns)
            d0s = datetime.fromtimestamp(t0, timezone.utc).strftime("%d/%m/%y")
            d1s = datetime.fromtimestamp(t1, timezone.utc).strftime("%d/%m/%y")
            rel.p(f"  {t:<18}{d0s:>12}{d1s:>12}"
                  f"{dias:>8.0f}{n/dias:>13,.0f}{ns:>7}")

        # ═══ 2. O CONFRONTO DIRETO ═══
        rel.p(f"\n{L2}\n  2. A MESMA JANELA, AS DUAS TABELAS\n{L2}")
        rel.p(f"""
  Aqui é onde a contradição se resolve. Últimos {args.dias} dias, os
  MESMOS símbolos, contando quantas vezes cada tabela registrou
  cada um. Se as duas gravam no mesmo ciclo, a razão é ~1.""")

        alvo = [t for t in temporais if info[t][2]]
        if len(alvo) < 2:
            rel.p("\n  [!] preciso de 2+ tabelas com símbolo.")
        else:
            # ⚠ CONTAR LINHAS AQUI SERIA ERRADO, e eu quase fiz.
            #   exchange_data grava até 7 linhas por ciclo (uma por
            #   exchange); indicators grava tf × exchange por ciclo.
            #   Contar linhas compararia FAN-OUT de schema, não
            #   cadência — e o meu primeiro teste devolveu razão 4,3×
            #   entre cycles e indicators que era só "indicators tem
            #   2 timeframes". O que se compara é INSTANTE DISTINTO.
            rel.p("""
  ⚠ Conto INSTANTES DISTINTOS, não linhas. exchange_data grava até
    7 linhas por ciclo (uma por exchange) e indicators grava
    timeframe × exchange. Contar linhas compararia o fan-out do
    schema, não a cadência — é o mesmo erro de tratar 7 cotações
    do mesmo instante como 7 observações.""")
            cont = {}
            for t in alvo:
                _, ct, cs, _ = info[t]
                d = {}
                for sym, c in con.execute(
                        f"SELECT {cs}, COUNT(DISTINCT {ct}) FROM {t} "
                        f"WHERE {ct} >= ? GROUP BY {cs}", (corte,)):
                    d[str(sym)] = c
                cont[t] = d
            ciclos_ed = {}
            simbolos = sorted({s for t in alvo for s in cont[t]})
            cab = f"\n  {'SÍMBOLO':<10}"
            for t in alvo:
                cab += f"{t[:11]:>13}"
            rel.p(cab + f"{'RAZÃO':>9}")
            rel.p(f"  {'-'*10}" + "".join("-" * 13 for _ in alvo) + "-" * 9)
            razoes = []
            for s in simbolos[:30]:
                lin = f"  {s.replace('/USDT',''):<10}"
                vals = []
                for t in alvo:
                    v = (ciclos_ed.get(s, 0) if t == "exchange_data"
                         and ciclos_ed else cont[t].get(s, 0))
                    vals.append(v)
                    lin += f"{v:>13,}"
                if len(vals) >= 2 and min(vals) > 0:
                    rz = max(vals) / min(vals)
                    razoes.append(rz)
                    lin += f"{rz:>8.1f}×"
                else:
                    lin += f"{'—':>9}"
                rel.p(lin)
            if razoes:
                r50 = med(razoes)
                rel.p(f"""
  RAZÃO MEDIANA: {r50:.1f}×   ·   menor {min(razoes):.1f}×  ·  maior {max(razoes):.1f}×""")
                if r50 < 1.2:
                    rel.p("""
  ✔ As tabelas gravam na MESMA cadência. A discrepância que eu
    apontei não existe nesta janela — ela tem que estar no
    histórico antigo, e o bloco 4 mostra onde.""")
                else:
                    rel.p(f"""
  ⚠ Uma tabela grava {r50:.0f}× mais que a outra. A discrepância é
    REAL e não é erro de leitura minha. Ver o bloco 3 para saber
    se a mais esparsa é lenta ou é intermitente.""")

        # ═══ 3. A DISTRIBUIÇÃO DOS INTERVALOS ═══
        rel.p(f"\n{L2}\n  3. LENTA OU INTERMITENTE?\n{L2}")
        rel.p(f"""
  A pergunta que a média não responde. Para cada tabela e cada
  símbolo, a distribuição dos INTERVALOS entre registros
  consecutivos, nos últimos {args.dias} dias.

    p50 alto e p99 parecido  → cadência LENTA e uniforme.
    p50 baixo e p99 enorme   → cadência RÁPIDA com BURACOS.

  A segunda é muito pior: o total de linhas engana, porque o dado
  está concentrado em poucos trechos.""")

        for t in alvo:
            _, ct, cs, colsx = info[t]
            rel.p(f"\n  ── {t} " + "─" * (66 - len(t)))
            rel.p(f"  {'SÍMBOLO':<10}{'REGS':>9}{'p50':>10}{'p90':>10}"
                  f"{'p99':>10}{'MAIOR':>10}   LEITURA")
            rel.p(f"  {'-'*10}{'-'*9}{'-'*10}{'-'*10}{'-'*10}{'-'*10}"
                  f"   {'-'*7}")
            usa_ciclo = (t == "exchange_data" and "cycle_id" in colsx)
            leituras = []
            for s in simbolos[:14]:
                if usa_ciclo:
                    q = (f"SELECT MIN({ct}) FROM exchange_data "
                         f"WHERE {cs} = ? AND {ct} >= ? "
                         f"GROUP BY cycle_id ORDER BY 1")
                else:
                    q = (f"SELECT {ct} FROM {t} WHERE {cs} = ? "
                         f"AND {ct} >= ? ORDER BY {ct}")
                ts = [float(r[0]) for r in con.execute(q, (s, corte))
                      if r[0] is not None]
                if len(ts) < 10:
                    continue
                gaps = [b - a for a, b in zip(ts, ts[1:]) if b > a]
                if not gaps:
                    continue
                p50, p90 = med(gaps), pctl(gaps, 0.90)
                p99, mx = pctl(gaps, 0.99), max(gaps)
                razao = mx / p50 if p50 > 0 else 0
                leit = ("uniforme" if razao < 5 else
                        "~ alguns buracos" if razao < 50 else
                        "⚠ INTERMITENTE")
                leituras.append((razao, s))
                rel.p(f"  {s.replace('/USDT',''):<10}{len(ts):>9,}"
                      f"{dur(p50):>10}{dur(p90):>10}{dur(p99):>10}"
                      f"{dur(mx):>10}   {leit}")
            if leituras:
                # ⚠ R4: distribuição, não média. Um símbolo intermitente
                #   no meio de treze uniformes some em qualquer resumo
                #   de centro — e é ele que estraga a amostra.
                un = sum(1 for r, _ in leituras if r < 5)
                al = sum(1 for r, _ in leituras if 5 <= r < 50)
                it = sum(1 for r, _ in leituras if r >= 50)
                rel.p(f"    → uniformes {un}  ·  com buracos {al}"
                      f"  ·  intermitentes {it}")

        # ═══ 4. LINHA DO TEMPO ═══
        rel.p(f"\n{L2}\n  4. A CADÊNCIA MUDOU AO LONGO DO TEMPO?\n{L2}")
        rel.p("""
  Linhas por dia, por semana. É aqui que aparecem as épocas — a
  virada de 18/07 (L/S), a ligação das MIMAs, e qualquer parada
  do coletor que eu não saiba que houve.""")
        for t in alvo:
            n, ct, cs, _ = info[t]
            if t not in resumo:
                continue
            t0, t1, _, _, _ = resumo[t]
            rel.p(f"\n  ── {t} " + "─" * (66 - len(t)))
            sem = {}
            for k, c in con.execute(
                    f"SELECT CAST({ct} / 604800 AS INTEGER), COUNT(*) "
                    f"FROM {t} GROUP BY 1 ORDER BY 1"):
                sem[int(k)] = c
            if not sem:
                continue
            mx = max(sem.values())
            for k in sorted(sem):
                d0 = datetime.fromtimestamp(k * 604800, timezone.utc)
                barra = "█" * max(1, int(round(28 * sem[k] / mx)))
                rel.p(f"  {d0:%d/%m/%y}  {sem[k]/7.0:>9,.0f}/dia  {barra}")

        # ═══ 5. CONSEQUÊNCIA ═══
        rel.p(f"\n{L2}\n  5. O QUE ISSO CUSTA EM AMOSTRA\n{L2}")
        rel.p("""
  Duas correções diferentes, e elas se multiplicam:

    COBERTURA — se a tabela só existe em 22% das barras, um teste
      que supõe 153 dias está usando ~34. Corrige o N por 0,22.

    INDEPENDÊNCIA — registros mais juntos que o horizonte do teste
      não são observações separadas. É o N_EF, já conhecido.

  Um teste que ignore as duas superestima a amostra pelo PRODUTO
  dos dois fatores, e é por isso que 'quase lá' vira 'longe' de
  repente. O monitor de poder precisa da cobertura real medida
  aqui, e não do total de linhas da tabela.

  ⚑ ANTES DE CONSERTAR NADA: se o bloco 2 deu razão ~1, então as
    tabelas concordam e o problema estava na minha leitura, não no
    coletor. Nesse caso o que precisa de conserto é o
    cfm_tools_regime.py, que talvez esteja jogando barras fora por
    exigir alinhamento perfeito entre os 12 símbolos.""")
        rel.p(L2)
    finally:
        rel.salvar()
        con.close()


if __name__ == "__main__":
    main()
