#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_tools_dispersao.py — as 7 exchanges dão INFORMAÇÃO ou CÓPIA?
════════════════════════════════════════════════════════════════════

 A PERGUNTA

 O CFM coleta de 7 exchanges para cobrir >80% do volume do mercado
 de perpétuos. A tese do operador: não é pelo preço — é pelos OUTROS
 sinais, funding, open interest, long/short, que são genuinamente
 diferentes em cada corretora.

 Isso está tecnicamente certo, mas divide os dados em dois grupos
 com comportamento OPOSTO:

   POSICIONAMENTO (funding, OI, L/S, CVD)
     Cada exchange tem número próprio. O OI é aditivo — o total de
     mercado não existe em corretora nenhuma isolada. Aqui os 80%
     de cobertura SÃO a informação.

   PREÇO e tudo que deriva dele (EMA, MIMA, ATR, RSI, BB, S/R, POC)
     A arbitragem mantém os perpétuos alinhados. Sete exchanges
     tendem a dar sete respostas quase iguais. Aqui os 80% podem
     ser sete cópias da mesma medida.

 ⚠ ESTA FERRAMENTA EXISTE PORQUE EU AFIRMEI ISSO SEM MEDIR.
   Disse ao Autor que "as sete dão preços quase idênticos" com base
   em teoria de arbitragem, não nos dados dele. Ele tem 152 dias de
   preço das 7 no banco — dá para medir em vez de supor. Se a
   dispersão for maior do que eu espero (e em alt de baixa liquidez
   pode ser), a escolha original dele se sustenta também para preço
   e eu estava errado.

────────────────────────────────────────────────────────────────────
 O QUE MEDE, E POR QUE CADA COISA
────────────────────────────────────────────────────────────────────

 1. DISPERSÃO DE PREÇO contra o ATR.
    Dispersão em % isolada não diz nada — 0,05% é muito ou pouco?
    Depende do quanto o ativo anda. A régua certa é a fração do ATR:
    se as exchanges discordam em 2% do ATR, é ruído de medição; se
    discordam em 40%, é informação de verdade.

 2. CONCORDÂNCIA DO ema_trend.
    A pergunta que decide não é "os preços são diferentes?", é
    "a DECISÃO mudaria?". Aqui: com que frequência o rótulo da
    Binance difere do rótulo da maioria. Se for raro, usar só a
    Binance para indicadores de preço é equivalente.

 3. DISPERSÃO DE FUNDING E OI.
    O espelho do bloco 1. Aqui a dispersão ALTA é o resultado
    desejado — prova que cada exchange traz número próprio e que
    agregar tem sentido.

 4. COBERTURA DO L/S.
    A meta dos 80% se cumpre? Só 3 das 7 publicam long/short.

 SOMENTE LEITURA.

   python cfm_tools_dispersao.py
   python cfm_tools_dispersao.py --dias 30
   python cfm_tools_dispersao.py --simbolo SOL/USDT

 Autor: o Autor, em colaboração com IA — 27/07/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone

try:
    import cfm_tools_censo as censo
except ImportError:
    print("[ERRO] cfm_tools_censo.py precisa estar na MESMA pasta.")
    sys.exit(1)

L = "─" * 70
L2 = "═" * 70


def pct(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def med(xs):
    return pct(xs, 0.5)


def main():
    ap = argparse.ArgumentParser(
        description="mede se as 7 exchanges dão informação ou cópia")
    ap.add_argument("--db")
    ap.add_argument("--dias", type=int, default=7,
                    help="janela a examinar (padrão 7)")
    ap.add_argument("--simbolo", action="append")
    ap.add_argument("--saida", default="CFM_DISPERSAO.txt")
    args = ap.parse_args()

    caminho = censo.achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db.")
        sys.exit(1)
    rel = censo.Relatorio(args.saida)
    con = censo.conectar_ro(caminho)
    corte = datetime.now(timezone.utc).timestamp() - args.dias * 86400
    filtro_sym = ""
    params = [corte]
    if args.simbolo:
        filtro_sym = " AND symbol IN (%s)" % ",".join("?" * len(args.simbolo))
        params += args.simbolo

    rel.p(L2)
    rel.p("  CFM — AS 7 EXCHANGES DÃO INFORMAÇÃO OU CÓPIA?")
    rel.p(L2)
    rel.p(f"  Rodado em: {datetime.now():%d/%m/%Y %H:%M}")
    rel.p(f"  Janela   : últimos {args.dias} dias")

    try:
        # ═══ 1. DISPERSÃO DE PREÇO ═══
        rel.p(f"\n{L2}\n  1. DISPERSÃO DE PREÇO — é ruído ou é sinal?\n{L2}")
        rel.p("""
  Para cada ciclo e símbolo, a diferença entre a maior e a menor
  cotação das exchanges, dividida pela média. E — o que importa —
  essa diferença como FRAÇÃO DO ATR do ativo.

  Regra de leitura: se a discordância entre exchanges for menos de
  ~10% do ATR, ela é menor que o ruído normal do próprio ativo e
  não carrega informação. Acima de ~30%, carrega.""")

        q = (f'SELECT cycle_id, symbol, COUNT(*), MIN(price), MAX(price), '
             f'AVG(price) FROM exchange_data '
             f'WHERE ts >= ? AND ok = 1 AND price > 0{filtro_sym} '
             f'GROUP BY cycle_id, symbol HAVING COUNT(*) >= 3')
        disp = defaultdict(list)
        n_ciclos = 0
        for cid, sym, n, mn, mx, av in con.execute(q, params):
            if not av or av <= 0:
                continue
            disp[sym].append(100.0 * (mx - mn) / av)
            n_ciclos += 1

        if not disp:
            rel.p("\n  [!] sem ciclos com 3+ exchanges na janela.")
            return

        # ATR relativo por símbolo, de cycles
        atr_rel = {}
        for sym in disp:
            r = con.execute(
                "SELECT AVG(avg_atr / avg_price) FROM cycles "
                "WHERE symbol = ? AND ts >= ? AND avg_price > 0",
                (sym, corte)).fetchone()
            atr_rel[sym] = (r[0] * 100.0) if r and r[0] else None

        rel.p(f"\n  {'SÍMBOLO':<14}{'CICLOS':>8}{'DISP p50':>10}"
              f"{'DISP p95':>10}{'ATR%':>8}{'DISP/ATR':>10}   LEITURA")
        rel.p(f"  {'-'*14}{'-'*8}{'-'*10}{'-'*10}{'-'*8}{'-'*10}   {'-'*7}")

        fracoes = []
        for sym in sorted(disp, key=lambda s: -len(disp[s])):
            v = disp[sym]
            p50, p95 = med(v), pct(v, 0.95)
            a = atr_rel.get(sym)
            if a and a > 0:
                fr = p50 / a
                fracoes.append(fr)
                leitura = ("ruído de medição" if fr < 0.10 else
                           "~ marginal" if fr < 0.30 else
                           "⭐ carrega informação")
                fr_s = f"{fr*100:.0f}%"
            else:
                fr_s, leitura = "—", ""
            rel.p(f"  {sym.replace('/USDT',''):<14}{len(v):>8,}"
                  f"{p50:>9.3f}%{p95:>9.3f}%{(a or 0):>7.3f}%"
                  f"{fr_s:>10}   {leitura}")

        if fracoes:
            # ⚠ R4 do projeto: DISTRIBUIÇÃO, não média. Uma mediana global
            #   esconderia que um token pode ser ruído e outro informação —
            #   e a decisão é por token, não para o conjunto.
            baixo = sum(1 for f in fracoes if f < 0.10)
            meio  = sum(1 for f in fracoes if 0.10 <= f < 0.30)
            alto  = sum(1 for f in fracoes if f >= 0.30)
            n = len(fracoes)
            rel.p(f"""
  DISTRIBUIÇÃO ENTRE OS {n} SÍMBOLOS (não a média — R4)
    < 10% do ATR  · ruído de medição     : {baixo:>3}  ({100.0*baixo/n:>4.0f}%)
    10-30%        · marginal             : {meio:>3}  ({100.0*meio/n:>4.0f}%)
    > 30%         · carrega informação   : {alto:>3}  ({100.0*alto/n:>4.0f}%)
    p10 {pct(fracoes,0.10)*100:.0f}%  ·  p50 {med(fracoes)*100:.0f}%  ·  p90 {pct(fracoes,0.90)*100:.0f}%""")
            if alto == 0:
                rel.p("""
  → NENHUM símbolo passa de 30%. As 7 exchanges dão essencialmente o
    mesmo preço em todo o universo. Para indicadores derivados de
    preço, coletar 7 é coletar 7 cópias — uma basta.""")
            elif baixo >= n * 0.8:
                rel.p(f"""
  → A grande maioria é ruído, mas {alto} símbolo(s) passa(m) de 30%.
    A decisão é POR TOKEN, não global: nos líquidos, uma exchange
    basta; nos de dispersão alta (veja a tabela), o agregado protege
    contra cotação isolada esquisita. Repare que dispersão alta
    costuma andar junto com baixa liquidez.""")
            elif alto >= n * 0.3:
                rel.p("""
  ⭐ EU ESTAVA ERRADO. Boa parte do universo tem discordância acima de
    30% do ATR — as exchanges NÃO dão o mesmo preço aqui. A coleta
    múltipla se justifica também para preço, e a mediana entre elas
    é mais robusta que qualquer uma isolada. Mantenha as 7.""")
            else:
                rel.p("""
  → Quadro misto. Nem "todas iguais" nem "todas diferentes". A
    redução para uma exchange perderia pouco na maioria e algo nos
    de baixa liquidez — decisão de custo-benefício, e por token.""")

        # ═══ 2. A DECISÃO MUDARIA? ═══
        rel.p(f"\n{L2}\n  2. O ema_trend DA BINANCE DIFERE DA MAIORIA?\n{L2}")
        rel.p("""
  O teste que decide de verdade. Não interessa se os preços diferem
  em algum decimal — interessa se o RÓTULO muda. Se a Binance diz
  'ALTA' e a maioria também, a informação extra das outras seis é
  zero para efeito de decisão.""")

        q2 = ('SELECT cycle_id, symbol, tf, exchange, ema_trend '
              'FROM indicators WHERE ts >= ? AND ema_trend IS NOT NULL'
              + filtro_sym.replace("symbol", "symbol"))
        grupos = defaultdict(dict)
        for cid, sym, tf, ex, tr in con.execute(q2, params):
            grupos[(cid, sym, tf)][ex] = tr

        total = iguais = sem_binance = 0
        div_por_tf = defaultdict(lambda: [0, 0])
        for (cid, sym, tf), d in grupos.items():
            if len(d) < 3:
                continue
            bina = next((v for k, v in d.items()
                         if k.lower().startswith("binance")), None)
            if bina is None:
                sem_binance += 1
                continue
            votos = defaultdict(int)
            for v in d.values():
                votos[v] += 1
            maioria = max(votos, key=votos.get)
            total += 1
            div_por_tf[tf][0] += 1
            if bina == maioria:
                iguais += 1
                div_por_tf[tf][1] += 1

        if total:
            rel.p(f"\n  grupos comparáveis (3+ exchanges): {total:,}")
            rel.p(f"  Binance = maioria                : {iguais:,}  "
                  f"({100.0*iguais/total:.1f}%)")
            rel.p(f"\n  {'TF':<8}{'GRUPOS':>9}{'CONCORDA':>10}{'%':>8}")
            rel.p(f"  {'-'*8}{'-'*9}{'-'*10}{'-'*8}")
            for tf, (n, ok) in sorted(div_por_tf.items()):
                rel.p(f"  {tf:<8}{n:>9,}{ok:>10,}{100.0*ok/n if n else 0:>7.1f}%")
            conc = iguais / total
            if conc >= 0.95:
                rel.p("""
  → A Binance concorda com a maioria em 95%+ dos casos. Para
    indicadores de PREÇO, ela sozinha é equivalente às sete. As
    outras seis custam requisição, linha de banco e risco de buraco
    sem mudar decisão nenhuma.""")
            elif conc >= 0.85:
                rel.p("""
  → Concordância alta mas não total. Em 1 de cada 7-10 casos a
    maioria discorda da Binance. Vale saber QUAIS casos — se forem
    os de baixa liquidez, a mediana entre exchanges é mais segura.""")
            else:
                rel.p("""
  ⭐ Concordância abaixo de 85%. As exchanges discordam com
    frequência relevante. Usar uma só introduziria erro de rótulo
    em mais de 1 de cada 7 leituras. Mantenha o agregado.""")
        else:
            rel.p("\n  [!] sem grupos comparáveis (precisa de 3+ exchanges).")

        # ═══ 3. FUNDING E OI ═══
        rel.p(f"\n{L2}\n  3. FUNDING E OI — aqui os 80% VALEM?\n{L2}")
        rel.p("""
  O espelho do bloco 1. Aqui dispersão ALTA é o resultado desejado:
  prova que cada exchange traz número próprio e que agregar produz
  informação que nenhuma isolada tem.""")

        qf = (f'SELECT cycle_id, symbol, COUNT(*), MIN(funding), '
              f'MAX(funding), COUNT(oi), SUM(oi), MAX(oi) '
              f'FROM exchange_data WHERE ts >= ? AND ok = 1{filtro_sym} '
              f'GROUP BY cycle_id, symbol HAVING COUNT(funding) >= 3')
        spreads, oi_ganho = [], []
        for cid, sym, n, fmn, fmx, n_oi, oi_sum, oi_max in con.execute(qf, params):
            if fmn is not None and fmx is not None:
                spreads.append(abs(fmx - fmn))
            if oi_sum and oi_max and oi_max > 0:
                oi_ganho.append(oi_sum / oi_max)

        if spreads:
            rel.p(f"\n  FUNDING — diferença entre a maior e a menor taxa")
            rel.p(f"    p50 {med(spreads):.4f} pp  ·  "
                  f"p95 {pct(spreads,0.95):.4f} pp")
            rel.p(f"    (para comparar: o limiar de funding extremo do "
                  f"config é 0,05 pp)")
            if med(spreads) >= 0.005:
                rel.p("""
    ⭐ As exchanges têm funding GENUINAMENTE diferente. Agregar as 7
       dá uma leitura de posicionamento que nenhuma isolada dá.
       A tese dos 80% se sustenta aqui.""")
            else:
                rel.p("""
    ~ Funding muito parecido entre exchanges nesta janela. Pode ser
      período calmo — vale reconferir num momento de estresse.""")

        if oi_ganho:
            g = med(oi_ganho)
            rel.p(f"\n  OPEN INTEREST — soma das exchanges ÷ maior isolada")
            rel.p(f"    mediana: {g:.2f}×")
            rel.p(f"""
    O OI é ADITIVO: o total de mercado é a soma. Usando só a maior
    exchange você enxergaria {100.0/g:.0f}% do posicionamento real.
    {'⭐ Multi-exchange é a única forma de ter esse número.' if g >= 1.5 else '~ O ganho é modesto nesta janela.'}""")

        # ═══ 4. COBERTURA DO L/S ═══
        rel.p(f"\n{L2}\n  4. LONG/SHORT — a meta dos 80% se cumpre?\n{L2}")
        ql = (f'SELECT exchange, COUNT(*), '
              f'SUM(CASE WHEN ls_long IS NOT NULL THEN 1 ELSE 0 END) '
              f'FROM exchange_data WHERE ts >= ? AND ok = 1{filtro_sym} '
              f'GROUP BY exchange ORDER BY 3 DESC')
        rel.p(f"\n  {'EXCHANGE':<14}{'LINHAS':>10}{'COM L/S':>10}{'%':>8}"
              f"   SHARE")
        rel.p(f"  {'-'*14}{'-'*10}{'-'*10}{'-'*8}   {'-'*5}")
        try:
            import cfm_config as cfg
            shares = {k: v.get("share", 0) for k, v in cfg.EXCHANGES.items()}
        except Exception:
            shares = {}
        cobertura = 0
        for ex, n, ok in con.execute(ql, params):
            ok = ok or 0
            sh = shares.get(ex, 0)
            if n and ok / n > 0.5:
                cobertura += sh
            rel.p(f"  {str(ex):<14}{n:>10,}{ok:>10,}"
                  f"{100.0*ok/n if n else 0:>7.1f}%   {sh:>3}%")
        rel.p(f"""
  COBERTURA DE VOLUME COM L/S DISPONÍVEL: ~{cobertura}%
  (soma do 'share' das exchanges que publicam o dado, do config)

  {'✔ A meta de 80% se cumpre para o L/S.' if cobertura >= 80 else f'⚠ Abaixo dos 80% pretendidos. O L/S do CFM enxerga ~{cobertura}% do mercado — e isso não é escolha, é o que as exchanges expõem.'}""")

        # ═══ VEREDITO ═══
        rel.p(f"\n{L2}\n  VEREDITO\n{L2}")
        rel.p("""
  A decisão não é "7 exchanges ou 1". É POR TIPO DE SINAL:

    POSICIONAMENTO (funding · OI · L/S · CVD)
      Cada exchange traz número próprio. Manter as 7 — é aqui que
      a cobertura de volume vira informação.

    PREÇO e derivados (EMA · MIMA · ATR · RSI · BB · S/R · POC)
      Ver blocos 1 e 2. Se a concordância for alta, reduzir para a
      Binance corta ~85% da tabela `indicators`, acelera o ciclo e
      diminui buraco de coleta, sem perder decisão.

  ⚠ E uma armadilha de análise que vale registrar: 7 exchanges dando
    o mesmo preço NÃO são 7 observações. Quem contar linhas de
    `indicators` como amostra vai inflar N por 7 em dado redundante.
    É o mesmo erro do N_EF, com outra roupa. A bancada v8 escapa
    disso porque lê `cycles` (já agregado), mas o backtest legado
    não necessariamente.""")
        rel.p(L2)
    finally:
        con.close()
        rel.salvar()


if __name__ == "__main__":
    main()
