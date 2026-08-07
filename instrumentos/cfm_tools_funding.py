#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_tools_funding.py — O FUNDING PAGA?
════════════════════════════════════════════════════════════════════

 ⚠ MUDANÇA DE PERGUNTA — leia isto antes de olhar qualquer número.

 Tudo que este projeto testou até hoje era PREVISÃO: o preço vai
 subir? o portão acerta? o pivô segura? Todas deram jogo justo ou
 nulo, e nenhuma delas está errada por isso.

 Funding não é previsão. É FLUXO DE CAIXA. Quem está vendido num
 perpétuo com funding positivo RECEBE, a cada 8 horas, tenha o
 preço ido para onde for. Não há acerto envolvido — há uma
 transferência contratual entre comprados e vendidos.

 Por isso este instrumento não tem controle pareado nem hipótese
 direcional. Ele responde três perguntas de ARITMÉTICA:

   1. Quanto o funding paga, em % ao ano?
   2. Quantos dias de funding pagam UM round-trip de taxa?
   3. A diferença de funding ENTRE EXCHANGES é grande o bastante
      para ser colhida com posições opostas — delta zero?

────────────────────────────────────────────────────────────────────
 A PERGUNTA 3 É A QUE INTERESSA, E É IDEIA DO ERIK
────────────────────────────────────────────────────────────────────

 Mesmo ativo, duas corretoras, posições opostas de mesmo tamanho:

     COMPRADO na exchange onde o funding é NEGATIVO  (recebe)
     VENDIDO  na exchange onde o funding é POSITIVO  (recebe)

 O preço cancela — se o ativo sobe, a perna vendida perde o que a
 comprada ganha. O que sobra é a DIFERENÇA de funding entre as
 duas praças, e ela é embolsada a cada janela de 8 horas.

 Não precisa de spot. Não precisa prever nada. Precisa que a
 diferença exista, seja persistente, e pague os custos.

 ⚠ E O CUSTO AQUI É DOBRADO: quatro fills (abre duas pernas, fecha
   duas). Com maker a 0,02% por ponta, são ~0,08% de ida e volta
   completa. O relatório calcula quantas janelas de funding isso
   consome ANTES de mostrar qualquer ganho.

────────────────────────────────────────────────────────────────────
 O QUE ESTE INSTRUMENTO NÃO PODE RESPONDER — e é muito
────────────────────────────────────────────────────────────────────

 O banco tem funding e preço de PERPÉTUO. Não tem spot, não tem
 livro de ofertas, não tem taxa de empréstimo. Logo:

   ⛔ NÃO mede a arbitragem clássica (spot comprado × perp vendido).
      Falta o spot.

   ⛔ NÃO mede slippage nem profundidade. Um spread de funding
      lindo em par ilíquido pode ser impossível de montar no
      tamanho que importa. O `avg_atr` e o volume não substituem
      livro.

   ⛔ NÃO mede risco de liquidação. Duas pernas opostas em
      corretoras diferentes NÃO se compensam para efeito de
      margem: cada praça olha só a sua. Um movimento forte
      liquida a perna perdedora enquanto a ganhadora fica presa
      na outra corretora. Isso é risco de RUÍNA, não de
      expectância, e nenhum número deste relatório o enxerga.

   ⛔ NÃO mede risco de contraparte, saque travado, ou mudança
      unilateral de regra da corretora.

 ⚑ Este relatório mede se a OPORTUNIDADE ARITMÉTICA existe. Se ela
   existir, a distância entre ela e um sistema que funciona ainda
   é grande, e é toda feita das quatro coisas acima.

────────────────────────────────────────────────────────────────────
 CRITÉRIO DE LEITURA — declarado antes (R5)
────────────────────────────────────────────────────────────────────

 O spread de funding entre exchanges é considerado APROVEITÁVEL se:

   · a mediana do spread pagar o custo de 4 fills em menos de
     ~7 dias de posição, E
   · o SINAL for persistente (a mesma corretora fica na ponta alta
     por horas, não alterna a cada leitura), E
   · valer nas DUAS épocas do banco (R3/T2), E
   · sobrar depois de olhar a DISTRIBUIÇÃO por símbolo, não a
     média (R4) — um par exótico carregando o número todo não é
     oportunidade, é ilusão de agregado.

 Se falhar em qualquer um dos quatro, registra-se e encerra.

 SOMENTE LEITURA.

   python cfm_tools_funding.py

 Autor: o Autor, em colaboração com IA — 28/07/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import math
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

JANELAS_ANO = 3 * 365.0          # funding a cada 8h
CUSTO_PONTA = 0.0002             # maker por ponta
FILLS_PAR = 4                    # abre 2 pernas + fecha 2
CUSTO_PAR = CUSTO_PONTA * FILLS_PAR
DIVISOR_PADRAO = "2026-07-18 21:45:00"
CAND_FUND = ("funding_rate", "funding", "rate", "fr", "taxa",
             "funding_pct", "value")


def pctl(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def med(xs):
    return pctl(xs, 0.5)


def achar_colunas(con, rel):
    """Descobre o schema de funding_history em vez de supor."""
    pi = list(con.execute("PRAGMA table_info(funding_history)"))
    if not pi:
        return None
    cols = [r[1] for r in pi]
    tipos = {r[1]: (r[2] or "").upper() for r in pi}
    rel.p(f"\n  colunas de funding_history: {', '.join(cols)}")
    cfund = None
    for c in CAND_FUND:
        for k in cols:
            if k.lower() == c:
                cfund = k
                break
        if cfund:
            break
    if cfund is None:
        for k in cols:
            if "fund" in k.lower() and "REAL" in tipos.get(k, ""):
                cfund = k
                break
    cts = next((k for k in cols if k.lower() == "ts"), None)
    csym = next((k for k in cols if k.lower() == "symbol"), None)
    cex = next((k for k in cols if k.lower() == "exchange"), None)
    if not all((cfund, cts, csym, cex)):
        rel.p(f"\n  [!] faltou coluna: taxa={cfund} ts={cts} "
              f"symbol={csym} exchange={cex}")
        return None
    rel.p(f"  usando → taxa: {cfund} · tempo: {cts} · "
          f"símbolo: {csym} · exchange: {cex}")
    return cfund, cts, csym, cex


def escala(amostra):
    """
    ⚠ O funding pode estar gravado em FRAÇÃO (0.0001) ou em PERCENTUAL
      (0.01). Confundir os dois erra o resultado por 100× — e erraria
      para o lado bonito. Decide pela magnitude típica: funding de
      perpétuo raramente passa de 0,3% por janela.
    """
    a = [abs(x) for x in amostra if x is not None and x != 0]
    if not a:
        return 1.0, "indefinida (sem valores não-nulos)"
    m = med(a)
    if m is None or m == 0:
        return 1.0, "indefinida"
    if m > 0.005:                       # 0,5% por janela em fração seria absurdo
        return 0.01, f"PERCENTUAL (mediana |fr| = {m:.4f})"
    return 1.0, f"FRAÇÃO (mediana |fr| = {m:.6f})"


def main():
    ap = argparse.ArgumentParser(description="o funding paga?")
    ap.add_argument("--db")
    ap.add_argument("--divisor", default=DIVISOR_PADRAO)
    ap.add_argument("--tol-min", type=float, default=60.0,
                    help="tolerância para casar leituras entre exchanges")
    ap.add_argument("--saida", default="CFM_FUNDING.txt")
    args = ap.parse_args()

    caminho = censo.achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db.")
        sys.exit(1)
    rel = censo.Relatorio(args.saida)
    con = censo.conectar_ro(caminho)
    div = datetime.strptime(args.divisor, "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=timezone.utc).timestamp()
    tol = args.tol_min * 60.0

    rel.p(L2)
    rel.p("  CFM — O FUNDING PAGA?")
    rel.p(L2)
    rel.p(f"  Rodado em: {datetime.now():%d/%m/%Y %H:%M}")
    rel.p(f"""
  ⚠ Isto NÃO é teste de previsão. Funding é fluxo de caixa: quem
    está vendido com funding positivo recebe, tenha o preço ido
    para onde for.

  CUSTO ASSUMIDO
    maker por ponta   : {CUSTO_PONTA:.4%}
    par completo      : {FILLS_PAR} fills = {CUSTO_PAR:.4%}
    janelas por ano   : {JANELAS_ANO:.0f}  (a cada 8h)""")

    try:
        cols = achar_colunas(con, rel)
        if not cols:
            rel.p("\n  [!] não consegui ler funding_history.")
            return
        cf, ct, cs, ce = cols

        amostra = [r[0] for r in con.execute(
            f"SELECT {cf} FROM funding_history WHERE {cf} IS NOT NULL "
            f"LIMIT 20000") if r[0] is not None]
        mult, nota = escala(amostra)
        rel.p(f"  escala detectada: {nota}  →  multiplicador {mult}")

        try:
            import cfm_config as cfg
            ok_sym = lambda s: cfg.pode_operar(s)
        except Exception:
            ok_sym = lambda s: True

        # ═══ 1. COBERTURA ═══
        rel.p(f"\n{L2}\n  1. QUEM PUBLICA FUNDING, E COM QUE FREQUÊNCIA\n{L2}")
        rel.p(f"\n  {'EXCHANGE':<14}{'LINHAS':>12}{'SÍMBOLOS':>10}"
              f"{'NÃO-NULOS':>12}{'%':>8}")
        rel.p(f"  {'-'*14}{'-'*12}{'-'*10}{'-'*12}{'-'*8}")
        for ex, n, ns, nn in con.execute(
                f"SELECT {ce}, COUNT(*), COUNT(DISTINCT {cs}), "
                f"SUM(CASE WHEN {cf} IS NOT NULL THEN 1 ELSE 0 END) "
                f"FROM funding_history GROUP BY {ce} ORDER BY 2 DESC"):
            nn = nn or 0
            rel.p(f"  {str(ex):<14}{n:>12,}{ns:>10}{nn:>12,}"
                  f"{100.0*nn/max(n,1):>7.1f}%")

        # ═══ 2. QUANTO PAGA, POR SÍMBOLO ═══
        rel.p(f"\n{L2}\n  2. QUANTO O FUNDING PAGA — por símbolo\n{L2}")
        rel.p("""
  Média do funding por janela de 8h, e o mesmo anualizado. Sinal
  POSITIVO significa que comprados pagam vendidos — quem está
  VENDIDO recebe.

  ⚠ R4: olhe a coluna por símbolo, não uma média geral. Um par
    exótico com funding altíssimo e sem liquidez não é
    oportunidade — é a média mentindo.""")

        dados = defaultdict(lambda: defaultdict(list))   # sym -> ex -> [(ts,fr)]
        for sym, ex, ts, fr in con.execute(
                f"SELECT {cs}, {ce}, {ct}, {cf} FROM funding_history "
                f"WHERE {cf} IS NOT NULL AND {ct} IS NOT NULL "
                f"ORDER BY {ct}"):
            if not ok_sym(sym):
                continue
            dados[str(sym)][str(ex)].append((float(ts), float(fr) * mult))

        rel.p(f"\n  {'SÍMBOLO':<10}{'N':>9}{'MÉDIA/8h':>11}{'p10':>10}"
              f"{'p90':>10}{'% POS':>8}{'ANUAL':>10}   PAGA A")
        rel.p(f"  {'-'*10}{'-'*9}{'-'*11}{'-'*10}{'-'*10}{'-'*8}{'-'*10}"
              f"   {'-'*6}")
        resumo = []
        for sym in sorted(dados):
            todos = [f for ex in dados[sym] for _, f in dados[sym][ex]]
            if len(todos) < 200:
                continue
            m = sum(todos) / len(todos)
            pos = sum(1 for f in todos if f > 0) / len(todos)
            anual = m * JANELAS_ANO
            resumo.append((sym, m, anual, pos, len(todos)))
            rel.p(f"  {sym.replace('/USDT',''):<10}{len(todos):>9,}"
                  f"{m:>10.5%}{pctl(todos,0.10):>9.4%}"
                  f"{pctl(todos,0.90):>9.4%}{100*pos:>7.1f}%"
                  f"{anual:>9.2%}   "
                  + ("VENDIDO" if m > 0 else "COMPRADO"))
        if resumo:
            anuais = [a for _, _, a, _, _ in resumo]
            rel.p(f"""
  DISTRIBUIÇÃO DO ANUALIZADO ENTRE OS {len(resumo)} SÍMBOLOS (R4)
    p10 {pctl(anuais,0.10):>7.2%}  ·  mediana {med(anuais):>7.2%}  ·  """
                  f"""p90 {pctl(anuais,0.90):>7.2%}

  ⚑ Um funding anualizado de X% NÃO é retorno de X%: para colhê-lo
    é preciso carregar a posição o ano inteiro, com o risco de
    preço da perna — a menos que esteja hedgeada, que é o bloco 3.""")

        # ═══ 3. O SPREAD ENTRE EXCHANGES ═══
        rel.p(f"\n{L2}\n  3. O SPREAD ENTRE EXCHANGES — a ideia do Autor\n{L2}")
        rel.p(f"""
  Para cada símbolo e cada instante em que 2+ corretoras publicam
  funding (casadas com tolerância de {args.tol_min:g} min), a
  diferença entre a MAIOR e a MENOR taxa. É o que um par
  delta-zero embolsaria por janela.

  ⚠ Casar por proximidade de tempo é aproximação: as corretoras
    não liquidam funding no mesmo instante. Uma tolerância grande
    demais compara janelas diferentes e infla o spread. Por isso
    ela é parâmetro e está impressa.""")

        rel.p(f"\n  {'SÍMBOLO':<10}{'PARES':>9}{'SPREAD p50':>12}"
              f"{'p90':>10}{'ANUAL p50':>11}{'DIAS p/ CUSTO':>15}")
        rel.p(f"  {'-'*10}{'-'*9}{'-'*12}{'-'*10}{'-'*11}{'-'*15}")
        spreads_glob = []
        desloc = []
        cnt_alto = defaultdict(int)
        cnt_baixo = defaultdict(int)
        persist = defaultdict(lambda: [0, 0])   # sym -> [iguais, total]
        for sym in sorted(dados):
            exs = [e for e in dados[sym] if len(dados[sym][e]) > 50]
            if len(exs) < 2:
                continue
            # grade de instantes: usa a exchange com mais leituras
            base_ex = max(exs, key=lambda e: len(dados[sym][e]))
            pontos = dados[sym][base_ex]
            ponteiros = {e: 0 for e in exs}
            sp, alto_ant = [], None
            iguais = tot = 0
            for t, _ in pontos:
                vals = {}
                for e in exs:
                    arr = dados[sym][e]
                    k = ponteiros[e]
                    while k + 1 < len(arr) and arr[k + 1][0] <= t:
                        k += 1
                    ponteiros[e] = k
                    # ⚠ CASAR PELO MAIS PRÓXIMO, não pelo último ANTES.
                    #   A versão anterior só olhava para trás e derrubava
                    #   em silêncio qualquer corretora que publicasse
                    #   alguns segundos DEPOIS da de referência — e o
                    #   descarte não era aleatório. Num banco onde plantei
                    #   a Bybit sempre na ponta alta, ela sumia de metade
                    #   das janelas e a persistência caiu de ~100% para
                    #   46%.
                    #   Aqui é comparação de INSTANTÂNEO entre praças, não
                    #   previsão — olhar os dois lados é correto. Qualquer
                    #   REGRA DE ENTRADA construída depois tem que voltar
                    #   a casar só para trás, senão vaza futuro.
                    cand = arr[k]
                    if k + 1 < len(arr) and \
                            abs(arr[k + 1][0] - t) < abs(cand[0] - t):
                        cand = arr[k + 1]
                    if abs(cand[0] - t) <= tol:
                        vals[e] = cand[1]
                        desloc.append(abs(cand[0] - t))
                if len(vals) < 2:
                    continue
                alto = max(vals, key=lambda e: vals[e])
                baixo = min(vals, key=lambda e: vals[e])
                sp.append(vals[alto] - vals[baixo])
                cnt_alto[alto] += 1
                cnt_baixo[baixo] += 1
                tot += 1
                if alto_ant is not None and alto == alto_ant:
                    iguais += 1
                alto_ant = alto
            if len(sp) < 200:
                continue
            persist[sym] = [iguais, tot]
            p50 = med(sp)
            anual = p50 * JANELAS_ANO
            dias = (CUSTO_PAR / p50 * 8 / 24.0) if p50 > 0 else float("inf")
            spreads_glob.append((sym, p50, anual, dias))
            rel.p(f"  {sym.replace('/USDT',''):<10}{len(sp):>9,}"
                  f"{p50:>11.5%}{pctl(sp,0.90):>9.4%}{anual:>10.2%}"
                  + (f"{dias:>14.1f}d" if dias < 1e4 else f"{'—':>15}"))

        if desloc:
            rel.p(f"""
  DESLOCAMENTO DO CASAMENTO (|Δt| entre a leitura usada e a de
  referência):  p50 {med(desloc)/60:.1f} min  ·  p90 {pctl(desloc,0.90)/60:.1f} min
  ·  máx {max(desloc)/60:.1f} min   (tolerância: {args.tol_min:g} min)

  ⚑ Se o p90 encostar na tolerância, o casamento está comparando
    janelas de funding DIFERENTES e o spread não é confiável.
    Baixe --tol-min e veja se o número sobrevive.""")

        if spreads_glob:
            ds = [d for _, _, _, d in spreads_glob]
            rel.p(f"""
  DISTRIBUIÇÃO DOS DIAS PARA PAGAR O CUSTO (R4)
    p10 {pctl(ds,0.10):.1f}d  ·  mediana {med(ds):.1f}d  ·  p90 {pctl(ds,0.90):.1f}d

  ⚑ "DIAS p/ CUSTO" = quanto tempo a posição precisa ficar aberta
    só para o spread de funding cobrir os {CUSTO_PAR:.2%} dos quatro
    fills. Antes disso o par está no prejuízo.""")

            rel.p(f"\n  PERSISTÊNCIA — a mesma corretora fica na ponta alta?")
            rel.p(f"\n  {'SÍMBOLO':<10}{'LEITURAS':>10}{'MANTEVE':>10}")
            rel.p(f"  {'-'*10}{'-'*10}{'-'*10}")
            fr_pers = []
            for sym, _, _, _ in spreads_glob:
                ig, tt = persist[sym]
                if tt < 100:
                    continue
                fr_pers.append(ig / tt)
                rel.p(f"  {sym.replace('/USDT',''):<10}{tt:>10,}"
                      f"{100.0*ig/tt:>9.1f}%")
            if fr_pers:
                rel.p(f"""
  mediana da persistência: {100*med(fr_pers):.1f}%

  ⚑ Se a ponta alta troca de corretora a cada leitura, o spread
    existe no papel e não dá para montar: você entraria e o sinal
    inverteria. Persistência alta é condição NECESSÁRIA.""")

        # ═══ 3b. O TESTE DE UNIDADE — antes de acreditar em qualquer spread
        rel.p(f"\n{L2}\n  3b. O SPREAD É REAL OU É UNIDADE DIFERENTE?\n{L2}")
        rel.p("""
  ⚠ ESTE BLOCO EXISTE PORQUE A PRIMEIRA RODADA QUASE ME ENGANOU.

  Nem toda corretora liquida funding a cada 8 horas. A Hyperliquid
  paga POR HORA, e a taxa dela é ~1/8 da dos outros pela definição,
  não por dislocação de mercado. Se as duas forem comparadas como
  se fossem a mesma unidade, aparece um spread falso de

      0,01000%  −  0,01000%/8  =  0,00875%   por janela

  que anualiza em ~9,6% e parece uma oportunidade linda.

  No banco do Autor o spread mediano do BTC deu 0,0087% e o do HYPE
  0,0087%. Bate com 0,00875 na terceira casa. Isso não é
  coincidência aceitável.

  As três tabelas abaixo decidem. Se UMA corretora aparece quase
  sempre na ponta BAIXA e a média dela for ~1/8 das demais, o
  spread do bloco 3 é artefato de unidade e não vale nada.""")

        rel.p(f"\n  MÉDIA DO FUNDING POR CORRETORA (todos os símbolos)")
        rel.p(f"\n  {'EXCHANGE':<14}{'N':>10}{'MÉDIA/leitura':>16}"
              f"{'RAZÃO vs MEDIANA':>19}   SUSPEITA")
        rel.p(f"  {'-'*14}{'-'*10}{'-'*16}{'-'*19}   {'-'*8}")
        por_ex = defaultdict(list)
        for sym in dados:
            for ex in dados[sym]:
                por_ex[ex].extend(f for _, f in dados[sym][ex])
        medias = {e: sum(v) / len(v) for e, v in por_ex.items() if len(v) > 500}
        if medias:
            ref = med([abs(m) for m in medias.values()]) or 1e-12
            for e in sorted(medias, key=lambda x: medias[x]):
                r = medias[e] / ref if ref else 0
                sus = ("⛔ ~1/8 — provável intervalo HORÁRIO"
                       if 0.05 < r < 0.30 else
                       "⚠ muito fora da escala" if (r > 3 or r < 0.05)
                       else "")
                rel.p(f"  {e:<14}{len(por_ex[e]):>10,}{medias[e]:>15.6%}"
                      f"{r:>18.2f}×   {sus}")

        rel.p(f"\n  QUEM FICA NAS PONTAS (contagem sobre todos os símbolos)")
        rel.p(f"\n  {'EXCHANGE':<14}{'PONTA ALTA':>12}{'PONTA BAIXA':>13}"
              f"{'% DAS BAIXAS':>14}")
        rel.p(f"  {'-'*14}{'-'*12}{'-'*13}{'-'*14}")
        tb = sum(cnt_baixo.values()) or 1
        for e in sorted(set(list(cnt_alto) + list(cnt_baixo)),
                        key=lambda x: -cnt_baixo.get(x, 0)):
            rel.p(f"  {e:<14}{cnt_alto.get(e,0):>12,}"
                  f"{cnt_baixo.get(e,0):>13,}"
                  f"{100.0*cnt_baixo.get(e,0)/tb:>13.1f}%")

        rel.p(f"\n  INTERVALO ENTRE MUDANÇAS DE VALOR (liquidação inferida)")
        rel.p(f"\n  {'EXCHANGE':<14}{'MUDANÇAS':>11}{'GAP p50':>11}"
              f"{'GAP p90':>11}   LEITURA")
        rel.p(f"  {'-'*14}{'-'*11}{'-'*11}{'-'*11}   {'-'*7}")
        for e in sorted(por_ex):
            gaps = []
            for sym in dados:
                arr = dados[sym].get(e)
                if not arr or len(arr) < 50:
                    continue
                ant_v, ant_t = None, None
                for t, f in arr:
                    if ant_v is None:
                        ant_v, ant_t = f, t
                        continue
                    if abs(f - ant_v) > 1e-12:
                        if ant_t is not None and t > ant_t:
                            gaps.append(t - ant_t)
                        ant_t = t
                        ant_v = f
            if len(gaps) < 30:
                continue
            g50 = med(gaps) / 3600.0
            g90 = pctl(gaps, 0.90) / 3600.0
            leit = ("~ horário" if g50 < 2 else
                    "~ 4 em 4 h" if g50 < 6 else
                    "~ 8 em 8 h" if g50 < 12 else "mais longo")
            rel.p(f"  {e:<14}{len(gaps):>11,}{g50:>10.2f}h{g90:>10.2f}h"
                  f"   {leit}")
        rel.p("""
  ⚑ COMO DECIDIR: se a corretora que domina a PONTA BAIXA for a
    mesma que tem média ~1/8 e intervalo horário, o spread do
    bloco 3 está morto — é conversão de unidade, não dislocação.
    O conserto é normalizar tudo para a MESMA janela antes de
    comparar, e refazer o bloco 3.

  ⚠ E mesmo com as unidades certas, sobra a pergunta de qual
    TAXA está gravada: a já liquidada da janela que passou, ou a
    prevista da próxima. Só a primeira é colhível.""")

        # ═══ 4. AS DUAS ÉPOCAS ═══
        rel.p(f"\n{L2}\n  4. AS DUAS ÉPOCAS (T2)\n{L2}")
        rel.p(f"\n  {'ÉPOCA':<8}{'LEITURAS':>11}{'MÉDIA/8h':>12}"
              f"{'ANUAL':>10}{'% POS':>9}")
        rel.p(f"  {'-'*8}{'-'*11}{'-'*12}{'-'*10}{'-'*9}")
        for nome, cond in (("PRÉ", lambda t: t < div),
                           ("PÓS", lambda t: t >= div)):
            vals = [f for sym in dados for ex in dados[sym]
                    for t, f in dados[sym][ex] if cond(t)]
            if len(vals) < 200:
                rel.p(f"  {nome:<8}{len(vals):>11,}   amostra insuficiente")
                continue
            m = sum(vals) / len(vals)
            rel.p(f"  {nome:<8}{len(vals):>11,}{m:>11.5%}"
                  f"{m*JANELAS_ANO:>9.2%}"
                  f"{100.0*sum(1 for v in vals if v>0)/len(vals):>8.1f}%")
        rel.p("""
  ⚑ Se as duas épocas discordarem muito, o funding mudou de regime
    e o número agrupado não serve para planejar — mesma lógica da
    R3 aplicada a qualquer outra grandeza.""")

        rel.p(f"""
{L2}
  O QUE FAZER COM ISTO
{L2}

  Se os DIAS p/ CUSTO forem pequenos (poucos dias) E a
  persistência for alta E as duas épocas concordarem, existe uma
  oportunidade ARITMÉTICA. Isso ainda não é um sistema.

  Falta, e não é pouco:
    · liquidez e livro — o spread pode não existir no tamanho
    · margem em duas praças — as pernas NÃO se compensam entre
      corretoras, e é isso que liquida quem faz esse trade
    · capital parado dividido em duas contas
    · risco de contraparte e de saque

  Se os DIAS p/ CUSTO forem grandes ou a persistência baixa,
  encerra-se aqui, e a resposta é: o funding entre estas
  corretoras não paga o custo de montar o par.
{L2}""")
    finally:
        rel.salvar()
        con.close()


if __name__ == "__main__":
    main()
