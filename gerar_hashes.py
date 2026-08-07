#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
  GERAR HASHES — ancorar os arquivos no tempo
════════════════════════════════════════════════════════════════════

  Escreve HASHES.txt no formato do `sha256sum`, para que qualquer
  pessoa possa conferir:

      sha256sum -c HASHES.txt          (Linux/macOS)
      python gerar_hashes.py --conferir  (qualquer sistema)

  ⚑ POR QUE ISSO IMPORTA
    O livro tem data de publicação. Se os hashes estão impressos
    nele e batem com os arquivos daqui, os arquivos existiam
    naquela data e não foram alterados depois. Não prova boa-fé —
    prova que a má-fé seria DETECTÁVEL, que é o máximo que um
    trabalho empírico entrega.

  ⛔ NÃO inclui os bancos .db da calibração: eles são recriáveis
    com semente fixa, e o hash deles muda porque a janela é
    relativa a agora. Reprodutibilidade aqui é de VEREDITO, não
    de bytes (ver gerar_bancos.py).

  Licença: MIT
════════════════════════════════════════════════════════════════════
"""

import sys
import argparse
import hashlib
from pathlib import Path

# ⛔ MESMO DEFEITO DO cfm_tools_censo.py, EM OUTRO ARQUIVO.
#   Este script imprime ═ ⚑ ⛔ ✔ e NÃO importa o censo — então o
#   conserto de lá não o alcança. No console do Windows (cp1252)
#   ele morre na primeira linha decorativa.
#
# ⚑ A LIÇÃO: consertar a biblioteca compartilhada resolve para quem
#   passa por ela. Quem não passa continua quebrado, e some da
#   vista justamente por não estar no caminho que se inspecionou.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass



AQUI = Path(__file__).resolve().parent
ARQUIVO = AQUI / "HASHES.txt"

IGNORAR_DIR = {".git", "__pycache__", "saidas", ".idea",
               ".vscode", "geradores"}
IGNORAR_EXT = {".db", ".sqlite", ".sqlite3", ".pyc", ".bak"}
IGNORAR_NOME = {"HASHES.txt"}
# ⚠ sqlite deixa .db-journal e .db-wal ao lado do banco. Sufixo, não
#   extensão — o filtro por suffix não pega.
IGNORAR_FIM = ("-journal", "-wal", ".db")


def alvos():
    for p in sorted(AQUI.rglob("*")):
        if not p.is_file():
            continue
        if any(d in IGNORAR_DIR for d in p.relative_to(AQUI).parts[:-1]):
            continue
        if p.suffix.lower() in IGNORAR_EXT or p.name in IGNORAR_NOME:
            continue
        if p.name.endswith(IGNORAR_FIM):
            continue
        yield p


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 16), b""):
            h.update(bloco)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--conferir", action="store_true")
    a = ap.parse_args()

    if a.conferir:
        if not ARQUIVO.exists():
            print("⛔ HASHES.txt não existe. Rode sem --conferir primeiro.")
            return 1
        ruim = ausente = ok = 0
        for linha in ARQUIVO.read_text(encoding="utf-8").splitlines():
            if not linha.strip() or linha.startswith("#"):
                continue
            esperado, _, rel = linha.partition("  ")
            p = AQUI / rel.strip()
            if not p.exists():
                print(f"⛔ AUSENTE   {rel.strip()}")
                ausente += 1
            elif sha(p) != esperado.strip():
                print(f"⛔ ALTERADO  {rel.strip()}")
                ruim += 1
            else:
                ok += 1
        print(f"\n  {ok} íntegros · {ruim} alterados · {ausente} ausentes")
        return 1 if (ruim or ausente) else 0

    linhas = []
    n = 0
    for p in alvos():
        rel = p.relative_to(AQUI).as_posix()
        linhas.append(f"{sha(p)}  {rel}")
        n += 1
    ARQUIVO.write_text(
        "# SHA-256 dos arquivos deste repositório.\n"
        "# Confira com:  sha256sum -c HASHES.txt\n"
        "#           ou:  python gerar_hashes.py --conferir\n"
        "#\n"
        "# Os bancos .db da calibração NÃO entram: são recriáveis com\n"
        "# semente fixa, e a janela é relativa ao instante da geração.\n\n"
        + "\n".join(linhas) + "\n", encoding="utf-8")
    print(f"✔ HASHES.txt escrito · {n} arquivos")
    print("\n⚑ Copie as primeiras linhas para o anexo do livro ANTES de")
    print("  gerar o EPUB final. Hash publicado depois não ancora nada.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
