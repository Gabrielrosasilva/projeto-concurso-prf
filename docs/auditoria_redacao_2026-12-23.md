# Auditoria do corretor de redação (23/12/2026, PRF-125)

Etapa 3 do plano de 22/12/2026. Feita pelo Claude Code (claude-opus-5-5) em
23/12/2026. A pergunta: o corretor do radar está rígido demais, ou a nota
baixa de 12/12 é real?

**Resposta curta:** a conta do radar segue o edital, e a nota de 12/12 (4,16)
é real pela fórmula. O que derrubou a nota foi o **conteúdo** (NC 6,83), e
não os erros de português: mesmo com zero erro, a nota seria 6,83, abaixo dos
10 que eliminam. Achei uma divergência na lista de erros (faltava
"propriedade vocabular"), já corrigida. Ela não mudou nenhuma nota.

## As fontes lidas

- **Edital PRF nº 1, de 18/1/2021, item 10** (`Edital 2021.pdf`, na raiz,
  fora do git). Lido de novo em 23/12, no texto do PDF.
- **Padrão de resposta definitivo da discursiva de 2021**
  (`PRF/cebraspe_prf_2021_policial_padrao_de_resposta_discursiva.pdf`,
  fora do git): os quesitos 2.1, 2.2 e 2.3, cada um com conceitos de 0 a 3.
- **O caderno da discursiva de 2021**, com o comando transcrito em
  `data/propostas_da_prf.json` (fora do git). O link original é
  https://cdn.cebraspe.org.br/concursos/prf_21/arquivos/PRF_21_PROVA_DISCURSIVA.PDF.
  Lá estão os valores: 5 pontos para o aspecto 1, 5 para o 2 e 9 para o 3.

**Um ponto do plano estava atribuído à fonte errada.** O edital NÃO traz a
divisão "apresentação até 1 + desenvolvimento até 19", nem o conceito de 0 a
3. Ele só diz:

- a NC é apresentação + estrutura textual + desenvolvimento do tema, até 20
  pontos (10.6.4, a);
- o NE conta os erros de grafia, morfossintaxe e propriedade vocabular
  (10.6.4, b);
- a fórmula é NPD = NC − 4 × (NE ÷ TL) (10.6.4, d).

Os conceitos de 0 a 3 vêm do padrão de resposta. Os valores 5, 5 e 9 vêm do
caderno. O "até 1,00 ponto" da apresentação também é do caderno, segundo a
PRF-70: a transcrição do acervo só guarda o comando, e por isso não pude
conferir essa frase hoje. A conta fecha: 5 + 5 + 9 = 19, e 19 + 1 = 20.

## Item por item

| # | O que a banca diz | Onde | O que o radar faz | Resultado |
|---|---|---|---|---|
| 1 | NPD = NC − 4 × (NE ÷ TL) | edital 10.6.4, d | `redacao.nota`, com `fator_dos_erros: 4` | **igual** |
| 2 | NPD abaixo de 0 vira 0 | 10.6.4, e | `max(0, ...)` | **igual** |
| 3 | NPD abaixo de 10 elimina | 10.6.4, f | `nota_minima: 10` ("abaixo de 10" na tela) | **igual** |
| 4 | Fuga ao tema ou sem texto: zero | 10.6.4, g | `motivo_zero` zera, e a conta continua na tela | **igual** |
| 5 | TL = as linhas efetivamente escritas; o que passa de 30 é desconsiderado | 10.6.4, c e d | TL = as linhas que você informa, no máximo 30 | **igual na conta**, com 2 ressalvas (abaixo) |
| 6 | Sem mínimo de linhas: só "até 30" | 10.1 | `linhas_minimo: 0`, e o desconto de 0,20 por linha (regra da AOCP, herdado da PMSC) fica desligado | **igual** |
| 7 | NC até 20 = apresentação + estrutura + desenvolvimento | 10.6.4, a | NC = apresentação (0 a 1) + os quesitos | **igual** |
| 8 | Apresentação e estrutura até 1 ponto | caderno (PRF-70) | `apresentacao_maxima: 1`, a IA dá de 0 a 1 em passos de 0,25 | **igual**; a frase do caderno não foi conferida hoje |
| 9 | O valor de cada aspecto: 5, 5 e 9 (2019: 7, 6 e 6) | caderno | `valores: [5, 5, 9]` no tema | **igual** |
| 10 | Conceito de 0 a 3 por quesito | padrão de resposta | conceito inteiro de 0 a 3; a escala vai no pedido | **igual** |
| 11 | Como o conceito vira pontos | **não publicado** | valor × conceito ÷ 3 (conceito 1 num quesito de 9 = 3 pontos) | **hipótese do radar**, e a tela diz isso |
| 12 | O que é erro (NE): grafia, morfossintaxe e propriedade vocabular, "aspectos tais como" | 10.6.4, b | o pedido já citava os três, mas a lista de tipos não tinha "propriedade vocabular" (caía em "outro") | **divergência, corrigida** |
| 13 | Pontuação | não listada; o "tais como" deixa aberto | entra só quando quebra a frase (a vírgula entre sujeito e verbo); a de estilo vai para "melhorias" | **escolha do radar**, a favor do candidato |
| 14 | A NC é a média de duas notas convergentes (até 5 pontos de diferença) | 10.6.3.1.1 e 10.6.3.1.2 | uma correção só, da IA | **diferente, e não dá para reproduzir**: a nota do radar é de um examinador |

**Ressalvas do item 5 (TL):**

- **Texto digitado:** as redações de 06, 12 e 19/12 foram digitadas. Nelas o
  TL é o número que você informou, e não a contagem da folha. Na folha, o
  mesmo texto pode ocupar mais linhas, e cada erro pesaria menos. Escreva à
  mão no sábado: a foto dá o TL de verdade.
- **Texto além da 30ª linha:** o radar corta o TL em 30, mas não corta os
  erros escritos depois da 30ª linha, e a banca não os veria. Até hoje
  nenhuma redação passou de 30 linhas, então isso não mudou nota. Fica
  anotado para corrigir se acontecer.

## A redação de 12/12, com a conta aberta

**Tema:** "A inovação legislativa como instrumento para a redução dos ATT" (a
discursiva da PRF 2021). Texto digitado, com 27 linhas.

| Parte | Conceito | Valor | Pontos |
|---|---|---|---|
| Apresentação e estrutura | — | 1 | 0,50 |
| 2.1 Impacto dos crimes de trânsito no CTB, e as causas | 1 de 3 | 5 | 5 × 1 ÷ 3 = 1,67 |
| 2.2 Impacto da Lei Seca, e as causas | 1 de 3 | 5 | 1,67 |
| 2.3 Ações para reduzir os acidentes | 1 de 3 | 9 | 9 × 1 ÷ 3 = 3,00 |
| **NC** | | 20 | **6,83** |

**NPD = 6,83 − 4 × 18 ÷ 27 = 6,83 − 2,67 = 4,16.** Ela confere com a nota
guardada, e a IA tinha calculado o mesmo.

**Os conceitos estão rígidos demais?** Comparei cada um com a escala do
padrão de resposta de 2021:

- **2.1:** pela escala, o conceito 1 é para quem cita o impacto da lei nos
  acidentes, mas não o desenvolve. O seu parágrafo
  fala em "divulgar os dados dos acidentes" e na falta de consciência das
  pessoas, e não diz o que a lei mudou nos acidentes. A escala dá **0** a
  quem não trata do impacto nem das causas dele.
  Então o 1 está, se tanto, **generoso**.
- **2.2:** o seu parágrafo diz por que a Lei Seca existe e que ela endureceu,
  mas não diz o impacto dela nos acidentes. Vale o mesmo do 2.1: o 1 está no
  limite, não abaixo.
- **2.3:** este é o único caso discutível. O 1 é para quem cita ações sem
  desenvolvê-las; o 2, para quem desenvolve ações com exemplos, mas de forma
  inconsistente ou solta. Você listou ações com exemplos (patrulhamento
  ostensivo, fiscalização eletrônica, tecnologia), mas não explicou nenhuma.
  O 1 se defende; um examinador poderia dar 2.

**E os 18 erros?** Cada um custou 4 ÷ 27 = 0,15 ponto, e juntos custaram
2,67. Uns 2 ou 3 são discutíveis:

- "e muitas vezes, levando": falta a vírgula da expressão intercalada.
- "como agente de trânsito": concordância do exemplo.
- As três frases sem verbo ("Em primeiro lugar, crime de trânsito."): elas
  contam no NE e também tiram ponto da estrutura.

Tirar todos esses daria de 0,3 a 0,9 ponto a mais. Não muda o resultado.

**O que mudaria a nota** (com os mesmos 18 erros em 27 linhas):

| Cenário | NC | NPD |
|---|---|---|
| A nota guardada | 6,83 | 4,16 |
| Nenhum erro de português | 6,83 | 6,83 (ainda eliminaria) |
| O mesmo texto ocupando 30 linhas na folha | 6,83 | 4,43 |
| 2.3 com conceito 2 (o caso discutível) | 9,83 | 7,16 |
| Conceito 2 nos três quesitos e apresentação 1 | 13,67 | **11,00 (passa)** |

**Conclusão:** a régua não está rígida. A nota baixa é real, e o caminho
para passar dos 10 é o conteúdo. Com conceito 2 nos três quesitos (explicar o
impacto e a causa, com um exemplo), a nota passa dos 10 mesmo com os 18
erros. A evolução já aparece: 06/12 deu 5,82, 12/12 deu 4,16 e 19/12 deu
7,28.

## O que mudou no radar (PRF-125)

1. **NE:** "propriedade vocabular" (a palavra usada com o sentido errado)
   virou um tipo de erro, como diz o edital (10.6.4, b). Entrou também no
   pedido de correção. O comentário que citava o edital da AOCP foi
   corrigido.
2. **A tela explica o que é quesito** (`quesito_explicado` no
   `PRF/config/redacao.yml`):
   - na aba Redação, embaixo do tema da vez;
   - na redação corrigida, no "Por quesito".
3. **O guia de reescrita em 5 passos** (`guia_de_reescrita` no
   `redacao.yml`):
   - **Na terça**, a aba Redação abre com ele no topo, aberto, com o link da
     última redação corrigida.
   - Nos outros dias, ele fica fechado no Histórico e na correção.
   - O parágrafo que a IA reescreveu agora fica **fechado**, com a nota
     "abra só depois de reescrever, para comparar".
   - O pedido de correção da reescrita passou a comparar quesito por quesito
     quando você reescreve mais de um parágrafo.
4. **O histórico** mostra, por redação: a nota, NC, NE, TL e, por quesito, o
   conceito e os pontos (por exemplo "2.3: 1/3 (3,00 de 9)"), mais a nota da
   apresentação.

## Fica para você decidir

- **Terça é treino ou reescrita?** No cronograma, a terça é o "Redação de
  treino": tema novo, por partes, com o Claude (PRF-117). O plano de 22/12
  fala da terça como dia de reescrita. O guia aparece na aba Redação toda
  terça, mas o cronograma não mudou: ele só muda com a sua decisão. Uma
  opção é reescrever primeiro os parágrafos fracos do sábado (uns 20 min) e
  depois fazer o treino.
- **Os critérios de cada quesito no pedido:** hoje a IA recebe a escala
  genérica de 0 a 3. Para os dois temas que caíram de verdade (2019 e 2021),
  daria para mandar a escala do próprio padrão de resposta, quesito por
  quesito.
