#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
 cfm_v9e_handler_console.py — O REBOOT TAMBÉM DEIXA BILHETE
════════════════════════════════════════════════════════════════════

 O QUE O v9d COBRE, E O QUE ELE NÃO COBRE

 O diário de bordo registra `parada_limpa` no Ctrl+C. Validado com
 dado real: doze bilhetes, doze pids, em 30/07 21:35.

 Mas o Ctrl+C é UM dos jeitos de o coletor morrer, e não é o mais
 comum:

     Ctrl+C                       ✔ registrado
     X da janela                  ✗ silêncio
     taskkill / Stop-Process      ✗ silêncio
     logoff do Windows            ✗ silêncio
     reboot / shutdown            ✗ silêncio
     falta de energia             ✗ (e nunca vai deixar bilhete)

 ⛔ E ISSO NÃO É LACUNA NEUTRA — É FALSO ALARME EMBUTIDO.

 Com o diário como está, um reboot do Windows e um clique no X leem
 os dois como "NENHUM bilhete de saída: morreram calados. Máquina,
 energia ou kill" — o veredito mais alarmante do instrumento, para
 o caso mais banal que existe.

 Um instrumento que grita no caso banal treina a pessoa a ignorá-lo.
 Aí, quando ele gritar no caso real, ninguém olha.

────────────────────────────────────────────────────────────────────
 O QUE O WINDOWS AVISA, E QUE O PYTHON IGNORA POR PADRÃO
────────────────────────────────────────────────────────────────────

 O Windows manda eventos de console ANTES de matar o processo:

     CTRL_C_EVENT        0   Ctrl+C          (o Python já converte
                                              em KeyboardInterrupt)
     CTRL_BREAK_EVENT    1   Ctrl+Break
     CTRL_CLOSE_EVENT    2   X da janela     ← carência ~5s
     CTRL_LOGOFF_EVENT   5   logoff
     CTRL_SHUTDOWN_EVENT 6   desligar/reboot ← carência do sistema

 Nos eventos 2, 5 e 6 o Python NÃO levanta KeyboardInterrupt. O
 processo simplesmente termina. Mas há uma janela de carência de
 alguns segundos — sobra de tempo para um INSERT.

 `SetConsoleCtrlHandler` registra uma função que roda nessa janela.
 Via `ctypes`, sem instalar dependência nenhuma.

 ⚠ O HANDLER RODA EM OUTRA THREAD. Ele não pode chamar coisa
   complicada, não pode usar a conexão de banco de outro contexto,
   e tem que ser rápido. Por isso ele abre uma conexão própria,
   grava uma linha, e sai.

────────────────────────────────────────────────────────────────────
 O QUE MUDA NA LEITURA DOS BURACOS
────────────────────────────────────────────────────────────────────

 Depois disto, no `cfm_tools_concorrencia`:

   buraco + parada_limpa (Ctrl+C)        → manutenção
   buraco + parada_limpa (X da janela)   → alguém fechou
   buraco + parada_limpa (SHUTDOWN)      → REBOOT DO WINDOWS  ← novo
   buraco + queda + traceback            → crash, com motivo
   buraco + SILÊNCIO                     → energia ou kill -9

 A última fica sendo o que ela deveria ter sido desde o começo:
 rara, e de verdade preocupante.

 ⚠ NÃO COBRE `taskkill /F` nem falta de energia. Morte violenta não
   avisa, e nenhum código conserta isso.

────────────────────────────────────────────────────────────────────
 ONDE ISTO ENTRA
────────────────────────────────────────────────────────────────────

 Uma função nova em `cfm_collector.py` e UMA chamada, logo depois
 do bilhete de entrada. Função nova nasce com o call site junto —
 é a R18, e foi violá-la que custou 152 dias das MIMAs e três dias
 da tabela `spot`.

 ⚠ EM LINUX/MAC O REGISTRO É PULADO EM SILÊNCIO — mas o `--ver` do
   v9d mostra a coluna `detalhe`, então dá para conferir se o
   handler foi registrado olhando o bilhete de entrada.

 USO
   python cfm_v9e_handler_console.py --conferir
   python cfm_v9e_handler_console.py --aplicar
   python cfm_v9e_handler_console.py --reverter

 Depois de aplicar, o TESTE (e ele não é opcional):
   1. suba um coletor sozinho:  python cfm_collector.py XAU MU
   2. feche a janela no X (não Ctrl+C)
   3. python cfm_v9d_diario_do_coletor.py --ver
   → tem que aparecer `parada_limpa` com detalhe "CTRL_CLOSE_EVENT"

 Autor: o Autor, em colaboração com IA — 30/07/2026
════════════════════════════════════════════════════════════════════
"""

import argparse
import ast
import glob
import os
import shutil
from datetime import datetime

MARCA = "CFM_V9E_HANDLER_CONSOLE"
HOJE = datetime.now().strftime("%d/%m/%Y")

# ── a função + o call site, num bloco só ──────────────────────────

DE = '''    # ── CFM_V9D_DIARIO — {HOJE_V9D} · BILHETE DE ENTRADA ──'''

# âncora real: o helper _anotar, definido pelo v9d logo antes de main()
ANCORA = '''def _anotar(tipo, detalhe=""):
    """Grava no diário de bordo. Nunca levanta."""
    try:
        import cfm_db as _db
        with _db.get_conn(DB_PATH) as _c:
            _db.registrar_evento(_c, tipo, _FATIA_DESTE_PROCESSO, detalhe)
    except Exception:
        pass'''

NOVO = f'''def _anotar(tipo, detalhe=""):
    """Grava no diário de bordo. Nunca levanta."""
    try:
        import cfm_db as _db
        with _db.get_conn(DB_PATH) as _c:
            _db.registrar_evento(_c, tipo, _FATIA_DESTE_PROCESSO, detalhe)
    except Exception:
        pass


# ── {MARCA} — {HOJE} ──
# ⛔ O v9d só pegava Ctrl+C. X da janela, logoff e REBOOT do Windows
#   passavam em silêncio — e silêncio, no cfm_tools_concorrencia,
#   é lido como "morreram calados: máquina, energia ou kill".
#   Ou seja: o veredito mais alarmante do instrumento saía para o
#   caso mais banal que existe. Instrumento que grita no banal
#   treina a pessoa a ignorá-lo.
#
#   O Windows AVISA antes de matar: CTRL_CLOSE_EVENT (X),
#   CTRL_LOGOFF_EVENT, CTRL_SHUTDOWN_EVENT. O Python não converte
#   esses três em KeyboardInterrupt, mas há alguns segundos de
#   carência — sobra para um INSERT.
_CTRL_NOMES = {{
    0: "CTRL_C_EVENT",
    1: "CTRL_BREAK_EVENT",
    2: "CTRL_CLOSE_EVENT",      # X da janela
    5: "CTRL_LOGOFF_EVENT",
    6: "CTRL_SHUTDOWN_EVENT",   # reboot / desligar
}}

# ⚠ a referência ao handler tem que sobreviver como GLOBAL. Se for
#   local, o Python coleta o objeto ctypes e o Windows chama um
#   ponteiro morto — que é pior que não registrar nada.
_CTRL_HANDLER_REF = None


def _instalar_handler_console():
    """Registra o handler de console do Windows. Devolve o que fez."""
    if os.name != "nt":
        return "handler console: n/a (não é Windows)"
    try:
        import ctypes
        from ctypes import wintypes

        PHANDLER = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

        def _handler(evento):
            ev = int(evento)
            # ⚠ NÃO ANOTAR Ctrl+C NEM Ctrl+Break (0 e 1).
            #   O Python já os converte em KeyboardInterrupt e o v9d
            #   já grava a linha por lá. Anotar aqui também produziria
            #   DUAS linhas por processo — e o `--ver`, que calcula
            #   reinício por fatia repetida, leria doze paradas
            #   normais como "doze reinícios".
            #   Este handler existe para cobrir o que o Python NÃO
            #   cobre: X da janela, logoff e shutdown.
            if ev in (0, 1):
                return False
            nome = _CTRL_NOMES.get(ev, f"EVENTO_{{ev}}")
            # ⚠ roda em OUTRA THREAD, com poucos segundos de vida.
            #   Abre conexão própria, grava uma linha, sai. Nada mais.
            try:
                _anotar("parada_limpa", nome)
            except Exception:
                pass
            # False = não tratamos; o Windows segue com o encerramento
            # padrão. Devolver True aqui SEGURARIA o desligamento da
            # máquina, o que seria péssimo e não é o objetivo.
            return False

        global _CTRL_HANDLER_REF
        _CTRL_HANDLER_REF = PHANDLER(_handler)
        ok = ctypes.windll.kernel32.SetConsoleCtrlHandler(
            _CTRL_HANDLER_REF, True)
        return ("handler console: OK" if ok
                else "handler console: FALHOU (SetConsoleCtrlHandler=0)")
    except Exception as _e:
        return f"handler console: erro ({{type(_e).__name__}})"'''

# o call site: junto do bilhete de entrada
CALL_DE = '''    _anotar("inicio", f"modo={modo} intervalo={intervalo}")'''

CALL_PARA = f'''    # ── {MARCA} — {HOJE} · CALL SITE ──
    # R18: função nova nasce com a chamada junto. O estado do
    # registro vai DENTRO do bilhete de entrada — assim o
    # `--ver` mostra se o handler subiu, sem precisar de outro teste.
    _estado_handler = _instalar_handler_console()
    _anotar("inicio", f"modo={{modo}} intervalo={{intervalo}} | "
                      f"{{_estado_handler}}")
    console.print(f"[dim]  {{_estado_handler}}[/dim]")'''

ARQS = {
    "cfm_collector.py": [
        ("função _instalar_handler_console", ANCORA, NOVO),
        ("call site + estado no bilhete de entrada", CALL_DE, CALL_PARA),
    ],
}


def achar(nome):
    for b in (".", "..", "../v8", "v8"):
        p = os.path.join(b, nome)
        if os.path.exists(p):
            return p
    return None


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
        # ⚠ MARCA PRIMEIRO: as substituições preservam o texto da
        #   âncora, então um segundo --aplicar duplicaria os blocos.
        if MARCA in src:
            print("     ~ já aplicado. Nada a fazer.")
            continue
        if "CFM_V9D_DIARIO" not in src:
            print("     ⛔ o patch v9d NÃO está aplicado.")
            print("        Rode antes: cfm_v9d_diario_do_coletor.py --aplicar")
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

  1. Reinicie os doze coletores.
     No arranque cada um imprime `handler console: OK`.

  2. Confira que o estado entrou no bilhete:

       python cfm_v9d_diario_do_coletor.py --ver

     A coluna de detalhe do `inicio` tem que terminar em
     "| handler console: OK". Se disser FALHOU ou erro, o
     handler não subiu e o reboot continua mudo.

  3. ⚠ O TESTE DE VERDADE, e ele não é opcional:

       python cfm_collector.py XAU MU     (num prompt separado)

     Feche a janela no **X**, não no Ctrl+C. Depois:

       python cfm_v9d_diario_do_coletor.py --ver

     Tem que aparecer `parada_limpa` com detalhe CTRL_CLOSE_EVENT.

     Sem este passo, você tem um handler REGISTRADO e nenhuma prova
     de que ele DISPARA — que é exatamente a diferença entre o
     código existir e o código rodar. (R18)

  ⚠ Este patch NÃO cobre `taskkill /F` nem falta de energia.
    Morte violenta não avisa, e nenhum código conserta isso.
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
        description="reboot do Windows também deixa bilhete")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--conferir", action="store_true")
    g.add_argument("--aplicar", action="store_true")
    g.add_argument("--reverter", action="store_true")
    a = ap.parse_args()
    if a.reverter:
        reverter()
    else:
        conferir(aplicar=a.aplicar)
