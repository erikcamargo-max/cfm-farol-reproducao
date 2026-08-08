#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_v9d_diario_do_coletor.py — O BURACO FOI VOCÊ OU FOI FALHA?
════════════════════════════════════════════════════════════════════

 O QUE O RELATÓRIO DE 3 DIAS MOSTROU

 Com todos os 26 símbolos vivos na janela, o veredito ficou sem
 ambiguidade nenhuma:

     26 de 26 símbolos   ·   φ mediano 1,00   ·   PARADA GERAL
     dois blocos, o maior de 2,50h, todos juntos

 Não é fatia. Não é API. Não é contenção — o banco está em WAL com
 busy_timeout de 60s. O sistema INTEIRO parou, duas vezes, em três
 dias.

 ⛔ E AQUI O INSTRUMENTO BATE NUM MURO QUE ELE MESMO NÃO ATRAVESSA.

 "Parada geral" é EXATAMENTE a assinatura de você parando o coletor
 para aplicar os patches v9, v9b e v9c — o que aconteceu nesses
 mesmos dois dias. É também a assinatura de queda de energia, de
 reboot do Windows, e de crash dos doze processos.

 As quatro coisas deixam o MESMO rastro num banco que só guarda
 ciclos. O que o banco não tem é o registro de que alguém apertou
 Ctrl+C.

 ⚑ LIÇÃO (R20): AUSÊNCIA DE DADO NÃO TEM ASSINATURA. Um buraco só
   conta uma história se o sistema tiver dito por que parou. Medir
   o buraco melhor não resolve — nenhuma estatística sobre nada
   inventa a causa. O conserto é de INSTRUMENTAÇÃO, não de análise:
   o coletor precisa deixar um bilhete ao sair.

   Isto é o mesmo erro de família da época não registrada (a virada
   de 18/06 descoberta por acidente três meses depois): o sistema
   sabia, na hora, e não escreveu.

────────────────────────────────────────────────────────────────────
 O QUE ESTE PATCH FAZ
────────────────────────────────────────────────────────────────────

 Tabela nova `eventos_coletor` — o diário de bordo:

     ts       quando
     tipo     inicio | parada_limpa | queda
     fatia    quais símbolos este processo cuidava
     pid      qual processo
     detalhe  a exceção, quando for queda

 E três CALL SITES (função nova nasce com o call site junto — R18):

   1. `inicio`        no startup, logo depois do registro de época
   2. `parada_limpa`  no Ctrl+C — nos DOIS lugares onde ele é
                      capturado (dentro do sleep e no __main__)
   3. `queda`         no __main__, num `except Exception` novo que
                      grava o traceback e RE-LEVANTA a exceção

 ⚠ O `except Exception` NÃO engole o erro. Ele grava e re-levanta.
   Engolir exceção foi o que fez o `_gravar_funding_history` perder
   escritas em silêncio por 153 dias.

────────────────────────────────────────────────────────────────────
 O QUE ISSO PASSA A RESPONDER
────────────────────────────────────────────────────────────────────

 Para cada buraco, o `cfm_tools_concorrencia` vai poder dizer:

   buraco começa e há `parada_limpa` de 12 processos  → FOI VOCÊ
   buraco começa e há `queda` com traceback           → CRASH, e o
                                                        motivo está
                                                        no detalhe
   buraco começa e há SILÊNCIO                        → máquina fora
                                                        (energia,
                                                        reboot, kill)

 A terceira é a única que exige investigar o Windows. As outras
 duas o próprio banco explica.

 ⚠ ESTE PATCH NÃO CONSERTA O PASSADO. Os buracos de 22/07 a 29/07
   continuam sem causa e vão continuar. O diário começa a valer do
   próximo reinício em diante — e é por isso que ele deveria ter
   existido desde o primeiro dia.

 USO
   python cfm_v9d_diario_do_coletor.py --conferir
   python cfm_v9d_diario_do_coletor.py --aplicar
   python cfm_v9d_diario_do_coletor.py --reverter

 Depois: reinicie os coletores e rode
   python cfm_v9d_diario_do_coletor.py --ver

 Autor: o Autor, em colaboração com IA — 29/07/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import ast
import glob
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone

MARCA = "CFM_V9D_DIARIO"
HOJE = datetime.now().strftime("%d/%m/%Y")

# ══════════════════════════════════════════════════════════════════
#  cfm_db.py — tabela + função
# ══════════════════════════════════════════════════════════════════

DB_SCHEMA_DE = """CREATE TABLE IF NOT EXISTS epocas (
    ts      REAL PRIMARY KEY,
    hash    TEXT,
    motivo  TEXT,
    detalhe TEXT
);"""

DB_SCHEMA_PARA = f"""CREATE TABLE IF NOT EXISTS epocas (
    ts      REAL PRIMARY KEY,
    hash    TEXT,
    motivo  TEXT,
    detalhe TEXT
);

-- ── {MARCA} — {HOJE} · O DIÁRIO DE BORDO ──
-- Sem isto, um buraco na coleta é indistinguível entre "o Autor
-- apertou Ctrl+C para aplicar um patch", "faltou luz", "o Windows
-- reiniciou" e "os doze processos caíram". As quatro deixam o MESMO
-- rastro: ausência de linhas. Ausência não tem assinatura. (R20)
--
-- ⚠ SEM PRIMARY KEY em ts: doze processos escrevem no mesmo instante
--   e todos os doze precisam constar. É justamente a contagem (12 de
--   12? ou 3 de 12?) que diz se a parada foi geral ou parcial.
CREATE TABLE IF NOT EXISTS eventos_coletor (
    ts      REAL NOT NULL,
    tipo    TEXT NOT NULL,          -- inicio | parada_limpa | queda
    fatia   TEXT,                   -- símbolos deste processo
    pid     INTEGER,
    detalhe TEXT
);
CREATE INDEX IF NOT EXISTS ix_eventos_ts ON eventos_coletor(ts);"""

DB_FUNC_DE = '''        conn.execute(
            "INSERT OR REPLACE INTO epocas (ts, hash, motivo, detalhe) "
            "VALUES (?,?,?,?)", (time.time(), hash_cfg, motivo, detalhe))
        return True
    except Exception:
        return False'''

DB_FUNC_PARA = f'''        conn.execute(
            "INSERT OR REPLACE INTO epocas (ts, hash, motivo, detalhe) "
            "VALUES (?,?,?,?)", (time.time(), hash_cfg, motivo, detalhe))
        return True
    except Exception:
        return False


# ── {MARCA} — {HOJE} ──
def registrar_evento(conn, tipo: str, fatia: str = "", detalhe: str = ""):
    """Bilhete de entrada e de saída do coletor.

    ⚑ R20: ausência de dado não tem assinatura. Um buraco na coleta
      só conta uma história se o processo tiver dito por que parou.
      Nenhuma estatística sobre nada inventa a causa.

    ⚠ SEMPRE grava — diferente de `registrar_epoca`, que só grava
      quando o hash muda. Aqui a repetição É o dado: doze linhas de
      `parada_limpa` no mesmo minuto significam parada coordenada;
      três linhas significam que nove processos morreram calados.
    """
    try:
        import os as _os
        conn.execute(
            "INSERT INTO eventos_coletor (ts, tipo, fatia, pid, detalhe) "
            "VALUES (?,?,?,?,?)",
            (time.time(), str(tipo), str(fatia)[:200],
             _os.getpid(), str(detalhe)[:500]))
        return True
    except Exception:
        # ⚠ falhar em ANOTAR não pode derrubar a COLETA. Mas também
        #   não é silencioso de verdade: a falta da linha `inicio`
        #   aparece no --ver como processo sem bilhete de entrada.
        return False'''

# ══════════════════════════════════════════════════════════════════
#  cfm_collector.py — os três call sites
# ══════════════════════════════════════════════════════════════════

# 1. guarda a fatia num global, para o __main__ alcançar
COL_GLOBAL_DE = '''def main():
    # ── Seleção de modo ──────────────────────────────────────────────
    simbolos, intervalo, modo = escolher_modo()
    print_header(simbolos, intervalo, modo)'''

COL_GLOBAL_PARA = f'''# ── {MARCA} — {HOJE} ──
# A fatia deste processo precisa ser alcançável do bloco __main__,
# onde `simbolos` não existe. Sem isto o bilhete de queda sairia sem
# dizer QUAL dos doze caiu — que é a única informação que importa.
_FATIA_DESTE_PROCESSO = ""


def _anotar(tipo, detalhe=""):
    """Grava no diário de bordo. Nunca levanta."""
    try:
        import cfm_db as _db
        with _db.get_conn(DB_PATH) as _c:
            _db.registrar_evento(_c, tipo, _FATIA_DESTE_PROCESSO, detalhe)
    except Exception:
        pass


def main():
    # ── Seleção de modo ──────────────────────────────────────────────
    simbolos, intervalo, modo = escolher_modo()
    print_header(simbolos, intervalo, modo)
    global _FATIA_DESTE_PROCESSO
    _FATIA_DESTE_PROCESSO = ",".join(sorted(simbolos))'''

# 2. evento de início, depois do registro de época
COL_INICIO_DE = '''    except Exception as _e:
        console.print(f"[yellow]⚠ época não registrada: {_e}[/yellow]")'''

COL_INICIO_PARA = f'''    except Exception as _e:
        console.print(f"[yellow]⚠ época não registrada: {{_e}}[/yellow]")

    # ── {MARCA} — {HOJE} · BILHETE DE ENTRADA ──
    # O relatório de concorrência acusou "PARADA GERAL, 26 de 26
    # símbolos" e não conseguiu dizer se a causa fui eu parando o
    # coletor para aplicar os patches ou uma queda real. As duas
    # coisas deixam o mesmo rastro. (R20)
    _anotar("inicio", f"modo={{modo}} intervalo={{intervalo}}")'''

# 3. parada limpa dentro do sleep
COL_CTRLC1_DE = '''        try:
            time.sleep(wait)
        except KeyboardInterrupt:
            console.print(
                "\\n[bold yellow]Collector encerrado. Bons trades! 🚀[/bold yellow]\\n")
            sys.exit(0)'''

COL_CTRLC1_PARA = f'''        try:
            time.sleep(wait)
        except KeyboardInterrupt:
            # ── {MARCA} — {HOJE} ──
            _anotar("parada_limpa", f"Ctrl+C no ciclo #{{cycle_n}}")
            console.print(
                "\\n[bold yellow]Collector encerrado. Bons trades! 🚀[/bold yellow]\\n")
            sys.exit(0)'''

# 4. parada limpa e QUEDA no __main__
COL_MAIN_DE = '''if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print(
            "\\n[bold yellow]Collector encerrado. Bons trades! 🚀[/bold yellow]\\n")
        sys.exit(0)'''

COL_MAIN_PARA = f'''if __name__ == "__main__":
    # ── {MARCA} — {HOJE} ──
    try:
        main()
    except KeyboardInterrupt:
        _anotar("parada_limpa", "Ctrl+C fora do sleep")
        console.print(
            "\\n[bold yellow]Collector encerrado. Bons trades! 🚀[/bold yellow]\\n")
        sys.exit(0)
    except SystemExit:
        # sys.exit(0) do Ctrl+C interno já anotou. Não anota de novo.
        raise
    except Exception as _e:
        # ⚠ ESTE except NÃO ENGOLE NADA — grava o motivo e RE-LEVANTA.
        #   Engolir exceção com `except Exception: pass` foi o que fez
        #   o funding perder escritas em silêncio por 153 dias. Aqui a
        #   exceção continua subindo e o traceback continua na tela.
        import traceback as _tb
        _anotar("queda", f"{{type(_e).__name__}}: {{_e}} | "
                         f"{{_tb.format_exc()[-400:]}}")
        raise'''

ARQS = {
    "cfm_db.py": [
        ("tabela eventos_coletor", DB_SCHEMA_DE, DB_SCHEMA_PARA),
        ("função registrar_evento", DB_FUNC_DE, DB_FUNC_PARA),
    ],
    "cfm_collector.py": [
        ("global da fatia + helper _anotar", COL_GLOBAL_DE, COL_GLOBAL_PARA),
        ("call site: inicio", COL_INICIO_DE, COL_INICIO_PARA),
        ("call site: parada_limpa no sleep", COL_CTRLC1_DE, COL_CTRLC1_PARA),
        ("call site: parada_limpa + queda no __main__",
         COL_MAIN_DE, COL_MAIN_PARA),
    ],
}


def achar(nome):
    for b in (".", "..", "../v8", "v8"):
        p = os.path.join(b, nome)
        if os.path.exists(p):
            return p
    return None


def abrir_ro(db):
    """Abre somente-leitura AGUENTANDO o caminho real do projeto.

    ⛔ O ERRO: a versão anterior era
      `sqlite3.connect(f"file:{db}?mode=ro", uri=True)`, e ela estourou
      com "unable to open database file" na máquina do Autor. O caminho
      tinha esta forma:

        C:\\Users\\Nome Com Espaco\\Nuvem\\Desktop\\# TRADER #\\...

      Dois defeitos, e o primeiro é invisível: em URI, `#` abre
      FRAGMENTO. O caminho é cortado em "...Desktop\\" e todo o resto
      vira fragmento descartado. O segundo é o espaço, em "Nome Com
      Espaco" e em "# TRADER #".

    ⚑ LIÇÃO (R21): montar URI por concatenação de string é bug à espera
      de um caminho de verdade. `Path.as_uri()` percent-encoda `#`,
      espaço e acento; a f-string não encoda nada. E o caminho do
      usuário NÃO é um detalhe cosmético — é entrada do programa.

      Note onde o erro apareceu: só na máquina de verdade. Nos bancos de
      teste o caminho era /tmp/tc/b1.db, sem um único caractere
      problemático. Teste que só usa caminho limpo não testa isto.
    """
    from pathlib import Path
    try:
        uri = Path(db).resolve().as_uri() + "?mode=ro"
        return sqlite3.connect(uri, uri=True, timeout=30)
    except Exception:
        # ⚠ fallback ABRE PARA ESCRITA. Aceitável aqui porque este
        #   script só faz SELECT — mas fica dito, não escondido.
        return sqlite3.connect(db, timeout=30)


def ver():
    """Mostra o diário. Rode depois de reiniciar os coletores."""
    try:
        import cfm_config as cfg
        db = cfg.DB_PATH
    except Exception:
        print("  ⛔ não achei cfm_config.DB_PATH")
        return
    print("═" * 68)
    print("  DIÁRIO DE BORDO DO COLETOR")
    print("═" * 68)
    if not os.path.exists(db):
        print(f"\n  ⛔ o banco não existe no caminho do config:\n     {db}")
        return
    con = abrir_ro(db)
    try:
        n = con.execute("SELECT COUNT(*) FROM eventos_coletor").fetchone()[0]
    except sqlite3.OperationalError:
        print("""
  ⛔ tabela `eventos_coletor` não existe.
     O patch não foi aplicado, ou o coletor não reiniciou depois
     (o CREATE TABLE só roda no init_db do startup).""")
        con.close()
        return
    if n == 0:
        print("""
  ~ tabela existe e está VAZIA.
    Se o coletor já reiniciou depois do patch, deveria haver uma
    linha `inicio` por processo. Vazia = o call site não rodou —
    é o defeito do R18 outra vez. Confira a marca no arquivo.""")
        con.close()
        return
    print(f"\n  {n:,} evento(s)\n")
    print(f"  {'QUANDO':<18}{'TIPO':<15}{'PID':>8}   FATIA / DETALHE")
    print(f"  {'-'*18}{'-'*15}{'-'*8}   {'-'*28}")
    for ts, tipo, fatia, pid, det in con.execute(
            "SELECT ts, tipo, fatia, pid, detalhe FROM eventos_coletor "
            "ORDER BY ts DESC LIMIT 60"):
        q = f"{datetime.fromtimestamp(ts, timezone.utc):%d/%m %H:%M:%S}"
        marca = {"inicio": "▲ inicio",
                 "parada_limpa": "■ parada_limpa",
                 "queda": "⛔ QUEDA"}.get(str(tipo), str(tipo))
        # ⚠ "/USDT" em toda linha é ruído que empurrava a fatia para
        #   fora da coluna: "AKE/USDT,ALLO/USDT,RIF/USD" saía cortada
        #   no meio do terceiro símbolo. O sufixo é o mesmo em todos.
        extra = str(fatia or "").replace("/USDT:USDT", "").replace("/USDT", "")
        extra = extra[:22]
        # ⚠ O DETALHE DA PARADA_LIMPA DIZ QUAL DOS DOIS HANDLERS PEGOU,
        #   e isso não é curiosidade. O collector roda com intervalo=90s
        #   mas ciclo estimado de ~126s: `wait = max(0, 90 - elapsed)`
        #   dá ZERO, então `time.sleep(0)` retorna na hora e o
        #   `except KeyboardInterrupt` de dentro do sleep quase nunca
        #   é alcançado. Quem pega é o handler do __main__.
        #   Se eu tivesse instrumentado só o do sleep — que é o óbvio,
        #   é onde o código já capturava Ctrl+C — o diário teria nascido
        #   mudo e eu só descobriria no primeiro buraco de verdade.
        det_s = str(det or "")
        if str(tipo) == "inicio":
            # ⚠ O ESTADO DO HANDLER DE CONSOLE MORA AQUI, e a versão
            #   anterior escondia o detalhe das linhas de `inicio` —
            #   justamente onde o v9e grava "handler console: OK".
            #   Ficava um instrumento cuja checagem principal era
            #   invisível no seu próprio relatório.
            #   Mostra só a parte do handler; modo/intervalo já
            #   aparecem no arranque do collector.
            h = [p.strip() for p in det_s.split("|")
                 if "handler console" in p]
            det_s = h[0] if h else "(sem registro de handler)"
        extra = f"{extra:<22} {det_s[:40]}"
        print(f"  {q:<18}{marca:<15}{pid or 0:>8}   {extra}")
    # ── agrupa por EVENTO, não por minuto ──
    # ⛔ A versão anterior fazia GROUP BY CAST(ts/60) — minuto de
    #   calendário. No banco real a parada dos doze levou 51 segundos e
    #   atravessou a virada do minuto: 3 processos em 21:35 e 9 em
    #   21:36. A tabela leu como DOIS eventos, um "coordenado" e um
    #   "parcial", quando foi UM Ctrl+C sequencial nas doze janelas.
    #
    # ⚑ É a TERCEIRA vez hoje que uma grade fixa corta um evento real:
    #     · balde de 10 min confundindo cadência lenta com buraco
    #     · corrida de 1 balde lida como co-ausência (φ=1 sobre n=1)
    #     · agora o minuto de calendário partindo uma parada em duas
    #   A grade é do analista; o evento não sabe dela. Quando o que se
    #   mede é "isto aconteceu junto?", agrupe por PROXIMIDADE entre os
    #   dados, nunca por fronteira de relógio. (R22)
    JANELA = 180.0        # eventos a menos de 3 min = mesma parada
    # ⚠ PRECISO DE TODOS OS EVENTOS, inclusive `inicio`, para saber
    #   quem estava VIVO no instante de cada parada. Comparar com o
    #   total histórico de fatias é o que fez um teste deliberado de
    #   UMA janela sair como "⚠ UM processo sozinho" — alarme para um
    #   evento provocado de propósito e com a causa escrita ao lado.
    todos_ev = list(con.execute(
        "SELECT ts, tipo, pid, fatia FROM eventos_coletor ORDER BY ts"))

    def vivos_em(t0):
        """fatias cujo último evento antes de t0 foi um `inicio`."""
        ultimo = {}
        for ts, tipo, _p, fat in todos_ev:
            if ts < t0:
                ultimo[fat] = tipo
        return {f for f, t in ultimo.items() if t == "inicio"}

    linhas = list(con.execute(
        "SELECT ts, tipo, pid, fatia FROM eventos_coletor "
        "WHERE tipo != 'inicio' ORDER BY ts DESC LIMIT 200"))
    paradas, atual = [], []
    for ts, tipo, pid, fat in linhas:
        if atual and (atual[-1][0] - ts) > JANELA:
            paradas.append(atual)
            atual = []
        atual.append((ts, tipo, pid, fat))
    if atual:
        paradas.append(atual)
    paradas = paradas[:20]
    print("\n  PARADAS AGRUPADAS POR EVENTO")
    if not paradas:
        # ⛔ EU REPETI O MEU PRÓPRIO DEFEITO, NO MESMO DIA.
        #   Horas antes eu consertei exatamente isto na seção 3 do
        #   cfm_tools_concorrencia: um laço que não itera, embaixo de um
        #   título e de um texto explicativo, produzindo silêncio com
        #   aparência de resultado. Escrevi o conserto lá e o defeito
        #   aqui, no arquivo novo.
        #   Cabeçalho impresso ANTES de saber se há linha é a forma
        #   estrutural do bug. Agora a consulta vem primeiro. (R15)
        n_ini = con.execute("SELECT COUNT(*) FROM eventos_coletor "
                            "WHERE tipo='inicio'").fetchone()[0]
        print(f"""
  ~ NENHUMA parada registrada ainda — e isto é o esperado: o diário
    nasceu agora e os {n_ini} processos estão de pé desde então.

    ⚠ MAS ISSO NÃO PROVA QUE O BILHETE DE SAÍDA FUNCIONA. Só o
      caminho de ENTRADA está demonstrado. Um diário que registra
      início e falha ao registrar a saída é pior que nenhum: dá
      impressão de cobertura e desaparece no único evento que
      interessa.

      Faça o teste de propósito — Ctrl+C em UMA das doze janelas e
      rode este --ver outra vez. Tem que aparecer `parada_limpa`
      com o pid e a fatia daquela janela.""")
    else:
        n_esperado = con.execute(
            "SELECT COUNT(DISTINCT fatia) FROM eventos_coletor "
            "WHERE tipo='inicio'").fetchone()[0] or 12
        print(f"""
  ⚠ Os {n_esperado} processos parando juntos = parada coordenada (você, ou
    a máquina). UM processo parando sozinho = aquele coletor morreu
    e os outros não souberam.

    Agrupado por PROXIMIDADE (janela de {JANELA:.0f}s), não por minuto de
    relógio: fechar doze janelas na mão leva ~50s e atravessa a
    virada do minuto.""")
        print(f"\n  {'QUANDO':<18}{'DURAÇÃO':>8}  {'TIPO':<15}"
              f"{'PROCS':>6}   LEITURA")
        print(f"  {'-'*18}{'-'*8}  {'-'*15}{'-'*6}   {'-'*26}")
        for grupo in paradas:
            ts_ini, ts_fim = grupo[-1][0], grupo[0][0]
            # ⚠ CONTAR EVENTOS DAVA 13 DE 12 — impossível. A fatia
            #   MU,XAU parou duas vezes na mesma janela (com pids
            #   diferentes, porque foi reiniciada no meio). Quem
            #   responde "quantos coletores pararam" é o pid distinto,
            #   e a fatia repetida é ela mesma um dado: houve reinício.
            pids = {p for _, _, p, _ in grupo}
            fatias = {f for _, _, _, f in grupo}
            c = len(pids)
            # ⚠ REINÍCIO É FATIA COM PID DIFERENTE, não fatia repetida.
            #   A versão anterior fazia len(lista) - len(set(lista)),
            #   o que contava qualquer linha duplicada como reinício.
            #   O handler de console do v9e produz uma segunda linha
            #   para o mesmo pid em alguns cenários — e doze paradas
            #   normais teriam saído como "doze reinícios".
            #   Com pids e fatias distintos, 12 pids / 12 fatias = 0;
            #   13 pids / 12 fatias = 1 reinício de verdade.
            reinic = max(0, len(pids) - len(fatias))
            tipos = {t for _, t, _, _ in grupo}
            tipo = "queda" if "queda" in tipos else "/".join(sorted(tipos))
            q = f"{datetime.fromtimestamp(ts_ini, timezone.utc):%d/%m %H:%M:%S}"
            dur = f"{ts_fim - ts_ini:.0f}s"
            # ⚑ O DENOMINADOR É QUEM ESTAVA VIVO, não o total histórico.
            #   Fechar UMA janela enquanto onze seguem rodando é evento
            #   banal com causa registrada. Alarmar nisso é treinar a
            #   pessoa a ignorar o instrumento — que é exatamente o que
            #   o v9e foi escrito para evitar.
            # ⚠ `ts_ini`, NÃO `ts_ini + 1`: o estado é o de ANTES do
            #   grupo começar. Com +1 o primeiro evento do próprio
            #   grupo já contava como parado, e a parada de onze
            #   processos saía como "todos os 11 que estavam de pé" —
            #   escondendo justamente o décimo segundo que faltou.
            n_vivos = len(vivos_em(ts_ini)) or n_esperado
            if "queda" in tipos:
                leitura = "⛔ crash — veja o detalhe"
            elif c >= n_vivos:
                leitura = f"✔ TODOS os {n_vivos} de pé — coordenada"
            else:
                # ⛔ AQUI EU TINHA ESCRITO "PARCIAL" COM ALARME, e
                #   estava errado na raiz. O diário vê quem PAROU. Ele
                #   não vê buraco. Um processo que continua rodando não
                #   está "sem bilhete de saída" — ele não saiu.
                #   Alarmar sobre os que seguiram vivos é inverter o
                #   instrumento: eu listei dez processos saudáveis como
                #   suspeitos porque um foi fechado de propósito.
                #
                #   O alarme certo mora no cfm_tools_concorrencia, que
                #   enxerga o BURACO em `cycles` e cruza com este
                #   diário: buraco sem bilhete é que é o achado. (R20)
                #   Aqui a linha é FATO, não veredito.
                leitura = f"{c} de {n_vivos} de pé — os outros seguiram"
            if reinic:
                leitura += f"  (+{reinic} reinício)"
            print(f"  {q:<18}{dur:>8}  {tipo:<15}{c:>6}   {leitura}")
    print("""
  ⚠ ESTE DIÁRIO NÃO EXPLICA O PASSADO. Os buracos de 22/07 a 29/07
    ficam sem causa para sempre. Ele vale do primeiro reinício em
    diante — e é por isso que devia existir desde o dia um.""")
    con.close()


def conferir(aplicar=False):
    print("═" * 68)
    print(f"  {MARCA} — {'APLICANDO' if aplicar else 'CONFERINDO'}")
    print("═" * 68)
    planos, tudo_ok = [], True
    for nome, edicoes in ARQS.items():
        p = achar(nome)
        if not p:
            print(f"\n  ⛔ {nome}: NÃO ENCONTRADO")
            tudo_ok = False
            continue
        src = open(p, encoding="utf-8").read()
        print(f"\n  ── {nome}")
        # ⚠ MARCA PRIMEIRO. As substituições preservam o texto da
        #   âncora, então um segundo --aplicar duplicaria os blocos
        #   sem reclamar de nada.
        if MARCA in src:
            print("     ~ já aplicado. Nada a fazer.")
            continue
        if nome == "cfm_collector.py" and "CFM_V9B_LIGADO" not in src:
            print("     ⛔ o patch v9b não está aplicado. Rode-o antes.")
            tudo_ok = False
            continue
        novo, ok = src, True
        for desc, de, para in edicoes:
            c = novo.count(de)
            if c == 1:
                novo = novo.replace(de, para, 1)
                print(f"     ✔ {desc}")
            else:
                print(f"     ⛔ {desc} → âncora aparece {c}× (esperado 1)")
                ok = tudo_ok = False
        if not ok:
            continue
        if nome.endswith(".py"):
            try:
                ast.parse(novo)
                print("     ✔ sintaxe do resultado: OK")
            except SyntaxError as e:
                print(f"     ⛔ SINTAXE linha {e.lineno}: {e.msg}")
                tudo_ok = False
                continue
        planos.append((p, novo))

    if not aplicar:
        print(f"\n  {'✔ pronto para aplicar' if tudo_ok else '⛔ NÃO aplicar'}")
        print("\n  Nada foi gravado. Use --aplicar.")
        return
    if not tudo_ok:
        print("\n  ⛔ ABORTADO. Nada foi gravado.")
        return
    carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
    for p, novo in planos:
        shutil.copy2(p, f"{p}.bak_{carimbo}")
        with open(p, "w", encoding="utf-8") as f:
            f.write(novo)
        print(f"\n  ✔ {os.path.basename(p)}  (backup .bak_{carimbo})")
    print(f"""
  ── FEITO ──

  1. Reinicie os coletores (o CREATE TABLE roda no init_db).
  2. Confira que os bilhetes de entrada apareceram:

       python cfm_v9d_diario_do_coletor.py --ver

     Esperado: doze linhas `inicio`, uma por processo, no mesmo
     minuto. Se aparecer ZERO, o call site não rodou e é o R18 de
     novo — função escrita e nunca chamada.

  3. Teste o bilhete de SAÍDA de propósito: dê Ctrl+C num dos doze
     e rode --ver outra vez. Tem que aparecer `parada_limpa` com o
     pid daquele processo.

     ⚠ Este passo não é opcional. Um diário que só registra entrada
       é pior que nenhum: ele dá a impressão de cobertura e some
       exatamente no evento que interessa.
""")


def reverter():
    for nome in ARQS:
        p = achar(nome)
        if not p:
            continue
        baks = sorted(glob.glob(f"{p}.bak_*"))
        if baks:
            shutil.copy2(baks[-1], p)
            print(f"  ✔ {nome} ← {os.path.basename(baks[-1])}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description="o coletor deixa um bilhete quando sai")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--conferir", action="store_true")
    g.add_argument("--aplicar", action="store_true")
    g.add_argument("--reverter", action="store_true")
    g.add_argument("--ver", action="store_true")
    a = ap.parse_args()
    if a.reverter:
        reverter()
    elif a.ver:
        ver()
    else:
        conferir(aplicar=a.aplicar)
