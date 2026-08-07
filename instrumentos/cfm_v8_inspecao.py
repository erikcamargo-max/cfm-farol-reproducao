#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 CFM FAROL v8 — INSPEÇÃO (Fase 0.2)
════════════════════════════════════════════════════════════════════

 O QUE FAZ
   Lê o banco em MODO SOMENTE-LEITURA e responde três perguntas antes
   de qualquer linha do Censo de Excursão ser escrita:

     1. QUAL É O SCHEMA REAL?  (não o schema lembrado — R6 da v8)
        Tabelas, colunas, tipos, contagens, candidatas a preço/tempo.

     2. QUAL É A COBERTURA?
        Por token, por exchange, por timeframe, por época.
        Quantas barras existem de fato antes e depois do divisor.

     3. A CAMADA MERCADO ESTÁ MESMO LIMPA NOS 150 DIAS?
        Teste de descontinuidade no divisor de águas (18/07 21:45):
          · perfil de retorno/volatilidade pré vs pós
          · penhasco de nulos nas colunas de SINAL (ls_*) — que DEVE
            aparecer, provando que o divisor está no lugar certo
          · ausência de penhasco nas colunas de PREÇO — que é o que
            libera os 150 dias como terreno (§5 do CFM_v8_NORTE.md)

 O QUE **NÃO** FAZ
   Não escreve NADA no banco. Não cria tabela, não altera, não apaga.
   Abre a conexão com mode=ro. É um estetoscópio, não um bisturi.

 USO
   python cfm_v8_inspecao.py
   python cfm_v8_inspecao.py --db "C:\\...\\crypto_monitor_1\\db\\cfm_data.db"
   python cfm_v8_inspecao.py --amostra 200000     # limite por símbolo
   python cfm_v8_inspecao.py --divisor "2026-07-18 21:45:00" --tz local
   python cfm_v8_inspecao.py --saida relatorio.txt

 ⚠ ANTES DE RODAR: pare os collectors. Leitura concorrente em WAL é
   segura, mas queremos um retrato estável e sem disputa de I/O.

 Autor: o Autor, em colaboração com IA — 24/07/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import calendar
import math
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone

# ───────────────────────────────────────────────────────────────────
# CONSTANTES
# ───────────────────────────────────────────────────────────────────

DIVISOR_PADRAO = "2026-07-18 21:45:00"   # o divisor de águas da v6

# Heurísticas de nome de coluna. Só sugerem — o relatório mostra tudo
# e QUEM DECIDE É VOCÊ olhando a lista completa (R6).
PISTAS_TEMPO  = ("timestamp", "ts", "time", "datetime", "created_at",
                 "collected_at", "date", "dt", "open_time")
PISTAS_PRECO  = ("close", "price", "last", "open", "high", "low",
                 "mark", "index_price", "vwap")
PISTAS_SIMBOLO = ("symbol", "token", "pair", "ticker", "moeda", "ativo")
PISTAS_SINAL  = ("ls_", "long_short", "score", "decision", "sinal",
                 "confluence", "confluencia", "bias", "signal")
PISTAS_TF     = ("timeframe", "tf", "interval", "periodo", "period")

LINHA = "─" * 68
LINHA2 = "═" * 68


# ───────────────────────────────────────────────────────────────────
# SAÍDA (tela + arquivo)
# ───────────────────────────────────────────────────────────────────

class Relatorio:
    def __init__(self, caminho=None):
        self.buf = []
        self.caminho = caminho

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
            print(f"\n[aviso] não consegui salvar o relatório: {e}")


# ───────────────────────────────────────────────────────────────────
# CONEXÃO SEGURA (somente leitura)
# ───────────────────────────────────────────────────────────────────

def achar_db(cli_db):
    """Ordem: --db  →  cfm_config.DB_PATH  →  caminhos relativos usuais."""
    if cli_db:
        return cli_db, "argumento --db"

    try:
        sys.path.insert(0, os.getcwd())
        from cfm_config import DB_PATH  # type: ignore
        return str(DB_PATH), "cfm_config.DB_PATH"
    except Exception:
        pass

    for tentativa in (
        os.path.join("db", "cfm_data.db"),
        os.path.join("..", "db", "cfm_data.db"),
        os.path.join("..", "..", "db", "cfm_data.db"),
        "cfm_data.db",
    ):
        if os.path.exists(tentativa):
            return os.path.abspath(tentativa), "busca por caminho relativo"

    return None, None


def conectar_ro(caminho):
    """Conexão SOMENTE-LEITURA. Falha alto e claro em vez de improvisar."""
    uri = f"file:{caminho.replace('?', '%3f').replace('#', '%23')}?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=30)
        con.execute("SELECT 1").fetchone()
        return con
    except sqlite3.OperationalError as e:
        print(f"\n[ERRO] não consegui abrir o banco em modo leitura: {e}")
        print("       Causas comuns:")
        print("       · o arquivo -wal precisa de recuperação → abra uma vez")
        print("         com o sistema parado, ou rode um 'PRAGMA wal_checkpoint'")
        print("         numa sessão normal antes desta inspeção;")
        print("       · caminho errado (use --db);")
        print("       · collector ainda rodando e travando o arquivo.")
        sys.exit(1)


# ───────────────────────────────────────────────────────────────────
# TEMPO — detecção de formato (não assume nada)
# ───────────────────────────────────────────────────────────────────

def divisor_para_epoch(txt, modo_tz):
    dt = datetime.strptime(txt, "%Y-%m-%d %H:%M:%S")
    if modo_tz == "utc":
        return calendar.timegm(dt.timetuple())
    return int(time.mktime(dt.timetuple()))


def detectar_formato_ts(valores):
    """
    Devolve ('epoch_s'|'epoch_ms'|'texto'|'desconhecido', exemplo).
    Só olha amostras reais — nada de suposição.
    """
    for v in valores:
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n = float(v)
            if n > 1e14:
                return "epoch_us", v
            if n > 1e11:
                return "epoch_ms", v
            if n > 1e8:
                return "epoch_s", v
            return "numero_pequeno", v
        if isinstance(v, str):
            s = v.strip()
            if s.replace(".", "").isdigit():
                n = float(s)
                if n > 1e11:
                    return "epoch_ms_texto", v
                if n > 1e8:
                    return "epoch_s_texto", v
            return "texto", v
    return "desconhecido", None


def ts_para_epoch(valor, formato):
    """Converte um valor de timestamp do banco para epoch em segundos."""
    if valor is None:
        return None
    try:
        if formato in ("epoch_s", "epoch_s_texto"):
            return float(valor)
        if formato in ("epoch_ms", "epoch_ms_texto"):
            return float(valor) / 1000.0
        if formato == "epoch_us":
            return float(valor) / 1_000_000.0
        if formato == "texto":
            s = str(valor).strip().replace("T", " ").replace("Z", "")
            s = s.split("+")[0].split(".")[0]
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
                try:
                    return calendar.timegm(
                        datetime.strptime(s, fmt).timetuple())
                except ValueError:
                    continue
    except Exception:
        return None
    return None


def humano(epoch_s):
    if epoch_s is None:
        return "?"
    try:
        return datetime.fromtimestamp(epoch_s, tz=timezone.utc)\
                       .strftime("%Y-%m-%d %H:%M UTC")
    except Exception:
        return "?"


# ───────────────────────────────────────────────────────────────────
# INTROSPECÇÃO DE SCHEMA
# ───────────────────────────────────────────────────────────────────

def listar_tabelas(con):
    q = ("SELECT name, type FROM sqlite_master "
         "WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' "
         "ORDER BY name")
    return con.execute(q).fetchall()


def colunas_de(con, tabela):
    try:
        return [(r[1], r[2]) for r in
                con.execute(f'PRAGMA table_info("{tabela}")').fetchall()]
    except Exception:
        return []


def contar(con, tabela):
    try:
        return con.execute(f'SELECT COUNT(*) FROM "{tabela}"').fetchone()[0]
    except Exception:
        return -1


def classificar(nome):
    n = nome.lower()
    tags = []
    if any(p in n for p in PISTAS_SINAL):
        tags.append("SINAL")                       # proibido pré-fix (T3)

    # timeframe é checado ANTES de tempo: "timeframe" começa com "time"
    # mas não é um instante — é uma duração. Confundir os dois quebraria
    # o Censo em silêncio.
    eh_tf = any(n == p or n.startswith(p) for p in PISTAS_TF)
    if eh_tf:
        tags.append("timeframe")
    elif any(n == p or n.startswith(p) for p in PISTAS_TEMPO):
        tags.append("tempo")

    # preço: nomes ambíguos exigem casamento EXATO. "open_interest" contém
    # "open" mas não é preço; "mark_price" contém "price" e é.
    # "open_interest" contém "open" e NÃO é preço; "close_price" é.
    # Lista de veto explícita — mais honesta que heurística silenciosa.
    VETO_PRECO = ("interest", "volume", "count", "qty", "quantity",
                  "amount", "time", "rate", "ratio")
    if "SINAL" not in tags and not any(v in n for v in VETO_PRECO):
        exatos = ("open", "high", "low", "close", "last", "mark", "vwap")
        if (n in exatos
                or any(p in n for p in ("price", "_px", "px_"))
                or any(n.endswith("_" + p) for p in exatos)):
            tags.append("preco")

    if any(p in n for p in PISTAS_SIMBOLO):
        tags.append("simbolo")
    return tags


def escolher(colunas, tags_alvo, preferidas=()):
    """Escolhe a melhor coluna com uma tag, priorizando nomes preferidos."""
    candidatas = [c for c, _ in colunas if tags_alvo in classificar(c)]
    for pref in preferidas:
        for c in candidatas:
            if c.lower() == pref:
                return c
    return candidatas[0] if candidatas else None


# ───────────────────────────────────────────────────────────────────
# RESOLVEDOR DE TEMPO — resolve tempo próprio OU via JOIN com o pai
# ───────────────────────────────────────────────────────────────────

def _formato_de(con, from_sql, ts_expr):
    try:
        amostra = [r[0] for r in con.execute(
            f'SELECT {ts_expr} FROM {from_sql} '
            f'WHERE {ts_expr} IS NOT NULL LIMIT 20').fetchall()]
        return detectar_formato_ts(amostra)[0]
    except Exception:
        return "desconhecido"


def resolver_tempo(con, info, tabela):
    """
    Devolve (from_sql, ts_expr, formato, nota) para qualquer tabela.

    Se a tabela tem coluna de tempo própria, usa direto. Se não tem mas
    tem FK (cycle_id), monta o JOIN EXPLÍCITO com a tabela-pai. O JOIN é
    escrito e mostrado — nunca implícito. (Na v6 um JOIN perdido enganou
    o mapa de dependências; aqui ele fica visível no relatório.)
    """
    cols = info[tabela]["cols"]
    ct = escolher(cols, "tempo", PISTAS_TEMPO)
    if ct:
        from_sql = f'"{tabela}" AS t'
        ts_expr = f't."{ct}"'
        return from_sql, ts_expr, _formato_de(con, from_sql, ts_expr), ""

    nomes = [c.lower() for c, _ in cols]
    for fk in ("cycle_id", "ciclo_id", "id_cycle"):
        if fk not in nomes:
            continue
        for pai, dp in info.items():
            if pai == tabela:
                continue
            cols_pai = [c for c, _ in dp["cols"]]
            tp = escolher(dp["cols"], "tempo", PISTAS_TEMPO)
            pk = next((c for c in cols_pai if c.lower() == "id"), None)
            if tp and pk:
                from_sql = (f'"{tabela}" AS t '
                            f'JOIN "{pai}" AS p ON t."{fk}" = p."{pk}"')
                ts_expr = f'p."{tp}"'
                nota = f"tempo via JOIN {tabela}.{fk} = {pai}.{pk} → {pai}.{tp}"
                return (from_sql, ts_expr,
                        _formato_de(con, from_sql, ts_expr), nota)
    return None, None, "desconhecido", "sem coluna de tempo e sem FK utilizável"


# ───────────────────────────────────────────────────────────────────
# SEÇÃO 1 — MAPA DO BANCO
# ───────────────────────────────────────────────────────────────────

def secao_schema(con, rel):
    rel.p(LINHA2)
    rel.p(" 1. SCHEMA REAL — o que existe no banco, hoje")
    rel.p(LINHA2)

    tabelas = listar_tabelas(con)
    if not tabelas:
        rel.p("  [!] nenhuma tabela encontrada.")
        return {}

    info = {}
    rel.p(f"\n  {len(tabelas)} objetos encontrados.\n")
    rel.p(f"  {'TABELA':<28} {'LINHAS':>12}   COLUNAS")
    rel.p(f"  {'-'*28} {'-'*12}   {'-'*7}")

    for nome, tipo in tabelas:
        cols = colunas_de(con, nome)
        n = contar(con, nome)
        info[nome] = {"cols": cols, "n": n, "tipo": tipo}
        marca = "" if tipo == "table" else "  (view)"
        rel.p(f"  {nome:<28} {n:>12,}   {len(cols):>3}{marca}")

    # Detalhe das tabelas grandes — onde a pesquisa vai morar
    rel.p(f"\n{LINHA}")
    rel.p("  DETALHE DAS TABELAS RELEVANTES (>1000 linhas)")
    rel.p(LINHA)

    for nome, d in sorted(info.items(), key=lambda x: -x[1]["n"]):
        if d["n"] < 1000:
            continue
        rel.p(f"\n  ► {nome}  ({d['n']:,} linhas)")
        for c, t in d["cols"]:
            tags = classificar(c)
            selo = ""
            if "SINAL" in tags:
                selo = "   ⛔ SINAL — proibido antes do divisor (T3)"
            elif tags:
                selo = "   ← " + ", ".join(tags)
            rel.p(f"      {c:<26} {str(t):<10}{selo}")

    return info


# ───────────────────────────────────────────────────────────────────
# SEÇÃO 2 — COBERTURA POR TOKEN E ÉPOCA
# ───────────────────────────────────────────────────────────────────

def secao_cobertura(con, info, divisor_ep, rel, tabela_alvo=None):
    rel.p(f"\n{LINHA2}")
    rel.p(" 2. COBERTURA — quantas barras existem, e de quando")
    rel.p(LINHA2)

    # Tabela de mercado = a maior com PREÇO cujo tempo seja resolvível
    # (por coluna própria ou por JOIN com a tabela-pai).
    candidatas = []
    for nome, d in info.items():
        if d["n"] <= 1000:
            continue
        if escolher(d["cols"], "preco", ("close", "price", "last")):
            candidatas.append((d["n"], nome))
    candidatas.sort(reverse=True)

    if tabela_alvo:
        candidatas = [c for c in candidatas if c[1] == tabela_alvo] or candidatas

    if not candidatas:
        rel.p("\n  [!] Nenhuma tabela com coluna de PREÇO encontrada.")
        rel.p("      Olhe a seção 1 e me diga os nomes reais das colunas —")
        rel.p("      o Censo será escrito em cima deles.")
        return None

    resultados = []
    for _, nome in candidatas[:3]:          # as 3 maiores bastam
        d = info[nome]
        cols = d["cols"]
        col_px  = escolher(cols, "preco", ("close", "price", "last"))
        col_sym = escolher(cols, "simbolo", PISTAS_SIMBOLO)
        col_tf  = escolher(cols, "timeframe", PISTAS_TF)

        from_sql, ts_expr, fmt, nota = resolver_tempo(con, info, nome)

        rel.p(f"\n  ► TABELA: {nome}")
        rel.p(f"    preco={col_px}  simbolo={col_sym or '(nenhuma)'}  "
              f"tf={col_tf or '(nenhuma)'}")
        if not from_sql:
            rel.p(f"    [!] tempo NÃO resolvível: {nota}")
            rel.p("        O Censo precisa disto — me diga qual coluna guarda")
            rel.p("        o instante da coleta nesta tabela.")
            continue
        rel.p(f"    tempo={ts_expr}" + (f"   ⤷ {nota}" if nota else ""))
        rel.p(f"    formato do timestamp: {fmt}")
        if fmt in ("desconhecido", "numero_pequeno"):
            rel.p("    [!] não reconheci o formato — o Censo precisa disto.")
            continue

        # faixa temporal
        try:
            mn, mx = con.execute(
                f'SELECT MIN({ts_expr}), MAX({ts_expr}) FROM {from_sql}'
            ).fetchone()
            mn_e, mx_e = ts_para_epoch(mn, fmt), ts_para_epoch(mx, fmt)
            dias = (mx_e - mn_e) / 86400.0 if (mn_e and mx_e) else 0
            rel.p(f"    faixa: {humano(mn_e)}  →  {humano(mx_e)}"
                  f"   ({dias:.1f} dias)")
        except Exception as e:
            rel.p(f"    [erro na faixa] {e}")
            continue

        div_nativo = divisor_nativo(divisor_ep, fmt)

        # contagem por época
        try:
            pre, pos = con.execute(
                f'SELECT SUM(CASE WHEN {ts_expr} <  ? THEN 1 ELSE 0 END), '
                f'       SUM(CASE WHEN {ts_expr} >= ? THEN 1 ELSE 0 END) '
                f'FROM {from_sql}', (div_nativo, div_nativo)).fetchone()
            pre, pos = pre or 0, pos or 0
            rel.p(f"    ÉPOCAS →  pré-fix: {pre:>10,}    pós-fix: {pos:>10,}")
            if pos < 5000:
                rel.p("    ⚠ amostra pós-fix pequena — é exatamente por isso")
                rel.p("      que os 150 dias entram como TERRENO (§5 do NORTE).")
        except Exception as e:
            rel.p(f"    [erro na contagem por época] {e}")
            pre = pos = 0

        # por símbolo
        if col_sym:
            try:
                q = (f'SELECT t."{col_sym}", COUNT(*), '
                     f'SUM(CASE WHEN {ts_expr} >= ? THEN 1 ELSE 0 END) '
                     f'FROM {from_sql} GROUP BY 1 ORDER BY 2 DESC LIMIT 30')
                linhas = con.execute(q, (div_nativo,)).fetchall()
                rel.p(f"\n    {'SÍMBOLO':<16}{'TOTAL':>12}{'PÓS-FIX':>12}"
                      f"{'% PÓS':>8}")
                rel.p(f"    {'-'*16}{'-'*12}{'-'*12}{'-'*8}")
                for s, tot, ps in linhas:
                    ps = ps or 0
                    pct = (100.0 * ps / tot) if tot else 0
                    rel.p(f"    {str(s):<16}{tot:>12,}{ps:>12,}{pct:>7.1f}%")
            except Exception as e:
                rel.p(f"    [erro no agrupamento por símbolo] {e}")

        resultados.append({
            "tabela": nome, "from": from_sql, "ts": ts_expr, "px": col_px,
            "sym": col_sym, "tf": col_tf, "fmt": fmt, "div": div_nativo,
            "pre": pre, "pos": pos, "nota": nota,
        })

    return resultados[0] if resultados else None


def divisor_nativo(divisor_ep, fmt):
    if fmt in ("epoch_ms", "epoch_ms_texto"):
        return int(divisor_ep * 1000)
    if fmt == "epoch_us":
        return int(divisor_ep * 1_000_000)
    if fmt in ("epoch_s", "epoch_s_texto"):
        return int(divisor_ep)
    return datetime.fromtimestamp(divisor_ep, tz=timezone.utc)\
                   .strftime("%Y-%m-%d %H:%M:%S")


# ───────────────────────────────────────────────────────────────────
# SEÇÃO 3 — O PENHASCO DE NULOS (prova de que o divisor está certo)
# ───────────────────────────────────────────────────────────────────

def secao_nulos(con, info, divisor_ep, rel):
    rel.p(f"\n{LINHA2}")
    rel.p(" 3. PENHASCO DE NULOS — a assinatura da contaminação")
    rel.p(LINHA2)
    rel.p("""
  O que esperamos ver, se a história do bug do hasattr estiver certa:

    · colunas de SINAL (ls_*)  → ~100% nulas ANTES do divisor,
                                  e bem preenchidas DEPOIS.
                                  Um PENHASCO. Isso prova que o
                                  timestamp do divisor está certo.

    · colunas de PREÇO         → taxa de nulos IGUAL nas duas épocas.
                                  SEM penhasco. Isso é o que libera
                                  os 150 dias como terreno (§5).

  Se aparecer penhasco no PREÇO, paramos tudo e reavaliamos.""")

    for nome, d in sorted(info.items(), key=lambda x: -x[1]["n"]):
        if d["n"] < 10000:
            continue
        cols = d["cols"]
        from_sql, ts_expr, fmt, nota = resolver_tempo(con, info, nome)
        if not from_sql or fmt in ("desconhecido", "numero_pequeno"):
            continue
        div = divisor_nativo(divisor_ep, fmt)

        alvos = [c for c, _ in cols
                 if any(t in classificar(c) for t in ("SINAL", "preco"))]
        if not alvos:
            continue

        rel.p(f"\n  ► {nome}" + (f"   ({nota})" if nota else ""))
        rel.p(f"    {'COLUNA':<26}{'%NULO PRÉ':>12}{'%NULO PÓS':>12}"
              f"   VEREDITO")
        rel.p(f"    {'-'*26}{'-'*12}{'-'*12}   {'-'*8}")

        for c in alvos[:14]:
            try:
                sel = (f'SELECT '
                       f'SUM(CASE WHEN {ts_expr} <  ? THEN 1 ELSE 0 END), '
                       f'SUM(CASE WHEN {ts_expr} <  ? AND t."{c}" IS NULL '
                       f'         THEN 1 ELSE 0 END), '
                       f'SUM(CASE WHEN {ts_expr} >= ? THEN 1 ELSE 0 END), '
                       f'SUM(CASE WHEN {ts_expr} >= ? AND t."{c}" IS NULL '
                       f'         THEN 1 ELSE 0 END) '
                       f'FROM {from_sql}')
                n_pre, nul_pre, n_pos, nul_pos = con.execute(
                    sel, (div, div, div, div)).fetchone()
                p_pre = 100.0 * (nul_pre or 0) / n_pre if n_pre else float("nan")
                p_pos = 100.0 * (nul_pos or 0) / n_pos if n_pos else float("nan")

                eh_sinal = "SINAL" in classificar(c)
                delta = (p_pre - p_pos) if not (math.isnan(p_pre)
                                                or math.isnan(p_pos)) else 0
                if eh_sinal and delta > 50:
                    vered = "✔ PENHASCO esperado (divisor confere)"
                elif eh_sinal and delta <= 50:
                    vered = "⚠ sem penhasco — investigar"
                elif not eh_sinal and abs(delta) > 10:
                    vered = "⛔ PREÇO com penhasco — PARAR e reavaliar"
                else:
                    vered = "✔ estável (camada mercado limpa)"

                rel.p(f"    {c:<26}{p_pre:>11.1f}%{p_pos:>11.1f}%   {vered}")
            except Exception as e:
                rel.p(f"    {c:<26}{'erro':>12}{'':>12}   {e}")


# ───────────────────────────────────────────────────────────────────
# SEÇÃO 4 — DESCONTINUIDADE DE MERCADO
# ───────────────────────────────────────────────────────────────────

def stats(xs):
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    dp = math.sqrt(var)
    mad = sum(abs(x - m) for x in xs) / n
    return {"n": n, "media": m, "dp": dp, "mad": mad}


def secao_descontinuidade(con, alvo, rel, limite_amostra):
    rel.p(f"\n{LINHA2}")
    rel.p(" 4. DESCONTINUIDADE DE MERCADO — o feed mudou em 18/07 21:45?")
    rel.p(LINHA2)

    if not alvo:
        rel.p("\n  [!] sem tabela de mercado identificada — pulei esta seção.")
        return

    rel.p(f"""
  Comparo o comportamento do RETORNO por barra antes e depois do
  divisor, por símbolo. O que interessa é o desvio-padrão (volatilidade
  realizada) e o retorno médio.

  ⚠ LEITURA HONESTA (R6): uma diferença aqui NÃO prova contaminação.
    O mercado muda de regime sozinho o tempo todo — julho pode ter sido
    mais volátil que março por razões de mercado. O que seria alarmante
    é uma mudança BRUTAL e instantânea (ex.: volatilidade 5× ou preço
    saltando de escala), típica de troca de fonte/unidade — não de
    regime. Diferenças de 10-50% são normais e esperadas.

  Tabela: {alvo['tabela']}  ·  preço={alvo['px']}  ·  tempo={alvo['ts']}
  {alvo['nota'] or ''}""")

    sym_col = alvo["sym"]
    try:
        if sym_col:
            simbolos = [r[0] for r in con.execute(
                f'SELECT DISTINCT t."{sym_col}" FROM {alvo["from"]} '
                f'LIMIT 40').fetchall()]
        else:
            simbolos = [None]
    except Exception as e:
        rel.p(f"\n  [erro listando símbolos] {e}")
        return

    rel.p(f"\n  {'SÍMBOLO':<14}{'N PRÉ':>9}{'N PÓS':>9}"
          f"{'DP PRÉ':>11}{'DP PÓS':>11}{'RAZÃO':>8}   ALERTA")
    rel.p(f"  {'-'*14}{'-'*9}{'-'*9}{'-'*11}{'-'*11}{'-'*8}   {'-'*6}")

    alertas = 0
    for s in simbolos:
        try:
            base = (f'SELECT {alvo["ts"]}, t."{alvo["px"]}" '
                    f'FROM {alvo["from"]} ')
            params = []
            if sym_col and s is not None:
                base += f'WHERE t."{sym_col}" = ? '
                params.append(s)
            base += f'ORDER BY {alvo["ts"]} LIMIT {limite_amostra}'
            linhas = con.execute(base, params).fetchall()
        except Exception as e:
            rel.p(f"  {str(s):<14} erro: {e}")
            continue

        ret_pre, ret_pos = [], []
        px_ant = None
        for ts, px in linhas:
            if px is None or px_ant is None or px_ant <= 0 or px <= 0:
                px_ant = px if (px is not None and px > 0) else px_ant
                continue
            r = math.log(px / px_ant)
            if abs(r) < 0.5:                      # descarta lixo óbvio
                (ret_pre if ts < alvo["div"] else ret_pos).append(r)
            px_ant = px

        a, b = stats(ret_pre), stats(ret_pos)
        if not a or not b or a["dp"] == 0:
            rel.p(f"  {str(s):<14}{len(ret_pre):>9,}{len(ret_pos):>9,}"
                  f"{'—':>11}{'—':>11}{'—':>8}   amostra insuficiente")
            continue

        razao = b["dp"] / a["dp"]
        if razao > 4 or razao < 0.25:
            alerta, alertas = "⛔ salto brusco — investigar", alertas + 1
        elif razao > 2 or razao < 0.5:
            alerta = "⚠ diferença grande (pode ser regime)"
        else:
            alerta = "✔ compatível"

        rel.p(f"  {str(s):<14}{a['n']:>9,}{b['n']:>9,}"
              f"{a['dp']:>11.5f}{b['dp']:>11.5f}{razao:>8.2f}   {alerta}")

    rel.p(f"\n  {LINHA}")
    if alertas == 0:
        rel.p("  VEREDITO: nenhum salto brusco de escala detectado.")
        rel.p("  → Consistente com a tese: a contaminação foi do MOTOR,")
        rel.p("    não do FEED. Os 150 dias de preço servem como terreno")
        rel.p("    para o Censo de Excursão, sob as travas T1/T2/T3.")
    else:
        rel.p(f"  VEREDITO: {alertas} símbolo(s) com salto brusco.")
        rel.p("  → NÃO liberar esses símbolos antes de entender o motivo.")
        rel.p("    Pode ser troca de exchange-fonte, unidade, ou split.")
    rel.p("  Lembre: isto é indício, não prova. Confira por segunda via (R6).")


# ───────────────────────────────────────────────────────────────────
# MAIN
# ───────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(
        description="CFM v8 — inspeção read-only do banco (Fase 0.2)")
    ap.add_argument("--db", help="caminho do cfm_data.db")
    ap.add_argument("--divisor", default=DIVISOR_PADRAO,
                    help=f'divisor de águas (padrão: "{DIVISOR_PADRAO}")')
    ap.add_argument("--tz", choices=("utc", "local"), default="utc",
                    help="fuso do divisor informado (padrão: utc)")
    ap.add_argument("--amostra", type=int, default=300000,
                    help="máx. de linhas por símbolo na seção 4")
    ap.add_argument("--tabela", help="forçar a tabela de mercado")
    ap.add_argument("--saida", default="cfm_v8_inspecao_relatorio.txt")
    args = ap.parse_args()

    caminho, origem = achar_db(args.db)
    if not caminho or not os.path.exists(caminho):
        print("[ERRO] não encontrei o banco. Use --db com o caminho completo.")
        sys.exit(1)

    rel = Relatorio(args.saida)
    div_ep = divisor_para_epoch(args.divisor, args.tz)
    tam = os.path.getsize(caminho) / (1024 ** 3)

    rel.p(LINHA2)
    rel.p(" CFM FAROL v8 — RELATÓRIO DE INSPEÇÃO (somente leitura)")
    rel.p(LINHA2)
    rel.p(f"  Rodado em:   {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    rel.p(f"  Banco:       {caminho}")
    rel.p(f"  Origem:      {origem}")
    rel.p(f"  Tamanho:     {tam:.2f} GB")
    rel.p(f"  Divisor:     {args.divisor} ({args.tz})  →  epoch {int(div_ep)}")
    rel.p("  Modo:        SOMENTE LEITURA — nada é escrito no banco.")

    con = conectar_ro(caminho)
    try:
        info = secao_schema(con, rel)
        alvo = secao_cobertura(con, info, div_ep, rel, args.tabela)
        secao_nulos(con, info, div_ep, rel)
        secao_descontinuidade(con, alvo, rel, args.amostra)

        rel.p(f"\n{LINHA2}")
        rel.p(" PRÓXIMO PASSO")
        rel.p(LINHA2)
        rel.p("""
  Me mande este relatório inteiro. Com ele eu escrevo o CENSO DE
  EXCURSÃO (Fase 1) em cima do schema que EXISTE — nomes de coluna
  reais, formato de timestamp real, cobertura real por token.

  Se a seção 3 mostrar penhasco nas colunas de SINAL e estabilidade
  nas de PREÇO, e a seção 4 não acusar salto brusco, os 150 dias
  estão liberados como terreno e a v8 começa com amostra de verdade.

  Se qualquer uma das duas acusar problema, a gente para e entende
  antes de seguir. Medir antes de afirmar.""")
        rel.p(LINHA2)
    finally:
        con.close()
        rel.salvar()


if __name__ == "__main__":
    main()
