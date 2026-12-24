# A leitura do Radar pelo Jarvis (PRF-130)

`GET /api/leitura/resumo.json`, na porta 8002. O Jarvis lê por ela o meu estudo
e o meu desempenho, sem raspar o HTML das telas e sem acesso ao banco.

- **Só leitura.** Só GET; qualquer outro método (POST, PUT, DELETE, PATCH, HEAD)
  leva 405. A rota não grava nada.
- **Só a rede privada.** Quem entra é o mesmo de toda tela (`web/acesso.py`,
  PRF-126): este PC (`127.0.0.1`) e a Tailscale (`100.64.0.0/10`). O Wi-Fi e
  qualquer outro endereço levam 403. Não há porta aberta no roteador. Pela
  Tailscale o endereço é `http://100.99.118.44:8002/api/leitura/resumo.json`.
- **Sem segredo.** O JSON não tem caminho de arquivo, configuração, senha nem
  documento. Tem números, datas, nomes de matéria e tema, e o texto que **eu**
  escrevi (veja "Texto livre").
- **Sem cache.** A resposta leva `Cache-Control: no-store`. Demora uns 2 s, porque
  junta as contas de seis telas.
- **Sem o cronograma**, a rota devolve 503 com `{"erro": ...}`, sem o caminho.

## As regras de todo campo

1. **A IA treina e nunca mede.** Todo número de questão gerada por IA fica num
   campo `ia` próprio, com `conta_para_desempenho: false`. Ele nunca entra em
   nota, projeção ou calibração das reais.
2. **A primeira resposta e a que vale hoje são campos separados.**
   - `primeira_vez`: a primeira resposta a cada item, o item nunca visto, como
     na prova.
   - `resposta_que_vale_hoje`: **a primeira resposta do último dia em que
     respondi o item** (a regra da PRF-92). Refazer no mesmo dia, depois do
     gabarito, é lembrança e não muda o número. A mesma questão em dois cadernos
     (a mesma chave: enunciado + alternativas) conta uma vez só.
3. **As origens nunca se somam.** Cada uma tem a sua conta:
   - `radar`: o que respondi no radar;
   - `anotado`: o "fiz X, acertei Y" das faixas e do estudo extra, que vem do
     Qconcursos;
   - `ia`: as questões geradas por IA;
   - `anotado_nas_faixas`: os motivos que dei no "como foi".
   A tela Minhas matérias soma o radar e o anotado na barra "sem consulta"; aqui
   eles vêm separados.
4. **Sem dado é `null`**, nunca zero inventado. Um zero no JSON é contado: por
   exemplo, `chutes: 0` quer dizer que respondi e não chutei nenhum.
5. **Toda amostra vem com o tamanho.** Os campos são `amostra` (quantas
   respostas), `minimo` (o mínimo do `config/amostra.yml` naquele nível) e
   `amostra_pequena` (`amostra < minimo`).
6. **A nota é a do Cebraspe.** No Certo/Errado, a nota líquida é
   `certos − errados`; o em branco vale 0. O acerto bruto fica ao lado, nunca
   no lugar. A múltipla escolha treina o conteúdo e não mede o padrão do
   Cebraspe, por isso vem em `multipla_escolha`, à parte.

## O formato (`versao_schema` 1.1)

O `versao_schema` muda quando um campo muda de nome ou de sentido.

```text
versao_schema   "1.1" (a 1.1 só acrescentou a `decisao`)
gerado_em       "2026-12-23T11:24:18-03:00" (horário daqui)
hoje            "2026-12-23"
dias[]          os últimos 60 dias e hoje (61), todos, do mais velho ao mais novo
materias[]      as matérias do edital, na ordem do peso na prova
blocos[]        I, II, III e total
temas[]         cada assunto e subassunto com resposta
fila_de_revisao[]   os temas que voltaram para revisão hoje
anotacoes_por_tema[]  as minhas anotações de cada tema
calibracao      sei, acho e chute
redacoes[]      as redações corrigidas
erros[]         os erros por tema e motivo
simulados[]     as rodadas
faltando[]      o que o radar não guarda hoje (veja o fim deste arquivo)
decisao         onde pôr ênfase (PRF-131): ranking, amostra pequena, esquecidas, recomendações
```

### `dias[]`

O dia é o daqui (America/Sao_Paulo): a resposta das 22h vai para o dia em que
foi dada, e não para o dia seguinte de UTC.

| campo | o que é |
|---|---|
| `data` | `AAAA-MM-DD` |
| `no_plano` | o dia tem faixas no cronograma (o domingo não tem) |
| `meta_do_dia` | o que registrei no fim do dia: `ideal`, `reduzida`, `minima`, `nao_fiz`; `null` sem registro |
| `materias_do_plano` | as matérias das faixas do dia; `null` fora do plano |
| `faixas.marcadas` / `faixas.do_plano` | as faixas que contam, feitas e do plano (a barra da tela Hoje) |
| `radar.reais.certo_errado` | Certo/Errado real que mede: `itens`, `certos`, `errados`, `em_branco`, `chutes` (e os certos e errados deles), `nota_liquida`, `nota_liquida_pct`, `acerto_bruto_pct` |
| `radar.reais.multipla_escolha` | `respondidas`, `acertos`, `erros`, `chutes` |
| `radar.reais.que_nao_medem` | questões reais anuladas ou com o gabarito ainda por conferir: só contadas |
| `radar.ia` | o mesmo, só das geradas, com `conta_para_desempenho: false` |
| `anotado` | o "fiz X, acertei Y": `questoes`, `acertos`, `erros`, `sem_acerto_anotado` |
| `tempo.tempo_real` | **sempre `null`**: o radar não guarda o relógio |
| `tempo.minutos_previstos_das_faixas_marcadas` | a soma das durações do cronograma das faixas que marquei. **É o previsto, não o tempo real** |
| `tempo.minutos_do_estudo_extra` | os minutos que eu digitei no estudo extra |
| `anotacao_do_dia` | o texto da anotação do dia, inteiro |
| `como_foi_as_faixas[]` | cada faixa com nota: `bloco`, `faixa`, `materia`, `nota` (texto), `chutes` (de fora do radar), `entendi` (`sim`, `mais_ou_menos`, `nao`), `motivos_dos_erros` ({motivo: quantos}), `motivos_passam_do_fiz` |

**Por dia, só a primeira resposta de cada questão conta.** Por isso o número
pode ser menor que o "Fiz hoje" da tela Hoje, que conta toda resposta. A tela
Hoje também difere em dois pontos:
- conta a real que não mede, que aqui fica em `que_nao_medem`;
- conta como erro o item de IA deixado em branco, que aqui fica em `em_branco`.

### `materias[]`

| campo | o que é |
|---|---|
| `materia`, `bloco`, `itens_na_prova` | do cronograma e do edital 2021 |
| `meta.acertos_do_cronograma` | a meta em certos (`cronograma.yml`) |
| `meta.nota_liquida_pct` | a meta em nota líquida: a mediana das 1.500 maiores notas de 2021 no bloco |
| `resposta_que_vale_hoje` | **Meu rendimento**: só o radar, a regra 2. Traz: `certo_errado` (a nota); `acerto_sem_chute` (as reais que medem sem o chute e o em branco, com `de_outras_bancas` ao lado); `chutes`; `em_branco`; `multipla_escolha` (aqui `chutes: null`: a tela não conta o chute da múltipla); `tendencia_14_dias` (`subindo`, `caindo`, `estavel` ou `null`); e a amostra |
| `primeira_vez` / `projecao_de_hoje` | **a prontidão**: `itens_respondidos`, `nota_liquida_pct`, `pontos_projetados` (na prova), `margem_95`. O Simulado do que já estudei fica fora daqui (PRF-123) |
| `entra_na_projecao` | tem o mínimo de respostas para entrar na soma do bloco |
| `no_ciclo` | **Minhas matérias**, só o ciclo atual. Traz: `amostra_sem_consulta.radar` e `.anotado`, separados; `radar` (`acertos`, `erros`, `porcentagem`, `em_branco`); `anotado`; `treino_ia` (as geradas na 1ª vez, fora do acerto); `ultima_vez` |
| `ultimo_estudo`, `ultima_pratica`, `ultima_revisao` | as datas do nó da matéria (a fila de revisão) |

### `blocos[]`

| campo | o que é |
|---|---|
| `bloco` | `I`, `II`, `III` ou `total` |
| `itens_na_prova` | quantos itens o bloco tem na prova |
| `itens_com_amostra` | os itens das matérias que entram na projeção |
| `completo` | o bloco tem todas as matérias com amostra |
| `primeira_vez` / `hoje` | `pontos` e `margem_95`; `null` sem matéria com amostra |
| `minimo_do_edital_2021` | 15, 10, 10 e 50 (item 9.12.4) |
| `meta` | 31, 27, 26 e 83: a mediana das 1.500 maiores notas de 2021 |
| `situacao` | `incompleto`, `acima`, `abaixo` ou `incerto` (o intervalo cruza o mínimo) |

### `temas[]`

São os nós de **Meu desempenho** com recorte `sempre`, todo assunto e
subassunto com resposta. Para conferir, abra `/analises/desempenho?recorte=sempre`.

| campo | o que é |
|---|---|
| `caminho`, `materia`, `tema`, `nivel` | o nó da árvore |
| `radar` | `certos`, `errados`, `porcentagem`, a amostra, `chutes`, `de_outras_bancas`, `multipla_escolha` |
| `anotado` | `certos`, `errados`, `porcentagem`, a amostra, `com_consulta`, `sem_acerto_anotado` |
| `em_branco` | **sempre `null`**: Meu desempenho não conta o em branco por tema |
| `ultima_vez_respondido`, `ultimo_estudo`, `ultima_revisao` | as datas do nó |
| `dias_sem_revisao` | desde a última revisão; `null` se nunca revisei |
| `erro_repetido` | `questoes`: as que errei em 2 dias ou mais; `vezes`: quantas vezes o erro voltou (cada dia de erro depois do primeiro). Erro no mesmo dia conta uma vez; o chute errado não conta |

A amostra pequena é de cada origem, contra o mínimo do nível. A tela soma as
duas origens para dar o estado do nó ("Desempenho consistente"); aqui elas
ficam separadas.

### `fila_de_revisao[]`

São os nós que voltaram para revisão hoje, do mais atrasado ao mais novo, com
recorte `sempre`. Campos: `caminho`, `tema`, `nivel`, `porque[]` (as frases da
tela), `vence_em`, `etapa` (do 1-7-30) e `dias_de_atraso`.

### `anotacoes_por_tema[]`

É o "Última vez" da tela Hoje: `tema` e `anotacoes[]`, da mais nova para a mais
velha. Cada anotação tem `data`, `faixa`, `texto`, `da_anotacao_do_dia`,
`entendi` e `chutes`. A anotação do dia entra no tema que ela cita pelo nome.

### `calibracao`

- `reais[]`: o sei, o acho e o chute, só nas questões reais de Certo/Errado. Cada
  um tem `respostas`, `certos`, `porcentagem`, `veredito` e a amostra. Só conta
  a primeira resposta de cada item em cada dia; o em branco fica fora.
- `acho_por_materia[]`: o "acho" de cada matéria. É ele que decide entre
  responder e deixar em branco.
- `ia[]`: o mesmo, só das geradas, com `conta_para_desempenho: false`.

### `redacoes[]`

Da mais nova para a mais velha. Campos: `data`, `tema`, `tipo`, `nc`, `ne`,
`tl`, `nota_final` e `corrigida_por` (a procedência da correção).

**Toda redação guardada tem `tipo: "sabado_para_valer"`.** O treino de terça
é feito no Claude Code e não é gravado; continua fora por enquanto.

### `erros[]`

Os erros por `origem`, `materia`, `tema` e `motivo`, com `vezes` (quantos) e
`ultima` (a data do último).

- `origem` é uma destas três, nunca somadas:
  - `radar`: cada resposta errada a questão real é um erro, e o chute errado
    fica fora. O tema é o assunto da árvore, como em Meus erros;
  - `ia`: o mesmo, só das geradas;
  - `anotado_nas_faixas`: os motivos que dei no "como foi" de cada faixa, pelo
    tema da faixa.
- `motivo` é `nao_sabia`, `confundi`, `li_errado`, `pegadinha`, `chutei` ou
  `sem_motivo`.

### `simulados[]`

Todas as rodadas com ao menos uma resposta, da mais nova para a mais velha.
Fica fora só a conferência de questão, que não é estudo.

| campo | o que é |
|---|---|
| `id`, `data` | o id da rodada e o dia em que ela foi aberta |
| `terminada_em` | o dia em que terminou; `null` se não terminou |
| `tipo` | o nome técnico (lista abaixo) |
| `nome` | o nome legível |
| `questoes`, `respondidas` | as questões da rodada e as que respondi |
| `placar.reais`, `placar.ia` | como no dia, cada um na sua conta |
| `ia` | `true` se a rodada tem questão gerada por IA |
| `conta_para_desempenho` | `true` se tem questão real (as reais medem; a IA, nunca) |
| `conta_para_projecao` | igual, mas `false` no Simulado do que já estudei (PRF-123) |

Os tipos são estes:
- `composta`, `erros_das_rodadas`, `simulado_avulso`, `simulado_real`;
- `simulado_da_semana`, `simulado_da_semana_ia`, `simulado_do_estudado`;
- `revisao_por_item`, `faixa_no_radar`, `fepese_no_radar` (o botão CEBRASPE);
- `outras_bancas`, `treino_do_que_confundi`.

As rodadas antigas não gravam o tipo. Ele sai da marca que cada uma deixou:
`revisao_espacada`, `refazer_erradas`, `compilado`, `simulado_do_alvo`,
`treino_de_ia` ou `rodada_comum`.

### `decisao` (PRF-131, desde a 1.1)

Onde pôr ênfase: a decisão em cima de `materias[]`, `blocos[]`, `temas[]` e
`erros[]` deste mesmo JSON, sem conta nova (`servico/enfase.py`). Só propõe:
o cronograma não muda. A mesma decisão aparece no topo de Análises > Meu
rendimento.

| campo | o que é |
|---|---|
| `so_propoe` | sempre `true` |
| `regras` | a regra de ordem, a conta dos pontos, os 14 dias da esquecida, o contato que conta |
| `blocos[]` | cada bloco: `pontos_hoje`, `margem_95`, `pontos_primeira_vez`, `minimo_do_edital_2021`, `meta`, `falta_para_o_minimo`, `falta_para_a_meta`, `situacao`, `materias_sem_amostra`; o que elimina primeiro, o total no fim |
| `ranking_das_materias[]` | só as com amostra e Certo/Errado, de quem mais falta para quem menos: `pontos_que_faltam` = (meta líquida do bloco − nota líquida de hoje) × itens na prova ÷ 100, com a primeira vez, a amostra, a tendência, o anotado e a IA ao lado (fora da conta) |
| `amostra_pequena[]` | as outras, pelo peso na prova: não ordenam nada |
| `esquecidas[]` | começaram no cronograma e passaram de 14 dias sem questão real ou anotada |
| `ainda_nao_comecaram[]` | `materia` e `comeca_em` (o primeiro dia dela no cronograma) |
| `recomendacoes.ciclo_2[]` | `acao` (`reforcar_bloco`, `reforcar`, `retomar`, `medir_bloco`, `medir_primeiro`, `manter`), `materia` ou `bloco`, `motivo` (o texto com os números) e `numeros`; o `reforcar` traz `assuntos_mais_fracos` (acerto, não nota líquida, só com amostra) |
| `recomendacoes.depois_do_ciclo_2` | `aviso` (o Ciclo 3 não existe) e `lista[]`: reforçar e medir, com `temas_com_mais_erros` (só erros reais) |

## Texto livre

Entram inteiros:
- a anotação do dia;
- a nota de cada faixa;
- as anotações por tema;
- o tema de cada redação.

São textos que eu escrevi. Ao ler a rota, eles saem desta máquina para o Jarvis.
O texto da redação, a correção e os comentários não entram.

## O que falta no radar hoje

| campo | por que falta | onde passaria a ser guardado |
|---|---|---|
| `dias[].tempo.tempo_real` | o radar guarda as faixas marcadas, não o relógio | um campo novo no estado do dia (`EstadoDoDia`), digitado por mim, com um passo em `migracoes.py` |
| redação de `tipo: "treino"` | o treino de terça não é gravado (PRF-117) | `data/redacoes.json`, com `tipo: "treino"`, fora da evolução da nota |
| `temas[].em_branco` | Meu desempenho não conta o em branco por tema | um campo em `desempenho_por_conteudo.Metade` (uma conta nova) |

## Conferência de 23/12/2026, com o banco de verdade

O JSON foi conferido contra seis telas:
- **Hoje:**
  - em 50 dos 61 dias, o radar, a IA, o anotado e os minutos batem;
  - os outros 11 diferem só pelas questões reais que não medem e pelo item de
    IA em branco (veja `dias[]`);
  - nenhum dia tinha questão refeita no mesmo dia.
- **Meu rendimento e prontidão:** a nota, o bruto, a 1ª vez, o hoje e a margem
  dos blocos são iguais; a tela arredonda para inteiro.
- **Minhas matérias:** o radar mais o anotado dão os 182 acertos e os 57 erros
  da tela.
- **Meu desempenho:** os números do radar e do anotado de cada tema são iguais
  aos da tela.
- **Certo/Errado:** a calibração é igual (6, 10 e 20 respostas).
- **Redação:** NC, NE, TL e a nota das três redações são iguais.
