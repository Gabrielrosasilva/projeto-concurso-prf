# Conteúdo antirracismo (PRF-129, 23/12/2026)

Etapa 4 do plano de 22/12/2026. Escrito pelo Claude Code (claude-opus-5-5) em
23/12/2026. **O cronograma não mudou:** o encaixe abaixo espera a aprovação
do Gabriel.

## O que é fato e o que é projeção

**FATO.** A fonte é a página oficial da PRF sobre o acordo, "Acordo
Extrajudicial - EDUCAFRO BRASIL":
https://www.gov.br/prf/pt-br/acesso-a-informacao/acoes-e-programas/acordo-extrajudicial-educafro-brasil
(publicada em 06/10/2025, modificada em 16/10/2025, lida em 23/12/2026).

- **Cláusula 2ª:** pelo menos 8% das questões da prova objetiva de primeira
  fase dos concursos da PRF tratam do combate ao racismo estrutural e
  institucional. Numa prova de 120 itens, como a de 2021, 8% são 9,6: pelo
  menos 10 itens.
- **Cláusula 3ª:** o curso de formação tem conteúdo de Direito
  Antidiscriminatório e Letramento Racial, na disciplina de Direitos Humanos.
- **Quem assinou:** a página diz que a União Federal assumiu os compromissos
  do acordo. A Educafro aparece só no título da página.
- **O termo inteiro:** a página tem um link para ele, mas o arquivo está no
  Google Drive, não no gov.br, e não foi lido.

**As outras fontes, e por que não as usei:**
- **A notícia da AGU sobre o acordo** pede login para abrir, e não foi lida.
- **A notícia do Ministério da Justiça** (17/08/2023): os trechos lidos ao pé
  da letra só confirmam a assinatura. Prazos, carga horária e vara vieram de
  um resumo automático da página, e por isso não entram aqui.
- **Prazo e número do processo:** não estão em nenhuma fonte lida.

**PROJEÇÃO, até sair o edital novo.**
- **Quais leis e conteúdos entram:** a página do acordo não cita nenhuma lei.
  As fichas cobrem as normas federais do tema que o Gabriel escolheu no plano:
  CF, art. 5º, XLII; Lei 7.716/1989; Lei 14.532/2023; Lei 12.288/2010.
- **Em que matéria o conteúdo cai:** a ficha de racismo foi em Legislação
  Especial e a do Estatuto em Direitos Humanos. A divisão é do radar.
- **Quando o edital sair:** conferir as fichas e os nós contra o programa
  oficial, e trocar o que não bater.

## As leis (texto vigente da Câmara, em `leis/`, fora do git)

| Norma | Arquivo | Como veio |
|---|---|---|
| CF, art. 5º, XLII | `leis/cf-1988-camara.html` | já estava |
| Lei 7.716/1989 | `leis/lei-7716-1989-camara.html` | baixada em 23/12, link achado na página do LexML |
| Lei 12.288/2010 | `leis/lei-12288-2010-camara.html` | baixada em 23/12, link achado na página do LexML |
| Lei 14.532/2023 | sem cópia própria | é uma lei que só altera outras. O texto dela já está na 7.716 (art. 2º-A, § 2º, § 2º-A, § 2º-B e § 3º do art. 20, arts. 20-A a 20-D) e no CP (art. 140, § 3º), com a nota "acrescido pela Lei nº 14.532" |

Os links estão em `leis/manifesto_ciclo2_antirracismo.json`. O `radar
leis-conferir` passa a vigiar as duas leis novas.

## O que entrou no radar

- **Dois nós na árvore**, marcados como fora do edital de 2021, com a
  procedência do acordo:
  - `Legislação Especial > Racismo (Lei 7.716/1989)`: é o mesmo nome que o
    `qconcursos_nos.yml` já usava;
  - `Direitos Humanos > Estatuto da Igualdade Racial (Lei 12.288/2010)`.

  Por estarem fora do edital, ficam fora da prioridade de estudo
  (`foco.py`).
- **Duas fichas** (🟣, escritas pelo Claude a partir do texto da lei, ainda
  não conferidas por você). O campo "por que estes nós" de cada uma diz o
  que é fato e o que é projeção.
  - "Racismo e injúria racial: CF, art. 5º, XLII, e Lei 7.716/1989 (com a
    Lei 14.532/2023)";
  - "Estatuto da Igualdade Racial (Lei 12.288/2010)".
- **Ainda não há questão real nesses nós.** A PRF 2013 tem itens de racismo
  que ficaram pendentes, sem classificação, na PRF-68. Eles podem ser
  classificados agora que os nós existem.

## A proposta de encaixe no Ciclo 2 (espera aprovação)

**A conta da ênfase.** No plano inteiro, a média é de 1,33 aula por item da
prova (160 aulas para 120 itens). Legislação Especial tem 6 itens e 10 aulas;
Direitos Humanos tem 5 itens e 3 aulas. Para uns 10 itens, a média daria umas
13 aulas, mas o conteúdo oficial que temos (duas leis e um inciso da CF) cabe
em 4. A proposta são **4 aulas**. Se o edital trouxer mais conteúdo, o número
de aulas sobe.

**Sem tirar nada.** Cada aula entra como uma 3ª teoria da manhã, com a fixação
logo depois, sempre numa quinta-feira:
- a quinta não tem o treino de redação, que é na terça;
- nenhuma das datas é feriado;
- as quatro ficam espaçadas, uma por semana.

| Dia | Aula (teoria 40 min + fixação 12 itens) | A revisão R+7 (10 itens, à noite) |
|---|---|---|
| qui 28/01 | 1. Racismo na CF e na Lei 7.716: arts. 1º, 3º a 14, 16 e 18 | qui 04/02 |
| qui 04/02 | 2. O art. 20 e a injúria racial (Lei 14.532/2023): art. 2º-A, arts. 20-A a 20-D, CP art. 140, § 3º | qui 11/02 |
| qui 18/02 | 3. Estatuto da Igualdade Racial: Título I (os conceitos, a ação afirmativa) | qui 25/02 |
| qui 25/02 | 4. Estatuto: Título III (Sinapir, ouvidorias, arts. 53 e 54) e os títulos do Título II | qui 04/03 |

- **Quanto custa:** uns 64 min a mais em cada um dos 4 dias de aula, e uns
  20 min a mais em cada dia de R+7. No ciclo todo, umas 5 horas.
- **O R+30** cairia depois de 20/03, já no ciclo contínuo. Lá os temas de
  teoria dos dois ciclos voltam em rodízio, e estes entram junto.
- **As questões:** como o nó ainda não tem questão real, a fixação começaria
  com questões geradas pela IA (🟣, que treinam e não medem) e com as de
  outras bancas que existirem. Depois da aprovação, dá para pedir a geração e
  classificar os itens pendentes da PRF 2013.

**As alternativas, se você preferir:**
- **No lugar de 4 faixas de Manutenção do Ciclo 1:** não aumenta o dia, mas
  tira itens que já existem, contra o pedido.
- **Só 2 aulas,** uma por ficha: menos tempo, mas menos ênfase que os 10
  itens pedem.

**Fica para o edital novo:**
- A Convenção Internacional sobre a Eliminação de Todas as Formas de
  Discriminação Racial e a Convenção Interamericana contra o Racismo não
  estão em `leis/` e não entraram.
- O letramento racial do curso de formação (cláusula 3ª) é do curso, não da
  prova objetiva.
