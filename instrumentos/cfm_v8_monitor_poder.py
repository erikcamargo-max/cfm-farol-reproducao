#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_v8_monitor_poder.py — O PODER ESTATÍSTICO COMO GRANDEZA VIGIADA
════════════════════════════════════════════════════════════════════

 A IDEIA

 A carteira de medição vale 8,54 ativos efetivos HOJE. O plano de
 ~113 dias depende desse número continuar de pé. Só que ele não é
 constante do projeto — é medida de mercado, e muda.

 Existe um fenômeno documentado à exaustão em gestão de risco: a
 correlação SOBE no estresse. Os 11 tokens de cripto que hoje
 correlacionam 0,033 entre si podem grudar de uma vez numa queda
 forte, e os 8,54 efetivos virarem 2 — exatamente quando os dados
 valeriam mais.

 Se isso acontecer no dia 20 e você descobrir no dia 113, perdeu
 três meses. Este script existe para você descobrir no dia 21.

   ╔══════════════════════════════════════════════════════════════╗
   ║  Poder estatístico não é premissa. É grandeza monitorada.    ║
   ╚══════════════════════════════════════════════════════════════╝

────────────────────────────────────────────────────────────────────
 O QUE ELE FAZ, TODA SEMANA
────────────────────────────────────────────────────────────────────

 1. ATIVOS EFETIVOS AGORA, com o que já entrou no banco.
    E a série histórica: 8,54 → 8,1 → 7,9 → 4,2 conta uma história
    que 8,54 sozinho não conta.

 2. DUPLICATAS INTERNAS. Foi o erro que passou na validação da
    carteira: XAU e PAXG tinham ρ = 1,00 (é o mesmo ouro) e os dois
    foram aprovados porque eu testei cada um contra o BTC e nunca
    testei os candidatos entre si. Aqui a checagem é obrigatória e
    roda toda vez.

 3. N_EF ACUMULADO e projeção de quando a Fase 4 fecha. Não é
    "faltam 113 dias" no papel: é a curva real do que foi coletado,
    projetada no ritmo observado.

 4. ALERTA DE REGIME. Se os ativos efetivos caírem abaixo de um
    piso, o script grita — porque a partir dali cada dia de coleta
    rende menos do que o plano supunha, e a decisão de continuar
    precisa ser reavaliada com número novo.

 5. QUEM SUBSTITUIR. Se um ativo colou no BTC ou virou cópia de
    outro, ele é apontado com nome — e a coleta segue sem ele em vez
    de contaminar a conta em silêncio.

 SOMENTE LEITURA. Lê o banco do CFM; não escreve nada.

 USO
   python cfm_v8_monitor_poder.py
   python cfm_v8_monitor_poder.py --horizonte 4 --piso 5.0
   python cfm_v8_monitor_poder.py --historico   (só mostra a série)

 Rode uma vez por semana. Guarde o CSV — é ele que vira a curva.

 Autor: o Autor, em colaboração com IA — 26/07/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import csv
import math
import os
import sys
from datetime import datetime, timezone

try:
    import cfm_v8_censo as censo
except ImportError:
    print("[ERRO] cfm_v8_censo.py precisa estar na MESMA pasta.")
    sys.exit(1)

# referências medidas em 26/07/2026 (ver CFM_VALIDACAO_CARTEIRA.txt)
EFETIVOS_INICIAL = 8.54
EFETIVOS_OPERACAO = 1.48
EP2_FASE4_HOJE = 0.0893      # 2EP a 4h, pré-fix, na carteira antiga
VIAVEL_4H = 0.0428

# ⚠ CORRIGIDO EM 27/07/2026 — eu tinha misturado DUAS convenções de N_EF.
#
#   O monitor calcula  n_ef = janelas_pooled × ativos_efetivos.
#   Essa é a unidade certa: observações independentes.
#
#   Mas a referência da Fase 4 (2EP = 0,0893) foi medida com 212 janelas
#   pooled e 1,48 ativos efetivos — ou seja, U = 212 × 1,48 = 314, não
#   212. Eu tinha posto 212 como referência e 923 como alvo, o que faz o
#   monitor declarar ALVO ATINGIDO com 108 janelas pooled — momento em
#   que o 2EP real ainda seria 0,0521, acima do viável de 0,0428.
#   No ritmo observado do Motor (1,47 janelas/dia), isso é 35 DIAS CEDO
#   DEMAIS: a Fase 4 rodaria sem o poder que ela precisa e devolveria
#   outro "indecidível" — desperdiçando 3 meses de coleta.
#
#   U_alvo = 314 × (0,0893 ÷ 0,0428)² = 1.366
U_REFERENCIA = 314           # 212 janelas pooled × 1,48 ativos efetivos
N_EF_ALVO = 1366             # observações independentes necessárias a 4h

DUPLICATA = 0.70             # |ρ| acima disto = ativo redundante
COLOU_BTC = 0.45             # |ρ| com BTC acima disto = perdeu a função

LINHA = "─" * 72
LINHA2 = "═" * 72


# ───────────────────────────────────────────────────────────────────

def correl(a, b):
    n = len(a)
    if n < 30:
        return None
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((x - mb) ** 2 for x in b)
    if va <= 0 or vb <= 0:
        return None
    return sum((a[i] - ma) * (b[i] - mb) for i in range(n)) / math.sqrt(va * vb)


def n_efetivo(M):
    n = len(M)
    if n < 2:
        return float(n)
    fora = [abs(M[i][j]) for i in range(n) for j in range(i + 1, n)]
    rho = sum(fora) / len(fora) if fora else 0.0
    den = 1.0 + (n - 1) * rho
    return n / den if den > 0 else float(n)


def grade_retornos(ts, px, passo_s, t0, t1):
    """Retornos numa grade de tempo fixa — comparáveis entre ativos."""
    import bisect
    grade, t = [], t0
    while t <= t1:
        grade.append(t)
        t += passo_s
    serie = []
    for g in grade:
        i = bisect.bisect_left(ts, g)
        if i >= len(ts):
            i = len(ts) - 1
        if i > 0 and abs(ts[i - 1] - g) < abs(ts[i] - g):
            i -= 1
        serie.append(px[i] if abs(ts[i] - g) <= passo_s / 2 else None)
    out = []
    for i in range(1, len(serie)):
        a, b = serie[i - 1], serie[i]
        out.append(math.log(b / a) if (a and b and a > 0 and b > 0) else None)
    return out


def pareados(ra, rb):
    a, b = [], []
    for x, y in zip(ra, rb):
        if x is not None and y is not None:
            a.append(x)
            b.append(y)
    return a, b


def n_ef_janelas(ts_por_simbolo, horizonte_s, efetivos):
    """
    N_EF acumulado: janelas de tempo não sobrepostas × ativos efetivos.
    Conta o calendário coberto, não o número de linhas.
    """
    todos = sorted(t for lista in ts_por_simbolo.values() for t in lista)
    if not todos:
        return 0.0
    n, ultimo = 0, -1e18
    for t in todos:
        if t - ultimo >= horizonte_s:
            n += 1
            ultimo = t
    return n * efetivos


# ───────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(
        description="monitor semanal do poder estatístico")
    ap.add_argument("--db")
    ap.add_argument("--horizonte", type=float, default=4.0)
    ap.add_argument("--tf-corr", type=float, default=1.0,
                    help="passo da grade de correlação, em horas")
    ap.add_argument("--dias", type=int, default=21,
                    help="janela recente para medir a correlação")
    ap.add_argument("--piso", type=float, default=5.0,
                    help="ativos efetivos abaixo disto = alerta")
    ap.add_argument("--excluir", default="",
                    help="símbolos a ignorar, separados por vírgula")
    ap.add_argument("--csv", default="cfm_v8_poder_historico.csv")
    ap.add_argument("--saida", default="CFM_MONITOR_PODER.txt")
    ap.add_argument("--historico", action="store_true")
    args = ap.parse_args()

    rel = censo.Relatorio(args.saida)
    caminho = censo.achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db.")
        sys.exit(1)

    if args.historico:
        if not os.path.exists(args.csv):
            print(f"[!] sem histórico ainda ({args.csv})")
            return
        with open(args.csv, encoding="utf-8") as f:
            for l in f:
                print(l.rstrip())
        return

    excluir = {s.strip() for s in args.excluir.split(",") if s.strip()}
    passo_s = args.tf_corr * 3600
    horizonte_s = args.horizonte * 3600

    con = censo.conectar_ro(caminho)
    try:
        simbolos = [s for s in censo.listar_simbolos(con) if s not in excluir]
        series, ts_por_simbolo = {}, {}
        agora = datetime.now(timezone.utc).timestamp()
        corte = agora - args.dias * 86400

        for s in simbolos:
            ts, px, _ = censo.carregar_serie(con, s)
            if len(ts) < 100:
                continue
            series[s] = (ts, px)
            ts_por_simbolo[s] = ts

        rel.p(LINHA2)
        rel.p("  CFM v8 — MONITOR DE PODER ESTATÍSTICO")
        rel.p(LINHA2)
        rel.p(f"  Rodado em  : {datetime.now():%Y-%m-%d %H:%M}")
        rel.p(f"  Horizonte  : {args.horizonte:.0f}h")
        rel.p(f"  Correlação : últimos {args.dias} dias, grade de "
              f"{args.tf_corr:.0f}h")
        rel.p(f"  Símbolos   : {len(series)}")

        # recorte recente
        recentes = {}
        for s, (ts, px) in series.items():
            par = [(t, p) for t, p in zip(ts, px) if t >= corte]
            if len(par) >= 50:
                recentes[s] = ([t for t, _ in par], [p for _, p in par])

        if len(recentes) < 3:
            rel.p("\n  [!] menos de 3 símbolos com dado recente. "
                  "Coleta ainda começando?")
            return

        t0 = max(v[0][0] for v in recentes.values())
        t1 = min(v[0][-1] for v in recentes.values())
        if t1 <= t0:
            rel.p("\n  [!] sem janela comum entre os símbolos.")
            return

        nomes = sorted(recentes)
        rets = {s: grade_retornos(*recentes[s], passo_s, t0, t1)
                for s in nomes}

        n = len(nomes)
        M = [[1.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i + 1, n):
                a, b = pareados(rets[nomes[i]], rets[nomes[j]])
                c = correl(a, b)
                M[i][j] = M[j][i] = c if c is not None else 0.0

        efet = n_efetivo(M)

        # ── 1. duplicatas internas ──
        rel.p(f"\n{LINHA}")
        rel.p("  1. DUPLICATAS INTERNAS")
        rel.p(LINHA)
        rel.p(f"""
  Dois ativos com |ρ| ≥ {DUPLICATA} são a mesma informação com dois
  nomes. Foi assim que XAU e PAXG (ρ = 1,00 — o mesmo ouro) passaram
  na validação da carteira: cada um foi testado contra o BTC, nenhum
  foi testado contra o outro. Aqui a checagem é obrigatória.""")
        dups = [(nomes[i], nomes[j], M[i][j])
                for i in range(n) for j in range(i + 1, n)
                if abs(M[i][j]) >= DUPLICATA]
        if dups:
            rel.p(f"\n  ⚠ {len(dups)} par(es) redundante(s):")
            for a, b, c in sorted(dups, key=lambda x: -abs(x[2])):
                rel.p(f"      {a:<20} × {b:<20} ρ {c:+.2f}")
            rel.p("\n  → remova UM de cada par. Manter os dois não")
            rel.p("    acrescenta informação e ainda DERRUBA a conta de")
            rel.p("    ativos efetivos, porque sobe a correlação média.")
        else:
            rel.p("\n  ✔ nenhum par redundante.")

        # ── 2. quem colou no BTC ──
        rel.p(f"\n{LINHA}")
        rel.p("  2. ALGUÉM PERDEU A FUNÇÃO?")
        rel.p(LINHA)
        btc_nome = next((s for s in nomes if s.upper().startswith("BTC")),
                        None)
        if btc_nome:
            k = nomes.index(btc_nome)
            colados = [(nomes[i], M[i][k]) for i in range(n)
                       if i != k and abs(M[i][k]) >= COLOU_BTC]
            if colados:
                rel.p(f"\n  ⚠ colaram no BTC (|ρ| ≥ {COLOU_BTC}):")
                for s, c in sorted(colados, key=lambda x: -abs(x[1])):
                    rel.p(f"      {s:<20} ρ {c:+.2f}")
                rel.p("\n  → estes não medem mais nada. Substituir.")
            else:
                rel.p(f"\n  ✔ nenhum colou no BTC.")
        else:
            rel.p("\n  (BTC não está entre os símbolos monitorados)")

        # ── 3. o número ──
        rel.p(f"\n{LINHA}")
        rel.p("  3. ATIVOS EFETIVOS AGORA")
        rel.p(LINHA)
        fora = [abs(M[i][j]) for i in range(n) for j in range(i + 1, n)]
        rho = sum(fora) / len(fora) if fora else 0.0
        rel.p(f"\n  |ρ| médio entre os {n} símbolos : {rho:.3f}")
        rel.p(f"  ATIVOS EFETIVOS                : {efet:.2f}")
        rel.p(f"  referência de 26/07            : {EFETIVOS_INICIAL:.2f}")
        var = (efet - EFETIVOS_INICIAL) / EFETIVOS_INICIAL * 100
        rel.p(f"  variação                       : {var:+.1f}%")

        if efet < args.piso:
            rel.p(f"\n  ⛔⛔ ALERTA — abaixo do piso de {args.piso:.1f}")
            rel.p("     A carteira perdeu independência. Cada dia de")
            rel.p("     coleta agora rende MENOS que o plano supunha.")
            rel.p("     Reavalie o prazo com o número novo antes de")
            rel.p("     seguir — não com o 8,54 do papel.")
        elif efet < EFETIVOS_INICIAL * 0.8:
            rel.p(f"\n  ⚠ caiu mais de 20% em relação à referência.")
            rel.p("    Ainda acima do piso, mas a tendência importa.")
            rel.p("    Compare com as rodadas anteriores (--historico).")
        else:
            rel.p(f"\n  ✔ independência preservada.")

        # ── 4. progresso e projeção ──
        rel.p(f"\n{LINHA}")
        rel.p("  4. PROGRESSO ATÉ FECHAR A FASE 4")
        rel.p(LINHA)
        n_ef = n_ef_janelas(ts_por_simbolo, horizonte_s, efet)
        pct = 100.0 * n_ef / N_EF_ALVO
        ep2 = EP2_FASE4_HOJE / math.sqrt(max(n_ef, 1) / U_REFERENCIA) \
            if n_ef > 0 else float("inf")

        rel.p(f"\n  N_EF acumulado a {args.horizonte:.0f}h : {n_ef:.0f}")
        rel.p(f"  N_EF alvo                : {N_EF_ALVO}")
        rel.p(f"  progresso                : {pct:.1f}%")
        rel.p(f"  2EP projetado            : {ep2:.4f}  "
              f"(viável = {VIAVEL_4H:.4f})")

        span_dias = (max(max(v) for v in ts_por_simbolo.values()) -
                     min(min(v) for v in ts_por_simbolo.values())) / 86400
        if span_dias > 3 and n_ef > 0:
            ritmo = n_ef / span_dias
            falta = max(0, N_EF_ALVO - n_ef)
            dias = falta / ritmo if ritmo > 0 else float("inf")
            rel.p(f"\n  ritmo observado          : {ritmo:.1f} N_EF/dia")
            if dias == 0:
                rel.p("  ✔✔ ALVO ATINGIDO — pode rodar a Fase 4 agora.")
            elif dias < 3650:
                rel.p(f"  dias restantes           : {dias:.0f}  "
                      f"(~{dias/30:.1f} meses)")
            else:
                rel.p("  dias restantes           : fora de alcance")
                rel.p("  → com este ritmo o alvo não chega. Reveja a")
                rel.p("    carteira antes de continuar coletando.")

        # ── histórico ──
        # UMA linha por dia. Rodar o monitor duas vezes no mesmo dia
        # (o que acontece toda vez que se quer conferir alguma coisa)
        # estava duplicando a linha e poluindo a curva — e a curva é o
        # produto principal deste script.
        hoje = datetime.now().strftime("%Y-%m-%d")
        linha = [hoje, n, f"{rho:.4f}", f"{efet:.2f}", f"{n_ef:.0f}",
                 f"{pct:.1f}", f"{ep2:.4f}"]
        cab = ["data", "n_simbolos", "rho_medio", "ativos_efetivos",
               "n_ef_acumulado", "pct_alvo", "ep2_projetado"]
        try:
            anteriores = []
            if os.path.exists(args.csv):
                with open(args.csv, encoding="utf-8") as f:
                    todas = list(csv.reader(f))
                if todas and todas[0] and todas[0][0] == "data":
                    todas = todas[1:]
                anteriores = [l for l in todas if l and l[0] != hoje]
            with open(args.csv, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(cab)
                w.writerows(anteriores)
                w.writerow(linha)
            rel.p(f"\n  [ok] anotado em {args.csv} "
                  f"({len(anteriores)+1} rodadas)")
        except Exception as e:
            rel.p(f"\n  [aviso] não gravei o histórico: {e}")

        if os.path.exists(args.csv):
            rel.p(f"\n{LINHA}")
            rel.p("  5. A CURVA — é ela que conta a história")
            rel.p(LINHA)
            try:
                with open(args.csv, encoding="utf-8") as f:
                    linhas = list(csv.reader(f))[1:]
                rel.p(f"\n  {'DATA':<12}{'SÍMB':>6}{'|ρ|':>8}"
                      f"{'EFETIVOS':>10}{'N_EF':>9}{'% ALVO':>9}")
                rel.p(f"  {'-'*12}{'-'*6}{'-'*8}{'-'*10}{'-'*9}{'-'*9}")
                for l in linhas[-12:]:
                    rel.p(f"  {l[0]:<12}{l[1]:>6}{float(l[2]):>8.3f}"
                          f"{float(l[3]):>10.2f}{float(l[4]):>9.0f}"
                          f"{float(l[5]):>8.1f}%")
                if len(linhas) >= 3:
                    e0 = float(linhas[0][3])
                    en = float(linhas[-1][3])
                    if en < e0 * 0.8:
                        rel.p("\n  ⚠ TENDÊNCIA DE QUEDA nos ativos efetivos.")
                        rel.p("    A correlação está subindo com o tempo —")
                        rel.p("    é o cenário de estresse que a validação")
                        rel.p("    avisou que era possível. Decida com este")
                        rel.p("    número, não com o do começo.")
            except Exception:
                pass

        rel.p(f"\n{LINHA2}")
        rel.p("  PARA QUE ISTO SERVE")
        rel.p(LINHA2)
        rel.p("""
  Não é acompanhamento decorativo. É a diferença entre descobrir no
  dia 21 que a carteira perdeu independência e descobrir no dia 113,
  com três meses gastos.

  O plano de ~113 dias vale enquanto os ativos efetivos valerem.
  Se caírem, o prazo cresce — e a decisão de continuar precisa ser
  tomada com o número novo, não com a promessa antiga.""")
        rel.p(LINHA2)
    finally:
        con.close()
        rel.salvar()


if __name__ == "__main__":
    main()
