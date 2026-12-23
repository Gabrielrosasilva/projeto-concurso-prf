# Conteúdo antirracismo (PRF-129, 23/12/2026)

Etapa 4 do plano de 22/12/2026. Escrito pelo Claude Code (claude-opus-5-5) em
23/12/2026. **O encaixe no Ciclo 2 foi aprovado pelo Gabriel em 23/12** e está
feito: 4 aulas nas quintas 28/01, 04/02, 18/02 e 25/02/2027 (o fim deste
arquivo).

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

## As leis (texto oficial, em `leis/`, fora do git)

| Norma | Arquivo | Como veio |
|---|---|---|
| CF, art. 5º, XLII | `leis/cf-1988-camara.html` | já estava |
| Lei 7.716/1989 | `leis/lei-7716-1989-camara.html` | baixada em 23/12, link achado na página do LexML |
| Lei 12.288/2010 | `leis/lei-12288-2010-camara.html` | baixada em 23/12, link achado na página do LexML |
| Lei 14.532/2023 | `leis/lei-14532-2023-senado.html` | baixada em 23/12 no encaixe, do Senado (o LexML não lista link da Câmara para ela). É uma lei que só altera outras: o texto dela também está na 7.716 (art. 2º-A, § 2º, § 2º-A, § 2º-B e § 3º do art. 20, arts. 20-A a 20-D) e no CP (art. 140, § 3º), com a nota "acrescido pela Lei nº 14.532" |

Os links estão em `leis/manifesto_ciclo2_antirracismo.json`. O `radar
leis-conferir` passa a vigiar as leis novas.

## O que entrou no radar

- **Dois nós na árvore**, marcados como fora do edital de 2021, com a
  procedência do acordo:
  - `Legislação Especial > Racismo (Lei 7.716/1989)`: é o mesmo nome que o
    `qconcursos_nos.yml` já usava;
  - `Direitos Humanos > Estatuto da Igualdade Racial (Lei 12.288/2010)`.

  Por estarem fora do edital, ficam fora da prioridade de estudo
  (`foco.py`).
- **Quatro fichas, uma por aula** (🟣, escritas pelo Claude a partir do texto
  oficial, ainda não conferidas por você). O campo "por que estes nós" de cada
  uma diz o que é fato e o que é projeção. O tema de cada ficha é o título da
  aula, e é assim que a faixa acha a ficha. Elas substituíram, no encaixe, as
  duas fichas maiores da primeira entrega, que nenhuma faixa usava.
  - "Racismo 1: CF, art. 5º, XLII, e os crimes da Lei 7.716/1989";
  - "Racismo 2: injúria racial e o art. 20 (Lei 14.532/2023)";
  - "Estatuto da Igualdade Racial 1: conceitos e ação afirmativa (Título I)";
  - "Estatuto da Igualdade Racial 2: direitos do Título II e o Sinapir (Título III)".
- **Ainda não há questão real nesses nós.** A PRF 2013 tem itens de racismo
  que ficaram pendentes, sem classificação, na PRF-68. Eles podem ser
  classificados agora que os nós existem.

## O encaixe no Ciclo 2 (aprovado em 23/12, feito)

**A conta da ênfase.** No plano inteiro, a média é de 1,33 aula por item da
prova (160 aulas para 120 itens). Para uns 10 itens, a média daria umas 13
aulas, mas o conteúdo oficial que temos (duas leis e um inciso da CF) cabe
em 4.

**A condição do Gabriel:** não aumentar a carga do dia e não tirar teoria do
Ciclo 2. Se a troca fosse com faixa de Aprendizagem, podia executar. Por isso
a primeira proposta (uma 3ª teoria de 40 min de manhã, uns 64 min a mais por
dia) deu lugar a esta: a aula entra **à noite, no lugar das duas faixas de
Aprendizagem**. A manhã, com as duas teorias, não muda.

| Dia | Entra | Sai (Aprendizagem) |
|---|---|---|
| qui 28/01 | Aula 1, Racismo 1: teoria 30 min + fixação 10 itens | Porcentagem (rampa, 15/20 itens) e Espanhol 2 (10) |
| qui 04/02 | Aula 2, Racismo 2 | Cinemática vetorial (rampa) e Espanhol 4 (10) |
| sex 05/02 | R+7 da aula 1 (10 itens) | Noções de vírus, worms, phishing (10) |
| qui 11/02 | R+7 da aula 2 (10 itens) | Espanhol 6 (10) |
| qui 18/02 | Aula 3, Estatuto 1 | Espanhol 8 (rampa) e Geopolítica, integração entre indústria (10) |
| qui 25/02 | Aula 4, Estatuto 2 | Análise combinatória, parte 2 (rampa) e Espanhol 10 (10) |
| sex 26/02 | R+7 da aula 3 (10 itens) | Leis de Newton, parte 2 (10) |
| qui 04/03 | R+7 da aula 4 (10 itens) | Espanhol 12 (10) |

- **A carga:** a aula ocupa 50 min (teoria 30, fixação 20), contra 50 min
  (nível 1) ou 60 min (nível 2) das duas Aprendizagens que saem. Conferido
  dia por dia com o `montar_dia`: 345 min no nível 1 e 345 ou 355 no nível 2,
  nunca mais que antes. A teoria é de 30 min, e não de 40, para caber nisso.
- **O R+8:** o R+7 das aulas 1 e 3 cairia em 04/02 e 25/02, que já são dias
  de aula. Por isso foi para a sexta seguinte (05/02 e 26/02), 8 dias depois.
- **O que se perde:** 8 Aprendizagens. Os temas da manhã continuam, mas sem
  a rodada sem consulta da noite. Espanhol perde 6 delas.
- **O R+30** cai depois de 20/03, já no ciclo contínuo, onde os temas de
  teoria voltam em rodízio.
- **As questões:** o nó ainda não tem questão real. A fixação começa com as
  geradas pela IA (🟣, treinam e não medem) e com as de outras bancas que
  existirem. Dá para pedir a geração e classificar os itens pendentes da PRF
  2013.
- **Onde está:** a lista `ANTIRRACISMO` e a função `com_antirracismo` em
  `PRF/cronograma/gerar_cronograma.py`. No `PRF/config/cronograma.yml` só
  mudaram os 8 dias: rodar o gerador inteiro só reformata linhas.

**Fica para o edital novo:**
- A Convenção Internacional sobre a Eliminação de Todas as Formas de
  Discriminação Racial e a Convenção Interamericana contra o Racismo não
  estão em `leis/` e não entraram.
- O letramento racial do curso de formação (cláusula 3ª) é do curso, não da
  prova objetiva.
