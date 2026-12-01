# Auditoria completa do Radar PRF — 29/11/2026

Claude Code (claude-opus-5-5), 29/11/2026, a pedido do Gabriel. **Somente leitura:** nenhum arquivo
do projeto, dado, configuração ou banco foi alterado. O banco foi aberto em modo somente leitura e
as simulações rodaram em cópias fora do projeto (scratchpad). Este arquivo é o único criado no
repositório, e não foi commitado.

> **Andamento:** a Etapa 1 do plano (P-01, P-02, P-03, P-04, P-14 e P-22) foi feita na
> PRF-91, a Etapa 2 na PRF-92, a Etapa 3 na PRF-93, a Etapa 4 na PRF-94 e PRF-95 e a Etapa 5 na
> PRF-96 a PRF-98, e o P-62 na PRF-99 (os avisos de segurança das dependências) e na PRF-100 (o ID do modelo), todas em
> 29/11/2026 (o que ficou para depois está na PRF-92 e na PRF-97). Em 30/11, a PRF-101 (Etapa 6,
> os pendentes): P-12, P-26, P-44, P-45, P-47, P-50, P-51, P-52, P-53 (a limpeza; conferir os avisos é do Gabriel) e P-55;
> o P-27 ficou de propósito (o C/E já tem a chave no enunciado). Em 01/12, a PRF-113: a releitura
> do P-03 (86 itens de volta ao treino) e o relógio do `test_automacao` (P-56); e a PRF-114: os
> macetes do Cebraspe (P-30, 227 por assunto). O que ainda falta está em
> `docs/estado.md`, "Falta". Veja `docs/decisoes.md`. O resto deste relatório é o retrato de antes
> das correções.

## Como a auditoria foi feita

- **Seis frentes em paralelo**, cada uma com a sua cópia dos dados:
  1. IA: Trânsito e checagens automáticas das 8.638 geradas;
  2. IA: Direito e as outras matérias;
  3. dados e estatísticas;
  4. técnica;
  5. banco real e material de estudo;
  6. pedagogia e uso.

  Os achados críticos e altos foram **reconferidos por mim** depois, com consulta própria ou
  leitura do código (marcados "reconferido").
- **Status:**
  - **CONFIRMADO:** reproduzido com consulta, simulação, código ou texto de lei.
  - **PROVÁVEL:** indício forte, falta uma prova.
  - **PENDENTE:** não deu para verificar; o motivo está dito.
- **Gravidade:**
  - **crítica:** perda irreversível, ou contaminação irreversível e iminente da medida;
  - **alta:** orienta errado o estudo ou ensina errado;
  - **média;**
  - **baixa.**
- **Fontes de conferência:**
  - texto vigente local em `leis/` (Câmara/LexML);
  - gabaritos definitivos em PDF (`PRF/`, `data/provas/`);
  - o `Edital 2021.pdf`;
  - página oficial do STF (RE 635.659, Tema 506).

  Jurisprudência citada "de memória" nunca foi contada como confirmada.
- **Testes:** só arquivos escolhidos; a suíte inteira, de ~37 min, fica para quando você pedir.
  Nenhuma falha:
  - frente 4: 447 testes em 22 arquivos;
  - frente 3: 109 em 7 arquivos, alguns em comum.
- **Telas:** 56 chamadas GET com a config da PRF, numa cópia. Nenhum erro 500, nenhuma escrita.

### Limitações (o que não foi possível analisar)

- **Histórico zerado:** desempenho, rendimento, fila de revisão e Meus erros só foram validados
  por **simulação** (um dia simulado, com respostas datadas à mão), não por semanas de uso real.
- **Amostra de erro raro:** "0 erro em 103 itens sorteados" não exclui um erro raro. O limite
  superior é de ~3% com 95% de confiança, pela regra de três.
- **Não verificado:**
  - os POST que acessam a internet;
  - a correção de redação pela IA (não há chave de API);
  - o TAF com dado real (não há registro);
  - a concorrência no SQLite;
  - a jurisprudência das fichas (não há texto oficial local);
  - o Manual de Redação da Presidência (não há cópia local);
  - 147 itens C/E do complementar sem gabarito único local;
  - o ID do modelo da API (`gerador.py:66`, `claude-sonnet-5`) e os avisos de segurança das
    dependências (sem rede nem `pip-audit`).
- **Detalhe item a item:** está nos anexos (fim deste arquivo), fora do git, porque contêm trechos
  de prova de terceiros.

---

## Parte 1 — Diagnóstico geral

### Situação atual

| O quê | Quanto |
|---|---|
| Questões reais | 10.448: 349 do alvo (PRF 2013, 2019 e 2021), ~3.000 complementares do Cebraspe (2.158 de C/E) e ~7.000 de outras bancas, que treinam e não medem |
| Geradas por IA | 8.638: 7.234 C/E, todas com explicação, pegadinha e "como ficaria certo" no Errado; 1.404 de múltipla escolha herdadas |
| Material | 272 fichas, 2.533 explicações, 1.006 verbetes de glossário, 45 macetes e a árvore do edital com 774 nós |
| Plano | 16 semanas, de 30/11/2026 a 20/03/2027, com diagnóstico em 05/12 |
| Uso real | começa amanhã: o histórico foi zerado em 29/11 |
| Código | ~61 mil linhas de Python e 176 arquivos de teste (3.813 testes na suíte de 28/11) |

### A notícia boa: o conteúdo é confiável

Para um sistema montado por IA em poucos dias, a base é sólida, e isso foi medido, não presumido:

- os **349 gabaritos do alvo batem com os definitivos**, inclusive as 24 anulações;
- **2.011 itens C/E do complementar** foram comparados com o gabarito definitivo, e nenhum diverge;
- **0 gabarito errado** em 103 questões geradas sorteadas e conferidas na lei ou na conta;
- **0 artigo inexistente** em 3.266 citações das geradas;
- os **799 trechos de lei** das explicações existem palavra por palavra em `leis/`;
- a **incidência do alvo**, recontada à mão em 9 nós, bate;
- a **nota líquida**, simulada item a item, bate com a conta à mão.

### Qualidade da arquitetura

- **Preservar:**
  - as métricas centralizadas em `servico/metricas.py`;
  - a procedência em todo dado;
  - a separação alvo, complementar e fora;
  - as migrações versionadas, com cópia e desfazer;
  - a identidade da questão pela chave (enunciado + alternativas);
  - os templates com autoescape e sem `|safe`;
  - a separação entre função pura e serviço com banco.
- **Questionar:**
  1. **A herança de três sistemas** (PP, PMSC e PRF): cerca de 6.300 linhas de radar de concursos
     de SC sem uso, nomes da PP no que serve à PRF (`fepese_no_radar`, `/fepese/treinar`) e um
     `servico/__init__.py` de 1.150 linhas que reexporta funções privadas.
  2. **A chave da questão não existe no banco:** é recalculada a cada tela. Isso causa a lentidão
     e deixa classificações órfãs.
  3. **Os dados insubstituíveis vivem só neste disco** (Parte 2, P-01).
  4. **Os testes protegem a config da Polícia Penal, não a da PRF.**
  5. **Módulos enormes para quem está aprendendo Python:** `cli.py` com 4.519 linhas, `web/app.py`
     com 3.198 e `servico/manual.py` com 2.754.

### Qualidade das funcionalidades

- **Feedback corretivo: o ponto mais forte do Radar.** A correção vem na hora, com o trecho da
  lei, a pegadinha e o "como ficaria certo".
- **A medida:** a fórmula está certa. O que está errado é **o que entra nela** (múltipla escolha,
  itens com a resposta à vista, gabarito dado pela IA, repetições) e **com o que ela é comparada**
  (uma meta em outra unidade).
- **A pedagogia:** o plano segue a evidência no papel (testar-se, espaçar, intercalar). A execução
  tem furos:
  - a revisão é por tema e para no D+30;
  - a noite repete a manhã;
  - o Português de todo dia não tem botão;
  - o branco e o chute não voltam;
  - o plano acaba em 20/03/2027, antes da prova provável.
- **O uso:** a Hoje está sobrecarregada (3.417 palavras e 30 botões com tudo recolhido; 9.710
  palavras em 25/01) e lenta (2 a 4 s; 7 s no dia 20/03).

### Principais riscos, em ordem

1. **Perder o banco de questões na troca de notebook:** ele não está no git e não tem backup.
2. **O diagnóstico de 05/12, a única linha de base do plano, sai contaminado:**
   - a revisão consome as questões reservadas para ele;
   - 88 itens ativos mostram a resposta no enunciado;
   - o estoque que mede tem múltipla escolha e itens com gabarito dado pela IA.
3. **Números que orientam o estudo enganam:**
   - meta em certos comparada com nota líquida;
   - múltipla escolha de outras bancas somada ao acerto;
   - reais e IA somadas no relatório;
   - a repetição da noite e o refazer inflam o domínio.
4. **O treino da IA é "chutável" pelo tamanho do item:** infla a nota da IA e ensina uma heurística
   que não vale na prova.
5. **O plano termina em 20/03/2027 e ninguém vigia o edital,** embora a tela diga que "o robô
   coleta todo dia".

### Pontos positivos a preservar

- As regras inegociáveis do CLAUDE.md estão no código, não só no papel:
  - a gerada nunca entra no acumulado, no desempenho nem na incidência;
  - o chute fica fora do acumulado e conta na nota;
  - o branco vale 0 e não vira erro;
  - a anulada nunca é servida.
- O feedback, com trecho de lei, pegadinha e "como ficaria certo".
- Os selos de procedência (🟢🔵🟡🟣) e a nota líquida com o bruto ao lado.
- A regra do chute, com margem, e o "vou no chute" marcado antes da letra.
- As telas vazias dizem o que fazer.
- O cuidado com lei vigente: as geradas acompanham até leis de 2025 e 2026 (15.397/2026,
  15.384/2026, 15.272/2025 e 15.153/2025 no CTB) e citam as resoluções do CONTRAN atuais, não as
  revogadas.
- O `docs/edital.md` confere com o PDF de 2021 nos itens 8.1, 8.2, 9.1, 9.12.2, 9.12.4, 10.1,
  10.6.1, 10.6.4, 17.1 e 18.1.

---

## Parte 2 — Problemas encontrados

Já documentados no `docs/estado.md` e **reconferidos** nesta auditoria:

- **14205:** era "suspeito"; agora está **confirmado**.
- **24067:** o gabarito E está certo. O problema real é a justificativa visível, em P-03.
- **2021-q112 (id 22342):** o inciso é o V; **confirmado**.
- **2021-q62 (id 22292):** **pode voltar** ao treino.

### Críticos

#### P-01 · O banco de questões não sobrevive à troca de notebook — **crítica** · CONFIRMADO (reconferido)

- **Onde:**
  - `.gitignore`;
  - `docs/estado.md` ("O Gabriel dispensou o backup em 27/11: vai trocar de note e está tudo no
    git");
  - `cli.py:3013`.
- **Problema:** ficam **fora do git e sem backup:**
  - `data/radar.db` (55 MB, as 10.448 questões, as classificações e as respostas);
  - os PDFs e scripts de `PRF/` (317 MB; 39 arquivos nem estão no `.gitignore`);
  - `fontes/` (86 MB, inclusive a cópia intocada do banco da PMSC);
  - `leis/` (15 MB);
  - `data/provas/` (50 MB);
  - `data/preparacao_fisica.json` (o TAF);
  - `data/propostas_da_prf.json`;
  - as fixtures locais dos testes.

  O histórico de treino tem espelho no git (`data/simulados.json`, pelo `radar sincronizar`), mas
  aponta para questões que **só existem no banco**: sem ele, o espelho não serve. O banco não se
  reconstrói pelo git, porque as questões saem dos PDFs e de `fontes/`.
- **Consequência:** um clone no notebook novo abre sem questões, sem histórico do TAF e sem leis.
  As semanas de leitura de PDF e de classificação se perdem.
- **Solução:**
  1. Antes da troca: copiar `data/`, `PRF/`, `fontes/`, `leis/` e `tests/fixtures/` (as locais)
     para um disco externo ou uma nuvem **privada**.
  2. Documentar no `docs/estado.md` a lista do que não está no git.
  3. Corrigir a frase "está tudo no git".
  4. Um comando `radar backup` que gera um .zip datado com essa lista, fora do git.
- **Recomendação:** fazer **já**, antes de começar a acumular respostas em 30/11.

#### P-02 · A revisão consome as questões reservadas para o diagnóstico e o fechamento — **crítica** · CONFIRMADO (reconferido)

- **Onde:** `servico/espacada.py:85-99`. A consulta das candidatas não usa
  `composicao.reserva_das_que_medem`, ao contrário de `simulado_avulso.py:102,106,136,139,237`.
- **Problema:** a rodada de revisão escolhe questões reais do nó sem excluir as reservadas.
  - Na simulação, a revisão de 01/12 trouxe as questões 22314, 24392 e 24399, reservadas para
    20/03, 05/12 e 20/03.
  - Na mesma linha: a ficha cita a resposta de questões reservadas (P-22).
- **Consequência:** o diagnóstico de 05/12 e o fechamento de 20/03 são a **única comparação
  antes/depois** do plano. Questão vista antes vira lembrança, não medida, e a contaminação não se
  desfaz. A revisão começa no D+1 do primeiro estudo, ou seja, **01/12**.
- **Solução:** aplicar a mesma exclusão da reserva na `espacada.py`. Um teste com uma questão
  reservada no nó vencido.
- **Recomendação:** corrigir **antes de 01/12**.

### Altos

#### P-03 · A justificativa da banca aparece dentro do enunciado (105 itens) — **alta** · CONFIRMADO (reconferido)

- **Onde:**
  - cadernos DPDF 2019, PCDF 2019 Escrivão e PCDF 2020 Agente;
  - o leitor em `questoes_cebraspe.py:37`;
  - a tela em `web/app.py:156`.
- **Problema:**
  - 105 itens do complementar (11 deles anulados) trazem "JUSTIFICATIVA - CERTO/ERRADO" no texto,
    muitas vezes a do item anterior, e o cabeçalho "Matriz_CE".
  - Em 5 deles a justificativa visível **contradiz** o gabarito: 22673, 24067, 24069, 24076 e
    24077.
  - 88 estão ativos no botão CEBRASPE, no simulado e na nota líquida.
- **Consequência:** a medida é inflada pelos itens com a resposta à vista. Nos 5 contraditórios, a
  tela ensina o contrário do gabarito.
- **Solução:**
  1. Já: tirar os 105 da medida e do treino, com aviso.
  2. Depois: cortar no leitor o padrão `JUSTIFICATIVA - (CERTO|ERRADO)` e o cabeçalho, e reler os
     três cadernos.
- **Recomendação:** antes de 05/12.

#### P-04 · O estoque das rodadas que medem tem múltipla escolha e gabarito dado pela IA — **alta** · CONFIRMADO (reconferido no código)

- **Onde:**
  - `servico/composicao.py:255-290`: `_estoque` filtra alvo/complementar, gabarito e anulada, mas
    não o formato C/E nem o `QUE_MEDE`;
  - `complementar.provas_aceitas()` aceita provas do Qconcursos.
- **Problema:** dos 2.093 itens do estoque:
  - 101 são de **múltipla escolha** do Cebraspe vindas do Qconcursos (Juiz, Promotor, Procurador,
    Delegado);
  - 39 têm **gabarito dado pela própria IA**, "pelo conhecimento" ou "pela lei", sem link.

  A PRF-81 afirma que "só o C/E foi aceito".
- **Consequência:** entram no diagnóstico, no fechamento e nos dois simulados. A medida que compara
  os ciclos deixa de ser o formato da prova, e parte dela tem gabarito não oficial (contra o
  espírito das regras 1 e 2).
- **Solução:** filtrar `e_certo_errado` e `QUE_MEDE` no `_estoque`, rever a aceitação das provas do
  Qconcursos e testar com um item de múltipla escolha aceito.
- **Recomendação:** antes de 05/12.

#### P-05 · Meu rendimento compara nota líquida com uma meta contada em certos — **alta** · CONFIRMADO (reconferido)

- **Onde:**
  - `servico/rendimento.py:40-63`: a `medida` é a nota líquida em %, e a `meta_em_porcentagem` sai
    de `meta`;
  - `PRF/config/cronograma.yml:30-33`: a meta é "itens × mediana de **certos** de 2019".
- **Problema:** as unidades são diferentes.
  - Simulando Trânsito com 27 certos e 3 errados em 30 (exatamente a meta de 27 certos), a tela dá
    nota 80% contra meta 90%.
  - Com a mediana de nota líquida dos 1.500 primeiros de 2021, por bloco, o Bloco I ficaria em 56%
    contra meta 74% (vermelho) e o Bloco III em 74% contra 86–87% (amarelo).
- **Consequência:** quem está **na mediana dos aprovados** vê "longe da meta" e muda a prioridade
  sem motivo.
- **Solução:** comparar unidades iguais. Ou meta em nota líquida por bloco (dado de 2021,
  `data/aprovados_prf.json`), ou medida em certos/itens. A manchete da Hoje ("Meta: 96 acertos")
  deveria trazer a nota líquida (83), que já está no `cronograma.yml:40-43`.

#### P-06 · Múltipla escolha de outras bancas entra no acerto que orienta o estudo — **alta** · CONFIRMADO

- **Onde:**
  - `metricas.py:649-680` (`acumulado_por`) e `:1369` (`rendimento_por_materia`);
  - `desempenho_por_conteudo.py:339-360`;
  - `outras_bancas.py:18-21`.
- **Problema:** na simulação:
  - o acumulado ficou em 31 de 36, com 3 de múltipla escolha dentro;
  - Português, só com FEPESE, aparece como "50% em 2 (0 Cebraspe, 2 de outras bancas)" e é a
    medida da cor;
  - no Simulado real, "Reais: 51 de 70" são 39 de C/E mais 12 de múltipla escolha.

  O CLAUDE.md diz que "o número dela aparece separado"; quem permite a soma é a decisão 166,
  herdada da PMSC.
- **Consequência:** o estado do assunto, o "Estude primeiro" e a prioridade podem ser puxados por
  FEPESE e AOCP.
- **Solução:** um contador próprio para a múltipla escolha, mostrado ao lado e fora do estado e da
  prioridade. Registrar em `decisoes.md` que a 166 não vale na PRF.

#### P-07 · O relatório da rodada soma questões reais e da IA — **alta** · CONFIRMADO

- **Onde:** `metricas.py:1434-1486` (`resumo_do_simulado` aplica `placar` a todas as respostas) e
  `relatorio.html`.
- **Problema:** no Simulado com 120 itens, 44 deles da IA:
  - "média desta rodada (67% em 120)" soma 51 acertos reais e 29 da IA, com os brancos no
    denominador;
  - "Dos N acertos…" também soma;
  - o cartão inteiro leva o selo 🟣.
- **Consequência:** viola a regra 1 ("os dois acertos nunca são somados") na própria tela.
- **Solução:** a média só das reais de C/E (nota líquida), e a nota da IA em linha separada.

#### P-08 · A noite repete as questões da manhã e infla o rendimento — **alta** · CONFIRMADO

- **Onde:** `servico/fepese_no_radar.py:182-191` e `servico/rendimento.py`.
- **Problema:**
  - Quando o tema tem pouca questão real, a "Aprendizagem" da noite serve as mesmas da manhã: na
    simulação, as 5 da noite foram as 5 da manhã.
  - Em **97 de 178 temas-dia** (54%) as reais livres não cobrem fixação e Aprendizagem; a mediana
    é 12 por tema.
  - Resultado na simulação: Meu rendimento dizia "5 em 5 (100%)", a tela Certo/Errado "5 em 10
    (50%)" e Meus erros "Nenhum erro".
- **Consequência:**
  - acertar a mesma questão horas depois vira "domínio";
  - o erro da manhã sai do caderno sem espaçamento;
  - duas telas dão números diferentes.
- **Solução:**
  1. Completar a noite com C/E da IA nunca feito do mesmo tema.
  2. Medir o domínio pela **primeira** tentativa.
  3. Marcar "repetida" no resultado.

#### P-09 · O Português de todo dia não tem botão de treino — **alta** · CONFIRMADO

- **Onde:** `hoje.html:1392` e `:1741`; `PRF/config/cronograma.yml:236-243`.
- **Problema:** a faixa tem 0 formulários e diz "Não há como gerar questão deste tema". O
  `materia_inteira` não está ligado ao nó da matéria.
- **Consequência:** cerca de 800 itens intercalados de Português do plano (15% da objetiva e base
  da discursiva) não acontecem no Radar.
- **Solução:** ligar a faixa ao nó da matéria inteira (reais de Português do Cebraspe + C/E da IA).
  Complexidade baixa.

#### P-10 · A revisão espaçada é por tema, avança com um acerto, trava sem questão e acaba no D+30 — **alta** · CONFIRMADO (reconferido)

- **Onde:**
  - `servico/estudo.py:463-489` (`_etapa_e_vencimento`: depois do D+30 o vencimento é `None`);
  - `:534` (qualquer acerto no nó conta como revisão);
  - `servico/espacada.py:107-111` (sem questão real nova, a rodada é `None`);
  - `web/app.py:2273-2282` (o botão volta para a Hoje sem aviso).
- **Problema:**
  - **Um** acerto qualquer no nó avança a etapa. Errar de novo não reinicia.
  - Depois do D+30 o tema **nunca mais volta por prazo**; só volta se o desempenho cair.
  - Quando as reais do nó acabam, a revisão não acontece: na simulação, dois nós vencidos em 07/12
    continuavam vencidos em 01/06/2027.
  - Rodam dois sistemas de espaçamento em paralelo: as faixas R+7 e R+30 do plano e a fila 1-7-30
    do cartão.
- **Consequência:** o que se aprende em dezembro não tem revisão programada depois de janeiro, e a
  prova deve ser no fim de 2027 ou depois. O esquecimento fica sem controle justamente no
  intervalo longo.
- **Solução:** revisão por **item** (O-02), com intervalos que crescem e não terminam, o erro
  voltando ao começo e C/E da IA quando as reais acabarem. Um sistema só.

#### P-11 · O plano termina em 20/03/2027 — **alta** · CONFIRMADO

- **Onde:** a tela Hoje renderizada em 22/03 e 27/03.
- **Problema:**
  - A Hoje mostra "O PRF terminou… Ciclo 3 entra quando o cronograma for atualizado".
  - Os temas de redação marcados até 08/2027 não aparecem.
  - Não há modo contínuo nem modo reta final.
- **Consequência:** sem edital, o estudo perde o roteiro diário depois de 16 semanas, quando o
  pré-edital pode durar um ano ou mais.
- **Solução:** O-04 (modo contínuo gerado pelos dados) e o modo reta final, que se liga ao cadastrar
  a data da prova.

#### P-12 · O tamanho do item gerado entrega o gabarito — **alta** · CONFIRMADO (reconferido)

- **Onde:** os dados de `questoes_geradas` e o pedido à IA (`gerador.py` e `servico/manual.py`).
- **Problema:** dentro do mesmo assunto, responder "Certo" quando o item é mais comprido que a
  mediana acerta **57–60%** nas geradas (57,3% pelo meu cálculo por assunto, 59,5% pela frente 1
  por conteúdo) e **47–49% nas reais** do Cebraspe.

  | Matéria | Acerto da regra "mais comprido = Certo" |
  |---|---|
  | Informática | 69,2% |
  | Processo Penal | 64,6% |
  | Trânsito | 59,8% |

  Palavras absolutas também pesam:
  - "Errado quando há palavra absoluta" acerta 55,1% nas geradas e 50,3% nas reais;
  - "apenas" é Errado em 75% das geradas e 67% das reais.
- **Consequência:**
  - a nota do treino de IA sobe por pista, não por saber;
  - o cérebro aprende uma heurística que **não vale** na prova: nas reais, o Errado é até um pouco
    mais longo.
- **Solução:**
  1. Medir esse "índice de chute" a cada importação e recusar o lote acima de um limite.
  2. Pedir Certo e Errado do mesmo tamanho, e Certos com "somente/apenas" verdadeiros.
  3. Mostrar o índice por assunto (O-06).

#### P-13 · Gabarito errado em questões reais de múltipla escolha — **alta** · CONFIRMADO em 2, PROVÁVEL em 1 (reconferido)

- **Onde:** ids 14076, 14205 e 14086. São múltipla escolha "CESPE / CEBRASPE" vindas do
  Qconcursos, complementar, sem link de gabarito, que treinam em Outras bancas.
- **Problema:**

  | Id | Pergunta | Gravado | Certo | Base |
  |---|---|---|---|---|
  | 14076 | excludente de ilicitude | "erro de proibição" (exclui a culpabilidade) | estado de necessidade | CP, art. 23, I |
  | 14205 | ato de ofício deixado de lado por amizade | concussão | prevaricação | CP, art. 319, "sentimento pessoal" |
  | 14086 | crime unissubsistente | ameaça por carta | injúria verbal (provável) | só doutrina, sem texto de lei |

- **Consequência:** ensina a resposta errada com cara de oficial.
- **Solução:** corrigir com nota da fonte, ou tirar do treino. Conferir o resto das ~300 de
  múltipla escolha do Cebraspe vindas do Qconcursos, cujo gabarito não tem link.

#### P-14 · Um clone novo abre como o radar da Polícia Penal, sem aviso — **alta** · CONFIRMADO (reconferido)

- **Onde:** `.env.example` (sem `RADAR_CONFIG_DIR`); `config.py:39-40` (o padrão é `config/` da
  raiz); `config/cronograma.yml`.
- **Problema:**
  - Sem a variável, o radar lê a config da PP/FEPESE: o cabeçalho do cronograma é o da Polícia
    Penal SC.
  - O `.env` atual aponta para `prf\config` em minúsculas. Funciona no Windows, quebra em sistema
    que diferencia maiúsculas.
- **Consequência:** no notebook novo, cronograma, alvo e banca saem errados sem nenhum erro na tela.
- **Solução:**
  1. A linha `RADAR_CONFIG_DIR` no `.env.example`, com caminho relativo e grafia `PRF`.
  2. O radar se recusa a subir quando o alvo carregado não é a PRF.
- **Recomendação:** junto com P-01.

### Médios

| ID | Problema e evidência | Onde | Consequência | Solução | Status |
|---|---|---|---|---|---|
| P-15 | **Três definições de "acerto bruto"**: `NotaLiquida.bruto` (certos/itens, com brancos), Meu rendimento (sem brancos e sem chutes) e "Por matéria" (com chutes, sem brancos). O mesmo Trânsito dá 85% e 88%; Meu desempenho diz "Em aprendizado 88%" e Meu rendimento, "vermelho 74%". A tela de resultado mostra "40%" no topo e "50% 2/4" na tabela. | `metricas.py`, `rendimento.py`, `relatorio.html` | Veredictos opostos sobre o mesmo dado | Uma definição só, em `metricas.py` | CONFIRMADO |
| P-16 | **Refazer logo depois de ver o gabarito infla o "o que sei hoje"**: vale a última resposta. Refazendo 2 vezes os 3 erros, Trânsito foi de 74% a 91% (verde). | `metricas.py:639` | Falsa sensação de domínio | O refazer conta como revisão; o estado só aceita resposta depois de um intervalo mínimo | CONFIRMADO |
| P-17 | **A mesma questão em vários cadernos conta várias vezes**: 165 grupos e 280 linhas a mais no complementar (o DETRAN/AL 2026 tem 8 cadernos). `/certo-errado` lista 1.955 itens para 1.708 distintos (Trânsito: 105 para 75). Um item contado certo numa cópia e errado na outra foi para Meus erros. | `certo_errado._todos`, métricas | Contagens infladas; "16 provas" que são 9 | Deduplicar pela chave em todas as contagens | CONFIRMADO |
| P-18 | **A prova de 2021 vira três** (os cadernos ESP e ING): "2021: 6 · 2021: — · 2021: —", com a legenda "fora do edital"; Língua Estrangeira "em 1 de 2 provas"; o gabarito de 2021 soma 128 itens. | `incidencia.py:713-745`, `certo_errado.py:208-256`, `ficha.html:72` | Leitura errada da incidência | Agrupar por aplicação (concurso + ano); o inglês fora do alvo | CONFIRMADO |
| P-19 | **O relatório do simulado não tem nota líquida por bloco nem os mínimos** (15/10/10/50, item 9.12.4): o "Por matéria" mostra só o bruto, com a múltipla escolha somada. | `relatorio.html`, `metricas.py` | Não mostra o risco de eliminação | Nota por bloco e alerta dos mínimos | CONFIRMADO |
| P-20 | **Meus erros aponta a ficha errada**: os erros do art. 96 e do art. 111 do CTB apontam para "CTB 1 (arts. 1º a 4º…)"; Interpretação aponta para Classes de palavras. | `meus_erros.py:76-90,118-121` | Revisa o texto errado | Escolher a ficha pelo nó do erro | CONFIRMADO |
| P-21 | **O branco e o chute errado não voltam**: ficam fora de Meus erros e da fila. | `simulado.py:801-818` | A regra "na dúvida, em branco" gera lacunas que somem | Incluir na revisão, sem contar no acerto | CONFIRMADO |
| P-22 | **A ficha conta a resposta de questão reservada**: "o item trocou a idade" (2021-q68, reservada para 05/12) e a 2019-q77. | `fichas.py:438-450` | O diagnóstico mede em parte a lembrança da ficha | Não citar questão reservada | CONFIRMADO |
| P-23 | **"O robô coleta todo dia às 06:00" é falso na PRF**: o `radar agendar` é proibido aqui e não há workflow no GitHub. | `acompanhando.html:144`, `automacao.py:60` | Ninguém vigia o edital, e a tela diz que sim | Corrigir o texto; mostrar na Hoje "última verificação: N dias" (O-10) | CONFIRMADO (reconferido) |
| P-24 | **Nenhum controle do conteúdo das geradas**: a importação confere forma, escopo e formato do artigo, nada contra o texto da lei; não há `conferida_em`/`por` na tabela. | `manual.py:2369-2466`, `gerador.py:436` | Taxa de erro presumida, não medida | Dupla leitura às cegas + amostra auditada por lote (O-06) | CONFIRMADO |
| P-25 | **Explicações erradas em geradas**: a **2321** diz que "todas as demais infrações entram no cômputo", mas o CTB, art. 259, § 4º, II (Lei 14.071/2020), exclui os arts. 221, 230 VII e XXI, 232, 233, 233-A, 240 e 241. A **7471** (cultivo para consumo, art. 28, § 1º) ignora o Tema 506 do STF (RE 635.659): o gabarito segue defensável, a explicação está incompleta. | `questoes_geradas` 2321, 7471 | Aprende uma regra absoluta errada | Corrigir as duas; no pedido de resolução, mandar o CTB junto ("se divergir, vale a lei") | CONFIRMADO (2321 reconferido) |
| P-26 | **Viés de letra na múltipla escolha gerada**: "a" em 47% (663/1.404), até 72% num lote; nada embaralha as alternativas. | dados; `src/` sem embaralhamento | Chutar "a" rende | Embaralhar ao mostrar, ou tirar do treino | CONFIRMADO |
| P-27 | **A identidade da gerada é só o enunciado**: `impressao` única feita do enunciado; 10 geradas têm a impressão de 61 reais diferentes. | `models.py:567`, `gerador.py:197`, `geradas.py:600` | Questão nova some como "repetida"; contraria a regra da CHAVE | Chave = enunciado + alternativas, por migração | CONFIRMADO |
| P-28 | **Geradas mais fáceis e menos variadas que a prova**: em Direito, 198 contra 357 caracteres de média; 20% contra 29% de situações hipotéticas; **0** dos 2.048 C/E de Direito sobre tese do STF/STJ (11% das reais de Direito citam STF, STJ ou súmula); `nivel` vazio em 7.234/7.234. | `questoes_geradas` | Treina pouco a leitura longa e nada de jurisprudência | Pedir proporção de situações e enunciados longos; lote de jurisprudência com fonte oficial (O-07); preencher o nível | CONFIRMADO (o nível reconferido) |
| P-29 | **A explicação de uma questão aparece em outra (67 casos)**: busca pela impressão do enunciado; o enunciado genérico da FEPESE se repete em 12 questões. | `servico/explicacoes.py:173-178`, `_explicacao.html` | Explicação que defende outra letra | Mostrar só se a letra bater com o gabarito, ou ligar pela chave | CONFIRMADO |
| P-30 | **Os macetes não vêm do Cebraspe**: dos 45, 25 são da FEPESE e 15 da AOCP; nenhum do Cebraspe. | `data/macetes.json`, menu | Pegadinhas de outra banca | Refazer a partir das reais do Cebraspe, ou rotular "outras bancas" | CONFIRMADO |
| P-31 | **Texto estragado pelo PDF**: 29 enunciados com glifos perdidos ("/g1859 /g3404 9,8 m/s/g2870", ex.: 24494) e ~29 com letras espaçadas (ex.: 24263). | leitores de PDF | Itens de Física e Raciocínio irrespondíveis | Reler os cadernos ou tirar do treino | CONFIRMADO |
| P-32 | **Fichas longas, quase todas não conferidas**: 7 de 272 conferidas; a de CONTRAN cargas tem 10.781 palavras para 50 min; a jurisprudência "por conferir" (15 fichas, `por_que_estes_nos`) não aparece na tela. | `data/fichas.json`, `ficha.html` | Muito texto de IA não conferido como fonte principal; leitura passiva | Ficha curta por padrão, o resto recolhido; o aviso junto da súmula citada | CONFIRMADO |
| P-33 | **O "Entendi?" nunca é posto ao lado do acerto**. | `desempenho.html:273-281` | A ilusão de domínio não é corrigida | Mostrar "disse que entendi" × acerto medido (O-03) | CONFIRMADO |
| P-34 | **A Hoje está sobrecarregada**: em 30/11, 3.417 palavras com tudo recolhido, 30 botões e 35 formulários; em 25/01, 9.710 palavras; 4 botões de treino por faixa, somando 27 itens para uma faixa de 15. | `/hoje` | Uma decisão a cada faixa; a próxima ação se perde | Modo foco: um botão principal por faixa (O-12) | CONFIRMADO |
| P-35 | **A Hoje é lenta**: 2 a 4 s, e 7 s com 5 MB em 20/03. `mesma_questao` roda 6.667 vezes por abertura (2,8 s); `provas_de_outras_bancas.yml` é lido 4 vezes por abertura, sem cache (1,7 s); o fechamento renderiza 160 resumos inteiros. | `outras_bancas.py:76-87,142`, `provas.py:464` | Atrito diário | Cache da `mesma_questao` e do YAML (`cache.do_arquivo`, `CSafeLoader`); resumo carregado só ao abrir | CONFIRMADO |
| P-36 | **JSON gravado sem escrita atômica**: 0 `os.replace` em `src/`. O `preparacao_fisica.json` cortado derruba `/taf` (500); o `simulados.json` cortado faz todo `encerrar` dar 500. O TAF grava sem trava. | `servico/preparacao_fisica.py:43,54`, `acervo.py:640` | Uma queda de energia corrompe a única cópia do TAF | Arquivo temporário + `os.replace`; leitura com `try` | CONFIRMADO |
| P-37 | **Os testes protegem a PP, não a PRF**: o `conftest.py:20` força a config da raiz; a varredura das telas testa a frase "FEPESE"; só 18 testes olham `PRF/config`. | `tests/conftest.py`, `test_varredura_das_telas.py` | 3.813 testes verdes dão falsa segurança | Um teste de fumaça que abre todo GET com a config da PRF e um banco mínimo | CONFIRMADO |
| P-38 | **Código morto e nomes herdados**: ~6.300 linhas do radar de SC; a tabela `concursos` vazia; `simulado_pmsc` roda em toda abertura da Hoje; o botão CEBRASPE mora em `fepese_no_radar`; o `pyproject` fala em "Grande Florianópolis". | `collectors/*`, `servico/__init__.py`, `pyproject.toml`, `app.py:1825` | Custo de manutenção para quem está aprendendo | Tirar o que é de SC e renomear o que serve à PRF (com aval, em etapa própria) | CONFIRMADO |
| P-39 | **O "por quê" do código fica inacessível**: 83 decisões da PP e 16 da PMSC são citadas em `src/` (442 citações), mas o texto está nos projetos que o CLAUDE.md proíbe abrir. | `src/` | Não dá para saber por que um trecho é como é | Copiar as decisões citadas para `fontes/decisoes_herdadas.md` (cópia feita por você) | CONFIRMADO |
| P-40 | **A chave não existe no banco**: é recalculada em Python a cada tela. Há 101 classificações órfãs, 314 chaves reais sem classificação e 2.138 linhas que repetem a chave de outra. | `classificacoes`, `questoes` | Lentidão; caderno relido deixa órfã sem aviso | Coluna `chave` indexada (migração) + conferência de órfãs na tela de Conferência | CONFIRMADO |

### Baixos

| ID | Problema e evidência | Onde | Solução | Status |
|---|---|---|---|---|
| P-41 | Gabarito não oficial passa a medir: o `so_treina` só exige link; 44 dos 103 itens com link usam gabarito extraoficial, preliminar ou de prova comentada. | `metricas.py:600-612` | Só mede com link para o definitivo oficial | CONFIRMADO |
| P-42 | "Falta 74 pontos" num bloco de 35 itens: são pontos percentuais, com 2 itens respondidos. | `aprovados.py:59-65`, `certo_errado_regra.html:84` | Dizer "pontos percentuais" e exigir amostra mínima | CONFIRMADO |
| P-43 | Docs e config desatualizados: `prioridade.md` ("duas provas", "o caderno de espanhol não está nele"); `prioridade.yml` e `amostra.yml` com comentários da PMSC; `estado.md` diz 638 nós (são 774) e 14 pendentes do alvo (são 41), e tem 31 linhas com uma de 3.065 caracteres (a regra é ≤ 30); o CLAUDE.md cita `config/taf.yml` (está em `PRF/config/`); "Estudar" abre o Simulado; o domingo cita o Anki desativado; `/foco` diz "325 questões" e "Rode radar provas". | `docs/`, `PRF/config/`, telas | Uma passada de limpeza | CONFIRMADO |
| P-44 | 693 questões do complementar (37 cadernos) sem `ano`; PCDF Escrivão gravado como 2019, aplicado em 2021. O aviso de lei mudada que vai por ano pode errar. | `questoes.ano`, `leis.py:205-207` | Ano da aplicação, tirado da URL ou do caderno | CONFIRMADO / PROVÁVEL |
| P-45 | PRF 2013 q116 (id 25725) com o texto do grupo seguinte colado. | `questoes` | Reler | CONFIRMADO |
| P-46 | Anulada depois de respondida continuaria no acerto (`acumulado_por` e `rendimento_por_materia` não filtram). Hoje não há caso. | `metricas.py` | Filtrar | PROVÁVEL |
| P-47 | 17 pegadinhas de geradas afirmam "a banca costuma…" sem dado (ex.: 5291, 5354, 5748): a recusa só vale para a explicação das reais. | `fichas.py:134`, `manual.py` | Recusa também nas geradas; reescrever as 17 | CONFIRMADO |
| P-48 | A suspeita da IA não é gravada (só sai no terminal); a rejeição não guarda o motivo e não tem desfazer. | `manual.py:1193`, `cli.py:1493`, `geradas.py:834-860` | Gravar `suspeita` e o motivo (as 8 categorias desta auditoria); permitir desfazer | CONFIRMADO |
| P-49 | Resolução sem "art." no nome passa sem conferir o artigo; cota de ~50 itens para fonte minúscula (Lei 5.970: 8 itens de 1 artigo; a 8183 é metadado de revogação); Geopolítica com 11 itens de conta de densidade (isso é Raciocínio) e cota fixa por assunto. | `manual.py:2349-2355`, `questoes_geradas` | Cota proporcional ao tamanho da norma e à incidência | CONFIRMADO |
| P-50 | 12 pares de geradas quase iguais (Jaccard ≥ 0,8; 5 entre assuntos diferentes) e a mesma pegadinha como "nova" (3235≈8564, 3321≈5820). | `questoes_geradas` | Detector de quase-duplicata na importação | CONFIRMADO |
| P-51 | 1.399 das 1.402 de múltipla escolha geradas não têm explicação: errar não ensina. | `questoes_geradas` | Explicar ou tirar do treino | CONFIRMADO |
| P-52 | 22342 (2021-q112): a classificação diz art. 3º, IV, da Lei 12.037; o texto põe o caso no V. 22292 (2021-q62) fora do treino sem necessidade: o gabarito E vale pela Res. 1.027/2026, art. 13, IV, e pelo CTB, art. 123, II. 11305: legalidade penal classificada em Constitucional. | `classificacoes` | Trocar para V; devolver a 22292 com aviso; mover a 11305 | CONFIRMADO / PROVÁVEL (11305) |
| P-53 | Os 146 avisos de lei mudada em `leis.yml` têm `conferida: false`; a 25691 está fora do treino sem aviso; resíduos da PP ("Lei de Execução Penal", "Administração Pública") no `leis.yml`. | `PRF/config/leis.yml` | Conferir e limpar | CONFIRMADO |
| P-54 | O servidor escuta em `0.0.0.0:8002` e há regra de firewall de entrada no perfil Public, com a rede atual como Public. Hoje o `acesso.py` segura (403 sem senha). | `automacao.py:48,352` | `subir` em 127.0.0.1 por padrão; regra só no perfil Private | CONFIRMADO |
| P-55 | POST sem conferir `Origin` (CSRF); `/geradas/{id}/errada` aceita `voltar=//site` (redirecionamento para fora, provado), quando a `_volta_interna` já existe (`app.py:269`). | `app.py:652,668,680,1412` | `_volta_interna` nas 4 rotas; middleware de `Origin` | CONFIRMADO (reconferido) |
| P-56 | Testes dependentes do Windows (regra 6): `"prf"/"config"` em minúsculas e `date.today()` em 7 arquivos. | `tests/test_acompanhamentos.py:1041` e outros | `"PRF"` e data fixa | CONFIRMADO |
| P-57 | `ALTER TABLE ADD COLUMN` roda no início, fora do `migracoes.py` (sem cópia antes). | `db.py:105` | Documentar a exceção ou levar para as migrações | CONFIRMADO |
| P-58 | `data/copias/` com 25 cópias, 1,6 GB em 5 dias, no mesmo disco; `.git` com 224 MiB em objetos soltos (os JSON de 15 e 6,4 MB entram inteiros a cada commit). | `data/copias`, `.git` | Retenção das cópias; `git gc` | CONFIRMADO |
| P-59 | Erros silenciosos: apagar ou rejeitar um id inexistente responde "apagado"; `/hoje?data=lixo` mostra hoje sem aviso; `/simulado/abc` devolve JSON cru (422). | rotas | Recado claro | CONFIRMADO |
| P-60 | A nota do CTB sobre o art. 256 aparece em toda explicação de Trânsito (até em bicicleta da Res. 349); a página de Macetes mostra contagem de palavras inútil e link para "(0)". | `_explicacao.html:46`, `/macetes` | Mostrar só quando o item cita o artigo; tirar a contagem | CONFIRMADO |
| P-61 | Variações geradas quase iguais à prova original no JSON rastreado do repositório público: 11 de 800 pares com semelhança ≥ 0,9 (regra 5). | `data/questoes_geradas.json` | Reescrever ou tirar do JSON rastreado | PROVÁVEL |
| P-62 | ID do modelo da API (`claude-sonnet-5`) e avisos de segurança em starlette 0.41.3, Jinja2 3.1.5 e requests 2.32.3 (de memória). | `gerador.py:66`, `pyproject.toml` | `pip-audit` e conferir o ID | PENDENTE |

---

## Parte 3 — Validação das questões e dos dados

### Questões geradas por IA: conferência manual

As amostras foram **aleatórias e estratificadas**, com semente fixa (2911 e 2912), e reproduzíveis.
A busca dirigida, escolhida a dedo nos temas mais traiçoeiros, fica fora das taxas.

| Grupo | n | Fonte da conferência | OK | Problemas |
|---|---|---|---|---|
| C/E de Trânsito (CTB 26, CONTRAN 10, MBFT 3, Lei 5.970 1) | 40 | CTB vigente local (até a Lei 15.153/2025), resoluções em `leis/contran/` | 39 | 1 de justificativa (2321); 1 leve repetição (7781) |
| C/E de Direito | 30 | CF, CP, CPP, leis especiais em `leis/` | 30 no gabarito | 4 fáceis demais; 2 repetem a pegadinha de outro item |
| C/E das outras matérias | 25 | contas de Raciocínio e Física refeitas; norma-padrão; conceitos de Informática | 25 no gabarito | 4 fáceis demais |
| Múltipla escolha herdada | 8 | lei e doutrina | 8 (uma correta cada) | 3 fáceis demais; 8 sem explicação |
| Busca dirigida (fora da taxa) | 22 | lei + STF (Tema 506) | 22 no gabarito | 1 de justificativa (7471) |

**Nas 8 categorias pedidas** (103 sorteadas + 22 dirigidas):

| Categoria | Casos | Detalhe |
|---|---|---|
| 1. Erro no gabarito | **0** em 103 | limite superior de ~3% com 95% de confiança; ~9% olhando só Trânsito (n = 40) |
| 2. Erro na justificativa | **2** | 2321, sorteada; 7471, dirigida |
| 3. Erro jurídico ou conceitual | **0** | |
| 4. Referência inexistente ou incorreta | **0** | e 0 nas 3.266 citações checadas automaticamente |
| 5. Ambígua | **0** | |
| 6. Fora do conteúdo programático | **0** | `fora_do_edital = 0` |
| 7. Repetitiva | **3** na amostra | e 12 pares no banco inteiro |
| 8. Baixa qualidade | **11** | fácil demais, genérica ou "decoreba de número" |
| Pendente | **0** na amostra | ressalvas: 6259 e 6306 dependem da Cartilha CERT.br, que não está em `leis/`; 5527, 5466 e 9308 são doutrina sem texto normativo |

**Conclusão:** o gabarito das geradas é confiável, com erro raro na amostra. O problema delas é
outro:
- **previsibilidade:** a pista de tamanho, em P-12;
- **ser mais fáceis e curtas que a prova** (P-28);
- **não ter jurisprudência** (P-28);
- **não ter nenhuma conferência registrada** (P-24).

### Questões geradas por IA: checagens automáticas (8.638)

| Checagem | Resultado |
|---|---|
| Certo × Errado | 50,9% de Certo (3.680 contra 3.554); por matéria, de 49% a 52,5%. Reais do Cebraspe: 48,4% |
| Pista de tamanho | 57–60% de acerto com "mais comprido = Certo" (reais: 47–49%). **Problema (P-12)** |
| Palavra absoluta | 55,1% de acerto com "absoluta = Errado" (reais: 50,3%). Leve |
| Múltipla escolha | "a" em 47% (até 72% num lote). **Problema (P-26)** |
| Duplicatas | 0 exatas; 12 pares quase iguais (6 de propósito, "gêmeos" C/E); nenhuma cópia de real (uma parecida com item da PRF: 7758 com 24384) |
| Artigos citados | 0 inexistentes em 964 citações do CTB e 2.302 de outras leis com cópia local |
| Explicação × gabarito | coerentes em 7.234 de 7.234; "como ficaria certo" só e sempre no Errado |
| Procedência (regra 2) | todas com data; 571 sem o nome do modelo ("Claude Code, importado manualmente, em 28/09 e 03/10") |
| Nível | vazio em 7.234 de 7.234 C/E |
| Conferência humana | nenhuma registrada (a tabela não tem o campo) |

### Banco real e material

| O quê | Alcance | Fonte | Resultado | Pendentes |
|---|---|---|---|---|
| Gabaritos do alvo | **349 de 349** | definitivos em PDF de 2013, 2019 e 2021 (prova, ESP, ING) | todos batem, inclusive as 24 anulações | 0 |
| C/E do complementar | 2.011 de 2.158 (automático) + 15 à mão | definitivos locais | 0 divergência | 147 sem gabarito único local |
| Lei que mudou depois da prova | 62 itens de até 2019 sem aviso (35 de Trânsito, 27 de Direito) | texto vigente | só 1 mudou (25691), que já está fora do treino; os 3 de bicicleta seguem valendo (Res. 955/2022 e 882/2021) | — |
| Classificação | 30 | edital 2021 | 29 certos, 1 discutível (11305) | **nenhuma conferida pelo Gabriel** |
| Explicações das reais | 799 trechos (automático) + 15 à mão | `leis/` + gabarito | 799/799 literais; 15/15 corretas | 67 ligadas à questão errada (P-29) |
| Fichas | 8 fichas, ~70 afirmações | `leis/` | 0 erro | jurisprudência sem texto oficial local; 265 de 272 não conferidas |
| Glossário / macetes | 15 / 8 | conhecimento + lei | 15/15 e 8/8 corretos | os macetes são de outras bancas (P-30) |
| Múltipla escolha do Cebraspe via Qconcursos | dirigida | CP | **2 gabaritos errados confirmados e 1 provável** (P-13) | as ~300 restantes, sem link de gabarito |
| Itens com a justificativa visível | todos | SQL | 105 (88 ativos) (P-03) | — |
| Integridade | todo o banco | SQL | nenhuma classificação para nó inexistente; nenhuma questão repetida com gabaritos divergentes; as três grafias de banca são normalizadas | 101 órfãs, 314 sem classificação (P-40) |

### Estatísticas

| O quê | Verificação | Resultado |
|---|---|---|
| Nota líquida | simulação com acerto, erro, branco, chute, anulada, gerada e múltipla escolha | **exata** (1 em 6, 24 em 30, 25 em 36 bateram à mão) |
| Geradas fora da medida | simulação | **correto** no acumulado, no desempenho e na incidência; **violado** no relatório da rodada (P-07) |
| Outras bancas separadas | simulação | **violado** no acumulado, no rendimento e no Simulado real (P-06) |
| Anuladas | SQL + código | nunca servidas e fora da incidência; risco teórico no acumulado (P-46) |
| Incidência | 9 nós recontados à mão | **bate**; denominador por matéria, n ao lado, complementar em linha separada |
| Denominadores | código + simulação | três definições de bruto (P-15); meta em outra unidade (P-05) |
| Amostra pequena | `amostra.yml` + telas | "pouca amostra" existe na cor; "falta 74 pontos" com 2 itens (P-42) |
| Procedência dos números | telas | selos e n presentes na maioria; o relatório da rodada carimba 🟣 no cartão misto (P-07) |

**Sobre a incidência** (diferença entre dado e estimativa):
- **Dado oficial:** é a contagem de 3 provas da PRF (2013, 2019 e 2021), mais o complementar com
  peso 0,25 (`prioridade.yml`).
- **Estimativa:** usar essa contagem como "chance de cair". Três aplicações, com editais e blocos
  diferentes (2019 tinha 50/40/30), são **amostra pequena por assunto**.
- O Radar mostra n e procedência. O que falta é dizer, na tela de prioridade, que a ordem é
  **histórica** e não previsão. Hoje isso está só nos docs.

---

## Parte 4 — Oportunidades de melhoria

Evidência:
- **forte:** meta-análises ou vários experimentos replicados;
- **moderada:** poucos estudos, ou de outro contexto;
- **hipótese:** ideia de UX ou de planejamento, não testada.

Complexidade para quem está aprendendo Python: baixa, média ou alta.

### O-01 · Medida limpa e um painel de prontidão honesto — prioridade 1 · média · evidência: aritmética, não pedagogia

- **Problema:** P-02 a P-08, P-15 a P-19 e P-41. Hoje não existe **um** número em que se possa
  confiar para "como estou para a prova".
- **Como funcionaria:**
  - um "Prontidão PRF" por bloco, calculado **só** com:
    - reais de C/E do Cebraspe;
    - na **primeira** tentativa;
    - sem repetição do mesmo dia;
    - deduplicadas pela chave;
  - mostrando:
    - a nota líquida estimada por bloco, com intervalo e n;
    - os mínimos eliminatórios (15/10/10/50);
    - o corte da ampla de 2021 para ter a discursiva corrigida (73 pontos de nota líquida na
      objetiva, `data/aprovados_prf.json`), rotulado como **referência histórica**, não meta
      garantida.
  - O resto (IA, múltipla escolha, refazer) aparece ao lado, nunca somado.
- **Benefício:** toda decisão de prioridade passa a se apoiar num número correto.

### O-02 · Revisão espaçada por item, unificada e sem fim — prioridade 1 · média · evidência forte

Base: Cepeda et al. 2006 e 2008; Dunlosky et al. 2013 (o `docs/metodo.md` já cita e conferiu).

- **Problema:** P-10 e P-21. Revisão por tema, que avança com um acerto, termina no D+30 e ignora o
  branco e o chute.
- **Como funcionaria:**
  - cada item real ou gerado que eu errar, deixar em branco ou chutar entra numa fila **por item**;
  - os intervalos crescem: 1, 3, 7, 21, 60 e 120 dias;
  - acertar sobe uma etapa; errar volta ao começo;
  - sai do histórico de respostas, sem tabela nova: a etapa se calcula pelas respostas;
  - quando o item já foi visto demais, entra um **irmão** (C/E da IA do mesmo dispositivo);
  - substitui a fila 1-7-30 por nó. As faixas R+7 e R+30 passam a servir desta fila.
- **Benefício:** o que foi aprendido em dezembro continua voltando em 2027, que é exatamente o
  intervalo longo em que o esquecimento acontece.

### O-03 · Calibração de confiança e limiar pessoal de branco — prioridade 1 · baixa a média

Evidência: a regra de decisão é aritmética; a calibração tem evidência **moderada** (literatura de
metacognição).

- **Problema:**
  - no Cebraspe, responder vale a pena quando a chance de acertar passa de 50%, porque o erro tira
    um acerto;
  - o Radar tem o "vou no chute", mas não mede **se o seu "acho que sei" acerta mais de 50%**;
  - o "Entendi?" não é confrontado com o acerto (P-33).
- **Como funcionaria:**
  - antes da letra, três toques: "sei", "acho" e "chute" (estendendo o `chutou` que já existe);
  - a tela mostra o acerto por nível de confiança e por matéria;
  - **o seu limiar:** por exemplo, "em Física, o seu 'acho' acerta 46%: deixe em branco"; "em
    Trânsito, 71%: responda";
  - o "Entendi?" de cada faixa aparece ao lado do acerto medido do tema.
- **Benefício:** transforma o mesmo conhecimento em mais pontos líquidos. É a habilidade que mais
  distingue quem vai bem no Cebraspe, e o Radar já tem quase todos os dados.

### O-04 · Modo contínuo (Ciclo 3 gerado pelos dados) e modo reta final — prioridade 2 · média · evidência moderada

- **Problema:** P-11.
- **Como funcionaria:**
  - depois do plano, o mesmo `gerar_cronograma.py` monta semanas a partir de: revisões vencidas
    (O-02), nós fracos pela prontidão (O-01) × peso na prova, matérias negligenciadas (dias desde o
    último estudo), redação semanal e simulado de sábado;
  - ao cadastrar a data da prova, um **modo reta final**: mais simulados completos cronometrados,
    revisão só de erros e de itens de alta incidência, nenhum conteúdo novo nas últimas 2 semanas
    (esta última é **hipótese** de planejamento).
- **Benefício:** o Radar continua útil durante todo o pré-edital, que é o cenário real.

### O-05 · Treino de infrações do CTB gerado da própria lei, sem IA — prioridade 2 · média · evidência forte (recuperação + espaçamento)

- **Problema:**
  - Trânsito é 25% da objetiva e o primeiro desempate;
  - o Cebraspe cobra muito natureza, penalidade e medida administrativa das infrações (arts.
    161–255);
  - hoje esse "decoreba estruturado" depende de itens da IA, com cota igual por assunto e risco de
    erro.
- **Como funcionaria:**
  - um leitor extrai de `leis/ctb-...html`, para cada artigo de infração: a conduta, a natureza
    (leve/média/grave/gravíssima, multiplicador), a penalidade e a medida administrativa;
  - daí saem, **de forma determinística**:
    - cartões ("Art. 165: natureza? penalidade? medida?");
    - itens C/E que trocam um campo por outro de verdade (o gabarito vem do texto, não de modelo);
  - entram na revisão por item (O-02);
  - o mesmo serve para prazos e valores de outras leis.
- **Benefício:** zero alucinação, cobertura completa do capítulo que mais pesa. É o lugar certo
  para "flashcards": onde o conteúdo é mesmo memorização.

### O-06 · Controle de qualidade das geradas — prioridade 2 · média · evidência: boa prática de dados

- **Problema:** P-12, P-24, P-26, P-27, P-47, P-48, P-50.
- **Como funcionaria:**
  1. **Na importação:**
     - o "índice de chute" (tamanho e palavras absolutas comparados às reais do mesmo assunto);
     - a detecção de quase-duplicata (≥ 0,8);
     - a chave = enunciado + alternativas;
     - as alternativas de múltipla escolha embaralhadas.
  2. **Segunda leitura às cegas:** outro agente ou modelo responde sem ver o gabarito; só entra se
     concordar. Grava `conferida_em` e `conferida_por`.
  3. **Rejeição com motivo**, nas 8 categorias desta auditoria, com desfazer.
  4. **Painel de defeitos** por lote e assunto, com uma amostra de 5% conferida por lote: a taxa de
     erro passa de presumida a medida.
- **Benefício:** as 7.234 geradas são o grosso do treino quando as reais acabam (em 54% dos
  temas-dia elas já não bastam). Elas precisam treinar o que a prova cobra, não pistas.

### O-07 · Jurisprudência com fonte oficial — prioridade 2 · média · evidência: necessidade do conteúdo (11% das reais de Direito)

- **Como funcionaria:**
  - uma pasta `leis/jurisprudencia/` com a página oficial de cada tese salva **por você** (STF,
    STJ; súmulas vinculantes, temas de repercussão geral, recursos repetitivos), com link e data;
  - geradas "segundo o STF…" só a partir desse texto (regra 2), com o tipo "jurisprudência";
  - as fichas passam a citar a tese com selo de conferida.
  - Começar pelos temas que tocam a PRF: Tema 506 (drogas), busca veicular e pessoal, abordagem,
    prisão em flagrante, abuso de autoridade, uso de algemas (SV 11).
- **Benefício:** cobre um buraco real, e sem "memória" da IA.

### O-08 · Treino de pares que se confundem — prioridade 2 · média · evidência moderada

Base: intercalação para discriminar categorias (Rohrer & Taylor 2007; Kornell & Bjork 2008).

- **Problema:** o erro típico do C/E é trocar conceitos vizinhos. Exemplos:
  - concussão × corrupção passiva × prevaricação;
  - suspensão × cassação;
  - retenção × remoção × apreensão;
  - infração × crime de trânsito;
  - prazos da 9.784.
- **Como funcionaria:**
  - rodadas curtas que misturam **só** itens de um par ou trio, sorteados;
  - as tabelas "Não confunda" das fichas viram a lista de pares;
  - o motivo de erro "Confundi" (já marcado num clique) alimenta a lista automaticamente.
- **Benefício:** ataca diretamente o padrão de erro do Cebraspe.

### O-09 · "Pense antes de ver" e pré-teste — prioridade 3 · baixa · evidência moderada

Base: autoexplicação e interrogação elaborativa (moderadas em Dunlosky 2013); efeito do pré-teste.

- **Como funcionaria:**
  - a explicação abre num clique, depois de uma pergunta "por quê?";
  - no erro, escrever a regra em uma linha (o caderno de erros já tem o campo `regra`);
  - antes da teoria, 5 C/E do tema sem consulta: o erro prepara a leitura.
- **Benefício:** custo quase zero, troca leitura passiva por processamento ativo.

### O-10 · Vigia do edital honesto — prioridade 2 · baixa a média · evidência: não se aplica

- **Problema:** P-23.
- **Como funcionaria:**
  - um "Verificar agora" que lê as páginas oficiais da PRF e do Cebraspe, respeitando `robots.txt`
    e os termos;
  - a Hoje mostra "edital: verificado há N dias";
  - uma tarefa do Windows **com nome próprio da PRF** (hoje o `radar agendar` está proibido porque
    os nomes são os da PP). Isso pede uma decisão sua.

### O-11 · Monitor de lei alterada — prioridade 2 · média · evidência: necessidade (CTB e CONTRAN mudam muito)

- **Como funcionaria:**
  - um comando `radar leis --conferir` baixa de novo, sob demanda (Câmara/LexML), as leis de
    `leis/` e compara artigo por artigo;
  - lista os artigos que mudaram e **todas** as questões, geradas, explicações e fichas que os
    citam (as geradas têm `artigo`, as explicações têm `dispositivo`);
  - marca o aviso, sem trocar gabarito sozinho.
- **Benefício:** mantém o banco vigente sem conferência manual de tudo.

### O-12 · Modo foco na Hoje — prioridade 2 · média · evidência: hipótese de UX

- **Problema:** P-34 e P-35.
- **Como funcionaria:** a Hoje mostra **a próxima faixa** e um botão principal; o resto (detalhes,
  outras fontes, resumos) fica recolhido ou em outra tela. O fechamento carrega os resumos só ao
  abrir.

### O-13 · Discursiva com correção estruturada e reescrita — prioridade 3 · média · evidência moderada

Base: Graham & Perin 2007, já citado no `metodo.md`: estratégia de planejar, revisar e editar.

- **Como funcionaria:**
  - autocorreção guiada pelo **padrão de resposta definitivo** do Cebraspe (aspectos e conceitos);
  - contagem de erros de português (NE) por categoria;
  - reescrita obrigatória da versão 2;
  - a correção da IA, quando houver, aparece como **faixa provável** (ex.: 12–15), nunca como nota
    exata (**hipótese**: a IA não foi validada como corretora do Cebraspe).
- **Benefício:** em 2021, 488 candidatos com a discursiva corrigida não passaram nela
  (`data/aprovados_prf.json`).

### O-14 · Professor IA restrito à fonte — prioridade 4 · alta · evidência: hipótese

- **Avaliação franca:**
  - é viável e útil para "não entendi", **se** responder só com base no trecho de `leis/` e na
    ficha do tema;
  - perguntar antes de explicar (socrático);
  - registrar a procedência (🟣);
  - recusar o que não estiver na fonte.
- **Por que não está no topo:**
  1. As explicações e o "Traduz pra mim" já cobrem a maior parte da necessidade.
  2. O caminho sem API é manual (copiar e colar).
  3. É o ponto de maior risco de alucinação (regra 2).
- Começar pequeno: um botão "Me explique de outro jeito", que monta o pedido com o trecho da lei e
  o item errado, para colar no Claude.

### O-15 · Página de etapas e títulos — prioridade 3 · baixa

O edital 2021, item 15, dava até 10 pontos de títulos:

| Título | Pontos | Máximo |
|---|---|---|
| Doutorado | 3 | 3 |
| Mestrado | 2 | 2 |
| Especialização (360 h) | 1 cada | 2 |
| Cargo dos arts. 142/144 da CF | 0,30 por ano | 3 |

Uma página que lista essas etapas (TAF, avaliação psicológica, investigação social, exame médico,
títulos) com o que preparar desde já. Que os títulos valham de novo depende do edital novo: é
**hipótese de planejamento**.

### O-16 · Conferência pelo uso — prioridade 3 · baixa

Ao responder uma real, um toque "o assunto está certo?". Ao responder uma gerada, além de "está
errada", um "conferi na lei". A conferência acontece aos poucos, sem tarefa à parte: hoje 0
classificações e 7 fichas foram conferidas por você.

### O que **não** vale construir (ou vale tirar)

- **Mapas mentais e mais resumos da IA:** baixa evidência e mais texto não conferido.
- **Gamificação** (pontos, medalhas): sem relação com a aprendizagem duradoura.
- **Um dos dois sistemas de espaçamento:** ficar com um só (O-02).
- **A integração com Anki:** a revisão por item (O-02) faz o papel dele, dentro do Radar.
- **A tela `/foco` e a contagem de palavras dos Macetes.**
- **O que é de SC:** coletores, Telegram, DOE/SC, AOCP, `simulado_pmsc`. Em etapa própria, com o
  seu aval.
- **O "Simulado que começa pelos erros"** (pedido seu, PRF-53 e PRF-55) é bom como revisão no
  formato da prova, mas **não serve como medida de prontidão**. Sugiro chamá-lo de "Simulado de
  revisão" e deixar o diagnóstico, o fechamento e a prontidão (O-01) como as únicas medidas.

---

## Parte 5 — Plano de evolução

Cada etapa cabe em uma ou duas conversas, como o CLAUDE.md pede ("uma etapa por conversa"), e espera
o seu aval.

### Etapa 1 — Correções críticas (antes de 01/12 e de 05/12)

1. **P-01 + P-14:**
   - fazer o backup fora do git do banco, `PRF/`, `fontes/`, `leis/`, `data/provas/`, TAF e
     propostas;
   - pôr o `RADAR_CONFIG_DIR` no `.env.example` e a trava "o alvo tem que ser a PRF";
   - corrigir a frase do `estado.md`.
2. **P-02 + P-22:** a revisão e a ficha respeitam a reserva do diagnóstico e do fechamento.
3. **P-03:** os 105 itens com a justificativa visível saem da medida e do treino (a releitura fica
   para a Etapa 2).
4. **P-04:** o estoque que mede só aceita C/E com gabarito oficial.

### Etapa 2 — Correções importantes (dezembro)

1. **A medida:**
   - P-05 (meta × nota);
   - P-06 (múltipla escolha separada; registrar que a decisão 166 não vale na PRF);
   - P-07 (relatório sem somar a IA);
   - P-15 (uma definição de bruto);
   - P-16 (o refazer não conta);
   - P-17 (deduplicar cadernos);
   - P-18 (a prova de 2021 como uma);
   - P-19 (nota por bloco e mínimos);
   - P-41 e P-46.
2. **O dia a dia:**
   - P-08 (a noite não repete a manhã);
   - P-09 (Português de todo dia);
   - P-20 (a ficha certa em Meus erros);
   - P-23 (o texto do robô).
3. **O conteúdo:**
   - P-13 (os 3 gabaritos, e conferir as ~300 de múltipla escolha do Qconcursos);
   - P-25 (2321 e 7471);
   - P-29 (explicação trocada);
   - P-31 (texto estragado);
   - releitura dos 3 cadernos de P-03;
   - P-52 e P-53.
4. **Segurança barata:** P-55 (`_volta_interna` nas 4 rotas) e P-54 (127.0.0.1 por padrão).

### Etapa 3 — Melhorias pedagógicas (dezembro e janeiro)

1. **O-02:** revisão por item, com o branco e o chute (resolve P-10 e P-21).
2. **O-03:** calibração e limiar de branco, com o "Entendi?" ao lado do acerto (P-33).
3. **O-09:** "pense antes de ver" e pré-teste.
4. **O-08:** pares que se confundem.
5. **Material:** fichas curtas por padrão, com o aviso da jurisprudência visível (P-32); macetes do
   Cebraspe (P-30).

### Etapa 4 — Novas funcionalidades (até 20/03/2027)

1. **O-01:** painel de prontidão. Depende da Etapa 2.
2. **O-04:** modo contínuo e reta final. Precisa estar pronto antes de 20/03.
3. **O-06:** controle de qualidade das geradas, antes de gerar mais lotes.
4. **O-05:** infrações do CTB da própria lei.
5. **O-10** (vigia do edital) e **O-11** (monitor de lei).
6. **O-07:** jurisprudência com fonte oficial.
7. **O-13** (discursiva), **O-15** (etapas e títulos) e **O-16** (conferência pelo uso).

### Etapa 5 — Otimizações e refinamentos (contínuo)

- **Desempenho:** P-35 (a Hoje) e P-40 (a coluna `chave` + conferência de órfãs).
- **Robustez:** P-36 (gravação atômica) e P-57 (`ALTER TABLE`).
- **Testes:** P-37 (teste de fumaça com a config da PRF) e P-56.
- **Manutenção:**
  - P-38 (tirar o código de SC, renomear o da PP);
  - P-39 (decisões herdadas em `fontes/`);
  - P-43 (docs);
  - P-58 (cópias e `git gc`);
  - P-59, P-60, P-61 e P-62.
- **UX:** O-12 (modo foco).
- **O-14** (professor IA), depois de tudo o resto estar estável.

---

## Parte 6 — As 10 melhores ideias

1. **Medida limpa e painel de prontidão (O-01 + Etapas 1 e 2).**
   - Toda outra melhoria depende de saber onde você está.
   - Hoje a fórmula está certa, mas o que entra e com o que se compara não estão.
   - Sem isso, o Radar pode mandar estudar o que você já sabe e esconder o que não sabe.
2. **Revisão espaçada por item que nunca termina (O-02).**
   - É a técnica com a evidência mais forte depois de testar-se.
   - A prova deve estar a 12 meses ou mais: o intervalo em que o esquecimento sem revisão programada
     é maior.
   - Hoje a revisão para no D+30.
3. **Calibração e limiar pessoal de branco (O-03).**
   - É específica do Cebraspe: o mesmo conhecimento vale mais ou menos pontos conforme a decisão de
     responder.
   - O Radar já registra o chute; falta medir a confiança e devolver o seu limiar por matéria.
   - Custo baixo, ganho direto na nota líquida.
4. **Modo contínuo e reta final (O-04).**
   - O plano acaba em 20/03/2027 e o edital não tem data.
   - Um plano que se gera dos seus dados mantém o Radar útil durante todo o pré-edital e muda de
     marcha quando a data sair.
5. **Infrações do CTB extraídas da lei (O-05).**
   - Trânsito vale 25% da objetiva e desempata.
   - Natureza, penalidade e medida são memorização pura, o lugar certo para cartões.
   - Gerar da própria lei elimina o risco de erro da IA no conteúdo mais cobrado.
6. **Controle de qualidade das geradas (O-06).**
   - As 7.234 geradas serão o grosso do treino quando as reais acabarem.
   - Hoje treinam uma pista falsa (o tamanho) e nunca foram conferidas por ninguém além de quem as
     escreveu.
   - Dupla leitura e índice de chute tornam o treino honesto.
7. **Português de todo dia funcionando, e interpretação com texto longo (P-09 + O-06).**
   - Português é a segunda matéria (15%) e a base da discursiva, onde cada erro tira nota.
   - O plano prevê ~800 itens intercalados que hoje não acontecem.
   - É a correção de maior retorno por linha de código.
8. **Pares que se confundem (O-08).**
   - O C/E do Cebraspe vive de trocar conceitos vizinhos.
   - Treinar a discriminação, misturando só os pares, ataca o mecanismo do erro, não o sintoma.
   - O Radar já tem a matéria-prima: o motivo "Confundi" e as tabelas "Não confunda".
9. **Monitor de lei e vigia do edital (O-11 + O-10).**
   - O banco só vale enquanto a lei for a vigente (CTB e CONTRAN mudam todo ano).
   - O plano só vale enquanto o edital não sair.
   - Os dois são vigias baratos para os dois eventos que mais mudam a preparação.
10. **Discursiva com correção pelo padrão de resposta e reescrita (O-13).**
    - Em 2021, 488 candidatos que chegaram à discursiva não passaram nela.
    - A redação já está no plano, mas a correção é a parte fraca.
    - Autocorreção guiada pelo padrão oficial, com reescrita, é a prática deliberada com retorno que
      o `metodo.md` já defende.

---

## Anexos (fora do git: têm trechos de prova de terceiros)

O detalhe item a item, as consultas SQL, os roteiros das simulações e as tabelas de rotas estão no
scratchpad desta sessão. É uma pasta temporária: peça para mover se quiser guardar.

`C:\Users\gabri\AppData\Local\Temp\claude\d53dc572cfd3bf3b\594e0e7b-484e-47c3-91d4-96dd03809871\scratchpad\`:

| Arquivo | Conteúdo |
|---|---|
| `f1_ia_transito\relatorio_f1.md` | geradas: checagens automáticas e os 40 de Trânsito |
| `f2_ia_direito\relatorio_f2.md` (e `amostra.json`) | geradas: Direito e outras matérias |
| `f3_dados\relatorio_f3.md` | dados e estatísticas, simulações |
| `f4_tecnica\relatorio_f4.md` | rotas, desempenho, segurança, testes |
| `f5_banco_real\relatorio_f5.md` | gabaritos, lei mudada, classificação, explicações, fichas |
| `f6_pedagogia\relatorio_f6.md` | princípios, UX, lacunas, propostas |
