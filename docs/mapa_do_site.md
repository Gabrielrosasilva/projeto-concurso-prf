# Mapa do Radar PRF - todas as telas, configuracoes e comandos

Levantado do codigo em 23/12/2026 (PRF-128): as rotas de `src/radar/web/app.py`,
o menu de `src/radar/web/templates/_topo.html` e o `radar --help`. Se uma tela
nova entrar, esta lista nao se atualiza sozinha.

**Endereco**: neste PC `http://localhost:8002`; no celular, com o Tailscale
ligado, `http://100.99.118.44:8002` (PRF-126). Todo caminho abaixo vem depois
disso: `/hoje` = `http://100.99.118.44:8002/hoje`.

Legenda: **GET** = pagina que se abre (da para salvar o link). **POST** = botao
ou formulario que grava algo (nao se abre pelo endereco). `?data=2027-01-15`
= parametro opcional no fim do endereco.

---

## 1. O menu do topo (as 7 abas)

| Aba | Caminho | O que e |
|---|---|---|
| 📅 Hoje | `/hoje` | O dia do cronograma (tambem e a pagina inicial `/`) |
| 📚 Estudar | `/estudar` | Abre no Simulado |
| ✍ Redacao | `/redacao` | Tema, metodo, correcao e historico da redacao |
| 🏃 TAF | `/taf` | O teste fisico: pontos, testes e treinos |
| 🧠 Revisao | `/revisao` | Meus erros (automatico) |
| 📊 Analises | `/analises` | Meu rendimento e os outros relatorios |
| 🏛 Concursos | `/acompanhando` | As carreiras que acompanho |
| ☀️ / 🌙 | `/tema` | Troca o tema claro/escuro (grava num cookie) |

---

## 2. Hoje (`/hoje`)

Sub-abas: **Hoje** `/hoje` · **Semanas** `/semanas` · **Fichas** `/fichas` ·
**Caderno de erros** `/erros`.

### Paginas
| Caminho | O que mostra |
|---|---|
| `/hoje` | O dia: horario, faixas (manha, noite, depois das 22h), materia, questoes, o "como foi", a revisao do dia, o vigia do edital |
| `/hoje?data=2027-01-15` | Qualquer outro dia do cronograma (passado ou futuro) |
| `/hoje/resumo?data=...&bloco=manha&indice=0` | O resumo de UMA faixa (o botao "📝 Resumo") |
| `/semanas` | Como fui em cada semana, por ciclo, e a reflexao da semana |
| `/fichas` | As fichas do dia, por bloco |
| `/fichas?ver=todas` | Todas as fichas do ciclo de hoje em diante |
| `/fichas/{id}` | A ficha inteira de um tema (resumo, artigos, "Traduz pra mim", pegadinhas) |

### Botoes da Hoje (POST)
| Caminho | O que faz |
|---|---|
| `/hoje/faixa` | O circulo da faixa: marca/desmarca como feita |
| `/hoje/faixa/questoes` | "Fiz X, acertei Y" de uma faixa de questoes |
| `/hoje/faixa/nota` | O "como foi" da faixa: nota, chutes, entendi, motivo dos erros |
| `/hoje/faixa/nota/texto` | Grava o texto do "como foi" enquanto escrevo (sozinho) |
| `/hoje/registrar` | Grava como foi o dia |
| `/hoje/anotacao-do-dia` | Grava a anotacao do dia enquanto escrevo (sozinho) |
| `/hoje/extra` e `/hoje/extra/{id}` | Anota, corrige ou apaga estudo feito fora das faixas |
| `/hoje/rodada` | Abre a rodada que mede da faixa |
| `/hoje/gerar-simulado-ia` | O "GERAR SIMULADO IA" do simulado da semana (so geradas) |
| `/hoje/plano-b` | Plano B: dia de 30 ou 60 minutos |
| `/hoje/revisar-itens` | "Revisar os itens": erro, branco e chute vencidos (1-3-7-21-60-120 dias) |
| `/hoje/revisar` | "Revisar agora no radar": uma questao por tema atrasado |
| `/hoje/refazer-erros` | "Refazer os erros de hoje" |
| `/revisao/hoje` | As revisoes espacadas vencidas, numa rodada |
| `/vigia/verificar` | "Verificar agora" as paginas oficiais do edital |
| `/semanas/nota` | Grava a reflexao da semana |
| `/fichas/{id}/conferir`, `/resumo/conferir`, `/traducao/conferir` | Marca a ficha, o resumo ou a traducao como conferidos por mim |

---

## 3. Estudar (`/estudar`)

Sub-abas: **Simulado** `/simulado` · **Gerar questoes** `/geradas`.

| Caminho | O que e |
|---|---|
| `/simulado` | Comecar simulado: por materia, compilado pelos pesos do edital, acumulado por materia |
| `/simulado/estudado` | O "Simulado do que ja estudei" (so os temas com o circulo marcado): a previa antes de confirmar |
| `/simulado/{id}` | A rodada: a proxima questao, ou o resultado quando acaba |
| `/simulado/{id}/revisao` | A revisao da rodada, uma por vez: errei, chutei, branco, acertei |
| `/geradas` | Gerar questoes com IA (mostra o custo antes) e treinar com as ja geradas |

Botoes (POST): `/simulado/novo`, `/simulado/compilado`, `/simulado/estudado`
(montar), `/simulado/{id}/responder`, `/simulado/{id}/motivo` (o "por que
errei"), `/simulado/{id}/encerrar`, `/simulado/{id}/descartar` (apaga a
rodada), `/geradas/gerar` (**gasta API**), `/geradas/treinar` (nao gasta),
`/outras-bancas/treinar`, `/fepese/treinar`, `/geradas/{id}/errada` (tira do
sorteio), `/geradas/{id}/desfazer`, `/geradas/{id}/conferi-na-lei`,
`/conferencia-pelo-uso/assunto` ("o assunto esta certo?").

---

## 4. Redacao (`/redacao`)

| Caminho | O que e |
|---|---|
| `/redacao` | Regras, metodo, tema da vez, guia de reescrita (terca), historico com NC/NE/TL |
| `/redacao?data=2026-12-29` | A aba como num outro dia (o tema daquele dia) |
| `/redacao/{id}` | Uma redacao corrigida: nota passo a passo, erros, paragrafo reescrito |

Botoes (POST): `/redacao/ideias` ("Me da ideias"), `/redacao/corrigir`,
`/redacao/{id}/autocorrecao` (a minha correcao, ao lado da IA).

---

## 5. TAF (`/taf`)

| Caminho | O que e |
|---|---|
| `/taf` | Pontos do TAF (edital 2021), testes, treinos, situacao |
| `/taf?barra=8&corrida=2400...` | A calculadora: mostra os pontos sem gravar |
| `/preparacao-fisica` | Nome antigo: leva para `/taf` |

Botoes (POST): `/taf/treino` (o "Como foi" do treino), `/taf/teste`,
`/taf/situacao` (liberacao, restricoes, data do TAF), `/taf/apagar`.

---

## 6. Revisao (`/revisao`)

Sub-abas: **Meus erros** `/revisao` · **Anotados a mao** `/erros` ·
**Macetes** `/macetes`.

| Caminho | O que e |
|---|---|
| `/revisao` | Toda questao real que errei da ultima vez, por materia e assunto (sozinho) |
| `/erros` | O caderno de erros manual (filtros: `?materia=`, `?motivo=`, `?situacao=`, `?semana=`) |
| `/erros/novo` | Anotar um erro a mao |
| `/macetes` | O que o Cebraspe costuma cobrar, por assunto (`?banca=`, `?cargo=`, `?tema=`) |
| `/macetes/{id}/questoes` | As questoes reais de um macete |

Botoes (POST): `/revisao/refazer` (refazer os erros da materia),
`/revisao/confundi` ("Treinar o que eu confundi"), `/revisar` (o que errei na
ultima vez), `/erros/novo`, `/erros/{id}/revisar` ("Ja sei" / "Ainda erro").

---

## 7. Analises (`/analises`)

Sub-abas: **Meu rendimento** · **Edital** · **Minhas materias** · **Meu
desempenho** · **Certo/Errado** · **Incidencia** · **Conferencia**.

| Caminho | O que e |
|---|---|
| `/analises` | Meu rendimento: onde por enfase (PRF-131, `servico/enfase.py`, so propoe), nota liquida por materia, bruto ao lado, meta dos aprovados, prontidao |
| `/analises/edital` | O edital contra as provas, acerto por materia, onde estudar primeiro |
| `/analises/materias` | Progresso em cada materia do edital e a projecao da prova |
| `/analises/desempenho` | Desempenho por tema da arvore, com amostra (`?materia=`, `?recorte=`) |
| `/analises/certo-errado` | Certo/Errado do Cebraspe: nota liquida, regra do chute, calibracao |
| `/analises/incidencia` | O que mais cai, por tema, com amostra (`?materia=`) |
| `/analises/conferencia` | Conferir a classificacao das questoes (confirmar/corrigir/pendente) |
| `/certo-errado?no=...` | Os itens C/E de um tema, so leitura |

Botoes (POST): `/analises/conferencia` (grava a decisao),
`/analises/conferencia/responder` (responder a questao no radar).

---

## 8. Concursos (`/acompanhando`)

| Caminho | O que e |
|---|---|
| `/acompanhando` | As carreiras que acompanho (um cartao cada) e os favoritos |
| `/concursos` | A lista de todos os concursos coletados, com filtros (UF, banca, salario...) |
| `/calendario` | O que vai para a agenda |
| `/calendario.ics` | Os prazos para assinar no calendario do celular |

Botoes (POST): `/acompanhando/verificar`, `/acompanhando/visto`,
`/acompanhando/pesquisa/{id}`, `/favoritar`, `/salario`, `/notas`, `/coletar`.

---

## 9. Paginas que nao estao no menu (so pelo endereco)

| Caminho | O que e |
|---|---|
| `/foco` | O antigo "Meu foco": o alvo, o que estudar e revisar agora |
| `/mais` | Fontes e evidencias: de onde vem cada dado e onde mudar as regras |
| `/auditoria` | O `docs/auditoria.md` como texto |
| `/api/leitura/resumo.json` | O JSON so de leitura para o Jarvis (PRF-130): so GET, formato em `docs/api_leitura.md` |

---

## 10. Configuracoes (os arquivos que mudam o comportamento)

O radar le **`PRF/config/`** (o `.env` aponta para la, em `RADAR_CONFIG_DIR`).
O `config/` da raiz e o dos testes e o da PMSC: mexer nele nao muda o radar.
Mudou um `.yml`? Em geral vale na proxima abertura da tela; na duvida,
`radar parar` e `radar subir --rede`.

| Arquivo | O que controla |
|---|---|
| `PRF/config/cronograma.yml` | O plano dia a dia (a Hoje inteira), `data_da_prova` (reta final). Gerado por `PRF/cronograma/gerar_cronograma.py` |
| `PRF/config/alvo.yml` | O alvo (PRF, Cebraspe, C/E), metas, minimos da objetiva, regras da IA |
| `PRF/config/amostra.yml` | Todo minimo de amostra ("amostra pequena") |
| `PRF/config/redacao.yml` | Regras, metodo, temas, treino de terca, sabado para valer |
| `PRF/config/taf.yml` | Pontos e tabelas do TAF (edital 2021) |
| `PRF/config/vigia.yml` | As paginas oficiais que o "Verificar agora" confere |
| `PRF/config/leis.yml` | Onde ler o texto oficial de cada assunto de Direito, avisos de lei mudada |
| `PRF/config/textos_de_lei.yml` | O texto de lei que vai no pedido de geracao a IA |
| `PRF/config/prioridade.yml` | A ordem de prioridade das fichas |
| `PRF/config/provas_de_outras_bancas.yml` | As provas de outras bancas que entram no acervo |
| `PRF/config/complementar.yml` | Termos que acham uma materia dentro de cadernos de outras provas |
| `PRF/config/qconcursos.yml`, `qconcursos_nos.yml` | Link do Qconcursos de cada tema; tema da arvore de cada assunto de la |
| `PRF/config/taxonomia.yml` | Os niveis da arvore de conteudos |
| `PRF/config/linguagem.yml` | Como a IA escreve o "Traduz pra mim" |
| `PRF/config/acompanhamentos.yml` | As carreiras da aba Concursos |
| `PRF/config/perfil.yml`, `regioes.yml` | Perfil e distancias a partir de Florianopolis (herdados da PMSC) |

**`.env`** (na raiz, fora do git): `RADAR_CONFIG_DIR` (a pasta de config),
`RADAR_USER_AGENT`, `RADAR_REQUEST_DELAY`, `RADAR_REQUEST_TIMEOUT` (a coleta
na internet). A senha de rede (`RADAR_USUARIO`, `RADAR_SENHA_RESUMO`) nao
esta definida e esta desligada desde a PRF-126.

**Onde ficam os meus dados** (`data/`, fora do git; `radar guardar` faz o .zip):
`radar.db` (questoes e respostas), `simulados.json`, `registro_estudo.json` e
`estado_do_dia.json` (a Hoje), `estudo_extra.json`, `caderno_erros.json`,
`redacoes.json`, `notas_semana.json`, `fichas.json`, `questoes_geradas.json`,
`conteudos.json` (a arvore), `sorteio_das_que_medem.json` (diagnostico e
fechamento), `preparacao_fisica.json` (TAF), `logs/web.log` (o servidor),
`copias/` (as copias de antes de cada mudanca).

**Fora do radar, no Windows**: o atalho "Radar PRF - subir --rede" na pasta
Inicializar (`Win + R` -> `shell:startup`, PRF-127) e a regra de firewall
"Radar PRF 8002 - so Tailscale" (PRF-126).

---

## 11. Comandos (`radar ...` no terminal do projeto)

`radar <comando> --help` mostra as opcoes de cada um.

**Servidor**: `subir [--rede]`, `parar`, `status`, `web` (com janela; Ctrl+C
para), `senha` (desligada desde a PRF-126). **Nunca** `agendar` (os nomes das
tarefas sao os da PP).

**Dia a dia**: `hoje`, `simulados`, `descartar` (apaga rodada, sem volta),
`chute` (Certo/Errado), `desempenho`, `incidencia`, `redacao`, `conferir-dias`.

**Copias e seguranca**: `guardar` (.zip do que o git nao tem), `copias
[--manter 5] [--apagar]`, `backup`, `sincronizar`, `migrar`.

**Conteudo e IA**: `gerar` (questoes com IA, **gasta API**), `fichas`,
`classificar`, `conteudos`, `infracoes-do-ctb`, `padrao`, `repetidas`.

**Leis e edital**: `vigia` (paginas do edital), `leis-conferir` (lei mudou?),
`jurisprudencia`.

**Acervo de provas**: `provas`, `baixar-provas`, `questoes`,
`questoes-do-qconcursos`, `complementar`, `auditar`, `assuntos`, `cobertura`,
`parecidas`.

**Concursos (coleta na internet)**: `coletar`, `atualizar`, `listar`,
`detalhar`, `situacoes`, `retificacoes`, `reclassificar`, `acompanhar`,
`eventos`, `favoritar`, `salario`, `elegibilidade`, `calendario`, `exportar`,
`importar`, `carga-inicial`.
