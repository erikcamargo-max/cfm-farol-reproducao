# O Farol Mede Até Onde Alcança — material de reprodução

[![calibracao](https://github.com/erikcamargo-max/cfm-farol-reproducao/actions/workflows/calibracao.yml/badge.svg)](https://github.com/erikcamargo-max/cfm-farol-reproducao/actions/workflows/calibracao.yml)
[![código: MIT](https://img.shields.io/badge/c%C3%B3digo-MIT-blue)](LICENSE)
[![dados: CC BY 4.0](https://img.shields.io/badge/dados-CC%20BY%204.0-lightgrey)](LICENSE-DADOS)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB)](https://www.python.org/)

> ⚑ **O que o selo verde acima significa:** que os instrumentos
> rodam numa máquina limpa e **emitem veredito**. Não significa que
> os vereditos estejam certos — para isso é preciso comparar com
> `calibracao/esperado/`, e uma execução única não estabelece taxa
> de falso positivo. Um selo que prometesse mais seria exatamente o
> defeito que o livro documenta.

Repositório complementar ao livro ***O Farol Mede Até Onde Alcança —
oito estudos sobre testar um sistema de trading contra a hipótese
nula***.

Este repositório existe por um motivo declarado no livro: **um texto
que exige calibração e evidência de tudo não pode pedir que se
acredite nele.**

Tudo aqui é gratuito. Não há versão paga, curso, sinal ou lista.

---

## COMEÇANDO EM TRÊS COMANDOS

```bash
git clone https://github.com/erikcamargo-max/cfm-farol-reproducao.git
cd cfm-farol-reproducao/calibracao
python gerar_bancos.py        # bancos com verdade plantada, semente fixa
python rodar_calibracao.py    # cada instrumento contra resposta conhecida
```

Isso não usa nenhum dado privado e não exige internet. É a parte
mais importante do repositório — ver a seção **Calibração** abaixo.

Requisitos: Python 3.9 ou superior. Nenhuma dependência externa,
exceto `ccxt` se você quiser recoletar dado de mercado.

---

## O QUE ESTÁ AQUI, E EM QUE NÍVEL

| nível | pasta | o que é |
|---|---|---|
| 1 | `instrumentos/` | código de medida · zero lógica de operação |
| 2 | `calibracao/` | verdade plantada · semente fixa |
| 3 | `dados_derivados/` | tabelas agregadas que sustentam o livro |
| 4 | `artefatos/` | relatórios brutos, verbatim, inclusive os errados |
| — | `replicar/` | recoleta de dado público para refazer tudo |

### `instrumentos/`

As ferramentas de medição usadas no livro. Elas contêm **zero lógica
de geração de sinal** — são código de medida, não de operação.

| arquivo | onde aparece |
|---|---|
| `cfm_tools_censo.py` | **dependência comum** — leitura, série, relatório |
| `cfm_tools_horizonte.py` | Artigo 1 — momento transversal |
| `cfm_tools_cobertura_hora.py` | Artigo 3 — viés de amostragem |
| `cfm_tools_cadencia.py` | Artigo 4 — buracos e bordas |
| `cfm_tools_concorrencia.py` | Artigo 4 — co-ausência e φ |
| `cfm_tools_funding_carry.py` | Artigo 5 — unidade e carry |
| `cfm_tools_funding.py` | Artigo 5 — taxas por praça |
| `cfm_v9d_diario_do_coletor.py` | Artigo 6 — o coletor explica as próprias paradas |
| `cfm_v9e_handler_console.py` | Artigo 6 — eventos de console no Windows |
| `cfm_tools_liquidez.py` | Artigo 7 — trava de preço vs independência |
| `cfm_tools_dispersao.py` | Artigo 7 — multi-praça é repetição ou informação |
| `cfm_v8_monitor_poder.py` | Artigo 2 — poder estatístico como grandeza vigiada |
| `cfm_v8_inspecao.py` | auditoria de esquema e de época |
| `cfm_tools_diagnostico.py` | inspeção geral do banco |
| `recalcular_artigo1.py` | Artigo 1 — contagem, borda, score, custo em R |
| `bootstrap_borda.py` | Artigo 1 — IC por bloco diário e piso medido |
| `conferir_sinais.py` | Artigo 1 — varredura das regras de inclusão |
| `arqueologia_journal.py` | Artigo 1 — `id` × `ts`, blocos, resolução em lote |
| `corte_por_resolucao.py` | Artigo 1 — prefixo por data de resolução |

Todos aceitam `--db caminho.db`. Nenhum precisa de arquivo de
configuração privado — quando não encontram um, caem para o `--db`.

⚠ `cfm_tools_censo.py` precisa estar **na mesma pasta** dos demais.
É a biblioteca compartilhada: abre o banco em modo somente-leitura,
carrega séries, percorre caminhos de preço e formata relatório. Ela
não gera sinal.

### `artefatos/calibracao_2026-08-05/`

A rodada completa de calibração feita antes da publicação, verbatim.
Inclui o momento em que os três bancos de carry devolveram
`⛔ NENHUM par (praça, símbolo) com intervalo medido` — e a
descoberta de que o defeito estava no **gerador**, não no
instrumento. Ver o `LEIA.md` da pasta.

### `calibracao/` — a parte que importa

Geradores de dados sintéticos com **verdade plantada** e semente
fixa.

Isto permite verificar, sem nenhum dado privado, que cada
instrumento:

- **acha** o efeito quando ele foi plantado
- **rejeita** quando não há efeito nenhum

> Um instrumento que nunca achou nada pode estar certo — ou estar
> quebrado. Os dois se parecem exatamente igual do lado de fora.
> `calibracao/` é o que distingue os dois casos.

```bash
python gerar_bancos.py                    # todos os grupos
python gerar_bancos.py --so liquidez      # só um
python rodar_calibracao.py                # roda e mostra os vereditos
python rodar_calibracao.py --gravar-esperado   # grava a referência
```

**`rodar_calibracao.py` não julga sozinho.** Ele executa, guarda a
saída inteira em `saidas/`, imprime as linhas de veredito, e compara
com `esperado/` se houver referência gravada. Quem conclui é quem lê.
Um comparador automático por expressão regular seria mais um
instrumento não calibrado no caminho — que é o defeito que o livro
documenta.

**Uma execução não é calibração.** O Artigo 8 usa vinte sementes por
caso, e o número que interessa é a taxa de falso positivo no banco
**sem** efeito: ela precisa bater com o alfa declarado.

#### ⛔ O que **não** está calibrado

`cfm_tools_concorrencia.py` está neste repositório **sem calibração
publicada.** As cinco sementes previstas para ele existem em
`gerar_bancos.py`; os geradores correspondentes, não. Rodar
`rodar_calibracao.py` não exercita este instrumento.

Isso importa porque o Artigo 4 é justamente onde ele mais errou — a
Cadeia 1 do anexo mostra quatro versões e quatro vereditos
diferentes, incluindo um `PARADA GERAL` num banco sem falha
plantada. O instrumento em circulação é a v4, e a v4 **não passou
pelo teste que reprovou a v3**.

Fica declarado, e não ressalvado no rodapé: **as conclusões do
Artigo 4 sobre co-ausência repousam num instrumento cuja taxa de
falso positivo não foi medida.** Um gerador que planta parada
conhecida — grupo, cego, fatia, API — é a contribuição mais útil que
alguém pode mandar para cá.

### `dados_derivados/`

Gerados por `exportar_derivados.py`, que lê o banco de coleta em
**somente leitura** e não exporta nada sobre como o score é
calculado — só o par `(score, desfecho)`, que é o que o livro usa.

As tabelas agregadas sobre as quais o livro tira conclusões. Servem
para conferir a **aritmética** dos números impressos, em precisão
total — o livro reporta menos casas decimais de propósito, e explica
por quê na nota de abertura.

### `artefatos/`

Os relatórios brutos, verbatim, sem edição — **incluindo os que deram
errado e foram substituídos**. Entre eles:

- o que acusou efeito nos **dois** bancos de teste, inclusive no que
  não tinha viés plantado
- o que imprimiu `3,00h` e `3,9 dias` para a mesma grandeza, na mesma
  página
- o que concluiu `✔ SOBREVIVE À ARITMÉTICA` e foi destruído três dias
  depois por um fator de conversão de hora
- o que acusou `PARADA GERAL` num banco com **zero** falhas plantadas

E `CFM_COBERTURA_HORA.txt`, o relatório que produziu o viés de
amostragem do Artigo 3. O cabeçalho dele traz a janela e a data da
execução — **porque número sem janela não se reconstrói, e artefato
sem data não prova qual número ele sustenta.**

> Saída autodestrutiva é evidência de autenticidade. Narrativa
> fabricada é internamente coerente, porque foi escrita de uma vez só.

### `replicar/`

`coletar_publico.py` monta um banco no formato dos instrumentos
usando só dado público, via `ccxt`.

```bash
pip install ccxt
cd replicar
python coletar_publico.py --saida publico.db --dias 120
python ../instrumentos/cfm_tools_liquidez.py --db publico.db --dias 7
```

---

## O QUE **NÃO** ESTÁ AQUI

**A lógica de geração de sinal.** É o único componente proprietário
do sistema — e, ironicamente, é aquilo que o livro conclui que **não
funciona**. Ela não é necessária para verificar nenhuma medição:

| medição do livro | precisa da lógica de sinal? |
|---|---|
| piso de custo vs borda bruta | não — só entrada, saída e resultado |
| score invertido | não — só os pares (score, desfecho) |
| momento transversal | não — só série de preços |
| viés de amostragem | não — só marcas de tempo |
| correlação e ativos efetivos | não — só série de preços |
| liquidez e travamento | não — só série de preços |
| carry de funding | não — só taxas de funding |

**O banco bruto de 2,4 GB.** Desnecessário, e há coisa melhor no
lugar dele:

> **Preço e funding são dados públicos.** Recolete no mesmo período e
> rode os mesmos instrumentos. Se um achado é real, ele replica em
> dado coletado por outra pessoa.

Isso é **mais forte** que compartilhar o banco original.
Compartilhar prova que *aquele banco* diz X. Replicação independente
prova que *o mercado* diz X.

---

## INTEGRIDADE

`HASHES.txt` traz o SHA-256 de cada arquivo. Os hashes dos principais
estão impressos no livro, que tem data de publicação — e portanto
**ancora os arquivos no tempo**. Alteração posterior é detectável.

```bash
sha256sum -c HASHES.txt          # Linux e macOS
python gerar_hashes.py --conferir  # qualquer sistema
```

Os bancos `.db` da calibração ficam de fora, de propósito: são
recriáveis com semente fixa e a janela deles é relativa ao instante
da geração. O que precisa se repetir entre duas execuções é o
**veredito**, não o hash do arquivo.

---

## O QUE ISSO ATESTA, E O QUE NÃO ATESTA

**Atesta:** que as medições foram executadas nas datas declaradas,
que os números do livro saíram destas ferramentas, e que os
instrumentos foram verificados contra verdade conhecida.

**Não atesta:** que os métodos escolhidos são os melhores. Bonferroni
ou White? Terço ou decil? Correlação condicionada ou correção de
Dimson? São discussões legítimas, e o livro sai melhor delas.

**Não atesta:** que o registro de operações é completo. Essa é a única
medida que não pode ser recoletada por terceiros. O que se podia
fazer está feito — log inteiro, regra de inclusão declarada,
contagens que reconciliam. Isso não elimina a necessidade de
confiança; torna a má-fé **detectável**, que é o máximo que qualquer
trabalho empírico entrega.

---

## COMO CONTRIBUIR, E O QUE É MAIS ÚTIL

Abrir um *issue* apontando erro de aritmética, de método ou de código
é a contribuição mais valiosa possível aqui. O livro inteiro é um
catálogo de erros encontrados tarde; encontrar mais um é continuar o
trabalho, não atacá-lo.

O que ajuda especialmente:

- um instrumento que falha na sua máquina na calibração
- um passo aritmético do livro que não fecha
- uma replicação independente que discorda — com o período declarado

---

## LICENÇA

Código (`instrumentos/`, `calibracao/`, `replicar/`, `gerar_hashes.py`):
**MIT** — ver `LICENSE`.

Dados e relatórios (`dados_derivados/`, `artefatos/`):
**CC BY 4.0** — ver `LICENSE-DADOS`.

---

## ESTRUTURA

```
.
├── README.md
├── LICENSE                 MIT · código
├── LICENSE-DADOS           CC BY 4.0 · dados e artefatos
├── HASHES.txt
├── gerar_hashes.py
├── exportar_derivados.py   gera os CSV a partir do banco
├── social-preview-1280x640.png
├── .github/workflows/
│   └── calibracao.yml      roda a calibração a cada envio
├── instrumentos/           19 ferramentas de medida
├── calibracao/
│   ├── gerar_bancos.py     verdade plantada, semente fixa
│   ├── rodar_calibracao.py roda e mostra os vereditos
│   └── esperado/           referência de comparação
├── dados_derivados/        CSV agregados, precisão total
├── artefatos/              relatórios verbatim
└── replicar/
    └── coletar_publico.py  recoleta via ccxt
```
