#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_tools_funding_carry.py — O DELTA-ZERO PAGA O PRÓPRIO CUSTO?
════════════════════════════════════════════════════════════════════

 A IDEIA A SER TESTADA (do Autor)

 Mesmo ativo, duas corretoras, posições opostas. Delta zero: o preço
 pode ir para onde quiser. O que se recebe é o DIFERENCIAL de
 funding entre as duas praças.

 ⛔ E A PRIMEIRA COISA A DIZER É QUE "NÃO DEPENDE DE PREVER NADA"
   É FALSO — e a frase foi minha, generosa demais.

   Delta-zero elimina a previsão de PREÇO. Mas para pagar, o
   diferencial precisa PERSISTIR na mesma direção tempo suficiente
   para amortizar a entrada. Isso é aposta em persistência, que é
   previsão com outro nome. O teste abaixo mede exatamente isso.

────────────────────────────────────────────────────────────────────
 A ARITMÉTICA QUE DECIDE, ANTES DE QUALQUER ESTATÍSTICA
────────────────────────────────────────────────────────────────────

     abrir long A  +  abrir short B    0,10%   (taker 0,05% × 2)
     fechar as duas pernas             0,10%
                                       ─────
                                       0,20%   antes de qualquer ganho

 Então a pergunta não é "qual o diferencial médio". É:

     O diferencial acumulado durante o período de permanência
     supera 0,20%?

 Se o diferencial típico for 0,005%/dia, são 40 dias só para
 empatar. Se for 0,05%/dia, são 4 dias. A diferença entre morto e
 vivo é uma ordem de grandeza, e ela se mede.

 ⚠ E O CAPITAL FICA PRESO NOS DOIS LADOS. O retorno sobre capital
   empregado é aproximadamente METADE do diferencial nominal, porque
   se deposita margem em A e em B. Este relatório mostra o número
   nominal e o dividido por dois, lado a lado.

────────────────────────────────────────────────────────────────────
 AS TRÊS TRAVAS QUE ESTE INSTRUMENTO CARREGA
────────────────────────────────────────────────────────────────────

 1. NORMALIZAR OS INTERVALOS — ou nada abaixo vale nada.

    Medido em 29/07/2026:  Binance 4h · Bybit 4h · Bitget 8h
                           OKX 8h · Gate 8h · Hyperliquid 1h

    Três intervalos diferentes convivendo. Somar 1h com 8h como se
    fosse a mesma unidade foi o que fabricou o "spread de 0,0087%"
    que quase virou oportunidade em 28/07. Aqui tudo é convertido
    para **% por dia** antes de qualquer comparação.

    ⚠ O intervalo é MEDIDO da tabela `funding_liquidado` quando há
      dados. A tabela declarada é só fallback, e sai avisando.

 2. A ESCALA É MEDIDA, NÃO SUPOSTA. `exchange_data.funding` está em
    PERCENTUAL e `funding_liquidado.taxa` em FRAÇÃO. Confundir erra
    por 100× e erraria para o lado bonito. O script olha a
    magnitude e decide, imprimindo o que decidiu.

 3. A DIREÇÃO É ESCOLHIDA NO INSTANTE DA ENTRADA, nunca com o
    resultado na mão. Em t você observa o sinal do diferencial e
    entra do lado que paga. É o que dá para fazer ao vivo.
    Escolher o par e o lado depois de ver o resultado seria
    fabricar uma borda que não existe.

────────────────────────────────────────────────────────────────────
 O QUE ESTE TESTE **NÃO** COBRE
────────────────────────────────────────────────────────────────────

 · risco de liquidação numa perna se os perps divergirem de preço
 · custo de manter margem, e chamada de margem no lado perdedor
 · slippage real e profundidade de livro nos exóticos
 · o fato de a coluna histórica ser PREVISÃO, não taxa liquidada —
   por isso o bloco 1 valida o proxy contra os dados reais de
   `funding_liquidado`, onde eles se sobrepõem

 Todos esses empurram o resultado para BAIXO. Se o teste der
 negativo, os itens acima não salvam. Se der positivo, eles ainda
 precisam ser enfrentados um a um.

 SOMENTE LEITURA.

   python cfm_tools_funding_carry.py
   python cfm_tools_funding_carry.py --dias 120 --custo 0.20

 Autor: o Autor, em colaboração com IA — 31/07/2026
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

# fallback SÓ se funding_liquidado não tiver dados. Medido em 29/07.
INTERVALO_DECLARADO = {
    "binance": 4.0, "bybit": 4.0, "bitget": 8.0,
    "okx": 8.0, "gate": 8.0, "hyperliquid": 1.0, "bingx": 8.0,
}


def pctl(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def med(xs):
    return pctl(xs, 0.5)


def base(s):
    return str(s).split("/")[0].split(":")[0].upper()


def main():
    ap = argparse.ArgumentParser(description="o carry de funding paga o custo?")
    ap.add_argument("--db")
    ap.add_argument("--dias", type=float, default=120.0)
    ap.add_argument("--custo", type=float, default=0.20,
                    help="custo round-trip das 4 pernas, em %% (padrão 0,20)")
    ap.add_argument("--saida", default="CFM_FUNDING_CARRY.txt")
    args = ap.parse_args()

    caminho = censo.achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db.")
        sys.exit(1)
    rel = censo.Relatorio(args.saida)
    con = censo.conectar_ro(caminho)
    corte = datetime.now(timezone.utc).timestamp() - args.dias * 86400

    rel.p(L2)
    rel.p("  CFM — O CARRY DE FUNDING PAGA O PRÓPRIO CUSTO?")
    rel.p(L2)
    rel.p(f"  Rodado em: {datetime.now():%d/%m/%Y %H:%M}")
    rel.p(f"  Janela   : últimos {args.dias:g} dias")
    rel.p(f"  Custo    : {args.custo:.3f}% round-trip (4 pernas)")

    try:
        # ═══ 1. INTERVALO POR CORRETORA — MEDIDO ═══
        rel.p(f"\n{L2}\n  1. QUAL O INTERVALO DE CADA PRAÇA?\n{L2}")
        rel.p("""
  Sem isto, nada abaixo vale nada. Uma taxa de 0,01% a cada 1h é
  OITO VEZES uma taxa de 0,01% a cada 8h. Somar as duas como se
  fossem a mesma coisa foi o que fabricou o "spread de 0,0087%"
  que quase virou oportunidade em 28/07.""")
        # ⛔ O ERRO DA v1, E ELE FABRICOU UM ACHADO INTEIRO.
        #   A v1 media `SELECT DISTINCT funding_ts ... WHERE exchange=?`,
        #   SEM filtrar por símbolo. Mas símbolos diferentes na MESMA
        #   praça liquidam em horários diferentes — a Binance usa 1h em
        #   alguns pares, 4h em outros e 8h no padrão. Misturando todos,
        #   os timestamps viram uma grade densa e a mediana dos
        #   intervalos colapsa para 1h.
        #
        #   Em 01/08 isso mediu binance=1h, bitget=1h e gate=1h, contra
        #   4h, 8h e 8h medidos em 29/07 no MESMO banco. A normalização
        #   é `taxa × 24/intervalo`: usar 1h onde são 8h infla por 8×.
        #   Resultado: a Bitget apareceu em 4 dos 5 melhores pares e o
        #   veredito saiu "SOBREVIVE À ARITMÉTICA".
        #
        #   Era o erro do "spread de 0,0087%" de 28/07 — o mesmo que
        #   este instrumento existe para impedir — reproduzido pela
        #   medição do próprio instrumento.
        #
        # ⚑ O INTERVALO É PROPRIEDADE DO PAR (praça, símbolo), nunca da
        #   praça sozinha.
        intervalo = {}          # (exchange, symbol_base) -> horas
        iv_por_ex = defaultdict(list)
        try:
            for ex, sym in con.execute(
                    "SELECT DISTINCT exchange, symbol FROM funding_liquidado"):
                ts = [r[0] for r in con.execute(
                    "SELECT DISTINCT funding_ts FROM funding_liquidado "
                    "WHERE exchange=? AND symbol=? ORDER BY funding_ts",
                    (ex, sym))]
                g = [(b - a) / 3600.0 for a, b in zip(ts, ts[1:]) if b > a]
                m = med(g)
                if m and m > 0.4:
                    # ⚠ encaixa no intervalo CANÔNICO mais próximo. Uma
                    #   liquidação perdida na coleta produziria mediana
                    #   de 12h onde são 8h, e 12 não existe como
                    #   intervalo de funding em praça nenhuma.
                    canon = min((1.0, 2.0, 4.0, 8.0), key=lambda c: abs(c - m))
                    if abs(canon - m) <= 0.35 * canon:
                        k = (str(ex).lower(), base(sym))
                        intervalo[k] = canon
                        iv_por_ex[str(ex).lower()].append(canon)
        except Exception:
            pass
        medido = set(iv_por_ex)
        rel.p(f"\n  {'CORRETORA':<14}{'SÍMBOLOS':>9}   INTERVALOS ENCONTRADOS")
        rel.p(f"  {'-'*14}{'-'*9}   {'-'*38}")
        exs = sorted({str(e[0]).lower() for e in con.execute(
            "SELECT DISTINCT exchange FROM exchange_data WHERE ts >= ?",
            (corte,))})
        for ex in sorted(set(list(iv_por_ex) + exs)):
            v = iv_por_ex.get(ex, [])
            if v:
                cont = defaultdict(int)
                for x in v:
                    cont[x] += 1
                det = " · ".join(f"{k:g}h ×{cont[k]}" for k in sorted(cont))
                aviso = "   ⚠ MISTURA" if len(cont) > 1 else ""
                rel.p(f"  {ex:<14}{len(v):>9}   {det}{aviso}")
            else:
                rel.p(f"  {ex:<14}{0:>9}   ⛔ nenhum símbolo medido")
        rel.p(f"""
  ⚑ O INTERVALO É DO PAR (praça, símbolo), NUNCA DA PRAÇA SOZINHA.
    Onde aparecer "MISTURA", aquela corretora usa intervalos
    diferentes conforme o símbolo — e é exatamente isso que a v1
    deste script apagou, medindo `DISTINCT funding_ts` por praça e
    obtendo 1h para todo mundo. A normalização é ×24/intervalo:
    tratar 8h como 1h infla a taxa por OITO.""")
        n_sem = 0
        if not intervalo:
            rel.p("""
  ⛔ NENHUM par (praça, símbolo) com intervalo medido.
     Sem isso não há normalização possível e qualquer número
     abaixo seria invenção. `funding_liquidado` começou em
     29/07/2026 — precisa de alguns dias para dar intervalo.""")
            return

        # ═══ 2. A ESCALA — MEDIDA, NÃO SUPOSTA ═══
        rel.p(f"\n{L2}\n  2. A COLUNA ESTÁ EM % OU EM FRAÇÃO?\n{L2}")
        vals = [abs(r[0]) for r in con.execute(
            "SELECT funding FROM exchange_data WHERE ts >= ? AND "
            "funding IS NOT NULL AND funding != 0 LIMIT 20000", (corte,))]
        if not vals:
            rel.p("\n  ⛔ nenhum funding na janela. Nada a medir.")
            return
        m = med(vals)
        # funding típico ≈ 0,01% = 1e-4 em fração
        escala = 1.0 if m > 1e-3 else 100.0
        rel.p(f"""
  |funding| mediano na coluna : {m:.8f}
  leitura                     : {'PERCENTUAL (×1)' if escala == 1 else 'FRAÇÃO (×100 para virar %)'}
  fator aplicado              : ×{escala:g}

  ⚠ Confundir os dois erra por 100× — e erraria para o lado bonito.""")

        # ═══ 3. O PROXY É VÁLIDO? ═══
        rel.p(f"\n{L2}\n  3. A COLUNA HISTÓRICA SERVE DE PROXY?\n{L2}")
        rel.p("""
  `exchange_data.funding` é a PREVISÃO, que flutua a cada ~3 min.
  `funding_liquidado.taxa` é o que foi PAGO. A previsão só serve
  como proxy se, perto da liquidação, ela convergir para o valor
  pago. Isso é checável onde as duas existem.""")
        # ⛔ POR PRAÇA, NUNCA AGREGADO. A v2 media o erro do proxy no
        #   conjunto todo e devolveu 1,5% — parecia ótimo. Mas uma
        #   única praça com problema de UNIDADE some na média das
        #   outras seis, e foi justamente uma praça sozinha
        #   (hyperliquid) que carregou os quatro pares positivos.
        #   É o mesmo erro do par afogado na mediana agregada, que eu
        #   corrigi na seção 5b e deixei aqui.
        try:
            por_ex_proxy = defaultdict(list)
            for ex, sym, fts, taxa in con.execute(
                    "SELECT exchange, symbol, funding_ts, taxa "
                    "FROM funding_liquidado ORDER BY funding_ts DESC "
                    "LIMIT 4000"):
                r = con.execute(
                    "SELECT funding FROM exchange_data WHERE exchange=? AND "
                    "symbol=? AND ts BETWEEN ? AND ? AND funding IS NOT NULL "
                    "ORDER BY ts DESC LIMIT 1",
                    (ex, sym, fts - 900, fts + 60)).fetchone()
                if r and r[0] is not None:
                    liq_pp = float(taxa) * 100.0
                    prev_pp = float(r[0]) * escala
                    if abs(liq_pp) > 1e-9:
                        por_ex_proxy[str(ex).lower()].append((liq_pp, prev_pp))
            if not por_ex_proxy:
                rel.p("""
  ~ nenhum par comparável. `funding_liquidado` começou em 29/07 e
    ainda é novo. O proxy NÃO foi validado — tudo abaixo vale como
    ORDEM DE GRANDEZA, não como medida.""")
            else:
                rel.p(f"\n  {'CORRETORA':<14}{'PARES':>7}{'RAZÃO prev/liq':>16}"
                      f"{'ERRO REL':>10}   LEITURA")
                rel.p(f"  {'-'*14}{'-'*7}{'-'*16}{'-'*10}   {'-'*24}")
                suspeitas = []
                for ex in sorted(por_ex_proxy):
                    v = por_ex_proxy[ex]
                    razoes = [p / l for l, p in v if abs(l) > 1e-9]
                    difs = [abs(l - p) for l, p in v]
                    mags = [abs(l) for l, _ in v]
                    rz = med(razoes)
                    err = 100 * med(difs) / max(med(mags), 1e-9)
                    # ⚠ razão longe de 1 é ERRO DE UNIDADE, não ruído.
                    #   8× ou 1/8 é exatamente a confusão 1h ↔ 8h.
                    if rz is None:
                        leitura = "—"
                    elif 0.8 <= rz <= 1.25:
                        leitura = "✔ mesma unidade"
                    else:
                        leitura = f"⛔ UNIDADE ERRADA (~{rz:.2f}×)"
                        suspeitas.append((ex, rz))
                    rel.p(f"  {ex:<14}{len(v):>7}{(rz if rz else 0):>16.3f}"
                          f"{err:>9.1f}%   {leitura}")
                if suspeitas:
                    nomes = ", ".join(f"{e} (~{r:.2f}×)" for e, r in suspeitas)
                    rel.p(f"""
  ⛔ UNIDADE INCOMPATÍVEL EM: {nomes}

     A previsão e a taxa paga NÃO estão na mesma escala nessas
     praças. Qualquer diferencial calculado contra elas mede a
     unidade, não o mercado — e uma razão perto de 8 ou de 1/8 é a
     assinatura exata da confusão 1h ↔ 8h.

     ⚠ ESTAS PRAÇAS SAEM DO TESTE ABAIXO. Melhor perder um par do
       que fabricar um achado com ele.""")
                    for ex, _ in suspeitas:
                        for k in [k for k in intervalo if k[0] == ex]:
                            intervalo.pop(k, None)
                else:
                    rel.p("""
  ✔ Todas as praças com dado suficiente estão na mesma escala entre
    previsão e taxa paga.""")
        except Exception as e:
            rel.p(f"\n  ~ não deu para validar o proxy ({e}).")

        # ═══ 4. TAXA POR DIA, POR PRAÇA ═══
        rel.p(f"\n{L2}\n  4. TAXA NORMALIZADA — % POR DIA\n{L2}")
        # amostra: uma leitura por (símbolo, praça, hora)
        serie = defaultdict(dict)          # (sym,ex) -> {hora: taxa_dia}
        fora = defaultdict(int)
        for sym, ex, ts, f in con.execute(
                "SELECT symbol, exchange, ts, funding FROM exchange_data "
                "WHERE ts >= ? AND funding IS NOT NULL AND ok=1 ORDER BY ts",
                (corte,)):
            e, s = str(ex).lower(), base(sym)
            iv = intervalo.get((e, s))
            if iv is None:
                # ⚠ FICA DE FORA, E DECLARADO. A alternativa seria
                #   chutar o intervalo da praça — que é precisamente o
                #   erro que produziu o achado falso de 01/08.
                fora[(e, s)] += 1
                continue
            # ⚠ % POR DIA: a taxa é por INTERVALO. 24/intervalo converte.
            serie[(s, e)][int(float(ts) // 3600)] = \
                float(f) * escala * (24.0 / iv)
        if fora:
            n_l = sum(fora.values())
            exs_f = sorted({e for e, _ in fora})
            rel.p(f"""
  ⚠ FORA por intervalo não medido: {len(fora)} par(es) (praça,símbolo),
    {n_l:,} leitura(s) — praças: {', '.join(exs_f[:8])}
    Elas voltam quando `funding_liquidado` tiver liquidações
    suficientes para medir o intervalo delas.""")
        if not serie:
            rel.p("""
  ⛔ SEM SÉRIE UTILIZÁVEL — nenhum par tem intervalo medido.
     Isto NÃO é um resultado negativo sobre o carry. É ausência de
     medida, e as duas coisas não se confundem.""")
            return
        por_ex = defaultdict(list)
        for (s, e), d in serie.items():
            por_ex[e].extend(d.values())
        rel.p(f"\n  {'CORRETORA':<14}{'AMOSTRAS':>10}{'%/DIA p50':>12}"
              f"{'p10':>10}{'p90':>10}")
        rel.p(f"  {'-'*14}{'-'*10}{'-'*12}{'-'*10}{'-'*10}")
        for e in sorted(por_ex):
            v = por_ex[e]
            rel.p(f"  {e:<14}{len(v):>10,}{med(v):>12.5f}"
                  f"{pctl(v,0.10):>10.5f}{pctl(v,0.90):>10.5f}")

        # ═══ 5. ⭐ O TESTE: ENTRAR, SEGURAR, CONTAR ═══
        rel.p(f"\n{L2}\n  5. ⭐ ENTRANDO PELO SINAL DO MOMENTO, PAGA?\n{L2}")
        rel.p(f"""
  Em cada instante t, para cada par de praças e cada símbolo:
  observa-se o SINAL do diferencial e entra-se do lado que paga.
  Segura H dias. Acumula o diferencial e desconta {args.custo:.2f}%.

  ⚠ A direção é escolhida em t, com o que se sabe em t. Escolher o
    par e o lado depois de ver o resultado fabricaria uma borda que
    não existe — e este projeto já matou achados assim antes.""")

        simbolos = sorted({s for s, _ in serie})
        praças = sorted({e for _, e in serie})
        HS = [1, 3, 7, 14, 30]
        rel.p(f"\n  {'H (dias)':<10}{'ENTRADAS':>10}{'MEDIANA':>12}"
              f"{'% > 0':>9}{'p90':>11}   VEREDITO")
        rel.p(f"  {'-'*10}{'-'*10}{'-'*12}{'-'*9}{'-'*11}   {'-'*22}")

        import random as _rnd

        def simular(H, filtro=None, moeda=False, semente=11):
            """filtro=(a,b) restringe ao par. moeda=True escolhe o lado
            no cara-ou-coroa, ignorando o sinal observado."""
            r = _rnd.Random(semente)
            res = []
            for s in simbolos:
                for i, a in enumerate(praças):
                    for b in praças[i + 1:]:
                        if filtro and (a, b) != filtro:
                            continue
                        da, db = serie.get((s, a)), serie.get((s, b))
                        if not da or not db:
                            continue
                        horas = sorted(set(da) & set(db))
                        if len(horas) < 24 * (H + 1):
                            continue
                        # passo de 6h entre entradas: amostras muito
                        # sobrepostas inflam a contagem sem informação
                        for k in range(0, len(horas) - 24 * H, 6):
                            h0 = horas[k]
                            d0 = da[h0] - db[h0]
                            if d0 == 0:
                                continue
                            lado = (r.choice((1.0, -1.0)) if moeda
                                    else (1.0 if d0 > 0 else -1.0))
                            jan = horas[k:k + 24 * H]
                            if len(jan) < 24 * H * 0.8:
                                continue
                            acum = lado * sum(
                                (da[h] - db[h]) for h in jan) / len(jan) * H
                            res.append(acum - args.custo)
            return res

        resumo, resumo_par = {}, []
        for H in HS:
            res = simular(H)
            if not res:
                rel.p(f"  {H:<10}{'—':>10}{'—':>12}{'—':>9}{'—':>11}"
                      f"   sem amostra")
                continue
            m50, p90 = med(res), pctl(res, 0.90)
            frac = 100.0 * sum(1 for x in res if x > 0) / len(res)
            v = "✔ paga" if m50 > 0 else "⛔ não paga"
            resumo[H] = (m50, frac, p90, len(res))
            rel.p(f"  {H:<10}{len(res):>10,}{m50:>+12.4f}{frac:>8.1f}%"
                  f"{p90:>+11.4f}   {v}")

        # ⚠ N NÃO É TAMANHO DE AMOSTRA AQUI. Com janela de H dias e
        #   entrada a cada 6h, duas entradas consecutivas compartilham
        #   quase toda a janela. Em 120 dias de dado, H=30 cabe 4 vezes
        #   sem sobrepor — as 18.778 "entradas" do relatório de 01/08
        #   eram, na prática, ~4 observações independentes por par.
        #   Reportar N bruto ao lado de uma mediana positiva é convite
        #   a acreditar em precisão que não existe.
        rel.p(f"\n  {'H (dias)':<10}{'N BRUTO':>10}{'INDEPENDENTES':>15}"
              f"   (janelas que não se sobrepõem, por par)")
        rel.p(f"  {'-'*10}{'-'*10}{'-'*15}")
        for H in HS:
            if H in resumo:
                n_ind = max(1, int(args.dias / H))
                marca = "  ⚠ poucas" if n_ind < 8 else ""
                rel.p(f"  {H:<10}{resumo[H][3]:>10,}{n_ind:>15}{marca}")
        rel.p("""
  MEDIANA = resultado líquido em % do notional, já descontado o
  custo. p90 = o décimo melhor caso em cada cem.

  ⚠ Com poucas janelas independentes, a mediana é uma medida frouxa.
    H = 30 em 120 dias de dado são QUATRO períodos — e quatro
    períodos não distinguem borda de regime de mercado.""")

        # ═══ 5b. POR PAR — A MEDIANA AGREGADA AFOGA O PAR QUE PAGA ═══
        # ⛔ ERRO PEGO NA CALIBRAÇÃO: plantei um spread estrutural de
        #   0,08%/dia em 4 dos 10 pares e a mediana agregada mostrou
        #   +0,035%. Os 6 pares neutros puxaram a mediana para perto
        #   de zero e o efeito real quase desapareceu.
        #   Mediana sobre todos os pares responde "o carry paga EM
        #   GERAL", que não é a pergunta. A pergunta é se ALGUM par
        #   paga — e essa exige a tabela por par.
        if resumo:
            Hb = max(resumo, key=lambda h: resumo[h][0])
            rel.p(f"\n{L}\n  5b. POR PAR DE PRAÇAS, em H = {Hb} dia(s)\n{L}")
            rel.p(f"""
  ⚠ A mediana agregada acima responde "o carry paga em geral". Não é
    a pergunta. A pergunta é se ALGUM par paga — e par neutro afoga
    par bom na mediana.

  ⚠ E COMPARAR COM CONTROLE: a coluna MOEDA entra do lado sorteado
    em vez do lado que o sinal indica. Se as duas colunas derem
    igual, seguir o sinal não acrescenta nada — o que sobrar é
    deriva estrutural, não decisão.""")
            linhas_par = []
            for i, a in enumerate(praças):
                for b in praças[i + 1:]:
                    r1 = simular(Hb, filtro=(a, b))
                    if len(r1) < 30:
                        continue
                    r0 = simular(Hb, filtro=(a, b), moeda=True)
                    linhas_par.append((med(r1), f"{a}×{b}", med(r0),
                                       len(r1),
                                       100.0 * sum(1 for x in r1 if x > 0)
                                       / len(r1)))
            linhas_par.sort(reverse=True)
            rel.p(f"\n  {'PAR':<22}{'PELO SINAL':>12}{'MOEDA':>11}"
                  f"{'% > 0':>8}{'N':>9}")
            rel.p(f"  {'-'*22}{'-'*12}{'-'*11}{'-'*8}{'-'*9}")
            for m1, nome, m0, n_, fr in linhas_par:
                marca = "  ⭐" if m1 > 0 else ""
                rel.p(f"  {nome:<22}{m1:>+12.4f}{m0:>+11.4f}"
                      f"{fr:>7.1f}%{n_:>9,}{marca}")
            n_pares = len(linhas_par)
            n_pos = sum(1 for m1, *_ in linhas_par if m1 > 0)
            p_fam_par = 1 - (0.95 ** max(n_pares, 1))
            # ── quantas PRAÇAS distintas aparecem entre os positivos ──
            praças_pos = set()
            for m1, nome, *_ in linhas_par:
                if m1 > 0:
                    praças_pos.update(nome.split("×"))
            rel.p(f"""
  {n_pares} par(es) testado(s) · {n_pos} com mediana positiva
  chance de ao menos 1 positivo por acaso, a 5% : {100*p_fam_par:.0f}%

  ⛔ E CONCENTRAÇÃO NUMA PRAÇA **NÃO** DISTINGUE EFEITO DE ACASO.
     Os pares COMPARTILHAM praças: se uma flutuar para cima por
     sorte, TODOS os pares dela ficam positivos de uma vez.

     Medido em bancos sintéticos SEM efeito nenhum: 15 de 20
     sementes produzem ao menos um falso positivo, e em 14 dessas
     15 uma única praça aparece em TODOS os positivos.

     Ou seja: o padrão "uma praça domina o topo" é exatamente o que
     o acaso produz aqui. Ele indica artefato DE PRAÇA — que pode
     ser real ou sorte — e nunca serve como evidência de efeito.""")
            # ⛔ A v1 AVISAVA E NÃO TRAVAVA. Na bateria de 20 sementes,
            #   o banco SEM efeito passou em 15 delas porque bastava
            #   "algum par com mediana positiva". Aviso que não trava é
            #   decoração — foi o mesmo defeito do screener R13, e lá
            #   já tinha sido consertado.
            if n_pos and n_pares >= 6:
                rel.p(f"""
  ⛔ PROMOÇÃO SUSPENSA POR MÚLTIPLA COMPARAÇÃO.
     Com {n_pares} pares e {100*p_fam_par:.0f}% de chance de ao menos um
     positivo por acaso, nenhum par pode ser tratado como achado
     sem replicar numa janela que NÃO foi usada para escolhê-lo.

     (Sem esta trava, esta rodada teria promovido:
      {', '.join(n for m1, n, *_ in linhas_par[:4] if m1 > 0)})""")
            resumo_par = linhas_par

        # ═══ 6. O VEREDITO ═══
        rel.p(f"\n{L2}\n  VEREDITO\n{L2}")
        if not resumo:
            rel.p("\n  ⛔ sem amostra suficiente para concluir.")
            return
        melhor_H = max(resumo, key=lambda h: resumo[h][0])
        m50, frac, p90, n = resumo[melhor_H]
        # ⚑ O VEREDITO OLHA O MELHOR PAR, não a mediana agregada — foi
        #   o que a calibração mostrou ser necessário.
        mp = resumo_par[0] if resumo_par else None
        rel.p(f"""
  melhor período de permanência : {melhor_H} dia(s)
  mediana agregada (todos pares): {m50:+.4f}% do notional
  entradas positivas            : {frac:.1f}%  ({n:,} entradas)""")
        if mp:
            m1, nome, m0, n_, fr = mp
            # ⚑ ANUALIZAR SOBRE CAPITAL É O QUE DECIDE. Um número como
            #   "+0,38% do notional" soa bem e não diz nada: falta em
            #   quanto tempo, e sobre quanto capital. Delta-zero prende
            #   margem nas DUAS praças, então o capital é ~2× o
            #   notional. E H dias por operação limita quantas vezes o
            #   ciclo se repete no ano.
            cap = m1 / 2.0
            ciclos_ano = 365.0 / max(melhor_H, 1)
            anual = ((1 + cap / 100.0) ** ciclos_ano - 1) * 100.0
            rel.p(f"""
  MELHOR PAR                    : {nome}
    pelo sinal                  : {m1:+.4f}% do notional
    controle (moeda)            : {m0:+.4f}%
    diferença sinal − moeda     : {m1-m0:+.4f}%   ← o que a DECISÃO agrega
    sobre CAPITAL empregado (÷2): {cap:+.4f}% por {melhor_H} dia(s)

  ⭐ RETORNO ANUALIZADO SOBRE CAPITAL : {anual:+.2f}% a.a.
     ({ciclos_ano:.1f} ciclos por ano, capital preso nas duas praças)""")

            # ── O TETO: e se o custo de entrada não existisse? ──
            # ⚑ A mediana melhora de forma MONOTÔNICA com H — de
            #   −0,19 em H=1 até −0,12 em H=30 no banco real. Isso não
            #   é um H ótimo: é a curva de diluição do custo fixo.
            #   Quanto mais tempo segura, menos os 0,20% pesam.
            #   Ou seja: a permanência ideal é NÃO SAIR — e aí a
            #   pergunta certa deixa de ser "quanto rende em H dias"
            #   e passa a ser "qual o teto quando o custo some".
            #   Sem este bloco, o relatório responde a pergunta errada
            #   com precisão.
            try:
                a_, b_ = nome.split("×")
                dif_dia = []
                for s in simbolos:
                    da, db = serie.get((s, a_)), serie.get((s, b_))
                    if not da or not db:
                        continue
                    hs = sorted(set(da) & set(db))
                    if len(hs) < 24:
                        continue
                    d = [da[h] - db[h] for h in hs]
                    dif_dia.append(abs(med(d)))
                if dif_dia:
                    dd = med(dif_dia)
                    teto_not = dd * 365.0
                    teto_cap = teto_not / 2.0
                    rel.p(f"""
  ── O TETO (custo de entrada → 0, posição mantida) ──

  diferencial bruto do par      : {dd:.5f} %/dia
  sobre notional, ao ano        : {teto_not:+.2f}%
  sobre CAPITAL (÷2), ao ano    : {teto_cap:+.2f}%   ← O TETO REAL

  ⚠ Este é o número que importa, e ele é o MÁXIMO ABSOLUTO: supõe
    posição mantida para sempre, custo de entrada diluído a zero,
    zero slippage, zero custo de margem, zero risco de liquidação
    e o diferencial mantendo a direção indefinidamente.
    Nenhuma dessas suposições é verdadeira. O número real fica
    ABAIXO disto, nunca acima.""")
                    if teto_cap < 15.0:
                        rel.p(f"""
  ⛔ O TETO É {teto_cap:.2f}% AO ANO SOBRE CAPITAL.
     Não é questão de afinar parâmetro, escolher melhor o momento
     ou segurar mais tempo — {teto_cap:.2f}% é o limite superior da
     ideia inteira, no cenário mais generoso possível.
     Operar duas praças em simultâneo, com capital travado nos dois
     lados e risco de liquidação numa perna, por menos que renda
     fixa, é assumir risco para render menos que ficar parado.""")
            except Exception:
                pass
            if anual < 15.0:
                rel.p(f"""
  ⚠ {anual:.2f}% ao ano é MENOS que renda fixa, e isto é o cenário
    otimista: sem slippage, sem custo de margem, sem risco de
    liquidação numa perna, com taxa de PREVISÃO em vez de paga.
    Operar duas praças simultaneamente por esse prêmio é assumir
    risco de execução para render menos que ficar parado.""")
            if m1 > 0 and abs(m1 - m0) < abs(m1) * 0.25:
                rel.p("""
  ⚠ O CONTROLE EMPATA COM O SINAL. O que este par rende não vem de
    escolher o lado — vem de deriva estrutural que existiria
    entrando ao acaso. Isso não é estratégia, é característica da
    praça, e ela pode inverter sem aviso.""")
        m50 = mp[0] if mp else m50
        if m50 <= 0:
            rel.p(f"""
  ⛔ NÃO PAGA. Em nenhum período de permanência o diferencial
     acumulado cobre os {args.custo:.2f}% de entrada e saída.

     E este é o cenário OTIMISTA: não há aqui slippage, nem custo
     de margem, nem risco de liquidação numa perna, nem o fato de
     a série histórica ser previsão em vez de taxa paga. Todos
     empurram para baixo.

  ⚑ A checagem de alcance (R17) foi feita ANTES de investir 30 dias
    esperando `funding_liquidado` encher. Era essa a função dela.""")
        elif m50 < args.custo * 0.5:
            rel.p(f"""
  ~ MARGEM ESTREITA. Paga, mas por menos que metade do próprio
    custo de entrada. Neste projeto, toda margem estreita virou
    custo quando o resto do mundo real entrou na conta.
    Não descarta — mas exige os 30 dias de `funding_liquidado` e
    um teste com taxa PAGA antes de qualquer coisa.""")
        else:
            rel.p(f"""
  ✔ SOBREVIVE À ARITMÉTICA. O diferencial cobre o custo com folga
    em {melhor_H} dia(s) de permanência.

    ⚠ ISSO NÃO É SINAL VERDE. É permissão para o próximo teste:
      esperar `funding_liquidado` acumular ~30 dias e refazer isto
      com taxa PAGA, não com previsão. Só então entram liquidação,
      margem e profundidade de livro.""")
    finally:
        rel.salvar()
        con.close()


if __name__ == "__main__":
    main()
