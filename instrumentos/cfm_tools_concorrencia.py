#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_tools_concorrencia.py — DOZE PROCESSOS, UM ARQUIVO
════════════════════════════════════════════════════════════════════

 O QUE O .BAT REVELOU

 O `cfm_start_v8.bat` sobe DOZE coletores em paralelo, cada um com
 sua fatia de símbolos, todos escrevendo no MESMO cfm_data.db:

     A  BTC            B  NEAR LINK      C  SOL SUI
     D  HYPE DYDX      E  AVAX ARB       F  BNB XRP
     G  LTC AAVE       M1 DEXE EPIC BEAT M2 RIF AKE ALLO
     M3 KAITO BZ Q     M4 ESP RE         M5 XAU MU

 E dois mecanismos de perda silenciosa moram aí:

   1. `_gravar_funding_history` abre com `timeout=10` e termina com
      `except Exception: pass`. Banco travado por outro escritor
      além de 10 segundos = escrita PERDIDA, sem log, sem aviso.

   2. Cada um dos doze chama `fetch_btc` a cada ciclo. São doze
      requisições de BTC onde uma bastaria, e doze linhas
      redundantes na tabela `btc` — que é exatamente por que ela
      tem as mesmas 299.226 linhas de `cycles`.

 O `cfm_tools_cadencia` achou buracos de até 22,4 horas e 11,4% de
 linhas sem `ts_req`. A contenção é candidata. É HIPÓTESE.

────────────────────────────────────────────────────────────────────
 O TESTE QUE SEPARA AS CAUSAS
────────────────────────────────────────────────────────────────────

 As três causas possíveis deixam assinaturas DIFERENTES nos
 buracos, e é isso que este instrumento explora:

   CONTENÇÃO DE BANCO  → buracos SIMULTÂNEOS em todos os símbolos.
                         O arquivo travou; ninguém escreve.

   PROCESSO MORTO      → buracos simultâneos DENTRO da fatia
                         (ex.: SOL e SUI juntos), e só nela.
                         Os outros dez seguem normais.

   FALHA DE API        → buracos INDEPENDENTES, sem coincidência.
                         Cada exchange/símbolo falha por conta.

 A medida é o LIFT de co-ausência: dado que o símbolo X está
 faltando, quantas vezes mais provável é que Y também falte?

   lift ≈ 1     independente  → API
   lift alto em PARES  → fatia do mesmo processo
   lift alto em TUDO   → contenção de banco

 ⚠ E o lift agrupa sozinho: se ele revelar os pares SOL–SUI,
   NEAR–LINK, AVAX–ARB, então ele redescobriu as fatias do .bat só
   olhando os buracos. Isso é a validação do próprio método.

────────────────────────────────────────────────────────────────────
 ⛔ O ERRO DA v2, E ELE ERA GRAVE (R19)
────────────────────────────────────────────────────────────────────

 A v2 media o universo GLOBAL de baldes contra CADA símbolo. Mas as
 doze fatias do .bat não nasceram juntas: as cinco de medição
 (M1..M5) entraram com o .bat de 26/07/2026.

 Resultado no banco real, janela de 7 dias:

   · os 13 símbolos de medição apareciam com 41% de presença e
     "197 baldes ausentes" — que era a PRÉ-HISTÓRIA deles
   · φ = 1,00 em todos os 78 pares de medição, co-ausência
     perfeita, e o veredito saiu "PROCESSO MORRENDO"
   · era DATA DE NASCIMENTO COMPARTILHADA, não falha

 E o relatório se contradizia sozinho, na cara:

     tabela 1 (buracos internos)  maior buraco   3,00h
     tabela 2 (bordas)            MAIOR          3,9d

 Duas máximas diferentes para o mesmo símbolo, porque a tabela 1 só
 olha ENTRE a primeira e a última aparição e era cega para a
 ausência inicial, enquanto a tabela 2 a enxergava. Um instrumento
 que imprime dois valores incompatíveis e não avisa é um
 instrumento que vai enganar.

 ⚑ R19: NENHUMA SÉRIE COMEÇA ANTES DE EXISTIR. Presença, ausência
   e co-ausência se medem no universo PRÓPRIO de cada símbolo — e,
   para um par, na INTERSEÇÃO das duas vidas. Ausência antes do
   nascimento não é buraco; é o relógio do analista, não do dado.
   Corolário: intervalo que toca a borda da janela é CENSURADO —
   à esquerda é nascimento, à direita é "parado agora".

 ⚑ E o veredito ganhou uma trava: FATIA É SUBCONJUNTO. Se
   praticamente todo par tem borda idêntica, não são as fatias do
   .bat — é evento de máquina. A v2 imprimiu "PROCESSO MORRENDO.
   325 par(es)", que é TODO par possível entre 26 símbolos, e
   listou seis deles chamando de "mesma fatia".

 SOMENTE LEITURA.

   python cfm_tools_concorrencia.py
   python cfm_tools_concorrencia.py --dias 14
   python cfm_tools_concorrencia.py --dias 3 --balde-min 30

 Autor: o Autor, em colaboração com IA — 29/07/2026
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


def pctl(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def med(xs):
    return pctl(xs, 0.5)


def base(s):
    return str(s).split("/")[0].split(":")[0].upper()


def dur(s):
    if s is None:
        return "—"
    if s < 90:
        return f"{s:.0f}s"
    if s < 5400:
        return f"{s/60:.1f}min"
    if s < 172800:
        return f"{s/3600:.2f}h"
    return f"{s/86400:.1f}d"


def main():
    ap = argparse.ArgumentParser(
        description="doze processos escrevendo num arquivo: dói?")
    ap.add_argument("--db")
    ap.add_argument("--dias", type=int, default=7)
    ap.add_argument("--balde-min", type=float, default=10.0,
                    help="tamanho do balde de presença (padrão 10 min)")
    ap.add_argument("--saida", default="CFM_CONCORRENCIA.txt")
    args = ap.parse_args()

    caminho = censo.achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db.")
        sys.exit(1)
    rel = censo.Relatorio(args.saida)
    con = censo.conectar_ro(caminho)
    corte = datetime.now(timezone.utc).timestamp() - args.dias * 86400
    passo = args.balde_min * 60.0

    rel.p(L2)
    rel.p("  CFM — DOZE PROCESSOS, UM ARQUIVO SQLITE")
    rel.p(L2)
    rel.p(f"  Rodado em: {datetime.now():%d/%m/%Y %H:%M}")
    rel.p(f"  Janela   : últimos {args.dias} dias")
    rel.p(f"  Balde    : {args.balde_min:g} min")

    try:
        # ═══ 0. COMO O BANCO ESTÁ CONFIGURADO ═══
        rel.p(f"\n{L2}\n  0. O BANCO SUPORTA ESCRITA CONCORRENTE?\n{L2}")
        rel.p("""
  Em modo DELETE (o padrão do SQLite), um escritor bloqueia TODOS
  os leitores e escritores. Em WAL, leitores não são bloqueados e
  escritores serializam de forma muito mais barata.

  Com doze escritores, a diferença entre os dois é enorme.""")
        for prag in ("journal_mode", "busy_timeout", "synchronous",
                     "wal_autocheckpoint", "page_size"):
            try:
                v = con.execute(f"PRAGMA {prag}").fetchone()
                rel.p(f"     {prag:<20} {v[0] if v else '—'}")
            except Exception as e:
                rel.p(f"     {prag:<20} (erro: {e})")
        try:
            tam = os.path.getsize(caminho) / (1024 ** 3)
            wal = caminho + "-wal"
            twal = (os.path.getsize(wal) / (1024 ** 2)
                    if os.path.exists(wal) else 0)
            rel.p(f"""
     arquivo principal    {tam:.2f} GB
     arquivo -wal         {twal:.1f} MB  """
                  f"""{'(existe → WAL ativo)' if twal else '(ausente)'}""")
        except OSError:
            pass

        # ═══ 1. PRESENÇA POR SÍMBOLO ═══
        rel.p(f"\n{L2}\n  1. QUEM ESTÁ PRESENTE, E QUANDO\n{L2}")
        presenca = defaultdict(set)
        for sym, ts in con.execute(
                "SELECT symbol, ts FROM cycles WHERE ts >= ?", (corte,)):
            presenca[base(sym)].add(int(float(ts) // passo))
        if not presenca:
            rel.p("\n  [!] nenhum ciclo na janela.")
            return
        todos_baldes = set()
        for s in presenca:
            todos_baldes |= presenca[s]
        b_min, b_max = min(todos_baldes), max(todos_baldes)
        n_baldes = b_max - b_min + 1
        rel.p(f"""
  baldes possíveis na janela : {n_baldes:,}
  símbolos                   : {len(presenca)}""")
        # ⚠ AUSÊNCIA NÃO É BURACO se o ciclo do processo for MAIS LONGO
        #   que o balde. Um coletor de 3 símbolos × 7 exchanges × 4 tfs
        #   leva muito mais que 10 min por volta — e some de baldes
        #   inteiros sem ter falhado em nada.
        #   Por isso a cadência PRÓPRIA de cada símbolo entra na tabela.
        cad = {}
        for s2 in presenca:
            ts_l = sorted(float(r[0]) for r in con.execute(
                "SELECT ts FROM cycles WHERE symbol LIKE ? AND ts >= ? "
                "ORDER BY ts", (f"{s2}/%", corte)))
            g = [b - a for a, b in zip(ts_l, ts_l[1:]) if b > a]
            cad[s2] = med(g) if g else None
        # ⚠⚠ E AUSÊNCIA TAMBÉM NÃO É BURACO ANTES DE O SÍMBOLO NASCER.
        #   A versão anterior media o universo GLOBAL (b_min..b_max)
        #   contra CADA símbolo. As doze fatias do .bat não nasceram
        #   juntas: as cinco de medição (M1..M5) entraram com o .bat de
        #   26/07 e por isso apareciam com 197 baldes "ausentes" — que
        #   era a PRÉ-HISTÓRIA delas, não falha nenhuma.
        #   No banco real isso produziu φ = 1,00 em todos os 78 pares de
        #   medição e um veredito de "processo morrendo" que era só
        #   DATA DE NASCIMENTO COMPARTILHADA. O relatório também se
        #   contradizia: "maior buraco 3,00h" na tabela 1 (que só olha
        #   entre a primeira e a última aparição) e "MAIOR 3,9d" na
        #   tabela de bordas (que enxergava a pré-história).
        #   Daqui em diante cada símbolo tem o SEU universo, começando
        #   no seu primeiro balde.
        primeiro = {s: min(presenca[s]) for s in presenca}

        def quando(b):
            return datetime.fromtimestamp(b * passo, timezone.utc)

        # ⚠ DUAS DEFINIÇÕES DE "MAIOR BURACO", E ELAS NÃO BATEM.
        #   Esta coluna mede a DISTÂNCIA entre o último balde presente e
        #   o próximo — que para um vazio de 5 baldes dá 6×30min = 3,00h.
        #   A tabela de bordas, adiante, conta os BALDES AUSENTES: 5,
        #   ou seja 2,50h. As duas estão certas e medem coisas
        #   diferentes, mas o relatório real imprimiu 3,00h numa e
        #   2,50h na outra sem dizer por quê — e um instrumento que
        #   mostra dois números para a mesma grandeza vai enganar.
        #   Agora a coluna diz qual das duas ela é.
        rel.p(f"\n  {'SÍMBOLO':<9}{'NASCEU':>13}{'BALDES':>8}{'PRESENÇA':>10}"
              f"{'CADÊNCIA':>10}{'MAIOR VÃO':>14}   ")
        rel.p(f"  {'-'*9}{'-'*13}{'-'*8}{'-'*10}{'-'*10}{'-'*14}")
        buracos = {}
        finos = []
        for s in sorted(presenca, key=lambda x: (primeiro[x],
                                                 -len(presenca[x]))):
            bs = sorted(presenca[s])
            gaps = [(bs[k + 1] - bs[k]) * passo
                    for k in range(len(bs) - 1) if bs[k + 1] - bs[k] > 1]
            buracos[s] = gaps
            c2 = cad[s]
            if c2 and c2 > passo * 0.5:
                finos.append(s)
            n_seu = b_max - primeiro[s] + 1
            nasceu = f"{quando(primeiro[s]):%d/%m %H:%M}"
            rel.p(f"  {s:<9}{nasceu:>13}{len(bs):>8,}"
                  f"{100.0*len(bs)/max(n_seu,1):>9.1f}%"
                  f"{dur(c2):>10}{dur(max(gaps) if gaps else 0):>14}")
        nasc = sorted(set(primeiro.values()))
        if len(nasc) > 1 and (nasc[-1] - nasc[0]) * passo > 6 * 3600:
            atraso = (nasc[-1] - nasc[0]) * passo
            tardios = [s for s in presenca if primeiro[s] > nasc[0]]
            rel.p(f"""
  ⚑ NASCIMENTOS DIFERENTES: {len(tardios)} símbolo(s) só aparecem
    {dur(atraso)} depois do primeiro. A presença acima já é calculada
    sobre o universo PRÓPRIO de cada um — mas a comparação entre
    grupos de idades diferentes continua enganosa.
    Para um teste limpo, rode com --dias {max(1, int(((b_max - nasc[-1]) * passo) // 86400)):d}
    (janela em que TODOS os {len(presenca)} símbolos já existem).""")
        if finos:
            pior = max((cad[s] for s in finos if cad[s]), default=0)
            rel.p(f"""
  ⚠ {len(finos)} símbolo(s) têm cadência PRÓPRIA comparável ao balde de
    {args.balde_min:g} min. Para eles, "ausente" não significa falha —
    significa que a volta do coletor demora mais que o balde.
    Rode também com --balde-min {max(10, int(pior/60*2.5)):d} e compare;
    se a presença subir para perto de 100%, não havia buraco nenhum.""")

        # ═══ 2. O TESTE — LIFT DE CO-AUSÊNCIA ═══
        rel.p(f"\n{L2}\n  2. ⭐ OS BURACOS SÃO SIMULTÂNEOS?\n{L2}")
        rel.p("""
  Para cada par (X, Y): dado que X está faltando num balde,
  quantas vezes MAIS provável é que Y também falte?

      lift = P(Y falta | X falta) ÷ P(Y falta)

  lift ≈ 1    independente        → falha de API, cada um por si
  lift alto   em PARES/TRIOS      → fatia do mesmo processo
  lift alto   em TODOS            → contenção de banco""")

        simbolos = sorted(presenca)
        # ⚠ UNIVERSO PRÓPRIO de cada símbolo: começa no nascimento dele.
        #   E para um PAR, a janela válida é a interseção — o período em
        #   que os DOIS já existiam. Sem isso, dois símbolos que nasceram
        #   no mesmo dia dão φ = 1,00 sem nunca terem falhado.
        univ = {s: set(range(primeiro[s], b_max + 1)) for s in simbolos}
        ausente = {s: univ[s] - presenca[s] for s in simbolos}
        p_aus = {s: len(ausente[s]) / max(len(univ[s]), 1) for s in simbolos}

        # ⚠ O LIFT TEM TETO: ele não pode passar de 1/P(Y ausente).
        #   No banco real isso arrebentou o veredito — o grupo de
        #   medição tem 60% de ausência, teto de lift 1,66×, e o meu
        #   limiar era 3×. IMPOSSÍVEL de atingir. É a R17 (critério
        #   inalcançável) que eu mesmo escrevi dois dias antes,
        #   repetida num limiar novo.
        #   Solução: φ (phi / Matthews) na indicadora de ausência.
        #   φ = 1 é co-ausência perfeita QUALQUER que seja a taxa base;
        #   φ = 0 é independência. Não satura.
        import math as _m

        def phi(A, B, N):
            a = len(A & B)
            b = len(A) - a
            c = len(B) - a
            d = N - a - b - c
            den = _m.sqrt(max(1e-12, (a + b) * (c + d) * (a + c) * (b + d)))
            return (a * d - b * c) / den

        # ⚠⚠ UM BALDE ISOLADO NÃO É BURACO — É JITTER.
        #   Com cadência de 2,8 min e balde de 30 min, o coletor pula uma
        #   fronteira de balde de vez em quando só por deriva de fase. E
        #   como os símbolos de um mesmo processo compartilham o relógio
        #   do ciclo, eles pulam O MESMO balde — o que dá φ = 1,00 sobre
        #   n = 1. No banco de teste SEM NENHUMA FALHA PLANTADA isso
        #   produziu φ mediano 1,00 e veredito "PARADA GERAL".
        #   Falso positivo em banco saudável é pior que o teto do lift:
        #   o teto escondia um efeito real, este INVENTA um.
        #   → só entra na conta o balde que está dentro de uma CORRIDA
        #     de MIN_BALDES ou mais, e que não toca as pontas da janela.
        MIN_BALDES = 2

        def corridas(sb):
            """(início, fim) de cada bloco contíguo de baldes ausentes."""
            if not sb:
                return []
            b2 = sorted(sb)
            out, ini = [], b2[0]
            for k in range(1, len(b2)):
                if b2[k] != b2[k - 1] + 1:
                    out.append((ini, b2[k - 1]))
                    ini = b2[k]
            out.append((ini, b2[-1]))
            return out

        def uteis(sb, e0, e1):
            """baldes de corridas LONGAS e não censuradas pelas pontas."""
            fora = set()
            for a, b in corridas(sb):
                if b - a + 1 >= MIN_BALDES and a > e0 and b < e1:
                    fora |= set(range(a, b + 1))
            return fora

        pares = []
        aus_par = {}          # (x,y) -> (janela_comum, ausência_x, ausência_y)
        for i, x in enumerate(simbolos):
            for y in simbolos[i + 1:]:
                com = univ[x] & univ[y]        # janela em que os DOIS existem
                N = len(com)
                if N < 4:
                    aus_par[(x, y)] = (com, set(), set())
                    continue
                e0, e1 = min(com), max(com)
                ax = uteis(ausente[x] & com, e0, e1)
                ay = uteis(ausente[y] & com, e0, e1)
                aus_par[(x, y)] = (com, ax, ay)
                if not ax or not ay:
                    continue
                pa_y = len(ay) / N
                cond = len(ax & ay) / len(ax)
                lf, teto = cond / pa_y, 1.0 / pa_y
                pares.append((phi(ax, ay, N), x, y, len(ax & ay), lf, teto))
        if not pares:
            rel.p("\n  ✔ nenhum símbolo tem buraco na janela. Nada a separar.")
        else:
            pares.sort(reverse=True)
            rel.p(f"\n  OS 15 PARES DE MAIOR φ  (φ=1 co-ausência perfeita)")
            rel.p(f"\n  {'X':<9}{'Y':<9}{'φ':>7}{'LIFT':>8}{'TETO':>8}"
                  f"{'JUNTOS':>9}   ")
            rel.p(f"  {'-'*9}{'-'*9}{'-'*7}{'-'*8}{'-'*8}{'-'*9}")
            for ph, x, y, n, lf, teto in pares[:15]:
                sat = " ← lift NO TETO" if lf > 0.95 * teto else ""
                rel.p(f"  {x:<9}{y:<9}{ph:>7.2f}{lf:>8.2f}{teto:>8.2f}"
                      f"{n:>9,}{sat}")
            lifts = [p[0] for p in pares]           # agora são φ
            rel.p(f"""
  DISTRIBUIÇÃO DE φ ENTRE OS {len(pares)} PARES (R4)
    p10 {pctl(lifts,0.10):.2f}  ·  mediana {med(lifts):.2f}  ·  """
                  f"""p90 {pctl(lifts,0.90):.2f}  ·  máx {max(lifts):.2f}

  ⚠ O LIFT está na tabela só para conferência, com o seu TETO ao
    lado. Onde aparecer "lift NO TETO", aquele par está em
    co-ausência perfeita e o lift não conseguia mostrar isso —
    foi o que aconteceu no primeiro relatório real.""")

            # ── 2b. AS BORDAS DOS BURACOS COINCIDEM? ──
            # ⚠ O lift sozinho NÃO separa "processo morto" de "falha
            #   de API". Nos bancos de teste, os dois deram o mesmo
            #   veredito: com buracos aleatórios esparsos, ~11% dos
            #   pares passam de 3× por coincidência.
            #   O teste FINO é a BORDA: dois símbolos do mesmo
            #   processo param e voltam no MESMO balde, exatamente.
            #   Falhas independentes não alinham bordas.
            def intervalos(faltando):
                if not faltando:
                    return []
                bs = sorted(faltando)
                out, ini = [], bs[0]
                for k in range(1, len(bs)):
                    if bs[k] != bs[k - 1] + 1:
                        out.append((ini, bs[k - 1]))
                        ini = bs[k]
                out.append((ini, bs[-1]))
                return out

            rel.p(f"\n  BORDAS IDÊNTICAS — o teste que separa processo de API")
            rel.p("""
  Dois símbolos do MESMO processo param e voltam no mesmo balde,
  exatamente. Falha de API não alinha borda.

  ⚠ Intervalos que TOCAM a borda da janela comum não contam: à
    esquerda seria o nascimento do símbolo mais novo, à direita
    seria "o coletor está parado AGORA". Nenhum dos dois é morte.""")
            rel.p(f"\n  {'X':<9}{'Y':<9}{'LONGOS X':>10}{'IGUAIS':>8}"
                  f"{'%':>7}{'MAIOR':>11}   LEITURA")
            rel.p(f"  {'-'*9}{'-'*9}{'-'*10}{'-'*8}{'-'*7}{'-'*11}"
                  f"   {'-'*7}")
            # ⚠ A primeira versão exigia `len(iv[x]) >= 2` e por isso
            #   PERDIA o caso mais comum de processo morto: uma fatia
            #   que cai UMA vez, por muito tempo. No banco de teste
            #   com processo plantado o veredito saiu "provável falha
            #   de API" — errado, e errado justamente no caso que o
            #   teste existe para pegar.
            #   Agora basta 1 buraco, mas o intervalo casado tem que
            #   ser LONGO (2+ baldes): coincidência produz borda igual
            #   em buraco de 1 balde, não em buraco extenso.
            casados, frs = [], []
            for i, x in enumerate(simbolos):
                for y in simbolos[i + 1:]:
                    com, ax, ay = aus_par[(x, y)]
                    # ax/ay já vêm filtrados: corridas longas, sem ponta
                    longos_x = set(intervalos(ax))
                    if not longos_x:
                        continue
                    ig = longos_x & set(intervalos(ay))
                    fr = len(ig) / len(longos_x)
                    frs.append(fr)
                    if fr >= 0.5:
                        maior = max((b - a + 1) * passo for a, b in ig)
                        casados.append((fr, x, y, len(longos_x), len(ig),
                                        maior))
            casados.sort(reverse=True)
            for fr, x, y, nx, ni, maior in casados[:15]:
                rel.p(f"  {x:<9}{y:<9}{nx:>10,}{ni:>8,}{100*fr:>6.0f}%"
                      f"{dur(maior):>11}   ⭐ mesma fatia")
            if not casados:
                rel.p("  (nenhum par com 50%+ de bordas idênticas)")
            if frs:
                rel.p(f"""
  fração de bordas idênticas: p50 {100*med(frs):.0f}%  ·  """
                      f"""p90 {100*pctl(frs,0.90):.0f}%  ·  máx {100*max(frs):.0f}%""")

            # ── leitura automática ──
            # ⚠ med() pode devolver 0.0, que é um valor VÁLIDO. A
            #   versão anterior fazia `med(lifts) or 1.0` e convertia
            #   0.0 em 1.0 — o relatório imprimia "mediana 0.0×" na
            #   tabela e "a mediana é 1.0×" no veredito, duas linhas
            #   abaixo, contradizendo a si mesmo.
            mediana = med(lifts)
            mediana = 0.0 if mediana is None else mediana
            altos = sum(1 for x in lifts if x > 0.7)
            frac_altos = altos / len(lifts)
            n_casados = len(casados)

            # ── QUEM falta junto com quem: o AGLOMERADO ──
            # ⚠ "φ mediano alto" não distingue "todo mundo parou" de "um
            #   GRUPO parou". No banco de teste com buraco só na carteira
            #   de operação (13 de 26 símbolos) o veredito saía PARADA
            #   GERAL — e metade do sistema estava coletando normalmente.
            #   O que decide é o TAMANHO do aglomerado co-ausente:
            #     = todos os símbolos      → máquina / banco
            #     > maior fatia do .bat    → grupo de processos
            #     ≤ 3 símbolos             → uma fatia
            viz = defaultdict(set)
            for ph, x, y, *_ in pares:
                if ph > 0.7:
                    viz[x].add(y)
                    viz[y].add(x)
            vistos, aglom = set(), []
            for s in simbolos:
                if s in vistos or s not in viz:
                    continue
                fila, comp = [s], set()
                while fila:
                    u = fila.pop()
                    if u in comp:
                        continue
                    comp.add(u)
                    fila.extend(viz[u] - comp)
                vistos |= comp
                aglom.append(comp)
            aglom.sort(key=len, reverse=True)
            maior_ag = aglom[0] if aglom else set()
            if aglom:
                rel.p(f"\n  AGLOMERADOS CO-AUSENTES (φ > 0,70)")
                for comp in aglom[:4]:
                    nn = ", ".join(sorted(comp)[:14])
                    rel.p(f"    {len(comp):>3} símbolos · {nn}"
                          f"{' ...' if len(comp) > 14 else ''}")
                rel.p(f"    {len(simbolos) - len(vistos)} símbolo(s) fora de "
                      f"qualquer aglomerado (falham sozinhos ou não falham)")

            # ── O DIÁRIO DE BORDO EXPLICA O BURACO? ──
            # ⚠ R20: AUSÊNCIA DE DADO NÃO TEM ASSINATURA. "Parada geral"
            #   é a mesma marca deixada por (a) o Autor apertando Ctrl+C
            #   para aplicar um patch, (b) queda de energia, (c) reboot
            #   do Windows e (d) os doze processos caindo. Nenhuma
            #   estatística sobre nada distingue as quatro.
            #   Só o registro de saída do próprio coletor distingue —
            #   e é o que o cfm_v9d_diario_do_coletor.py instala.
            # ⛔ A JANELA FIXA CORTOU O EVENTO — pela QUARTA vez hoje.
            #   A versão anterior procurava bilhetes entre `t0 - passo` e
            #   `t0 + 2*passo`. Fechar doze janelas na mão leva ~3 min, e
            #   o buraco só "abre" quando o ÚLTIMO processo cai. Então a
            #   parada COMEÇA antes do buraco, e uma janela de um balde
            #   para trás pega só o rabo dela.
            #   No banco real: parada de 11 processos entre 11:09:42 e
            #   11:12:51, buraco abrindo às 11:20 — a janela pegou 6.
            #   É a R22 de novo: agrupar por PROXIMIDADE, não por grade.
            try:
                _ev_todos = list(con.execute(
                    "SELECT ts, tipo, pid, detalhe FROM eventos_coletor "
                    "WHERE tipo != 'inicio' ORDER BY ts"))
                _tem_diario = True
            except Exception:
                _ev_todos, _tem_diario = [], False

            _JAN = 180.0        # mesma janela do cfm_v9d
            _clusters, _at = [], []
            for _e in _ev_todos:
                if _at and (_e[0] - _at[-1][0]) > _JAN:
                    _clusters.append(_at)
                    _at = []
                _at.append(_e)
            if _at:
                _clusters.append(_at)

            def explicar(a_ini):
                """acha a PARADA inteira que corresponde a este buraco"""
                if not _tem_diario:
                    return ("", "sem diário de bordo — tabela "
                            "`eventos_coletor` não existe. Instale o "
                            "cfm_v9d_diario_do_coletor.py e este buraco "
                            "passa a se explicar sozinho.")
                t0 = a_ini * passo
                # a parada tem que TERMINAR perto de onde o buraco abre:
                # até 3 baldes antes (ela leva tempo) ou 1 depois.
                cand = [c for c in _clusters
                        if (t0 - 3 * passo) <= c[-1][0] <= (t0 + passo)]
                if not cand:
                    return ("⛔", "NENHUM bilhete de saída. Os processos "
                            "não pararam por Ctrl+C nem por exceção — "
                            "morreram calados. Máquina, energia ou kill.")
                # o mais próximo do início do buraco
                c = min(cand, key=lambda c: abs(c[-1][0] - t0))
                pids = {e[2] for e in c}
                tipos = {e[1] for e in c}
                span = c[-1][0] - c[0][0]
                quando_ = datetime.fromtimestamp(c[0][0], timezone.utc)
                if "queda" in tipos:
                    det = next((e[3] for e in c if e[1] == "queda"), "")
                    return ("⛔", f"QUEDA em {len(pids)} processo(s) às "
                                 f"{quando_:%H:%M:%S}: {str(det)[:100]}")
                return ("✔", f"PARADA LIMPA de {len(pids)} processo(s), "
                             f"iniciada {quando_:%d/%m %H:%M:%S} e "
                             f"levando {span:.0f}s. Manutenção, não falha.")

            MAIOR_FATIA = 3          # a maior fatia do .bat tem 3 símbolos
            if len(maior_ag) >= len(simbolos) and len(simbolos) >= 4:
                comum = None
                for s3 in maior_ag:
                    comum = (ausente[s3] if comum is None
                             else comum & ausente[s3])
                blocos = sorted(corridas(comum or set()),
                                key=lambda ab: ab[1] - ab[0], reverse=True)
                # ⚠ CONSULTAR O DIÁRIO ANTES DE ESCREVER A MANCHETE.
                #   A versão anterior abria com "⛔ PARADA GERAL —
                #   contenção, máquina fora ou parada deliberada" e só
                #   DEPOIS mostrava que o diário explicava tudo. Ler o
                #   alarme e depois a explicação treina a pessoa a
                #   ignorar o alarme. Se a causa está registrada, ela
                #   é a manchete.
                expl = [(a0, b0) + explicar(a0) for a0, b0 in blocos[:6]]
                _tudo_ok = expl and all(s == "✔" for _, _, s, _ in expl)
                if _tudo_ok:
                    rel.p(f"""
  ✔ PARADA GERAL — E COM CAUSA REGISTRADA.
     {len(maior_ag)} de {len(simbolos)} símbolos faltando junto, φ mediano
     {mediana:.2f} — mas o diário de bordo explica cada bloco abaixo.
     Não há nada a investigar: o sistema parou porque foi parado.""")
                else:
                    rel.p(f"""
  ⛔ PARADA GERAL. O aglomerado co-ausente é o sistema INTEIRO:
     {len(maior_ag)} de {len(simbolos)} símbolos, φ mediano {mediana:.2f}.
     Não são pares isolados nem fatias — é todo mundo faltando junto.
     Contenção de banco, máquina fora, ou parada deliberada.""")
                if expl:
                    rel.p(f"\n     OS BLOCOS, E O QUE O DIÁRIO DIZ DE CADA UM")
                    for a0, b0, sim, txt in expl:
                        rel.p(f"\n     {quando(a0):%d/%m %H:%M} → "
                              f"{quando(b0 + 1):%d/%m %H:%M}"
                              f"  ({dur((b0 - a0 + 1) * passo)})  {sim}")
                        for ln in [txt[i:i + 58]
                                   for i in range(0, len(txt), 58)]:
                            rel.p(f"        {ln}")
            elif len(maior_ag) > MAIOR_FATIA:
                # ── QUANDO foi o buraco do grupo, e quem estava vivo ──
                # ⚠ "os outros seguiram coletando" só vale para quem JÁ
                #   EXISTIA. Um símbolo que nasceu depois do buraco não é
                #   testemunha de nada — e no banco de teste B3 (buraco
                #   antes do nascimento da medição) o veredito dizia que
                #   13 símbolos "seguiram coletando" durante um período
                #   em que eles não existiam.
                comum = None
                for s3 in maior_ag:
                    comum = (ausente[s3] if comum is None
                             else comum & ausente[s3])
                blocos = [(a, b) for a, b in corridas(comum or set())]
                blocos.sort(key=lambda ab: ab[1] - ab[0], reverse=True)
                if blocos:
                    a0, b0 = blocos[0]
                    quadro = (f"{quando(a0):%d/%m %H:%M} → "
                              f"{quando(b0 + 1):%d/%m %H:%M}  "
                              f"({dur((b0 - a0 + 1) * passo)})")
                else:
                    a0, quadro = b_max + 1, "(não isolei um bloco único)"
                vivos = sorted(s3 for s3 in set(simbolos) - maior_ag
                               if primeiro[s3] <= a0)
                nao_nasc = sorted(s3 for s3 in set(simbolos) - maior_ag
                                  if primeiro[s3] > a0)
                rel.p(f"""
  ⛔ UM GRUPO PAROU — {len(maior_ag)} de {len(simbolos)} símbolos, junto.
     Isso é MAIOR que a maior fatia do .bat ({MAIOR_FATIA} símbolos), logo
     não é UM coletor morrendo: são vários, ao mesmo tempo.

     maior buraco do grupo : {quadro}""")
                if vivos:
                    rel.p(f"""
     E NÃO é a máquina: {len(vivos)} símbolo(s) JÁ EXISTIAM e seguiram
     coletando no mesmo período — {', '.join(vivos[:14])}"""
                          f"""{' ...' if len(vivos) > 14 else ''}
     Leitura: o .bat que sobe esse grupo caiu, ou o grupo foi
     reiniciado. Confira a hora acima contra a tabela `epocas`.""")
                else:
                    rel.p(f"""
     ⚠ NÃO DÁ PARA SEPARAR "grupo" de "máquina": nenhum símbolo fora
       do aglomerado existia quando o buraco aconteceu."""
                          + (f"""
       Os {len(nao_nasc)} de fora nasceram DEPOIS """
                             f"""({', '.join(nao_nasc[:10])}"""
                             f"""{' ...' if len(nao_nasc) > 10 else ''}),
       então não são testemunhas — a ausência deles nesse período é
       pré-história, não falha.""" if nao_nasc else "")
                          + """
       Leitura possível: máquina fora, ou o sistema inteiro (que
       naquele momento era só este grupo) reiniciado. O Visualizador
       de Eventos do Windows na hora acima resolve.""")
            elif n_casados >= 0.9 * max(len(pares), 1) and len(pares) >= 10:
                # ⚠ FATIA É SUBCONJUNTO. Se QUASE TODO par tem borda
                #   idêntica, não são as fatias do .bat — é evento de
                #   MÁQUINA (reboot, .bat reiniciado, queda de energia).
                #   No primeiro relatório real o veredito imprimiu
                #   "PROCESSO MORRENDO. 325 par(es)" — que era TODO par
                #   possível entre 26 símbolos — e depois listou seis
                #   deles chamando de "mesma fatia". Se tudo é fatia,
                #   nada é fatia.
                rel.p(f"""
  ⛔ EVENTO DE MÁQUINA, não fatia. {n_casados} de {len(pares)} pares têm
     bordas idênticas — ou seja, PRATICAMENTE TODOS, inclusive pares
     que o .bat pôs em processos diferentes.
     Fatia é SUBCONJUNTO: se todo par coincide, o que caiu foi a
     máquina ou o .bat inteiro, não um coletor.
     Conserto: olhar o Visualizador de Eventos do Windows no
     instante do maior buraco, não o código do coletor.""")
            elif n_casados >= 1:
                nomes = ", ".join(f"{x}+{y}"
                                  for _, x, y, _, _, _ in casados[:6])
                rel.p(f"""
  ~ PROCESSO MORRENDO. {n_casados} par(es) com bordas IDÊNTICAS: {nomes}
     Símbolos que param e voltam no mesmo balde exato estão no mesmo
     processo. Confira se batem com as fatias do .bat — se baterem,
     o método se validou sozinho.
     Conserto: descobrir por que o coletor cai, e reinício automático.""")
            elif frac_altos > 0.05:
                rel.p(f"""
  ~ INDEFINIDO. {altos} pares ({100*frac_altos:.0f}%) passam de φ 0,70, mas
     NENHUM tem bordas idênticas. Sobreposição sem alinhamento é o
     que buracos aleatórios produzem por coincidência — foi o que os
     bancos de teste mostraram.
     Leitura provável: falha de API. Não mexa em concorrência.""")
            else:
                rel.p(f"""
  ✔ BURACOS INDEPENDENTES.
     φ mediano {mediana:.2f}, nenhum par com bordas idênticas. Cada
     símbolo falha por conta própria — assinatura de API por
     exchange. A hipótese da concorrência NÃO se sustenta.""")

        # ═══ 3. OS PROCESSOS ESTÃO EM FASE? ═══
        rel.p(f"\n{L2}\n  3. AS ESCRITAS COLIDEM NO TEMPO?\n{L2}")
        rel.p("""
  Os doze sobem juntos pelo .bat e têm o mesmo intervalo. Se
  ficarem em FASE, colidem no mesmo instante a cada ciclo — o
  pior caso para contenção. Se derivarem, se espalham sozinhos.

  Aqui: quantas escritas de `cycles` caem no mesmo SEGUNDO.""")
        por_seg = defaultdict(int)
        for (ts,) in con.execute(
                "SELECT ts FROM cycles WHERE ts >= ?",
                (max(corte, datetime.now(timezone.utc).timestamp()
                     - 2 * 3600),)):
            por_seg[int(float(ts))] += 1
        if por_seg:
            vals = sorted(por_seg.values(), reverse=True)
            rel.p(f"""
  janela examinada           : últimas 2 h
  segundos com escrita       : {len(por_seg):,}
  escritas no mesmo segundo  : p50 {med(vals)}  ·  p90 {pctl(vals,0.90)}"""
                  f"""  ·  máx {max(vals)}""")
            if max(vals) >= 6:
                rel.p(f"""
  ⚠ Até {max(vals)} escritas no MESMO segundo. Os processos estão em
    fase e disputam o arquivo. Não é fatal com WAL, mas é onde o
    `timeout=10` do funding pode estourar.
    Conserto barato: escalonar o start no .bat (um `timeout /t 7`
    entre os `start`), que espalha as escritas sem mudar nada de
    lógica.""")
            else:
                rel.p("""
  ✔ As escritas estão espalhadas. Os processos derivaram de fase
    sozinhos e não colidem de forma sistemática.""")
        else:
            # ⚠ A versão anterior tinha `if por_seg:` SEM else e não
            #   imprimia NADA quando não havia escrita nenhuma. No
            #   relatório real a seção 3 saiu com o título, o texto
            #   explicativo e nenhum número — silêncio que parece
            #   resultado. É a R15 (guarda ABORTA, não substitui) na
            #   forma mais barata: um else que faltava.
            rel.p("""
  ⛔ ZERO escritas em `cycles` nas últimas 2 horas.

     O coletor está PARADO AGORA. Isto não é resultado do teste de
     fase — é a ausência do dado que o teste precisa. E explica a
     ausência de arquivo -wal na seção 0: sem escritor, o WAL foi
     consolidado e removido.

     ⚠ Consequência para a seção 2: a ausência no fim da janela é
       "parado agora", não buraco. Ela já entra censurada, mas o
       último bloco de qualquer buraco perto do fim merece
       desconfiança.""")

        # ═══ 4. A REDUNDÂNCIA DO BTC ═══
        rel.p(f"\n{L2}\n  4. QUANTAS VEZES O BTC É COLETADO À TOA?\n{L2}")
        rel.p("""
  Cada coletor chama `fetch_btc` a cada ciclo e grava na tabela
  `btc`. Com doze processos, são doze leituras do MESMO ativo no
  mesmo período — doze requisições e doze linhas onde uma bastaria.""")
        n_btc = con.execute("SELECT COUNT(*) FROM btc WHERE ts >= ?",
                            (corte,)).fetchone()[0]
        n_cyc = con.execute("SELECT COUNT(*) FROM cycles WHERE ts >= ?",
                            (corte,)).fetchone()[0]
        # instantes distintos de BTC agrupados em baldes de 1 min
        bt = set()
        for (ts,) in con.execute("SELECT ts FROM btc WHERE ts >= ?", (corte,)):
            bt.add(int(float(ts) // 60))
        rel.p(f"""
  linhas em `btc`            : {n_btc:,}
  linhas em `cycles`         : {n_cyc:,}
  minutos distintos com BTC  : {len(bt):,}
  linhas de BTC por minuto   : {n_btc/max(len(bt),1):.1f}

  ⚑ Se a última linha for ~12, confirma-se: doze processos lendo o
    mesmo BTC. Isso não corrompe nada — o BTC é o mesmo para todos
    — mas gasta 12× a cota de requisição e engorda o banco.
    O conserto NÃO é urgente e mexe em arquitetura; fica anotado.""")

        rel.p(f"""
{L2}
  O QUE FAZER COM ISTO
{L2}

  Este relatório NÃO propõe mexer em concorrência com base em
  suspeita. Ele separa três causas que produzem o MESMO sintoma
  (buracos na coleta) e pedem consertos opostos:

    · contenção de banco  → escalonar o start, conferir WAL
    · processo morrendo   → descobrir por que cai, adicionar
                            reinício automático
    · falha de API        → nada a fazer no lado do banco; é a
                            corretora

  Corrigir a causa errada gasta tempo e não melhora nada — e pior,
  cria a impressão de que foi consertado.
{L2}""")
    finally:
        rel.salvar()
        con.close()


if __name__ == "__main__":
    main()
