# O que os agentes acharam ao escrever os macetes do Cebraspe (PRF-114, 01/12/2026)

Os 7 agentes do Claude Code (claude-opus-5-5) que escreveram os 227 macetes leram 1.427 itens
reais de C/E do Cebraspe. Nada abaixo foi trocado no banco: é a lista para conferir numa etapa
própria. "Citado" quer dizer que o item é um dos que sustentam um macete (o macete concorda com o
gabarito); os outros ficaram de fora dos macetes.

## Gabarito que parece duvidoso

| Item | O que o agente viu | Citado? |
|---|---|---|
| CEBRASPE-2021-q49 (PRF 2021, LAI) | sem motivo claro para o Errado no Decreto 7.724 (art. 11 aceita o formulário e o telefone); talvez o art. 7º, § 3º, V | não |
| CEBRASPE-2021-PCALAGE-q58 | dispensa de "cem mil reais": o art. 75, I, da Lei 14.133 diz "inferiores a"; o valor de hoje está no Anexo do Decreto 12.807, que não está em `leis/` (o mesmo de `estado.md`) | não |
| CEBRASPE-2021-PCALAGE-q74 | tráfico sem alcance internacional: a CF não põe esse limite na PF, mas o § 4º deixa a polícia civil apurar | não |
| CEBRASPE-2021-PCALAGE-q66 | "só" em flagrante: o art. 5º, XI, também permite em desastre ou para socorro | não |
| CEBRASPE-2024-PREFCACHOGU2-q24 | o Errado contradiz a letra do art. 144, § 8º (depende de jurisprudência que o item não cita) | não |
| CEBRASPE-s/a-DPDFDEFEN-q27 | a Defensoria não está no art. 5º, LXX; a legitimação dela por outra lei não está em `leis/` | sim |
| CEBRASPE-2021-CBMALASP-q104 | a CEF e o CDC (que não está em `leis/`) | não |
| CEBRASPE-2023-POLCALPAP-q3 | "procedida mediante" x "precedida de": a troca parece correta e muda o sentido | não |
| CEBRASPE-2017-PMALSOLDASO2-q8 | "Enquanto se diz" -> "disser": construção aceita | não |
| CEBRASPE-2021-SESAUAL-q5 | "viver o século" admite objeto direto | sim |
| CEBRASPE-2018-ABINOFI-q10, CEBRASPE-2024-PETROBRASTE2-q6 | a vírgula depois da adverbial anteposta tratada como obrigatória | sim (o macete diz "trate como obrigatória") |
| CEBRASPE-2018-PFPAP-q7, q10 | o erro depende do parágrafo original | não |
| CEBRASPE-2022-SEEPEEDUCPR3-q89, q64 | "se incluyeron" é passiva reflexa; o estilo indireto é discutível | não |
| CEBRASPE-2022-MJSPPSS-q14 | o texto mostra exceções ao "em geral" | não |
| CEBRASPE-2017-CBMALCOMBSO2-q5 | o referente de "eso" é frouxo | não |
| CEBRASPE-2021-PFAGE-q23 | digníssimo e ilustríssimo no MRPR (o Manual não está em `leis/`) | não |
| CEBRASPE-2021-CBMALASP-q27, q30 | a PA dos "seis últimos acidentes"; ambulâncias distintas ou não | não |
| CEBRASPE-2023-PETROBRASEN2-q25 | "se a ordem não importar, mais de 20 ordens" se contradiz | não |
| CEBRASPE-2018-PMALSOLDA-q116 | "8 andares a partir do térreo": o Certo supõe 8 x 3 m | sim (a regra diz a conta) |
| CEBRASPE-2018-PFPAP-q72 | extensões antiphishing existem | não |
| CEBRASPE-2021-PRFCFP2-q1 | "limite presumido" de maconha: o código diz 2021, o limite do STF é de 2024 | não |
| CEBRASPE-2019-q119 (PRF 2019) | depende do status supralegal dos tratados (STF), que o item não cita | não |
| CEBRASPE-2023-POLCALPAP-q32, q36 | técnica de criminalística, sem base no CPP | não |

## Lei que mudou depois da prova (candidatas a aviso no `leis.yml`)

- Naturalização (CF, art. 12, § 4º, I, pela EC 131/2023): CEBRASPE-2021-PCALESC-q72 e
  CEBRASPE-2021-CBMALASP-q112. O Errado continua; o macete explica.
- Jornada de 40 horas (CF, art. 7º, XIII, pela EC 141/2026): os itens antigos de "44 horas".
- Aposentadoria compulsória aos 75 (EC 88/2015): CEBRASPE-2018-ABINAGE-q16 (o Errado continua).
- Lei 8.666 revogada: CEBRASPE-2017-PMALSOLDASOL-q96 (citado, com o aviso na regra),
  CEBRASPE-2018-PF-q15 (citado; vale o art. 28, § 2º, da Lei 14.133), CEBRASPE-2020-PCDFAGENT-q55.
- Órgão máximo do SNT (CTB, art. 9º): CEBRASPE-2021-PRFCFP3-q18 (desatualizado).
- Fiscalização concorrente (CTB, art. 24-A, Lei 14.599/2023): CEBRASPE-2026-DETRANALASS2-q63
  (o Errado continua).
- Audiência de custódia por videoconferência (CPP, art. 310, pela Lei 15.358/2026):
  CEBRASPE-s/a-DPDFDEFEN-q102 (o Errado continua; o cenário presencial ficou velho).
- Decadência na violência doméstica, 12 meses (CPP, art. 38, § 2º, Lei 15.438/2026):
  CEBRASPE-2018-PMALSOLDA-q92 (o gabarito continua).
- Homicídio de menor de 14 anos (CP, art. 121, § 2º, IX, Lei 14.344/2022): PCALAGE-q78.
- Feminicídio, art. 121-A (Lei 14.994/2024): TRT10TEC-q51 e DPDFDEFEN-q69.
- Largura de 2,80 m dos tratores (Res. CONTRAN 994/2023): CEBRASPE-2021-PRFCFP-q19; a Res. 92/1998
  virou a 938/2022 (2019-q80).

## Defeito de leitura do PDF

- CEBRASPE-2018-PF-q20: o texto de apoio da questão seguinte colado no fim.
- Sem o texto de apoio no banco: CBMALSOL-q24, q26, q27, q30; CBMALCOMBSO2-q13, q14, q15, q17,
  q18; CBMALCOMBOF2-q15, q19; PMAL-q21, q22.
- O título do texto de inglês colado no fim: CBMALSOL-q30, CBMALASP-q15.
- Um texto de apoio cortado ("entre 2014 e O documento") no pedido de tempos e modos verbais.
- Sem a tabela, a fração ou a definição: DETRANALANA2-q16, q17; 2018-PFAGE-q58; 2021-PFAGE-q58,
  q59, q60; 2021-PFPAP-q58.
