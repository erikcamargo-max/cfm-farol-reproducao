# Calibração de 05/08/2026 — saída verbatim

As dez execuções que fecharam a calibração antes da publicação.
Nenhuma edição.

| banco | esperado | obtido |
|---|---|---|
| `liquidez_indep` | independência real | ✔ ρ_ativas = ρ_todas nos 11 tokens |
| `liquidez_travado` | atenuação | ⛔ 1,29× a 1,39× · ~43% parado |
| `liquidez_travado_extremo` | nega o achado | ⛔ 2,30× a 2,86× · ~86% parado |
| `horizonte_momento` | acha | ✔ 14d · p = 0,0005 |
| `horizonte_ruido` | rejeita | ⛔ nenhum horizonte sobrevive |
| `horizonte_reversao` | acha invertido | ✔ 1d positivo · 7d fortemente negativo |
| `cobertura_cob_neutro` | viés ~ zero | ✔ +0,20% |
| `cobertura_cob_viesado` | viés plantado | ~ −5,18% |
| `carry_estrutural` | acha | ✔ 5 de 15 pares · teto 14,54% a.a. |
| `carry_neutro` | rejeita | ⛔ 0 de 15 pares |
| `carry_unidade` | detecta a mistura | ⛔ hyperliquid 8,00× · erro 700% |

## O que esta rodada encontrou no próprio gerador

A primeira execução devolveu, nos três bancos de carry:

```
⛔ NENHUM par (praça, símbolo) com intervalo medido.
```

A tabela `funding_liquidado` estava **vazia**. O `AGORA` do gerador
carrega fração de segundo, e a grade horária das previsões herdava
essa fração — enquanto a liquidação era encaixada na hora cheia. As
duas grades nunca coincidiam, e a busca da taxa prevista falhava em
100% dos casos.

O instrumento respondeu certo: um banco sem liquidações não tem
intervalo mensurável, e ele disse isso. **Quem estava quebrado era o
gerador.** O defeito sobreviveu meses porque a saída tinha aparência
de veredito.

Correção: ancorar o início da grade em `ini - (ini % 3600)`. Depois
dela, 705 liquidações por banco e os três casos passam.

⚑ Isto é o Artigo 6 acontecendo durante a montagem do repositório do
próprio livro que descreve o Artigo 6.


---

## O caso que foi acrescentado DEPOIS desta rodada

O `liquidez_travado_extremo` não existia quando as dez execuções
acima foram feitas. Ele nasceu de uma pergunta levantada ao ler
justamente estes resultados, e o relato entra aqui porque omitir
seria escolher a versão bonita da história.

**O que o `travado` original não testava.** Ele planta trava de
preço em 8% das barras e produz ρ **medido** entre 0,22 e 0,27.
Isso prova que o detector funciona — mas não é o regime da
afirmação do livro.

A dúvida que originou o instrumento era outra: no dado real os
exóticos mediam **ρ ≈ 0,002 a 0,010**, e a pergunta era se aquilo
era independência ou trava. Calibrar em ρ médio e concluir sobre ρ
quase-zero responde uma pergunta diferente da que foi feita.

⚑ **Isto é o Artigo 8 acontecendo com o próprio livro.** Uma
calibração adjacente ao problema parece calibração e não é.

**O conserto.** Um terceiro banco, com negociação em 1,5% das
barras, mantendo beta real de 0,80. O ρ medido desaba para perto de
zero — independência aparente que é artefato puro.

```
TOKEN     ρ_TODAS  ρ_ATIVAS        Δ  N_ATIVAS   LEITURA
EPIC        0.014     0.044   +0.031        97   ~ independe, mas 86% parado
AKE         0.030     0.081   +0.051       102   ⛔ ATENUAÇÃO (2.70× · 85% parado)
KAITO       0.111     0.318   +0.207        85   ⛔ ATENUAÇÃO (2.86× · 87% parado)
ALLO        0.153     0.374   +0.221        78   ⛔ ATENUAÇÃO (2.44× · 88% parado)
RIF         0.184     0.423   +0.239        91   ⛔ ATENUAÇÃO (2.30× · 86% parado)

⛔ O ACHADO NÃO SOBREVIVE.
```

**O par que importa agora existe:**

| banco | verdade plantada | ρ medido | veredito |
|---|---|---:|---|
| `indep` | independência real | baixo | ✔ o achado sobrevive |
| `travado_extremo` | trava de preço | baixo | ⛔ o achado não sobrevive |

Dois bancos com ρ medido igualmente baixo e verdades opostas — e o
instrumento separa os dois. **É essa dupla que sustenta o Artigo 7**,
não a anterior.

⚠ **Um caso não fecha — e ele se move.** Em cada execução, **um
dos cinco** tokens travados sai como `~ independe, mas 8x% parado`
em vez de `⛔ ATENUAÇÃO`. Quatro de cinco marcados, um intermediário.

O detalhe que só apareceu depois de rodar em três máquinas
diferentes: **não é sempre o mesmo token.** Numa execução foi o
EPIC, noutra o AKE, noutra o KAITO. A janela dos bancos é relativa
ao instante da geração, os dados mudam um pouco, e o token que está
em cima do limiar cai ora de um lado ora do outro.

⚑ Isso não é ruído da comparação — é **propriedade do instrumento**.
Existe uma faixa de fronteira em que a decisão por token não é
estável, e a honestidade exige dizer isso em vez de escolher a
execução em que os cinco fecharam.

O que **é** estável, nas três máquinas e em todas as execuções, é o
veredito agregado: `⛔ O ACHADO NÃO SOBREVIVE`. É esse que sustenta
o Artigo 7, e é só esse que a comparação com `esperado/` verifica.
