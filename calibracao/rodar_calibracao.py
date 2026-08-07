#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
════════════════════════════════════════════════════════════════════
  RODAR CALIBRAÇÃO — o instrumento acha o que foi plantado?
════════════════════════════════════════════════════════════════════

  Roda cada instrumento contra os bancos com verdade plantada e
  mostra o veredito lado a lado.

  ⚑ O QUE ESTE SCRIPT NÃO FAZ: julgar sozinho.
    Ele não tenta adivinhar o veredito por expressão regular. Ele
    executa, guarda a saída inteira em `saidas/`, e imprime as
    linhas de veredito para leitura humana. Se existir um arquivo
    correspondente em `esperado/`, ele compara e aponta a diferença.

  ⛔ POR QUE NÃO AUTOMATIZAR O JULGAMENTO:
    um comparador que casa texto por regex passa a ser mais um
    instrumento não calibrado no meio do caminho — exatamente o
    defeito que o livro documenta. Quem julga é quem lê.

  USO
    python gerar_bancos.py            # cria os bancos (semente fixa)
    python rodar_calibracao.py        # roda tudo
    python rodar_calibracao.py --so liquidez

  Licença: MIT
════════════════════════════════════════════════════════════════════
"""

import argparse
import difflib
import re
import os
import subprocess
import sys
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
INSTR = AQUI.parent / "instrumentos"
SAIDAS = AQUI / "saidas"
ESPERADO = AQUI / "esperado"

# ⚠ Cada linha é: (grupo, banco, instrumento, argumentos extras)
#   O nome do banco tem que bater com o que gerar_bancos.py escreve.
CASOS = [
    ("liquidez",  "liquidez_indep.db",     "cfm_tools_liquidez.py",
     ["--dias", "7"],   "independência REAL — ρ_ativas ≈ ρ_todas"),
    ("liquidez",  "liquidez_travado.db",   "cfm_tools_liquidez.py",
     ["--dias", "7"],   "ATENUAÇÃO — ρ_ativas bem acima de ρ_todas"),
    # ⚑ O CASO ADVERSARIAL: ρ medido perto de zero, mas por trava.
    #   É a hipótese que a crítica externa levantou sobre o Artigo 7.
    #   Aqui o instrumento PRECISA negar independência.
    ("liquidez",  "liquidez_travado_extremo.db", "cfm_tools_liquidez.py",
     ["--dias", "7"],   "NEGA o achado — ρ baixo é artefato, não independência"),

    ("horizonte", "horizonte_momento.db",  "cfm_tools_horizonte.py",
     ["--dias", "120"], "ACHA o momento plantado"),
    ("horizonte", "horizonte_ruido.db",    "cfm_tools_horizonte.py",
     ["--dias", "120"], "REJEITA — não há efeito"),
    ("horizonte", "horizonte_reversao.db", "cfm_tools_horizonte.py",
     ["--dias", "120"], "ACHA reversão (sinal invertido)"),

    ("cobertura", "cobertura_cob_neutro.db",  "cfm_tools_cobertura_hora.py",
     ["--dias", "60"],  "viés próximo de zero"),
    ("cobertura", "cobertura_cob_viesado.db", "cfm_tools_cobertura_hora.py",
     ["--dias", "60"],  "viés na direção plantada"),

    ("carry", "carry_estrutural.db", "cfm_tools_funding_carry.py",
     ["--dias", "60"],  "ACHA o spread estrutural"),
    ("carry", "carry_neutro.db",     "cfm_tools_funding_carry.py",
     ["--dias", "60"],  "REJEITA — ⚠ falso positivo esperado em ~5/20"),
    ("carry", "carry_unidade.db",    "cfm_tools_funding_carry.py",
     ["--dias", "60"],  "detecta a mistura de intervalos"),
]

# linhas que carregam veredito nos relatórios deste projeto
#
# ⛔ O "~" FALTAVA, E ERA O QUE MAIS IMPORTAVA.
#   Os instrumentos usam ~ para o caso INTERMEDIÁRIO — "existe e é
#   mensurável, mas é pequeno". Sem ele na lista, o resumo mostrava
#   os casos categóricos e engolia justamente o ambíguo, que é o
#   único que exige leitura humana.
MARCAS = ("✔", "⛔", "⚠", "⚑", "~", "VEREDITO", "LEITURA", "CONCLUSÃO",
          "VIÉS")


def veredito(txt):
    return [l.rstrip() for l in txt.splitlines()
            if any(m in l for m in MARCAS)]


# ⛔ COMPARAR OS NÚMEROS TORNARIA `esperado/` INÚTIL.
#   A janela dos bancos é relativa ao instante da geração, então
#   N_ATIVAS sai 672 numa execução e 671 na seguinte. Um diff
#   literal acusaria "DIVERGE" toda vez, o alarme viraria ruído, e
#   em pouco tempo ninguém mais olharia — que é como uma trava
#   deixa de proteger sem nunca ser desligada.
#
# ⚑ O QUE PRECISA SE REPETIR É O VEREDITO, NÃO O VALOR.
#   Mesma regra que `gerar_bancos.py` já declarava para os bancos:
#   reprodutibilidade de conclusão, não de bytes. Aqui ela vira
#   código — os dígitos saem antes da comparação.
_NUM = re.compile(r"[-+]?\d[\d.,]*")

# ⛔ AS LINHAS DE TABELA NAO PODEM ENTRAR NA COMPARACAO.
#   Duas razoes, descobertas em execucoes reais:
#
#   1. O ALINHAMENTO CARREGA O NUMERO. "-0.021" tem seis caracteres
#      e "0.021" tem cinco; o sinal de menos desloca a coluna. Apagar
#      os digitos nao apaga o espacamento que eles produziram.
#
#   2. TOKEN NO LIMIAR ALTERNA DE VEREDITO. A janela dos bancos e
#      relativa a AGORA, entao os dados mudam um pouco a cada
#      execucao. Um token que fica em cima do limiar cai ora de um
#      lado, ora do outro — e isso é uma propriedade REAL do
#      instrumento, nao um defeito da comparacao.
#
# ⚑ O QUE PRECISA SE REPETIR É O VEREDITO DO INSTRUMENTO, nao a
#   classificacao de cada linha da tabela. Linha de veredito comeca
#   com o simbolo; linha de tabela comeca com o nome do token. É
#   isso que o filtro abaixo separa.
#
# ⚠ E o que se perde fica registrado: a instabilidade de fronteira
#   some do alarme, mas continua impressa no relatorio completo, que
#   o fluxo guarda como artefato a cada execucao.
_INICIO = ("✔", "⛔", "⚠", "⚑", "~", "VEREDITO", "LEITURA", "CONCLUSÃO")
_ESPACO = re.compile(r"\s+")


def so_veredito(linhas):
    """apaga os números, ordena, e mantém só a classificação

    ⛔ APAGAR OS NÚMEROS NÃO BASTOU.
      As tabelas saem ORDENADAS POR ρ. Entre duas execuções o ρ do
      RIF passa de 0.024 para 0.272 e ele troca de lugar com o AKE.
      As linhas são as mesmas, os vereditos são os mesmos, mas o
      diff acusava:

          +  AKE   #  #  #  #  ⛔ ATENUAÇÃO
          -  AKE   #  #  #  #  ⛔ ATENUAÇÃO

      Uma diferença de posição relatada como mudança de resultado.

    ⚑ A ORDEM É DERIVADA DOS NÚMEROS QUE JÁ DECIDIMOS NÃO COMPARAR.
      Comparar a ordem é comparar o número pela porta dos fundos.
      Por isso o conjunto é ordenado antes: o que se compara é
      QUAIS vereditos saíram, não em que sequência.

    ⚠ E o alarme falso é pior que a falta de alarme. Um "⛔ DIVERGE"
      que aparece em toda execução por motivo nenhum treina quem lê
      a ignorá-lo — e no dia em que a divergência for real, ela
      passa junto com o ruído.
    """
    return sorted(
        _ESPACO.sub(" ", _NUM.sub("#", l)).strip()
        for l in linhas if l.strip().startswith(_INICIO))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--so", help="rodar só um grupo")
    ap.add_argument("--gravar-esperado", action="store_true",
                    help="grava a saída atual como referência")
    a = ap.parse_args()

    SAIDAS.mkdir(exist_ok=True)
    ESPERADO.mkdir(exist_ok=True)

    casos = [c for c in CASOS if not a.so or c[0] == a.so]
    if not casos:
        print(f"⛔ grupo desconhecido: {a.so}")
        return 1

    # ⛔ A PRIMEIRA VERSÃO DIZIA "instrumento ausente" E PARAVA AÍ.
    #   Sem o caminho procurado, o leitor não sabe se o arquivo não
    #   existe, se a pasta tem outro nome, ou se o script foi movido.
    #   Mensagem de erro que não diz ONDE procurou é o Artigo 6 de
    #   novo: parece diagnóstico e não é.
    if not INSTR.is_dir():
        print(f"⛔ pasta de instrumentos não encontrada.\n")
        print(f"     procurei em : {INSTR}")
        print(f"     este script : {Path(__file__).resolve()}")
        print(f"\n   A estrutura esperada é:\n")
        print("     repo/")
        print("     ├── instrumentos/     ← precisa existir aqui")
        print("     └── calibracao/")
        print("         └── rodar_calibracao.py")
        print("\n   Provavelmente só a pasta calibracao/ foi copiada.")
        return 1

    achados = sorted(p.name for p in INSTR.glob("*.py"))
    print(f"  instrumentos em {INSTR}")
    print(f"  {len(achados)} arquivo(s) .py encontrado(s)")
    if not achados:
        print("  ⛔ a pasta existe mas está VAZIA.")
        return 1

    faltando = [c[1] for c in casos if not (AQUI / c[1]).exists()]
    if faltando:
        print("⛔ bancos ausentes. Rode primeiro:\n")
        print("     python gerar_bancos.py\n")
        for f in sorted(set(faltando)):
            print(f"     falta  {f}")
        return 1

    print("═" * 68)
    print("  CALIBRAÇÃO — instrumento contra verdade conhecida")
    print("═" * 68)

    problemas = 0
    for grupo, banco, script, extra, espero in casos:
        alvo = INSTR / script
        if not alvo.exists():
            print(f"\n⛔ instrumento ausente: {script}")
            print(f"   procurei em: {alvo}")
            perto = [n for n in achados if n[:12] == script[:12]]
            if perto:
                print(f"   parecidos na pasta: {', '.join(perto)}")
            problemas += 1
            continue

        rot = f"{banco[:-3]}"
        arq = SAIDAS / f"{rot}.txt"
        cmd = [sys.executable, str(alvo), "--db", str(AQUI / banco),
               *extra, "--saida", str(arq)]

        print(f"\n── {grupo} · {banco}")
        print(f"   espero: {espero}")
        # ⚠ o pai lê em UTF-8; o filho precisa ESCREVER em UTF-8.
        #   Sem isto, no Windows o instrumento morre com
        #   UnicodeEncodeError antes de imprimir o primeiro veredito.
        amb = dict(os.environ, PYTHONIOENCODING="utf-8",
                   PYTHONUTF8="1")
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=amb)

        if r.returncode != 0:
            print(f"   ⛔ saiu com código {r.returncode}")
            print("   " + (r.stderr or "").strip()[:400].replace("\n", "\n   "))
            problemas += 1
            continue

        txt = arq.read_text(encoding="utf-8") if arq.exists() else r.stdout
        if not arq.exists():
            arq.write_text(txt, encoding="utf-8")

        vs = veredito(txt)
        if not vs:
            # ⛔ Artigo 6: seção sem número é defeito, não resultado.
            print("   ⛔ NENHUMA linha de veredito na saída.")
            print("      Isso não é 'nada a reportar' — é o instrumento")
            print("      calando. Abra o arquivo e descubra por quê.")
            problemas += 1
        else:
            # ⛔ A PRIMEIRA VERSÃO MOSTRAVA vs[:8] — AS OITO PRIMEIRAS.
            #   Só que num relatório deste projeto as primeiras linhas
            #   marcadas são cabeçalho, aviso metodológico e nota de
            #   rodapé. A CONCLUSÃO fica no fim.
            #
            #   Resultado: a tela mostrava ⚑ ⚠ e tabela intermediária,
            #   e o leitor tinha de abrir o arquivo para saber se o
            #   instrumento achou ou negou. Um resumo que omite
            #   justamente o que se quer saber não é resumo — é ruído
            #   com aparência de resposta.
            # ⛔ A BUSCA PELA PRIMEIRA "VEREDITO" CASOU COM O
            #   CABEÇALHO DA TABELA:
            #
            #     H (dias)  ENTRADAS  MEDIANA  % > 0  p90  VEREDITO
            #
            #   O resumo saltava para o cabeçalho, mostrava nove
            #   linhas de tabela, e parava antes da seção VEREDITO
            #   de verdade — que fica no fim do relatório.
            #
            # ⚑ A DISTINÇÃO QUE RESOLVE: no cabeçalho a palavra está
            #   no FIM da linha; na seção ela está no COMEÇO. E a
            #   varredura vai de trás para frente, porque a conclusão
            #   é sempre a última coisa que o instrumento escreve.
            i = next((k for k in range(len(vs) - 1, -1, -1)
                      if vs[k].strip().startswith("VEREDITO")), None)
            mostrar = vs[i:i + 9] if i is not None else vs[-9:]
            omitidas = (i if i is not None else len(vs) - 9)
            if omitidas > 0:
                print(f"   │ … {omitidas} linha(s) antes (cabeçalho e avisos)")
            for l in mostrar:
                print(f"   │ {l[:100]}")
            print(f"   │ relatório completo: saidas/{arq.name}")

        ref = ESPERADO / f"{rot}.txt"
        if a.gravar_esperado:
            ref.write_text(txt, encoding="utf-8")
            print(f"   ⚑ gravado como referência: esperado/{ref.name}")
        elif ref.exists():
            d = list(difflib.unified_diff(
                so_veredito(veredito(ref.read_text(encoding="utf-8"))),
                so_veredito(vs),
                "esperado", "agora", lineterm="", n=0))
            if d:
                print("   ⛔ DIVERGE da referência:")
                for l in d[2:12]:
                    print(f"      {l[:96]}")
                problemas += 1
            else:
                print("   ✔ bate com a referência")

    print("\n" + "═" * 68)
    if problemas:
        print(f"  {problemas} caso(s) exigem leitura. Nada aqui é automático.")
    else:
        print("  Todos os casos rodaram e emitiram veredito.")
    print("""
  ⚑ RODAR UMA VEZ NÃO É CALIBRAR.
    Uma semente é anedota. O livro (Artigo 8) usa vinte sementes por
    caso. Para repetir isso, altere SEMENTES em gerar_bancos.py e
    rode de novo — a taxa de acerto no banco SEM efeito é o que
    interessa, e ela precisa bater com o alfa declarado.
""")
    return 1 if problemas else 0


if __name__ == "__main__":
    raise SystemExit(main())
