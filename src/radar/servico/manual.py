"""Usar a IA sem pagar a API: o pedido vai para um arquivo, a resposta volta.

O `radar gerar --valendo` chama a API e custa dinheiro. Este e o outro
caminho: o radar escreve TODOS os pedidos em `data/pedido_ia.json`, com a
instrucao e o formato da resposta dentro, eu respondo pelo Claude Code do VS
Code (na minha assinatura), e o radar le a resposta de volta.

Duas regras seguram tudo, e sao as mesmas da API:

  * **procedencia honesta.** O que entra por aqui e gravado como "Claude
    Code, importado manualmente, em <data>" - NUNCA com o nome do modelo da
    API. O radar nao sabe qual modelo o Claude Code usou, e dizer que sabe
    seria inventar procedencia;
  * **resposta torta e recusada, e contada.** Questao sem as cinco
    alternativas, sem gabarito ou sem o artigo da lei nao entra; macete sem
    fonte, ou citando questao que nao foi enviada, tambem nao.

Serve para os dois: questao gerada (`tipo: questoes`) e macete (`tipo:
macetes`). A questao gerada entra na tabela `questoes_geradas`, com a mesma
separacao de sempre - treina, nunca mede. O macete ainda nao tem tela: ele
vai para `data/macetes.json`, versionado, e a Central de Macetes (fase 5 da
especificacao) le de la.
"""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from radar import alvo, config, fichas, gerador, leis, niveis, questoes_certo_errado
from radar.db import criar_tabelas, sessao
from radar.models import agora
from radar.origem import FRASE_SEM_EVIDENCIA, IA
from radar.questoes import chave_da_questao, impressao_de
from radar.regioes import normalizar
from radar.servico import geradas
from radar.util import fuso_local, gravar_texto

TIPOS = ("questoes", "macetes", "explicacoes", "classificacao", "fichas", "associados",
         "resumos", "novidades", "traducoes", "redacao_correcao", "redacao_ideias",
         "redacao_reescrita", "certo_errado", "partes_das_geradas", "dicas")

# Quantos macetes por materia. Tres cabe numa resposta so e obriga a IA a
# escolher o que mais cai, em vez de listar tudo.
MACETES_POR_MATERIA = 3


def caminho_do_pedido() -> Path:
    return config.diretorio_dados() / "pedido_ia.json"


def caminho_dos_macetes() -> Path:
    return config.diretorio_dados() / "macetes.json"


def caminho_das_explicacoes() -> Path:
    return config.diretorio_dados() / "explicacoes.json"


#: O nome de modelo que a resposta pode declarar: letras, numeros, ponto,
#: hifen e sublinhado ("claude-opus-5-5"). Outra coisa nao entra no texto.
MODELO_DECLARADO = re.compile(r"^[A-Za-z0-9._-]{3,60}$")


def procedencia(quando: datetime | None = None, modelo_ia: str | None = None) -> str:
    """O que vai no campo `modelo`: o caminho e, quando a resposta diz, o
    modelo que escreveu (decisao 116, revisa a 47). O importador nao sabe
    quem respondeu; quem escreve sabe, e declara no `modelo` da resposta.

    A data e a do relogio de Florianopolis: o `agora()` e UTC, e uma
    importacao depois das 21h saia com o dia seguinte (as 61 fichas de
    02/10/2026, importadas as 22h, sairam "em 03/10/2026")."""
    momento = quando or agora()
    if momento.tzinfo is not None:
        momento = momento.astimezone(fuso_local())
    quem = "Claude Code"
    if modelo_ia and MODELO_DECLARADO.match(modelo_ia.strip()):
        quem = f"Claude Code ({modelo_ia.strip()})"
    return f"{quem}, importado manualmente, em {momento:%d/%m/%Y}"


# --- as instrucoes ----------------------------------------------------------

INSTRUCAO_MACETE = """Voce recebe questoes reais de concurso publico brasileiro, da banca FEPESE, com o gabarito oficial ja conferido, todas da mesma materia.

Escreva macetes para estudar esta materia para a proxima prova da mesma banca.

Regras:
- cada macete e uma regra pratica curta, que ajuda a resolver questoes como
  estas - nao um resumo da materia;
- diga a FONTE de cada macete: o artigo da lei, assim: "art. 165 da Lei
  9.503/1997"; fora de Direito, a regra gramatical ou logica. Sem fonte
  segura, nao escreva o macete;
- a lei pode ter mudado depois da prova: cite o texto VIGENTE, e se a questao
  antiga ficou desatualizada, diga isso na regra;
- se houver uma pegadinha recorrente (a alternativa ou o item de Certo/Errado
  que a banca usa para enganar), descreva-a em "pegadinha"; se nao houver,
  responda "";
- em "questoes", cite os CODIGOS (ex.: "2019-q66") das questoes reais em que o
  macete se apoia. So codigos que estao neste pedido;
- no maximo %d macetes, os que mais ajudam.

Responda SOMENTE um JSON, no formato:
{"macetes": [{"assunto": "...", "regra": "...", "fonte": "art. 165 da Lei 9.503/1997", "pegadinha": "...", "questoes": ["2019-q66"]}]}""" % MACETES_POR_MATERIA


#: Os macetes do Cebraspe, por assunto (PRF-114, auditoria P-30). Os 45 de
#: antes vinham de provas da FEPESE e da AOCP (os projetos anteriores).
INSTRUCAO_MACETE_CE = """Voce recebe itens reais de Certo/Errado do Cebraspe, com o gabarito oficial (c = Certo, e = Errado), todos do mesmo assunto do edital: os da prova da PRF primeiro, depois os de outros concursos da banca. Eu estudo para Policial Rodoviario Federal (PRF); na prova, um item errado anula um certo.

Escreva macetes para julgar itens deste assunto.

Regras:
- cada macete e uma regra pratica curta, que ajuda a julgar itens como estes,
  e nao um resumo da materia;
- cada macete se apoia em PELO MENOS %d itens deste pedido, citados em
  "questoes" pelos CODIGOS entre colchetes (ex.: "2021-q62",
  "CEBRASPE-2019-PCDFESCRI-q70"). So codigos que estao neste pedido;
- a "pegadinha" diz o que os itens citados trocam ou generalizam (o prazo, o
  numero, quem e competente, o "salvo", o instituto vizinho, o "sempre"), com a
  contagem ("em 3 dos itens citados, ..."). Nunca diga o que a banca "costuma",
  "adora" ou "sempre faz": o padrao e o que os itens mostram, com o numero.
  Sem troca que se repita, responda "";
- diga a FONTE: o dispositivo VIGENTE ("CTB, art. 165, caput"), conferido no
  texto de `leis/` (o arquivo de `onde_ler`, quando o pedido tem); fora de
  Direito, a regra gramatical, logica ou o conceito. Sem fonte segura, nao
  escreva o macete;
- a lei pode ter mudado depois da prova: o macete segue o texto vigente, e se
  um item citado ficou desatualizado, diga isso na regra;
- no maximo %d macetes, so os que os itens sustentam: menos e melhor que um
  macete fraco.

Responda SOMENTE um JSON, no formato:
{"macetes": [{"assunto": "...", "regra": "...", "fonte": "CTB, art. 165, caput", "pegadinha": "...", "questoes": ["2021-q62", "2019-q70"]}]}"""


# Sem a banca no texto (PRF-74): a multipla escolha que eu erro e quase
# sempre de OUTRA banca (FCC, UECE...), e a banca de cada uma ja vai no pedido.
INSTRUCAO_EXPLICACAO = """Voce recebe UMA questao real de concurso publico brasileiro, de multipla escolha, com o gabarito oficial ja conferido (a banca vem no pedido). Eu errei esta questao.

Explique por que a alternativa do gabarito oficial e a correta.

Regras:
- o gabarito oficial manda: explique a alternativa dele, e repita a letra dele
  no campo "correta". Se voce discordar do gabarito, NAO responda este pedido;
- diga a FONTE: o artigo da lei, assim: "art. 165 da Lei 9.503/1997"; fora de
  Direito, a regra gramatical ou logica. Sem fonte segura, nao responda;
- a lei pode ter mudado depois da prova: se o texto vigente mudou o gabarito,
  diga isso na explicacao;
- diga tambem por que a alternativa errada mais tentadora esta errada;
- curto: no maximo 5 frases.

Responda SOMENTE um JSON, no formato:
{"correta": "c", "explicacao": "...", "fonte": "art. 165 da Lei 9.503/1997"}"""


# A explicacao do item de Certo/Errado do Cebraspe (PRF-31): em partes, para
# o painel depois da resposta. O trecho da lei e copiado do texto oficial e o
# radar confere palavra por palavra antes de mostrar (servico.explicacoes).
INSTRUCAO_EXPLICACAO_CE = """Voce recebe UM item real de Certo/Errado do Cebraspe, com o gabarito oficial (c = Certo, e = Errado). Eu estudo para Policial Rodoviario Federal (PRF), e esta explicacao aparece logo depois que eu respondo o item, acertando ou errando.

Explique o item em partes curtas, para eu fixar.

Regras:
- o gabarito oficial manda: repita a letra dele em "correta". Se voce
  discordar do gabarito, NAO responda este pedido;
- "veredito": uma ou duas frases, comecando por "O item esta certo" ou "O
  item esta errado", e o porque;
- "o_que_cobra": o conceito ou a regra que o item testa, em ate 3 frases;
- "dispositivo": o artigo da lei, assim: "CTB, art. 67-E, § 4º"; fora de
  Direito, a regra gramatical ou logica. Sem fonte segura, nao responda;
- "trecho_da_lei": o pedaco do artigo que decide o item, COPIADO do texto
  oficial vigente (a compilacao da Camara), sem trocar uma palavra. O radar
  confere palavra por palavra e descarta o que nao achar. Fora de Direito,
  ou sem o texto a mao, deixe "";
- "pegadinha": onde o Cebraspe tenta pegar quem le rapido (a palavra trocada,
  o "somente", o prazo, a excecao), em 1 ou 2 frases;
- "como_ficaria_certo": SO se o gabarito for Errado: o item reescrito para
  ficar certo, mudando o minimo. Se o gabarito for Certo, deixe "";
- "fonte": de onde vem a regra, como em "dispositivo";
- a lei pode ter mudado depois da prova: se o texto vigente mudou o
  gabarito, diga isso no veredito.

Responda SOMENTE um JSON, no formato:
{"correta": "e", "veredito": "O item esta errado: ...", "o_que_cobra": "...", "dispositivo": "CTB, art. 280", "trecho_da_lei": "...", "pegadinha": "...", "como_ficaria_certo": "...", "fonte": "art. 280 do CTB"}"""


# A explicacao da questao real que e EXEMPLO de um tema do cronograma (R2): o
# "onde estava a pegadinha" do exemplo da ficha. Eu nao errei estas.
INSTRUCAO_EXPLICACAO_DO_TEMA = """Voce recebe UMA questao real da prova do meu cargo (Policia Penal / Agente Penitenciario de SC, banca FEPESE), com o gabarito oficial ja conferido. Ela e exemplo de um tema do meu cronograma.

Explique onde estava a pegadinha: por que a alternativa do gabarito oficial e a correta, e por que a errada mais tentadora esta errada.

Regras:
- o gabarito oficial manda: explique a alternativa dele, e repita a letra dele
  no campo "correta". Se voce discordar do gabarito, NAO responda este pedido;
- diga a FONTE: o artigo da lei, assim: "art. 165 da Lei 9.503/1997"; nas
  Regras de Mandela, "Regras de Mandela, regra 12.1"; fora de Direito, a regra
  gramatical ou logica. Sem fonte segura, nao responda;
- a lei pode ter mudado depois da prova: se o texto vigente mudou o gabarito,
  diga isso na explicacao;
- curto: no maximo 5 frases.

Responda SOMENTE um JSON, no formato:
{"correta": "c", "explicacao": "...", "fonte": "art. 165 da Lei 9.503/1997"}"""


INSTRUCAO_EXPLICACAO_DO_COMPLEMENTAR = INSTRUCAO_EXPLICACAO_DO_TEMA.replace(
    "UMA questao real da prova do meu cargo (Policia Penal / Agente Penitenciario "
    "de SC, banca FEPESE)",
    "UMA questao real de OUTRA prova da FEPESE (o acervo complementar: outro "
    "cargo, a mesma banca)",
).replace("Ela e exemplo de um tema do meu cronograma.",
          "O resumo de um tema do meu cronograma a cita como exemplo de como a "
          "banca cobra.")


INSTRUCAO_CLASSIFICACAO = """Voce recebe questoes reais da prova do meu cargo (Policia Penal / Agente Penitenciario de SC, banca FEPESE), com o gabarito oficial, todas da mesma materia, e a arvore de conteudos dessa materia.

Classifique cada questao na arvore: materia > assunto > subassunto > elemento.

Regras:
- o ASSUNTO e escolhido DENTRO da lista `assuntos_do_edital` do pedido, com o
  nome escrito exatamente como esta la. Assunto fora da lista sera RECUSADO;
- proponha o SUBASSUNTO (o tema dentro do assunto, ex.: "Lei penal no tempo")
  e, quando se aplicar, o ELEMENTO especifico cobrado (ex.: "CP, art. 2º"),
  com o `tipo_elemento` tirado da lista `elementos` do pedido e a `referencia`
  onde ler. Elemento sem subassunto sera recusado. Os dois sao opcionais:
  nao invente um para preencher;
- diga o `tipo_de_questao`, escolhido na lista `tipos_de_questao`;
- descreva a `pegadinha`: o que torna a alternativa errada atraente. Se nao
  houver, responda "";
- justifique: `trecho` (o pedaco do enunciado ou da alternativa que decide o
  assunto), `item_do_edital` (o item do edital, literal) e `dispositivo` (o
  artigo da lei; fora de Direito, a regra);
- SEM SEGURANCA, responda `"status": "pendente"` com o `motivo`. Pendente e
  uma resposta valida e honesta; uma classificacao forcada nao e;
- na materia FORA do edital atual (`fora_do_edital: true`), so use um assunto
  de outra materia do edital (campo `materia`, e o assunto da lista
  `outras_materias_do_edital`) se o item do edital justificar; senao,
  proponha o assunto debaixo da propria materia.

Responda SOMENTE um JSON, no formato:
{"classificacoes": [{"questao": "2019-q51", "status": "classificada", "assunto": "...", "subassunto": "...", "elemento": "...", "tipo_elemento": "artigo", "referencia": "CP, art. 2º", "tipo_de_questao": "literalidade da lei", "pegadinha": "...", "trecho": "...", "item_do_edital": "...", "dispositivo": "art. 2º do Código Penal"}]}"""


# Os conceitos ASSOCIADOS (§14, item 7 do novo.md): a questao ja tem o no
# principal, conferido; aqui se pede o que ELA TAMBEM cobra. Nunca entram na
# incidencia - la so conta a principal (decisao 86).
INSTRUCAO_ASSOCIADOS = """Voce recebe questoes reais da prova do meu cargo (Policia Penal / Agente Penitenciario de SC, banca FEPESE), cada uma com o no PRINCIPAL da arvore de conteudos em que ela ja foi classificada e conferida, e a arvore inteira (`arvore`).

Diga, para cada questao, os OUTROS conceitos que ela tambem cobra: os nos da arvore que aparecem no enunciado ou nas alternativas, alem do principal. E o que responde "quais conceitos aparecem associados".

Regras:
- use so nos da lista `arvore`, com o caminho escrito exatamente como esta la. No fora da lista sera RECUSADO;
- o associado e de assunto para baixo: a materia inteira nao e conceito;
- nunca o principal, nem um no acima ou abaixo dele: isso e o mesmo conceito;
- justifique cada um com o `trecho` da questao (do enunciado ou da alternativa) em que ele aparece;
- alternativa errada tambem conta: se ela fala de outro conceito, a questao o poe ao lado do principal;
- nao force: a questao que so cobra o principal responde "nos": []. Na duvida, deixe de fora.

Responda SOMENTE um JSON, no formato:
{"associados": [{"questao": "2019-q83", "nos": [{"no": "<caminho da arvore>", "trecho": "..."}]}]}"""



# A mesma tarefa, noutro acervo. O que muda e de QUEM e a prova, e para onde
# vai o numero: o complementar mostra o estilo da banca e NUNCA entra na
# incidencia da Policia Penal.
INSTRUCAO_CLASSIFICACAO_COMPLEMENTAR = INSTRUCAO_CLASSIFICACAO.replace(
    "Voce recebe questoes reais da prova do meu cargo (Policia Penal / Agente "
    "Penitenciario de SC, banca FEPESE), com o gabarito oficial, todas da mesma "
    "materia, e a arvore de conteudos dessa materia.",
    "Voce recebe questoes reais de OUTRO concurso da FEPESE (o acervo "
    "complementar: nao e a prova do meu cargo), com o gabarito, todas da mesma "
    "materia, e a arvore de conteudos dessa materia - a do MEU edital, que e "
    "onde elas serao penduradas. "
    "Isto serve para estudar o estilo da banca. O numero daqui vive numa linha "
    "separada e NUNCA e somado a incidencia da Policia Penal SC. Se o conteudo "
    "cobrado nao couber em nenhum assunto do meu edital, responda "
    '"status": "pendente" com o motivo - nao force.')


# As outras bancas (decisao 166): a mesma tarefa, e a prova e de outra banca.
# O numero daqui mede o MEU acerto no no e nunca o que a FEPESE cobra. A lei
# de outro estado ou de um municipio nao tem no na arvore: fica pendente.
INSTRUCAO_CLASSIFICACAO_OUTRAS_BANCAS = INSTRUCAO_CLASSIFICACAO.replace(
    "Voce recebe questoes reais da prova do meu cargo (Policia Penal / Agente "
    "Penitenciario de SC, banca FEPESE), com o gabarito oficial, todas da mesma "
    "materia, e a arvore de conteudos dessa materia.",
    "Voce recebe questoes reais de OUTRA BANCA (nao e a FEPESE, e nao e a prova "
    "do meu cargo), com o gabarito, todas da mesma materia, e a arvore de "
    "conteudos dessa materia - a do MEU edital, que e onde elas serao "
    "penduradas. "
    "Isto serve para eu treinar e medir o meu acerto em cada assunto, e NUNCA "
    "entra no que a FEPESE cobra. Se o conteudo cobrado nao couber em nenhum "
    "assunto do meu edital - inclusive lei de outro estado ou de um municipio "
    "(estatuto, lei organica, regimento) -, responda "
    '"status": "pendente" com o motivo - nao force.')


# No bloco generico a MATERIA tambem e pergunta: o caderno so diz
# "Conhecimentos Especificos", e a questao pode nem ser de materia minha.
INSTRUCAO_CLASSIFICACAO_GENERICA = """Voce recebe questoes reais de OUTRO concurso da FEPESE (o acervo complementar: nao e a prova do meu cargo), com o gabarito. O caderno NAO diz a materia delas: o bloco se chama "Conhecimentos Especificos" ou parecido. O nome do lote e so a suspeita que um termo levantou, e pode estar errado.

Para cada questao, diga em que materia DO MEU EDITAL ela cai, e classifique nela.

Regras:
- a MATERIA vai no campo `materia`, escrita exatamente como aparece em
  `outras_materias_do_edital`. O ASSUNTO e escolhido dentro da lista daquela
  materia, com o nome exatamente como esta la;
- **a questao que nao for de nenhuma materia do meu edital** (conteudo do
  cargo daquele concurso: pedagogia, enfermagem, contabilidade, informatica,
  atualidades...) recebe `"status": "pendente"` com o motivo. Isso e o
  esperado para a maioria: o termo so levantou suspeita. Nao force;
- no resto, valem as mesmas regras da classificacao normal: subassunto e
  elemento opcionais (elemento sem subassunto e recusado), `tipo_elemento` da
  lista `elementos`, `tipo_de_questao` da lista, `pegadinha`, e a
  justificativa com `trecho`, `item_do_edital` e `dispositivo`.

O numero daqui vive numa linha separada e NUNCA e somado a incidencia da Policia Penal SC.

Responda SOMENTE um JSON, no formato:
{"classificacoes": [{"questao": "2024-q31", "status": "classificada", "materia": "Direito Penal", "assunto": "...", "subassunto": "...", "tipo_de_questao": "conceito", "pegadinha": "...", "trecho": "...", "item_do_edital": "...", "dispositivo": "..."}]}"""


# As outras bancas sem materia no caderno (o Cebraspe, decisao 169): a
# materia e resposta, e o Portugues e o Raciocinio de outra banca ficam de
# fora (o seu pedido de 17/10).
INSTRUCAO_CLASSIFICACAO_GENERICA_OUTRAS_BANCAS = INSTRUCAO_CLASSIFICACAO_GENERICA.replace(
    'Voce recebe questoes reais de OUTRO concurso da FEPESE (o acervo complementar: '
    'nao e a prova do meu cargo), com o gabarito. O caderno NAO diz a materia delas: '
    'o bloco se chama "Conhecimentos Especificos" ou parecido. O nome do lote e so a '
    'suspeita que um termo levantou, e pode estar errado.',
    'Voce recebe questoes reais de OUTRA BANCA (nao e a FEPESE, e nao e a prova do '
    'meu cargo), com o gabarito, todas de um mesmo caderno. O caderno NAO diz a '
    'materia delas: so "Conhecimentos Basicos" ou "Especificos". Isto serve para eu '
    'treinar e medir o meu acerto em cada assunto, e NUNCA entra no que a FEPESE '
    'cobra. Portugues e Raciocinio Logico de outra banca nao interessam: responda '
    'pendente. Lei de outro estado ou de municipio, Direito Penal Militar, Civil, '
    'Tributario e legislacao da corporacao: pendente.').replace(
    "O numero daqui vive numa linha separada e NUNCA e somado a incidencia da "
    "Policia Penal SC.\n\n", "")


# A ficha de estudo (Etapa 6B, secao 11): o texto que o cronograma nao tem -
# o que ler, como pesquisar, o que entender e memorizar - e os nos da arvore
# que o tema cobre. O resto da ficha (incidencia, padroes, questoes reais,
# desempenho, prioridade) o radar calcula: a IA nao escreve numero do acervo.
INSTRUCAO_FICHA = """Voce recebe UM tema do meu cronograma de estudo para a Policia Penal SC (banca FEPESE): as faixas em que ele aparece, com o detalhe que o plano escreveu, os artigos-chave do dia quando houver, e a arvore de conteudos da materia, com quantas questoes reais o acervo tem em cada no (alvo = as provas do meu cargo; complementar = outras provas da FEPESE).

Escreva a FICHA DE ESTUDO do tema: o que eu preciso fazer para estudar exatamente isto, com comeco, meio e fim.

Regras:
- `nos`: os caminhos da arvore que este tema cobre, copiados EXATAMENTE da lista `arvore` do pedido. Escolha os nos do tema, e nao um no amplo que contenha outros temas (a materia inteira e recusada; um no dentro do outro tambem). Sem no que sirva, responda "nos": [] e diga por que - nao force. Justifique em `por_que_estes_nos`;
- `assunto` e `subassunto`: os nomes do edital, copiados da arvore (opcionais; subassunto exige assunto);
- `elemento`: a parte exata ("CF, art. 5º, caput e incisos I a XVI"; em Portugues, a regra; em Raciocinio, o tipo de problema), e `tipo_elemento` da lista `elementos`;
- `ler_exatamente`: o que ler, com os dispositivos e onde (o texto oficial, quando houver lei);
- `como_pesquisar`: 3 buscas para YouTube ou Google, do jeito que se digita;
- `entender`: os conceitos que eu preciso entender, curtos e objetivos;
- `memorizar`: o que decorar - prazos, fracoes, listas, excecoes -, com o dispositivo de cada um;
- `pegadinhas`: as confusoes comuns NESTE conteudo (o que costuma ser trocado ou invertido). NAO afirme o que a FEPESE faz: o padrao da banca sai do acervo, com o numero, e quem mostra e o sistema;
- `fonte_sugerida`: so quando NAO houver lei (Portugues, Raciocinio, doutrina): uma fonte de estudo, uma so;
- a lei pode ter mudado depois das provas de 2013 e 2019: escreva pelo texto VIGENTE e diga quando a mudanca importa;
- nada de previsao ("vai cair", "certamente", "a FEPESE sempre..."): sera RECUSADO;
- sem seguranca sobre um artigo ou um numero, nao escreva: um prazo errado ensina errado.

Responda SOMENTE um JSON, no formato:
{"ficha": {"tema": "...", "assunto": "...", "subassunto": "", "elemento": "...", "tipo_elemento": "...", "nos": ["..."], "por_que_estes_nos": "...", "ler_exatamente": "...", "como_pesquisar": ["..."], "entender": ["..."], "memorizar": ["..."], "pegadinhas": ["..."], "fonte_sugerida": ""}}"""


# O resumo do tema (R2, revisao final do estudo): o texto de uma tela para o
# caderno. A parte 1 (caiu ou nao caiu) o radar calcula na hora; a IA escreve
# as outras, e cada frase diz o que a sustenta.
INSTRUCAO_RESUMO = """Voce recebe UM tema do meu cronograma de estudo para a Policia Penal SC (banca FEPESE), com a ficha de estudo dele, o que as provas do meu cargo (2013 e 2019) mostram desse tema, as questoes reais do tema (com as alternativas e o gabarito oficial) e as de outras provas da FEPESE, separadas.

Escreva o RESUMO do tema: um texto curto, que caiba numa tela, para eu passar para o caderno antes da videoaula. Partes, nesta ordem:
- `dominar`: o que eu preciso dominar (3 a 6 frases curtas);
- `artigos`: os artigos ou regras-chave (2 a 6), cada um com o que ele diz;
- `como_cobra`: como a banca cobrou ESTE tema, so a partir das questoes reais do pedido, cada frase citando o codigo da questao ("2019-q51" nas provas do meu cargo; "FEPESE-2024-q8" nas outras provas da FEPESE, sempre com o prefixo, e dizendo que sao de outro concurso). Sem questao real no pedido, a parte e EXATAMENTE uma frase com o texto "{frase_sem_evidencia}" (com os acentos, igual) e a fonte "acervo";
- `pegadinhas`: as pegadinhas, cada uma com o codigo da questao real em que aparece; a confusao comum que nao vem de questao real leva a fonte "sem questão real";
- `basico`: SO quando o pedido diz que o tema NAO caiu: o basico do tema (2 a 4 frases). Quando caiu, nao escreva esta parte.

Regras:
- CADA frase tem `texto` e `fontes`: a lista do que a sustenta - o dispositivo ("CP, art. 13, § 2º"; "Regras de Mandela, regra 12.1"), a regra gramatical com a obra ("regra de concordancia - Pestana"), ou o codigo da questao real ("2013-q7"). Frase sem fonte sera RECUSADA;
- so cite questao que esta no pedido; ao citar o gabarito, escreva "2013-q7 (gabarito B)" e use a letra do gabarito oficial do pedido;
- escreva pelo texto VIGENTE da lei; se ela mudou depois da prova, diga isso na frase;
- nada de previsao ("vai cair", "certamente", "a FEPESE sempre..."): sera RECUSADO. O que a banca fez e o que as questoes do pedido mostram, e so;
- sem seguranca sobre um artigo, uma regra ou um numero, nao escreva a frase.

Responda SOMENTE um JSON, no formato:
{"resumo": {"dominar": [{"texto": "...", "fontes": ["..."]}], "artigos": [...], "como_cobra": [...], "pegadinhas": [...], "basico": [...]}}"""
# A frase do acervo mora so no origem.py (o teste dela vigia): entra aqui.
INSTRUCAO_RESUMO = INSTRUCAO_RESUMO.replace("{frase_sem_evidencia}", FRASE_SEM_EVIDENCIA)


# A traducao dos artigos "do meu jeito" (decisao 161, pedido de 12/10). O
# perfil (o jeito, as tres linhas, o tom) vem do config/linguagem.yml e entra
# no lugar de {perfil}; a regra de nao dizer o que o artigo nao diz e do
# radar, e fica aqui.
INSTRUCAO_TRADUCAO = """Voce recebe UM tema do meu cronograma de estudo para Policial Rodoviario Federal (PRF, banca Cebraspe, itens de Certo/Errado): os artigos que o tema cobre, as frases do resumo de cada artigo (o texto que eu ja tenho, e que NAO muda), como a banca cobrou o tema e as pegadinhas, os codigos das questoes reais do tema e os termos que ja estao no meu glossario.

Eu estudei esses artigos e nao entendi a linguagem. Escreva a TRADUCAO de cada artigo, do meu jeito:

{perfil}

Partes:
- `comece_por_aqui`: de 3 a 5 linhas, o mapa da aula para quem nunca viu o tema: que problema cada norma resolve, na vida real, e a ordem de leitura. Sem numero solto; a fonte de cada linha e o artigo do tema que ela resume (ou o art. 1º da norma, que diz o objeto dela);
- `normas`: so quando o tema tem MAIS DE UMA norma (ex.: o CTB e tres resolucoes do CONTRAN): uma linha por norma, `norma` escrita como no artigo ("Res. CONTRAN 945/2022", "CTB") e `do_que_trata` em ate 8 palavras ("amarração de cargas"). Os artigos da tela saem agrupados por norma, com este titulo. Com uma norma so, responda "normas": [];
- `itens`: um por artigo. Traduza CADA artigo da lista "AS FRASES DO RESUMO, POR ARTIGO"; outro artigo do tema (da lista "OS ARTIGOS QUE O TEMA COBRE") so se a ficha manda ler e ele ajuda a entender o tema. Cada item tem `artigo` (o dispositivo, do jeito "CP, art. 15"; "Res. CONTRAN 945/2022, art. 4º"; "Regras de Mandela, regra 12"; "Declaracao de Viena (1993), § 5") e as TRES linhas, sempre as tres:
  - `na_real`: o artigo em uma frase do dia a dia;
  - `exemplo`: uma cena concreta;
  - `na_prova`: o numero ou a palavra que a banca troca para derrubar.
- `nao_confunda`: SO quando o tema tem coisas parecidas que se confundem (ex.: tentativa, desistencia, arrependimento eficaz, arrependimento posterior, crime impossivel). Uma linha por coisa: `situacao` (a cena, curta), `o_que_e` (o nome e o artigo), `o_que_acontece` (a consequencia) e `fontes`. Sem coisas parecidas, responda "nao_confunda": [];
- `glossario`: os termos dificeis que aparecem nas frases dos artigos e que um leigo nao entende (ex.: "inescusavel", "dolo eventual"), um por termo: `termo` (como aparece no texto), `variantes` (plural ou outra forma que aparece no texto), `significado` (uma frase do dia a dia, no mesmo jeito) e `fontes`. NAO repita os termos da lista "TERMOS JA NO GLOSSARIO".

Regras - a traducao nunca diz o que o artigo nao diz:
- CADA linha tem `texto` e `fontes`. Linha sem texto ou sem fonte sera RECUSADA;
- o `na_real` e o `exemplo` citam SO o proprio artigo: as fontes deles sao o dispositivo do item ("CP, art. 15", ou um paragrafo ou inciso dele, "CP, art. 15, caput"), e nada mais - nem outro artigo, nem questao, nem sumula. Sera RECUSADO;
- o `na_prova` (e o `nao_confunda`) pode citar outro artigo DO TEMA, sumula, ou questao real da lista "QUESTOES QUE O NA PROVA PODE CITAR"; ao citar o gabarito, escreva "2019-q55 (gabarito E)" com a letra oficial da lista. Artigo de fora do tema, questao de fora da lista ou gabarito trocado serao RECUSADOS;
- so artigos do tema; um item por artigo;
- escreva pelo texto VIGENTE da lei; sem seguranca sobre um artigo, um numero ou um prazo, nao escreva a linha - um prazo errado ensina errado;
- sem palavrao (a lista do perfil e conferida) e sem previsao ("vai cair", "certamente", "o Cebraspe sempre..."): sera RECUSADO.

Responda SOMENTE um JSON, no formato:
{"traducao": {"comece_por_aqui": [{"texto": "...", "fontes": ["..."]}], "normas": [{"norma": "...", "do_que_trata": "..."}], "itens": [{"artigo": "CP, art. 15", "na_real": {"texto": "...", "fontes": ["CP, art. 15"]}, "exemplo": {"texto": "...", "fontes": ["CP, art. 15"]}, "na_prova": {"texto": "...", "fontes": ["CP, art. 15", "CP, art. 14, II"]}}], "nao_confunda": [{"situacao": "...", "o_que_e": "...", "o_que_acontece": "...", "fontes": ["..."]}], "glossario": [{"termo": "...", "variantes": [], "significado": "...", "fontes": ["..."]}]}}"""


# A dica da frase escondida (PRF-102, pedido do Gabriel de 30/11/2026).
INSTRUCAO_DICA = """Voce recebe UM tema do meu resumo de estudo para Policial Rodoviario Federal (PRF, banca Cebraspe, itens de Certo/Errado). Algumas frases do resumo citam uma questao real que esta GUARDADA para um simulado que mede o meu nivel (o diagnostico ou o fechamento). Essas frases ficam escondidas, porque contam o que a questao dizia e a resposta dela; so que com elas some tambem a licao, e eu preciso estudar agora.

Escreva, para CADA frase da lista "AS FRASES ESCONDIDAS", a DICA: a licao da frase, sem a questao. Um lembrete de estudo do tipo "Fator de seguranca da amarracao: no minimo 2 vezes o peso da carga".

Regras:
- a dica diz a REGRA que se aprende com a frase: o numero, o prazo, a excecao, quem faz o que, a diferenca entre duas coisas;
- a dica NUNCA conta a questao: nada de "o item", "a questao", "o enunciado", "gabarito", certo ou errado de um item, codigo de questao ("2019-q84") ou ano e numero de prova. Sera RECUSADA;
- a dica tambem nao diz o valor ou a palavra ERRADA que a questao usou: "no minimo 2 vezes o peso", e nunca "2 vezes, e nao 1,5"; "menor de 10 anos", e nunca "10, e nao 18". O certo, sozinho;
- quando a frase so conta itens ou diz a ordem de leitura ("Comece pela Res. 945/2022: foram 4 dos 8 itens das provas da PRF"), a dica e a mesma frase sem os codigos e sem o que os itens diziam;
- na linha do "Nao confunda" (situacao | o que e | o que acontece), a dica junta as tres colunas numa frase so;
- a dica nao diz nada que a frase e "O QUE O RESUMO JA DIZ" nao digam: nada de regra nova, numero novo ou artigo novo;
- `fontes`: o artigo (ou a regra) que sustenta a dica, escrito como no resumo ("Res. CONTRAN 945/2022, art. 4º"); so artigo que o resumo ja cita, nunca codigo de questao. Sem artigo seguro, use a fonte de artigo da propria frase;
- sem previsao ("vai cair", "certamente", "a banca costuma") e sem palavrao;
- curta: uma ou duas frases, no maximo 400 caracteres.

Responda SOMENTE um JSON, no formato:
{"dicas": [{"frase": "f1", "texto": "...", "fontes": ["..."]}]}"""


def texto_do_perfil(perfil: dict) -> str:
    """O perfil do config/linguagem.yml como vai para a instrucao."""
    linhas = ["O JEITO (config/linguagem.yml, que eu edito):"]
    linhas += [f"- {j}" for j in perfil.get("jeito") or []]
    nomes = {"na_real": "Na real", "exemplo": "Exemplo", "na_prova": "Na prova"}
    tres = perfil.get("linhas") or {}
    if tres:
        linhas.append("- sempre tres linhas por artigo: "
                      + "; ".join(f"{nomes.get(c, c)}: {t}" for c, t in tres.items()))
    if perfil.get("tom_aprovado"):
        linhas.append("- o TOM que eu aprovei (escreva o seu, NAO copie este): "
                      + " ".join(str(perfil["tom_aprovado"]).split()))
    if perfil.get("palavroes"):
        linhas.append("- palavras proibidas (a importacao confere): "
                      + ", ".join(str(p) for p in perfil["palavroes"]))
    return "\n".join(linhas)


def _como_responder(tipo: str, nivel: str | None = None) -> str:
    """O recado para quem responde. Vai dentro do arquivo, no topo."""
    if tipo == "partes_das_geradas":
        return (
            "Este arquivo foi gerado por `radar gerar --pedido --partes`. Para cada "
            "item de `pedidos`, siga a `instrucao`: escreva a `pegadinha` e, no item "
            "errado, o `como_ficaria_certo` de CADA item da lista `itens`, conferindo "
            "nos textos de `textos_da_lei` cujos ids estao em `textos_da_lei_do_pedido` "
            "(ou na copia oficial em `leis/`). Responda TODOS num unico arquivo JSON, "
            "no formato de `formato_da_resposta`: o mesmo `lote`, o `modelo` que "
            "escreveu e o `id` de cada pedido com a lista `itens` dele. Salve como "
            "data/resposta_ia.json e rode `radar gerar --importar data/resposta_ia.json`. "
            "Item sem pegadinha, item errado sem o como ficaria certo, ou id que nao e "
            "do pedido sera RECUSADO; o enunciado e o gabarito nao mudam."
        )
    if tipo == "dicas":
        return (
            "Este arquivo foi gerado por `radar fichas --pedido --dicas`. Para cada "
            "item de `pedidos`, siga a `instrucao` usando o texto de `pedido`: uma "
            "dica para cada frase da lista `frases` (pelo `id` dela, \"f1\"). "
            "Responda TODOS num unico arquivo JSON, no formato de "
            "`formato_da_resposta`: o mesmo `lote`, o `modelo` que escreveu (ex.: "
            "\"claude-opus-5-5\") e o `id` de cada pedido com a lista `dicas` dele. "
            "Salve como data/resposta_ia.json e rode `radar fichas --importar "
            "data/resposta_ia.json`. Dica com codigo de questao, que fala do item, "
            "da questao ou do gabarito, sem fonte, com artigo que o resumo nao cita, "
            "com previsao ou palavrao sera RECUSADA."
        )
    if tipo == "traducoes":
        return (
            "Este arquivo foi gerado por `radar fichas --pedido --traducoes`. Para "
            "cada item de `pedidos`, siga a `instrucao` usando o texto de `pedido`. "
            "Antes de escrever, confira cada artigo no texto oficial da lei. "
            "Responda TODOS num unico arquivo JSON, no formato de "
            "`formato_da_resposta`: o mesmo `lote`, o `modelo` que escreveu (ex.: "
            "\"claude-opus-5-5\") e o `id` de cada pedido com o objeto `traducao` "
            "dele. Salve como data/resposta_ia.json e rode `radar fichas --importar "
            "data/resposta_ia.json`. Linha sem texto ou sem fonte, 'na real' ou "
            "'exemplo' com fonte que nao e o proprio artigo, artigo que nao e do "
            "tema, questao fora da lista ou com gabarito trocado, palavrao ou "
            "previsao sera RECUSADO."
        )
    if tipo == "resumos":
        return (
            "Este arquivo foi gerado por `radar fichas --pedido --resumos`. Para "
            "cada item de `pedidos`, siga a `instrucao` usando o texto de `pedido` "
            "e as listas do proprio item. Responda TODOS num unico arquivo JSON, "
            "no formato de `formato_da_resposta`: o mesmo `lote`, o `modelo` que "
            "escreveu (ex.: \"claude-opus-5-5\") e o `id` de cada pedido com o "
            "objeto `resumo` dele. Salve como data/resposta_ia.json e rode "
            "`radar fichas --importar data/resposta_ia.json`. Frase sem fonte, "
            "questao que nao esta no pedido, gabarito diferente do oficial, "
            "'como a banca cobra' sem questao real ou texto de previsao sera "
            "RECUSADO."
        )
    if tipo == "fichas":
        return (
            "Este arquivo foi gerado por `radar fichas --pedido`. Para cada item "
            "de `pedidos`, siga a `instrucao` usando o texto de `pedido` e as "
            "listas do proprio item. Responda TODOS num unico arquivo JSON, no "
            "formato de `formato_da_resposta`: o mesmo `lote`, e o `id` de cada "
            "pedido com o objeto `ficha` dele. Salve como data/resposta_ia.json e "
            "rode `radar fichas --importar data/resposta_ia.json`. Ficha com no "
            "fora da arvore, sem o que ler, sem como pesquisar, sem o que "
            "entender ou memorizar, ou com texto de previsao sera RECUSADA."
        )
    if tipo == "classificacao":
        return (
            "Este arquivo foi gerado por `radar classificar --pedido`. Para cada "
            "item de `pedidos`, siga a `instrucao` usando o texto de `pedido` e as "
            "listas do proprio item. Responda TODOS num unico arquivo JSON, no "
            "formato de `formato_da_resposta`: o mesmo `lote`, e o `id` de cada "
            "pedido com a lista `classificacoes` dele. Salve como "
            "data/resposta_ia.json e rode `radar classificar --importar "
            "data/resposta_ia.json`. Classificacao com assunto fora do edital, "
            "tipo fora da lista, sem justificativa, ou de questao que nao estava "
            "no pedido sera RECUSADA."
        )
    if tipo == "associados":
        return (
            "Este arquivo foi gerado por `radar classificar --pedido --associados`. "
            "Para cada item de `pedidos`, siga a `instrucao` usando o texto de "
            "`pedido` e a `arvore` do item. Responda TODOS num unico arquivo JSON, "
            "no formato de `formato_da_resposta`: o mesmo `lote`, e o `id` de cada "
            "pedido com a lista `associados` dele. Salve como data/resposta_ia.json "
            "e rode `radar classificar --importar data/resposta_ia.json`. No fora "
            "da arvore, a materia inteira, o ramo da principal, conceito sem "
            "`trecho` ou questao que nao estava no pedido serao RECUSADOS."
        )
    if tipo == "niveis":
        return (
            "Este arquivo foi gerado por `radar gerar --pedido --classificar-nivel`. "
            "Para cada item de `pedidos`, siga a `instrucao` com as questoes da "
            "lista `questoes` do proprio item. Responda TODOS num unico arquivo "
            "JSON, no formato de `formato_da_resposta`: o mesmo `lote`, o `modelo` "
            "que escreveu (ex.: \"claude-opus-5-5\") e o `id` de cada pedido com a "
            "lista `niveis` dele, uma linha por questao, pela `questao` (a "
            "impressao). Salve como data/resposta_ia.json e rode `radar gerar "
            "--importar data/resposta_ia.json`. So o nivel, o porque e a suspeita: "
            "nao reescreva enunciado, alternativa nem gabarito. Nivel fora da "
            "lista, sem `por_que_o_nivel`, ou de questao que nao estava no pedido "
            "sera RECUSADO."
        )
    if tipo == "explicacoes":
        return (
            "Este arquivo foi gerado por `radar gerar --pedido --explicacoes`. "
            "Para cada item de `pedidos`, siga a `instrucao` usando o texto de "
            "`pedido`. Responda TODOS num unico arquivo JSON, no formato de "
            "`formato_da_resposta`: o mesmo `lote` deste arquivo, e o `id` de "
            "cada pedido com o objeto `explicacao` dele. Salve como "
            "data/resposta_ia.json e rode `radar gerar --importar "
            "data/resposta_ia.json`. Explicacao cuja `correta` nao for a letra "
            "do gabarito oficial, ou sem `fonte`, sera RECUSADA. No Certo/Errado "
            "(`formato: certo_errado`) a explicacao vem em partes, como a "
            "`instrucao` do pedido diz, e o `trecho_da_lei` que nao estiver no "
            "texto oficial do projeto e descartado."
        )
    if tipo == "certo_errado":
        return (
            "Este arquivo foi gerado por `radar gerar --pedido --certo-errado`. "
            "Para cada item de `pedidos`, siga a `instrucao` usando o texto de "
            "`pedido`, os `exemplos` (so o estilo: nao copie) e os textos de "
            "`textos_da_lei` cujos ids estao em `textos_da_lei_do_pedido`. "
            "Responda TODOS num unico arquivo JSON, no formato de "
            "`formato_da_resposta`: o mesmo `lote`, o `modelo` que escreveu (ex.: "
            "\"claude-opus-5-5\") e o `id` de cada pedido com a lista `questoes` "
            "dele, no maximo `quantas`. Salve como data/resposta_ia.json e rode "
            "`radar gerar --importar data/resposta_ia.json`. Item sem `artigo`, "
            "sem `explicacao`, com `resposta` que nao e c ou e, com `conteudo` "
            "fora dos nos do pedido, ou igual a um exemplo sera RECUSADO; no "
            "pedido com `com_partes`, tambem o item sem `pegadinha` e o item "
            "errado sem `como_ficaria_certo`. Os `ja_escritos` ja existem: nao "
            "repita nenhum."
        )
    campo = "questoes" if tipo == "questoes" else "macetes"
    comando = f"radar gerar --pedido --nivel {nivel}" if nivel else "radar gerar --pedido"
    texto = (
        f"Este arquivo foi gerado por `{comando}`. Para cada item de "
        "`pedidos`, siga a `instrucao` usando o texto de `pedido`. Responda "
        "TODOS os pedidos num unico arquivo JSON, no formato de "
        "`formato_da_resposta`: o mesmo `lote` deste arquivo, e o `id` de cada "
        f"pedido com a lista `{campo}` dele. Salve como data/resposta_ia.json e "
        "rode `radar gerar --importar data/resposta_ia.json`. "
    )
    if tipo == "questoes":
        texto += (
            "Questao sem o artigo da lei no campo `artigo` sera RECUSADA - nas "
            "Regras de Mandela, que nao tem artigo, cite a regra pelo numero "
            "(\"Regras de Mandela, regra 12.1\"); fora "
            "de Direito (Portugues, Raciocinio Logico), ponha ali a regra em "
            "que a resposta se apoia. Se nao tiver certeza do artigo, nao "
            "escreva a questao: a instrucao diz para deixar vazio, mas aqui "
            "vazio e recusado. Escreva no maximo `quantas` questoes por pedido."
        )
        if nivel:
            texto += (
                " Cada questao com `nivel` (facil, media ou dificil) e "
                "`por_que_o_nivel` (uma linha, pelo criterio da instrucao): sem "
                "os dois, ou com outro valor, ela sera RECUSADA. O pedido diz "
                "quantas de cada nivel (`niveis`); declare o nivel que a questao "
                "TEM, e nao o que foi pedido."
            )
    else:
        texto += (
            "Macete sem `fonte`, ou citando em `questoes` um codigo que nao "
            "esta no pedido, sera RECUSADO."
        )
    return texto


def _formato(tipo: str) -> dict:
    """O exemplo de resposta do lote, sempre com o `modelo`: e por ele que a
    procedencia diz quem escreveu (decisao 116). So o de resumos o tinha, e as
    82 geradas e 10 explicacoes de 06/10/2026 entraram sem o modelo."""
    formato = _formato_das_respostas(tipo)
    return {"lote": formato["lote"], "modelo": "<o modelo que escreveu>",
            **{chave: valor for chave, valor in formato.items() if chave != "lote"}}


def _formato_das_respostas(tipo: str) -> dict:
    if tipo == "dicas":
        dica = {"frase": "f1", "texto": "...", "fontes": ["Res. CONTRAN 945/2022, art. 4º"]}
        return {"lote": "<o lote deste arquivo>",
                "respostas": [{"id": "d1", "dicas": [dica]}]}
    if tipo == "partes_das_geradas":
        item = {"id": 123, "pegadinha": "...", "como_ficaria_certo": "...", "suspeita": ""}
        return {"lote": "<o lote deste arquivo>",
                "respostas": [{"id": "p1", "itens": [item]}]}
    if tipo == "traducoes":
        linha = {"texto": "...", "fontes": ["CP, art. 15"]}
        item = {"itens": [{"artigo": "CP, art. 15", "na_real": linha, "exemplo": linha,
                           "na_prova": {"texto": "...",
                                        "fontes": ["CP, art. 15", "2019-q55 (gabarito E)"]}}],
                "nao_confunda": [{"situacao": "...", "o_que_e": "...",
                                  "o_que_acontece": "...", "fontes": ["CP, art. 15"]}],
                "glossario": [{"termo": "...", "variantes": [], "significado": "...",
                               "fontes": ["CP, art. 21"]}]}
        return {"lote": "<o lote deste arquivo>", "modelo": "<o modelo que escreveu>",
                "respostas": [{"id": "t1", "traducao": item}]}
    if tipo == "resumos":
        frase = {"texto": "...", "fontes": ["CP, art. 13, § 2º", "2019-q51 (gabarito C)"]}
        item = {"dominar": [frase], "artigos": [frase], "como_cobra": [frase],
                "pegadinhas": [frase], "basico": []}
        return {"lote": "<o lote deste arquivo>", "modelo": "<o modelo que escreveu>",
                "respostas": [{"id": "r1", "resumo": item}]}
    if tipo == "fichas":
        item = {"tema": "<o tema do pedido>", "assunto": "...", "subassunto": "",
                "elemento": "...", "tipo_elemento": "...", "nos": ["..."],
                "por_que_estes_nos": "...", "ler_exatamente": "...",
                "como_pesquisar": ["..."], "entender": ["..."], "memorizar": ["..."],
                "pegadinhas": ["..."], "fonte_sugerida": ""}
        return {"lote": "<o lote deste arquivo>",
                "respostas": [{"id": "f1", "ficha": item}]}
    if tipo == "classificacao":
        item = {"questao": "2019-q51", "status": "classificada", "assunto": "...",
                "subassunto": "...", "elemento": "...", "tipo_elemento": "artigo",
                "referencia": "CP, art. 2º", "tipo_de_questao": "literalidade da lei",
                "pegadinha": "...", "trecho": "...", "item_do_edital": "...",
                "dispositivo": "art. 2º do Código Penal"}
        pendente = {"questao": "2019-q52", "status": "pendente", "motivo": "..."}
        return {"lote": "<o lote deste arquivo>",
                "respostas": [{"id": "c1", "classificacoes": [item, pendente]}]}
    if tipo == "associados":
        item = {"questao": "2019-q83",
                "nos": [{"no": "<caminho da arvore>", "trecho": "..."}]}
        return {"lote": "<o lote deste arquivo>",
                "respostas": [{"id": "a1", "associados": [item]}]}
    if tipo == "niveis":
        item = {"questao": "<a impressao da questao>", "nivel": "dificil",
                "por_que_o_nivel": "junta os arts. 39 e 41 da LEP, e as cinco "
                                   "alternativas soam plausiveis",
                "suspeita": ""}
        return {"lote": "<o lote deste arquivo>", "modelo": "<o modelo que escreveu>",
                "respostas": [{"id": "n1", "niveis": [item]}]}
    if tipo == "explicacoes":
        item = {"correta": "c", "explicacao": "...",
                "fonte": "art. 165 da Lei 9.503/1997"}
        item_ce = {"correta": "e", "veredito": "O item esta errado: ...",
                   "o_que_cobra": "...", "dispositivo": "CTB, art. 280",
                   "trecho_da_lei": "...", "pegadinha": "...",
                   "como_ficaria_certo": "...", "fonte": "art. 280 do CTB"}
        return {"lote": "<o lote deste arquivo>", "modelo": "<o modelo que escreveu>",
                "respostas": [{"id": "e1", "explicacao": item},
                              {"id": "e2", "explicacao": item_ce}]}
    if tipo == "certo_errado":
        item = {"enunciado": "...", "resposta": "e",
                "artigo": "CTB, art. 165, caput",
                "conteudo": "<um dos NOS do pedido, copiado igual>",
                "explicacao": "Errado: ... (CTB, art. 165).",
                "pegadinha": "...", "como_ficaria_certo": "..."}
        return {"lote": "<o lote deste arquivo>",
                "respostas": [{"id": "ce1", "questoes": [item]}]}
    if tipo == "questoes":
        # `conteudo` so e exigido no pedido com escopo (Etapa 5), e esta no
        # formato sempre: mostrar o campo e o que faz a resposta vir com ele.
        item = {"enunciado": "...", "alternativas": {
            "a": "...", "b": "...", "c": "...", "d": "...", "e": "..."},
            "resposta": "c", "artigo": "art. 41, XV, da Lei 7.210/1984",
            "conteudo": "<copie o CONTEUDO do pedido, quando houver>",
            "nivel": "media",
            "por_que_o_nivel": "a letra do art. 41, XV, com o prazo trocado"}
        return {"lote": "<o lote deste arquivo>",
                "respostas": [{"id": "p1", "questoes": [item]}]}
    item = {"assunto": "...", "regra": "...", "fonte": "art. 165 da Lei 9.503/1997",
            "pegadinha": "...", "questoes": ["2019-q66"]}
    return {"lote": "<o lote deste arquivo>",
            "respostas": [{"id": "m1", "macetes": [item]}]}


def _novo_lote(tipo: str, pedidos: list[dict], nivel: str | None = None) -> dict:
    agora_ = agora()
    for pedido in pedidos:
        if isinstance(pedido.get("instrucao"), str):
            pedido["instrucao"] = _com_o_alvo(pedido["instrucao"])
    return {
        "lote": f"{tipo}-{agora_:%Y%m%d-%H%M%S}",
        "tipo": tipo,
        "criado_em": agora_.isoformat(),
        **({"nivel": nivel} if nivel else {}),
        "como_responder": _como_responder(tipo, nivel),
        "formato_da_resposta": _formato(tipo),
        "pedidos": pedidos,
    }


def _com_o_alvo(instrucao: str) -> str:
    """As instrucoes vieram da PP: "a Policia Penal SC (banca FEPESE)", "outra
    prova da FEPESE", "as provas do meu cargo (2013 e 2019)". Na copia PMSC o
    alvo, a banca e as provas saem do config/alvo.yml (`nome_na_tela`); sem a
    chave, a instrucao fica como esta - e a da PP."""
    from radar import alvo

    if not alvo.principal().get("nome_na_tela"):
        return instrucao
    nome, provas, banca = alvo.nome_na_tela(), alvo.provas_na_tela(), alvo.banca_na_tela()
    bancas = alvo.bancas_do_principal()
    inteira = bancas[0] if bancas else banca
    trocas = [
        # O codigo do complementar e a sigla em maiuscula ("CEBRASPE-2021-q103",
        # fichas.CODIGO_DA_QUESTAO): "Cebraspe-2024-q8" nao seria reconhecido (PRF-74).
        ("FEPESE-2024-q8", f"{banca.upper()}-2024-q8"),
        ("Policia Penal / Agente Penitenciario de SC, banca FEPESE", f"{nome}, banca {inteira}"),
        ("a Policia Penal SC (banca FEPESE)", f"a {nome} (banca {inteira})"),
        ("Policia Penal SC", nome),
        ("depois das provas de 2013 e 2019", "depois de cada prova"),
        ("(2013 e 2019)", f"({provas})"),
    ]
    for velho, novo in trocas:
        instrucao = instrucao.replace(velho, novo)
    # O artigo vai junto com o nome: "da FEPESE" vira "do Cebraspe", e nao "da
    # Cebraspe" (PRF-83). So o artigo e a preposicao colados no nome mudam.
    contracoes = {"a": "", "da": "de", "na": "em", "pela": "por"}

    def com_artigo(achado: re.Match) -> str:
        palavra = achado.group(1)
        novo = alvo.banca_com_artigo(contracoes[palavra.lower()])
        return novo[0].upper() + novo[1:] if palavra[0].isupper() else novo

    instrucao = re.sub(r"\b(a|da|na|pela)\s+FEPESE\b", com_artigo, instrucao,
                       flags=re.IGNORECASE)
    return instrucao.replace("FEPESE", banca)


# --- montar o pedido --------------------------------------------------------

#: O que entra no pedido quando ele tem ESCOPO (Etapa 5, secoes 7 a 9). A
#: ordem de nao sair do escopo e a parte que importa, e ela vem com a exigencia
#: de cada questao DECLARAR o no e o dispositivo: e declarando que a importacao
#: pode recusar o que saiu, e e isso que faz a garantia ser verificavel em vez
#: de confianca.
INSTRUCAO_DO_ESCOPO = """
ESCOPO FECHADO - a regra mais importante deste pedido:

- toda questao tem de estar DENTRO do conteudo indicado em CONTEUDO, abaixo.
  Nao escreva questao de outro assunto da mesma materia, nem de um assunto
  vizinho, nem de um tema mais amplo que contenha este;
- se o escopo listar DISPOSITIVOS, cada questao tem de cobrar um deles;
- em cada questao, responda tambem:
    "conteudo": o caminho do conteudo, copiado igual ao que esta em CONTEUDO
                (se CONTEUDO listar mais de um caminho, copie o da questao);
    "artigo":   o dispositivo em que ela se apoia ("CTB, art. 165"), ou "" se
                voce nao tiver certeza - artigo inventado e pior que nenhum;
- se voce nao conseguir escrever a quantidade pedida SEM sair do escopo,
  escreva menos questoes. Faltar questao e um problema pequeno; questao de
  outro assunto estraga o treino, porque eu vou estudar achando que e isto.
"""


def _instrucao_com_escopo(instrucao: str, escopo, lei=None) -> str:
    """A instrucao original mais o escopo, o dispositivo e o link oficial."""
    if escopo.elementos:
        from radar import conteudos as arvore

        # Com elemento pedido, o conteudo de cada questao e um dos elementos,
        # e nao o no de cima: a importacao recusa o subassunto e o irmao.
        linhas = [instrucao, INSTRUCAO_DO_ESCOPO,
                  "CONTEUDO (um destes caminhos):",
                  *[f"  {e}" for e in escopo.elementos]]
        nomes = [arvore.partes(e)[-1] for e in escopo.elementos]
        linhas.append(f"DISPOSITIVOS: {'; '.join(nomes)}")
    else:
        linhas = [instrucao, INSTRUCAO_DO_ESCOPO, f"CONTEUDO: {escopo.no}"]
    if lei is not None:
        linhas.append(f"FONTE OFICIAL: {lei.titulo}")
        if lei.url:
            linhas.append(f"TEXTO DA LEI: {lei.url}")
        if lei.nota:
            # A ressalva do config/leis.yml (lei revogada, data divergente): se
            # ela existe, a IA tem de saber antes de escrever a questao.
            linhas.append(f"ATENCAO: {lei.nota}")
    return "\n".join(linhas)


def pedido_de_questoes(materia: str | None = None, quantas: int = 5,
                       semente: int | None = None, escopo=None,
                       modo: str | None = None,
                       nivel: str = niveis.MISTURADA) -> dict:
    """Os mesmos pedidos que o `--valendo` mandaria a API, todos num lote.

    Sai do mesmo `geradas.preparar`: a escolha da questao de base, o modo do
    zero, a divisao em chamadas e a parte de cada nivel sao os de sempre. O
    que muda e so quem responde.
    """
    plano = geradas.preparar(materia, quantas, semente, escopo=escopo, modo=modo,
                             nivel=nivel)
    pedidos = []
    textos: dict[str, dict] = {}
    for numero, pedido in enumerate(plano["pedidos"], start=1):
        se_escopo = pedido.get("escopo")
        if pedido["modo"] == "do_zero":
            instrucao = gerador.INSTRUCAO_DO_ZERO
            corpo = gerador._montar_pedido_do_zero(
                pedido["materia"], pedido.get("assunto"),
                pedido.get("exemplos") or [], pedido["quantas"],
            )
            base = {"materia": pedido["materia"], "assunto": pedido.get("assunto"),
                    "origem_impressao": None, "origem_chave": None}
        else:
            questao = pedido["questao"]
            instrucao = gerador.INSTRUCAO_VARIACAO
            corpo = gerador._montar_pedido_variacao(questao, pedido["quantas"])
            # Com escopo, a materia e o assunto vem do pedido (os do escopo);
            # no pedido amplo, sem escopo, continuam os da questao de base.
            base = {"materia": pedido.get("materia") or questao.materia,
                    "assunto": pedido.get("assunto") or getattr(questao, "assunto", None),
                    "origem_impressao": questao.impressao,
                    # A chave diz QUAL questao foi: o enunciado sozinho se
                    # repete em questoes diferentes da mesma prova.
                    "origem_chave": chave_da_questao(questao.enunciado,
                                                     questao.alternativas)}
        if se_escopo is not None:
            instrucao = _instrucao_com_escopo(instrucao, se_escopo,
                                              pedido.get("lei"))
        texto_da_lei = _texto_da_lei(se_escopo, textos)
        if texto_da_lei:
            instrucao += INSTRUCAO_DO_TEXTO_DA_LEI.format(id=texto_da_lei)
        instrucao = _com_a_banca_do_alvo(instrucao)
        # O nivel por ultimo (decisao 151): quantas de cada, e os criterios.
        instrucao = gerador.instrucao_com_nivel(instrucao, pedido.get("niveis"))
        pedidos.append({
            "id": f"p{numero}", "modo": pedido["modo"],
            "quantas": pedido["quantas"], **base,
            # O escopo viaja NO PEDIDO, pelo caminho de nomes: e contra ele que
            # a importacao recusa questao de fora, e o arquivo do pedido e o
            # que fica para eu auditar depois.
            "modo_do_pedido": plano["modo_do_pedido"],
            "conteudo": pedido.get("conteudo"),
            "escopo": se_escopo.no if se_escopo is not None else None,
            "escopo_dispositivos": list(se_escopo.elementos) if se_escopo is not None else [],
            "base": pedido.get("base"),
            "evidencia_da_base": pedido.get("evidencia_da_base"),
            "niveis": pedido.get("niveis"),
            "texto_da_lei": texto_da_lei,
            "instrucao": instrucao, "pedido": corpo,
        })
    lote = _novo_lote("questoes", pedidos, nivel)
    if textos:
        # Uma vez por lote, e nao por pedido: o Decreto 1.601 inteiro tem 140
        # mil letras, e dez questoes dele sao quatro pedidos.
        lote["textos_da_lei"] = textos
        lote["como_responder"] += (" Os pedidos com `texto_da_lei` escrevem SO pelo texto "
                                   "da lei em `textos_da_lei`, pelo id.")
    return lote


#: O que o pedido ganha quando o no tem o texto da lei (decisao PMSC-8).
INSTRUCAO_DO_TEXTO_DA_LEI = """

O TEXTO VIGENTE: os artigos deste conteudo estao em
`textos_da_lei["{id}"]` deste arquivo (sem o que foi revogado). Escreva a
questao SO pelo que esta nele: nada de redacao antiga, de outra lei ou de
memoria. O "artigo" de cada questao e um artigo desse texto, e a resposta
certa se confere lendo esse artigo. Cobre a letra da lei, o detalhe que
derruba (o prazo, o numero, quem e competente) e a excecao a regra (o
"salvo", o "exceto", o "ressalvado")."""


def _texto_da_lei(escopo, textos: dict) -> str | None:
    """O id do texto da lei do escopo em `textos` (que ganha o texto na
    primeira vez), ou None quando o no nao tem texto na lista."""
    if escopo is None:
        return None
    from radar import textos_de_lei

    achado = textos_de_lei.do_no(escopo.no)
    if achado is None:
        return None
    id_ = f"t{len(textos) + 1}"
    for chave, ja in textos.items():
        if ja["arquivo"] == achado.arquivo and ja["artigos"] == achado.artigos:
            return chave
    textos[id_] = {"fonte": achado.fonte, "url": achado.url, "arquivo": achado.arquivo,
                   "artigos": achado.artigos, "texto": achado.texto}
    return id_


def _com_a_banca_do_alvo(instrucao: str) -> str:
    """A instrucao herdada da PP diz "da banca FEPESE"; o exemplo e a base
    sao da banca do alvo (na copia PMSC, o Instituto AOCP)."""
    from radar import alvo

    bancas = alvo.bancas_do_principal()
    if not bancas or bancas[0].upper() == "FEPESE":
        return instrucao
    return instrucao.replace("da banca FEPESE", f"da banca {bancas[0]}")


# --- o Certo/Errado do Cebraspe, por aula do cronograma (PRF-40) ---------------------
#
# O `pedido_de_questoes` e o da multipla escolha: varia uma questao real com
# cinco alternativas. O Certo/Errado vai por AULA: a unidade do cronograma e o
# tema da teoria, e e pelos nos da ficha dele que a faixa sorteia as geradas
# (decisao 71). Cada pedido leva o texto vigente da lei desses nos e os itens
# reais do Cebraspe do tema como exemplo de estilo.

#: Quantos itens de Certo/Errado cada aula pede de uma vez: os 15 da Fixacao e
#: os 20 da Aprendizagem do mesmo dia, sem repetir item. As revisoes R+7 e R+30
#: repetem, as erradas primeiro (decisao 142). O pedido completa ate aqui,
#: contando os reais de treino e as geradas que o tema ja tem.
ITENS_POR_AULA = 35

#: Quantos itens reais vao de exemplo em cada pedido: o bastante para mostrar o
#: estilo do tema, e pouco para nao virar molde.
EXEMPLOS_POR_AULA = 12


def _aulas(materia: str, temas: list[str] | None = None):
    """[(data, faixa de teoria)] das aulas da materia no cronograma, uma por
    tema, na ordem do plano. Com `temas`, so as daqueles titulos."""
    from radar import cronograma as plano_de_estudo

    vistas, aulas = set(), []
    for dia in plano_de_estudo.carregar().dias:
        for faixa in dia.manha:
            if (faixa.tipo == "teoria" and faixa.materia == materia
                    and faixa.titulo not in vistas
                    and (not temas or faixa.titulo in temas)):
                vistas.add(faixa.titulo)
                aulas.append((dia.data, faixa))
    return aulas


def titulos_das_aulas() -> set[tuple[str, str]]:
    """{(materia, titulo)} das aulas de teoria do cronograma, pelo mesmo
    criterio do `_aulas`: e por elas que o pedido de Certo/Errado sai (a faixa
    so mostra o comando do tema que tem aula, PRF-48)."""
    from radar import cronograma as plano_de_estudo

    return {(faixa.materia, faixa.titulo)
            for dia in plano_de_estudo.carregar().dias for faixa in dia.manha
            if faixa.tipo == "teoria"}


def _geradas_de_certo_errado_por_id(nos: list[str],
                                    nivel: str | None = None) -> dict[int, str]:
    """{id: enunciado} das geradas de Certo/Errado valendo dentro dos nos; com
    `nivel`, so as daquele nivel (PRF-118)."""
    return {i: enunciado for i, enunciado, do_nivel in _geradas_de_certo_errado_dos_nos(nos)
            if nivel is None or do_nivel == nivel}


def _geradas_de_certo_errado(nos: list[str], nivel: str | None = None) -> int:
    """Quantas geradas de Certo/Errado ja valem dentro dos nos (nao rejeitada,
    com resposta): sao as que a faixa ja tem para sortear. Com `nivel`, so
    as daquele nivel (PRF-118)."""
    return len(_geradas_de_certo_errado_por_id(nos, nivel))


def _geradas_de_certo_errado_dos_nos(nos: list[str]) -> list[tuple[int, str, str | None]]:
    """(id, enunciado, nivel) das geradas de Certo/Errado valendo dentro dos nos."""
    from sqlalchemy import select

    from radar.conteudos import SEPARADOR
    from radar.models import QuestaoGerada

    criar_tabelas()
    with sessao() as s:
        linhas = s.execute(
            select(QuestaoGerada.id, QuestaoGerada.conteudo, QuestaoGerada.alternativas,
                   QuestaoGerada.enunciado, QuestaoGerada.nivel)
            .where(QuestaoGerada.rejeitada.is_(False))
            .where(QuestaoGerada.resposta.is_not(None))
            .where(QuestaoGerada.conteudo.is_not(None))).all()
    return [(i, enunciado, nivel) for i, conteudo, alternativas, enunciado, nivel in linhas
            if questoes_certo_errado.e_certo_errado(alternativas)
            and any(conteudo == n or conteudo.startswith(n + SEPARADOR) for n in nos)]


def pedido_de_certo_errado(materia: str, ate: int = ITENS_POR_AULA,
                           temas: list[str] | None = None,
                           novas: int | None = None,
                           nivel: str = niveis.MISTURADA) -> dict:
    """Um pedido por aula da materia que tem menos de `ate` itens de treino.

    Os itens de treino sao os reais de Certo/Errado do complementar dentro dos
    nos da ficha (`certo_errado.do_tema`, os mesmos do botao da faixa) e as
    geradas de Certo/Errado que ja estao la. Aula sem ficha fica de fora: sem
    os nos dela, nao ha como fechar o escopo. A prova da PRF (o alvo) nao vai
    de exemplo: e ela que mede, e item variado dela treinaria a resposta.

    Com `novas` (PRF-48), a conta e outra: completa a aula ate `novas` geradas
    que eu NUNCA fiz - e o botao "IA" da faixa, que nao repete. Ai o pedido
    leva as geradas que ja existem (`ja_escritos`), para a IA nao repetir.

    O nivel (PRF-118): todo item novo declara o seu, como na multipla escolha
    (decisao 151). Misturada divide os pedidos em partes iguais; com um nivel
    so ("dificil"), a conta e so das geradas DAQUELE nivel - as reais nao tem
    nivel, e nao entram nela.
    """
    from radar import fichas as fichas_puras
    from radar import textos_de_lei
    from radar.servico import certo_errado
    from radar.servico import fichas as servico_fichas
    from radar.servico import metricas

    escritas = servico_fichas.carregar()
    lei = leis.da_materia(materia)
    ja_fiz = set(metricas.ultimas_das_geradas()) if novas is not None else set()
    textos: dict[str, dict] = {}
    pedidos, sem_ficha = [], []
    aulas = _aulas(materia, temas)
    for data, faixa in aulas:
        escrita = fichas_puras.da_faixa(faixa, escritas)
        if escrita is None or not escrita.nos:
            sem_ficha.append(faixa.titulo)
            continue
        nos = list(escrita.nos)
        reais = certo_errado.do_tema(nos)
        ja_escritos = {}
        um_nivel = nivel if nivel in niveis.NIVEIS else None
        if novas is None:
            ja = _geradas_de_certo_errado(nos, um_nivel)
            quantas = ate - ja - (0 if um_nivel else len(reais))
        else:
            ja_escritos = _geradas_de_certo_errado_por_id(nos)
            do_nivel = _geradas_de_certo_errado_por_id(nos, um_nivel) if um_nivel else ja_escritos
            ja = sum(1 for i in do_nivel if i not in ja_fiz)
            quantas = novas - ja
        if quantas <= 0:
            continue
        contagem = niveis.dividir(quantas, nivel)

        ids = []
        for achado in (t for no in nos for t in textos_de_lei.todos_do_no(no)):
            id_ = next((chave for chave, t in textos.items()
                        if t["arquivo"] == achado.arquivo and t["artigos"] == achado.artigos),
                       None)
            if id_ is None:
                id_ = f"t{len(textos) + 1}"
                textos[id_] = {"fonte": achado.fonte, "url": achado.url,
                               "arquivo": achado.arquivo, "artigos": achado.artigos,
                               "texto": achado.texto}
            if id_ not in ids:
                ids.append(id_)

        # A impressao e a mesma da questao gerada: e por ela que a importacao
        # recusa o item que so copiou um exemplo.
        exemplos = [{"enunciado": i.enunciado, "gabarito": i.gabarito,
                     "impressao": impressao_de(i.enunciado)}
                    for i in reais[:EXEMPLOS_POR_AULA]]
        corpo = "\n".join([
            f"AULA: {faixa.titulo} ({data:%d/%m/%Y})",
            f"MATERIA: {materia}",
            "NOS (o `conteudo` de cada item e um destes, copiado igual):",
            *[f"  {n}" for n in nos],
            f"ONDE LER: {escrita.ler_exatamente}" if escrita.ler_exatamente else "",
            # A ressalva do config/leis.yml, como no pedido de multipla escolha
            # (_instrucao_com_escopo): a apreensao do veiculo no CTB (PRF-75).
            f"ATENCAO: {lei.nota}" if lei is not None and lei.nota else "",
            f"QUANTOS: {quantas}",
        ]).strip()
        pedidos.append({
            "id": f"ce{len(pedidos) + 1}", "formato": "certo_errado",
            # A pegadinha e o "como ficaria certo" vem junto (PRF-51).
            "com_partes": True,
            "modo": "do_zero", "quantas": quantas, "materia": materia,
            "assunto": None, "origem_impressao": None, "origem_chave": None,
            "tema": faixa.titulo, "data_da_aula": data.isoformat(),
            "modo_do_pedido": "treino",
            # O escopo e o assunto da teoria; os nos da ficha sao os
            # dispositivos: e contra eles que a importacao confere o item.
            "conteudo": faixa.conteudo, "escopo": faixa.conteudo,
            "escopo_dispositivos": nos,
            "base": "fonte_oficial" if ids else "item_do_edital",
            "evidencia_da_base": "nenhuma",
            # Todo item novo declara o nivel (PRF-118); a importacao recusa o
            # que vier sem ele.
            "niveis": contagem,
            "reais_de_treino": len(reais),
            "geradas_que_ja_tem": len(ja_escritos) if novas is not None else ja,
            **({"geradas_que_nao_fiz": ja} if novas is not None else {}),
            "textos_da_lei_do_pedido": ids,
            "exemplos": exemplos,
            # Os itens que a IA ja escreveu para a aula: o pedido e de itens
            # NOVOS, e a instrucao manda nao repetir nenhum (PRF-48).
            **({"ja_escritos": sorted(ja_escritos.values())} if ja_escritos else {}),
            "instrucao": gerador.instrucao_com_nivel(gerador.INSTRUCAO_CERTO_ERRADO,
                                                     contagem, certo_errado=True),
            "pedido": corpo,
        })
    lote = _novo_lote("certo_errado", pedidos)
    lote["nivel"] = nivel
    lote["ate"] = ate
    if novas is not None:
        lote["novas"] = novas
    lote["sem_ficha"] = sem_ficha
    # O titulo pedido que nao e aula de teoria da materia (a faixa so mostra o
    # comando do tema que tem aula; o terminal avisa o resto).
    achadas = {faixa.titulo for _data, faixa in aulas}
    lote["sem_aula"] = [t for t in (temas or []) if t not in achadas]
    if textos:
        lote["textos_da_lei"] = textos
    return lote


# --- as partes das geradas antigas (PRF-54) -------------------------------------
#
# As 3.399 geradas de Certo/Errado de antes da PRF-51 tem o porque, mas nao a
# pegadinha nem o "como ficaria certo". O pedido manda cada item com o gabarito
# e o porque, e a IA escreve so as duas partes; o item nao muda.

#: Itens por pedido: o no inteiro, cortado neste tamanho.
ITENS_POR_PEDIDO_DE_PARTES = 50


def _geradas_sem_partes(materia: str | None = None) -> list:
    """As geradas de Certo/Errado valendo que ainda nao tem a pegadinha, na
    ordem do no e do id."""
    from sqlalchemy import select

    from radar.conteudos import SEPARADOR
    from radar.models import QuestaoGerada

    criar_tabelas()
    with sessao() as s:
        geradas = list(s.scalars(
            select(QuestaoGerada)
            .where(QuestaoGerada.rejeitada.is_(False))
            .where(QuestaoGerada.resposta.is_not(None))
            .where(QuestaoGerada.pegadinha.is_(None))
            .order_by(QuestaoGerada.conteudo, QuestaoGerada.id)))
    return [q for q in geradas
            if questoes_certo_errado.e_certo_errado(q.alternativas)
            and (not materia or (q.conteudo or q.materia or "").split(SEPARADOR)[0] == materia)]


def pedido_de_partes(materia: str | None = None) -> dict:
    """Um pedido por no (cortado em ITENS_POR_PEDIDO_DE_PARTES) com as geradas
    de Certo/Errado sem a pegadinha: o item, o gabarito, o apoio e o porque, e
    o texto da lei do no quando o projeto o tem."""
    from itertools import groupby

    from radar import textos_de_lei

    textos: dict[str, dict] = {}
    pedidos = []
    for no, grupo in groupby(_geradas_sem_partes(materia), key=lambda q: q.conteudo or q.materia):
        grupo = list(grupo)
        ids = []
        for achado in textos_de_lei.todos_do_no(no or ""):
            id_ = next((chave for chave, t in textos.items()
                        if t["arquivo"] == achado.arquivo and t["artigos"] == achado.artigos), None)
            if id_ is None:
                id_ = f"t{len(textos) + 1}"
                textos[id_] = {"fonte": achado.fonte, "url": achado.url,
                               "arquivo": achado.arquivo, "artigos": achado.artigos,
                               "texto": achado.texto}
            if id_ not in ids:
                ids.append(id_)
        for inicio in range(0, len(grupo), ITENS_POR_PEDIDO_DE_PARTES):
            pedidos.append({
                "id": f"p{len(pedidos) + 1}", "formato": "partes", "conteudo": no,
                "materia": (no or "").split(" > ")[0],
                "itens": [{"id": q.id, "enunciado": q.enunciado,
                           "resposta": questoes_certo_errado.ALTERNATIVAS[q.resposta],
                           "artigo": q.artigo, "explicacao": q.explicacao}
                          for q in grupo[inicio:inicio + ITENS_POR_PEDIDO_DE_PARTES]],
                "textos_da_lei_do_pedido": ids,
                "instrucao": gerador.INSTRUCAO_PARTES,
            })
    lote = _novo_lote("partes_das_geradas", pedidos)
    if textos:
        lote["textos_da_lei"] = textos
    return lote


def _importar_partes(lote: dict, respostas: list[dict], modelo: str) -> dict:
    """Grava a pegadinha e, no item errado, o "como ficaria certo" das geradas
    do pedido, com a procedencia (regra 2). So preenche o que esta vazio: a
    parte que ja existe (a da PRF-51, ou de um lote anterior) nao e trocada."""
    from sqlalchemy import select

    from radar import acervo
    from radar.models import QuestaoGerada

    por_id = {p["id"]: {i["id"] for i in p["itens"]} for p in lote["pedidos"]}
    aceitas, recusas, suspeitas = {}, [], []
    for resposta in respostas:
        do_pedido = por_id.get(resposta.get("id"))
        if do_pedido is None:
            recusas.append(f"{resposta.get('id')}: nao existe esse pedido no lote")
            continue
        for item in resposta.get("itens") or []:
            if not isinstance(item, dict):
                continue
            ident = item.get("id")
            onde = f"{resposta['id']}, item {ident}"
            if ident not in do_pedido:
                recusas.append(f"{onde}: o item nao e deste pedido")
                continue
            pegadinha = " ".join(str(item.get("pegadinha") or "").split())
            if not pegadinha:
                recusas.append(f"{onde}: sem a pegadinha")
                continue
            aceitas[ident] = (pegadinha,
                              " ".join(str(item.get("como_ficaria_certo") or "").split()),
                              " ".join(str(item.get("suspeita") or "").split()))

    gravadas = repetidas = 0
    criar_tabelas()
    with sessao() as s:
        for q in s.scalars(select(QuestaoGerada).where(QuestaoGerada.id.in_(list(aceitas)))):
            pegadinha, ficaria, suspeita = aceitas[q.id]
            if suspeita:
                suspeitas.append((q.impressao, q.conteudo, suspeita))
            if q.pegadinha:
                repetidas += 1
                continue
            if q.resposta == "e" and not ficaria:
                recusas.append(f"item {q.id}: item errado sem o como ficaria certo")
                continue
            q.pegadinha = pegadinha
            q.como_ficaria_certo = ficaria if q.resposta == "e" else None
            q.partes_procedencia = modelo
            gravadas += 1
    if gravadas:
        acervo.exportar_geradas()
    return {"gravadas": gravadas, "repetidas": repetidas, "recusas": recusas,
            "suspeitas": suspeitas}


#: Quantas questoes vao num pedido da classificacao de nivel: o bastante para
#: o lote de uma materia caber em poucos pedidos, e pouco para quem responde
#: ler cada uma com cuidado.
QUESTOES_POR_PEDIDO_DE_NIVEL = 40


def instrucao_da_classificacao_de_nivel(certo_errado: bool = False) -> str:
    """A instrucao da classificacao das geradas que nao tem nivel (decisao
    151): os mesmos criterios do pedido de gerar, do `radar.niveis`. O item
    de Certo/Errado tem a instrucao e os criterios dele (PRF-118): a de
    multipla escolha falava em alternativa marcada."""
    if certo_errado:
        return _instrucao_do_nivel_de_certo_errado()
    criterios = "\n".join(niveis.criterios())
    return f"""Voce recebe questoes de TREINO que uma IA escreveu para um concurso publico brasileiro (banca FEPESE), com o gabarito que a propria IA deu.

De a cada questao um NIVEL, pelos criterios abaixo, e justifique em uma linha.

{criterios}
{niveis.CRITERIO_FORA_DO_DIREITO}

Regras:
- so o nivel: NAO reescreva o enunciado, as alternativas nem o gabarito;
- o nivel e o que a questao E, pelo criterio - nao o que voce acha que ela
  deveria ser;
- "por_que_o_nivel": uma linha, dizendo o que no criterio a pos ali (o artigo
  so, a troca sutil, os dois dispositivos, a excecao);
- se, ao ler, voce desconfiar do gabarito ou da lei (a alternativa marcada nao
  e a certa, o artigo citado nao diz isso, a lei mudou), escreva o motivo em
  "suspeita"; senao, "". A suspeita so e listada para conferir: nada e
  apagado nem corrigido por ela.

Responda SOMENTE um JSON, no formato:
{{"niveis": [{{"questao": "<a impressao>", "nivel": "media", "por_que_o_nivel": "...", "suspeita": ""}}]}}"""


def _instrucao_do_nivel_de_certo_errado() -> str:
    """A classificacao do item de Certo/Errado (PRF-118). "FEPESE" vira a
    banca do alvo no `_novo_lote`, como nas outras instrucoes."""
    criterios = "\n".join(niveis.criterios(certo_errado=True))
    return f"""Voce recebe itens de Certo/Errado de TREINO que uma IA escreveu para um concurso publico brasileiro (banca FEPESE), cada um com o gabarito que a propria IA deu ("resposta": c = Certo, e = Errado).

De a cada item um NIVEL, pelos criterios abaixo, e justifique em uma linha.

{criterios}
{niveis.CRITERIO_FORA_DO_DIREITO}

Regras:
- so o nivel: NAO reescreva o item nem o gabarito;
- o nivel e o que o item E, pelo criterio - nao o que voce acha que ele
  deveria ser; o gabarito nao decide o nivel (o item Certo tambem pode ser
  dificil: a excecao dita certa);
- "por_que_o_nivel": uma linha curta, dizendo o que no criterio o pos ali (a
  letra de um artigo so, a troca sutil, os dois dispositivos, a excecao, o
  caso concreto, a generalizacao);
- se, ao ler, voce desconfiar do gabarito ou da lei (o item dado como Certo
  esta errado, o artigo citado nao diz isso, a lei mudou), escreva o motivo
  em "suspeita"; senao, "". A suspeita so e listada para conferir: nada e
  apagado nem corrigido por ela.

Responda SOMENTE um JSON, no formato:
{{"niveis": [{{"questao": "<a impressao>", "nivel": "media", "por_que_o_nivel": "...", "suspeita": ""}}]}}"""


def materias_sem_nivel() -> dict[str, int]:
    """{materia: quantas geradas valendo ainda sem nivel}."""
    from radar.models import QuestaoGerada
    from sqlalchemy import func, select

    criar_tabelas()
    with sessao() as s:
        linhas = s.execute(
            select(QuestaoGerada.materia, func.count())
            .where(QuestaoGerada.rejeitada.is_(False))
            .where(QuestaoGerada.nivel.is_(None))
            .group_by(QuestaoGerada.materia)).all()
    return {materia or "sem materia": n for materia, n in sorted(linhas, key=lambda l: str(l[0]))}


def pedido_de_niveis(materia: str) -> dict:
    """A classificacao de nivel das geradas de uma materia que ainda nao tem
    nivel (decisao 151), em pedidos de QUESTOES_POR_PEDIDO_DE_NIVEL. Rodar de
    novo pede so as que continuam sem nivel. A rejeitada fica de fora: ela ja
    saiu do sorteio."""
    from radar.models import QuestaoGerada
    from sqlalchemy import select

    criar_tabelas()
    with sessao() as s:
        geradas_sem_nivel = list(s.scalars(
            select(QuestaoGerada)
            .where(QuestaoGerada.materia == materia)
            .where(QuestaoGerada.rejeitada.is_(False))
            .where(QuestaoGerada.nivel.is_(None))
            .order_by(QuestaoGerada.conteudo, QuestaoGerada.impressao)))
        # O item de Certo/Errado vai em pedido proprio, com a instrucao dele
        # (PRF-118), e sem as "alternativas" (sao so Certo e Errado).
        de_certo_errado, de_multipla_escolha = [], []
        for q in geradas_sem_nivel:
            if questoes_certo_errado.e_certo_errado(q.alternativas):
                de_certo_errado.append(
                    {"questao": q.impressao, "conteudo": q.conteudo, "artigo": q.artigo,
                     "enunciado": q.enunciado, "resposta": q.resposta})
            else:
                de_multipla_escolha.append(
                    {"questao": q.impressao, "conteudo": q.conteudo, "artigo": q.artigo,
                     "enunciado": q.enunciado, "alternativas": q.alternativas,
                     "resposta": q.resposta})
    pedidos = []
    for questoes, certo_errado in ((de_multipla_escolha, False), (de_certo_errado, True)):
        instrucao = instrucao_da_classificacao_de_nivel(certo_errado)
        for inicio in range(0, len(questoes), QUESTOES_POR_PEDIDO_DE_NIVEL):
            pedidos.append({"id": f"n{len(pedidos) + 1}", "materia": materia,
                            "instrucao": instrucao,
                            "questoes": questoes[inicio:inicio + QUESTOES_POR_PEDIDO_DE_NIVEL]})
    return _novo_lote("niveis", pedidos)


def _importar_niveis(lote: dict, respostas: list[dict], modelo: str) -> dict:
    """Grava SO o nivel, o porque, a procedencia e a suspeita (decisao 151):
    o enunciado, as alternativas e o gabarito nao mudam, porque o codigo nao
    toca neles. A suspeita so e listada; nada e rejeitado por ela."""
    por_id = {p["id"]: p for p in lote["pedidos"]}
    aceitos, recusas, vistas = [], [], set()
    for resposta in respostas:
        pedido = por_id.get(resposta.get("id"))
        if pedido is None:
            recusas.append(f"{resposta.get('id')}: nao existe esse pedido no lote")
            continue
        do_pedido = {q["questao"]: q for q in pedido.get("questoes") or []}
        for item in resposta.get("niveis") or []:
            if not isinstance(item, dict):
                continue
            questao = str(item.get("questao") or "")
            onde = f"{pedido['id']}/{questao[:8] or '?'}"
            if questao not in do_pedido:
                recusas.append(f"{onde}: a questao nao estava neste pedido")
                continue
            if questao in vistas:
                recusas.append(f"{onde}: classificada duas vezes na resposta")
                continue
            vistas.add(questao)
            nivel, por_que, motivo = niveis.ler_da_resposta(item)
            if motivo:
                recusas.append(f"{onde}: {motivo}")
                continue
            suspeita = " ".join(str(item.get("suspeita") or "").split()) or None
            aceitos.append({"impressao": questao, "nivel": nivel,
                            "por_que_o_nivel": por_que, "suspeita": suspeita,
                            "conteudo": do_pedido[questao].get("conteudo")})
    gravadas, ja_tinham = geradas.gravar_niveis(aceitos, modelo)
    recusas += [f"{i[:8]}: ja tinha nivel, ficou o de antes" for i in ja_tinham]
    if gravadas:
        from radar import acervo

        acervo.exportar_geradas()
    gravados = [a for a in aceitos if a["impressao"] not in ja_tinham]
    return {"gravadas": gravadas, "repetidas": 0, "recusas": recusas,
            "distribuicao": {chave: sum(1 for a in gravados if a["nivel"] == chave)
                             for chave in niveis.NIVEIS},
            "suspeitas": [(a["impressao"], a["conteudo"], a["suspeita"])
                          for a in gravados if a["suspeita"]]}


def _codigo(questao, sigla: str | None = None) -> str:
    return (f"{questao.ano}-{sigla}-q{questao.numero}" if sigla
            else f"{questao.ano}-q{questao.numero}")


def pedido_de_macetes(materia: str | None = None) -> dict:
    """Um pedido por materia, com as questoes reais do MEU cargo nela.

    So as provas do alvo (2013 e 2019), e nao o reforco: macete e sobre o que
    a banca cobra de mim. Anulada fica de fora - a banca disse que ela nao tem
    resposta certa, e um macete apoiado nela ensinaria o erro.

    Na PRF (prova de Certo/Errado), o pedido e por assunto, com o alvo e o
    complementar aceito: `pedido_de_macetes_por_assunto`.
    """
    from radar import fichas

    if alvo.formato_da_prova() == "certo_errado":
        return pedido_de_macetes_por_assunto(materia)
    criar_tabelas()
    with sessao() as s:
        reais = geradas._reais_do_alvo(s, materia)
        # Na copia PMSC o alvo nao tem prova: o macete sai das provas da banca
        # do alvo de outros cargos (o complementar aceito), como a gerada.
        do_complementar = not reais
        if do_complementar:
            reais = geradas._do_complementar_aceito(s, materia)

    por_materia: dict[str, list] = {}
    for q in sorted(reais, key=lambda q: (q.ano or 0, q.numero)):
        por_materia.setdefault(q.materia or "sem materia", []).append(q)

    pedidos = []
    for numero, (nome, questoes) in enumerate(sorted(por_materia.items()), start=1):
        citaveis, blocos = {}, []
        for q in questoes:
            # Com a sigla da prova o codigo ja e unico; o sufixo fica para a
            # banca sem sigla na lista.
            codigo = (_codigo_unico(fichas.prefixo_do_complementar()
                                    + _codigo(q, fichas.sigla_da_prova(q.prova_url)), citaveis)
                      if do_complementar else _codigo(q))
            citaveis[codigo] = {"prova_url": q.prova_url, "numero": q.numero,
                                "impressao": q.impressao, "ano": q.ano}
            blocos.append(f"[{codigo}]\n{gerador._questao_por_extenso(q)}")
        corpo = (f"MATERIA: {nome}\n\nQUESTOES REAIS\n\n" + "\n\n".join(blocos)
                 + f"\n\nEscreva ate {MACETES_POR_MATERIA} macetes.")
        pedidos.append({
            "id": f"m{numero}", "materia": nome,
            "instrucao": _com_a_banca_do_alvo(INSTRUCAO_MACETE), "pedido": corpo,
            "citaveis": citaveis,
        })
    return _novo_lote("macetes", pedidos)


def _codigo_unico(codigo: str, usados) -> str:
    """O codigo com um sufixo quando ja existe: duas provas da banca no mesmo
    ano tem a mesma q25 ("AOCP-2022-q25" e "AOCP-2022-q25-2")."""
    if codigo not in usados:
        return codigo
    n = 2
    while f"{codigo}-{n}" in usados:
        n += 1
    return f"{codigo}-{n}"


#: De quais questoes o `radar gerar --pedido --explicacoes --quais` pede
#: (PRF-31): as que eu errei (o padrao, a mesma lista do [Revisar agora]),
#: as do alvo (a prova da PRF) ou todas as que treinam e medem.
QUAIS_EXPLICAR = ("erradas", "alvo", "todas")


def pedido_de_explicacoes(quais: str = "erradas", materia: str | None = None,
                          limite: int | None = None) -> dict:
    """Um pedido por questao real, sem a explicacao que ja existe.

    Por padrao, as que eu errei na ultima vez que respondi. `alvo` pede as da
    prova da PRF e `todas` as do alvo e do complementar (as que treinam e
    medem); `materia` restringe. A anulada fica de fora (nao ha o que
    explicar), e a questao que ja tem explicacao - pela chave, ou pela
    impressao nas antigas - tambem: pedir duas vezes nao ensina nada novo.
    O item de Certo/Errado vai com a instrucao em partes (PRF-31).
    """
    from sqlalchemy import select

    from radar.models import QuestaoDeProva
    from radar.questoes_certo_errado import e_certo_errado
    from radar.servico import simulado as treino
    from radar.servico.classificacoes import chave_de
    from radar.servico.explicacoes import carregar

    if quais not in QUAIS_EXPLICAR:
        raise ValueError(f"--quais {quais!r} nao existe: use {', '.join(QUAIS_EXPLICAR)}")
    por_chave, por_impressao = carregar()
    criar_tabelas()
    with sessao() as s:
        if quais == "erradas":
            questoes = [s.get(QuestaoDeProva, qid) for qid in treino.questoes_erradas()]
        else:
            evidencias = ("alvo",) if quais == "alvo" else ("alvo", "complementar")
            questoes = list(s.scalars(select(QuestaoDeProva)
                                      .where(QuestaoDeProva.evidencia.in_(evidencias))))
        questoes = [
            q for q in questoes
            if q is not None and q.resposta and not q.anulada
            and (materia is None or q.materia == materia)
            and chave_de(q) not in por_chave and q.impressao not in por_impressao
        ]
        pedidos = []
        vistas = set()
        for q in sorted(questoes, key=lambda q: (q.materia or "", q.ano or 0, q.numero)):
            chave = chave_de(q)
            if chave in vistas:
                continue
            vistas.add(chave)
            ce = e_certo_errado(q.alternativas)
            pedidos.append({
                "id": f"e{len(pedidos) + 1}", "materia": q.materia,
                "impressao": q.impressao, "chave": chave, "gabarito": q.resposta,
                "formato": "certo_errado" if ce else "multipla_escolha",
                "instrucao": INSTRUCAO_EXPLICACAO_CE if ce else INSTRUCAO_EXPLICACAO,
                "pedido": (f"MATERIA: {q.materia or 'nao informada'}\n\n"
                           f"QUESTAO ({q.banca or 'banca nao informada'} {q.ano or ''})\n\n"
                           f"{gerador._questao_por_extenso(q, inteira=True)}"),
            })
            if limite and len(pedidos) >= limite:
                break
    return _novo_lote("explicacoes", pedidos)


def pedido_de_explicacoes_dos_temas(desde=None) -> dict:
    """Um pedido por questao real do ALVO que e exemplo de um tema do
    cronograma (as que a ficha conta e as pendentes do tema), de `desde`
    (padrao: o comeco do plano) em diante, e que ainda nao tem explicacao
    (R2). E o mesmo lote "explicacoes", com a mesma importacao: o gabarito
    oficial manda e a fonte e obrigatoria."""
    from sqlalchemy import select

    from radar import fichas
    from radar.models import QuestaoDeProva
    from radar.servico import fichas as servico_fichas

    ctx = servico_fichas.contexto()
    ja_explicadas = set(carregar_explicacoes())
    temas_por_questao: dict[tuple, list[str]] = {}
    materia_da_ficha: dict[tuple, str] = {}
    for tema in fichas.temas_do_plano(ctx.plano, desde or ctx.plano.inicio):
        escrita = next((e for e in ctx.escritas if e.chave == fichas.chave_do_tema(tema.tema)
                        and e.materia == tema.materia), None)
        if escrita is None:
            continue
        for q in fichas.montar(escrita, ctx).exemplos:
            temas_por_questao.setdefault((q.prova, q.numero), []).append(escrita.tema)
            materia_da_ficha.setdefault((q.prova, q.numero), escrita.materia)
    criar_tabelas()
    pedidos = []
    with sessao() as s:
        for (prova, numero), temas in sorted(temas_por_questao.items(),
                                             key=lambda x: (x[0][0], x[0][1] or 0)):
            q = s.scalar(select(QuestaoDeProva).where(QuestaoDeProva.prova_url == prova)
                         .where(QuestaoDeProva.numero == numero))
            if q is None or not q.resposta or q.anulada or q.impressao in ja_explicadas:
                continue
            ja_explicadas.add(q.impressao)
            materia = materia_da_ficha.get((prova, numero)) or q.materia
            pedidos.append({
                "id": f"e{len(pedidos) + 1}", "materia": materia,
                "impressao": q.impressao, "gabarito": q.resposta,
                "codigo": f"{q.ano}-q{q.numero}", "temas": temas,
                "instrucao": INSTRUCAO_EXPLICACAO_DO_TEMA,
                "pedido": (f"TEMA: {'; '.join(temas)}\nMATERIA: {_materia_no_pedido(materia, q)}"
                           f"\n\nQUESTAO {q.ano}-q{q.numero} ({q.banca or 'banca nao informada'} {q.ano or ''})"
                           f"\n\n{gerador._questao_por_extenso(q, inteira=True)}"),
            })
    return _novo_lote("explicacoes", pedidos)


def _materia_no_pedido(materia: str | None, q) -> str:
    """A materia da ficha, e a da prova quando o caderno escreve outra.

    A regra da fonte (`fonte_serve`) olha a materia do pedido, e o caderno do
    complementar chama Portugues de "Conhecimentos Especificos" (decisao 133):
    pela prova, a explicacao de crase exigiria artigo de lei. A ficha sabe a
    materia pela arvore; a da prova vai junto so para quem le o pedido.
    """
    if q.materia and q.materia != materia:
        return f"{materia or 'nao informada'} (na prova: {q.materia})"
    return materia or "nao informada"


def pedido_de_explicacoes_dos_resumos() -> dict:
    """Um pedido por questao do COMPLEMENTAR que algum resumo cita ("FEPESE-
    2024-q3") e que ainda nao tem explicacao (item 5, 06/10/2026). O resumo
    manda ler aquela questao como exemplo do padrao da banca; sem explicacao,
    ela e so um gabarito. O mesmo lote "explicacoes", com a mesma importacao."""
    from sqlalchemy import select

    from radar import fichas
    from radar.models import QuestaoDeProva
    from radar.servico import fichas as servico_fichas

    ctx = servico_fichas.contexto()
    ja_explicadas = set(carregar_explicacoes())
    temas_por_questao: dict[tuple, list[str]] = {}
    codigo_da_questao: dict[tuple, str] = {}
    materia_da_ficha: dict[tuple, str] = {}
    for escrita in ctx.escritas:
        if not escrita.resumo:
            continue
        citados = {codigo for frases in escrita.resumo.get("partes", {}).values()
                   for frase in frases for fonte in [frase.get("texto", "")] + frase.get("fontes", [])
                   for codigo in fichas.CODIGO_DA_QUESTAO.findall(fonte)
                   if codigo.startswith(fichas.prefixo_do_complementar())}
        if not citados:
            continue
        for q in fichas.montar(escrita, ctx).questoes_reais:
            codigo = fichas.codigo_citavel(q)
            if codigo in citados:
                temas_por_questao.setdefault((q.prova, q.numero), []).append(escrita.tema)
                codigo_da_questao[(q.prova, q.numero)] = codigo
                materia_da_ficha.setdefault((q.prova, q.numero), escrita.materia)
    criar_tabelas()
    pedidos = []
    with sessao() as s:
        for (prova, numero), temas in sorted(temas_por_questao.items(),
                                             key=lambda x: (x[0][0], x[0][1] or 0)):
            q = s.scalar(select(QuestaoDeProva).where(QuestaoDeProva.prova_url == prova)
                         .where(QuestaoDeProva.numero == numero))
            if q is None or not q.resposta or q.anulada or q.impressao in ja_explicadas:
                continue
            ja_explicadas.add(q.impressao)
            codigo = codigo_da_questao[(prova, numero)]
            materia = materia_da_ficha.get((prova, numero)) or q.materia
            pedidos.append({
                "id": f"e{len(pedidos) + 1}", "materia": materia,
                "impressao": q.impressao, "gabarito": q.resposta,
                "codigo": codigo, "temas": temas,
                "instrucao": INSTRUCAO_EXPLICACAO_DO_COMPLEMENTAR,
                "pedido": (f"TEMA: {'; '.join(temas)}\nMATERIA: {_materia_no_pedido(materia, q)}"
                           f"\n\nQUESTAO {codigo} ({q.banca or 'banca nao informada'} {q.ano or ''}, "
                           f"{q.cargo or 'outro cargo'})"
                           f"\n\n{gerador._questao_por_extenso(q, inteira=True)}"),
            })
    return _novo_lote("explicacoes", pedidos)


def _materia_sugerida_por_termo():
    """Devolve f(questao) -> materia do edital que os termos sugerem, ou None.

    E so uma SUSPEITA, para agrupar o pedido em lotes do tamanho de uma
    leitura: o termo pode estar de passagem, e quem decide a materia e a
    classificacao. A lista mora no `config/complementar.yml`.
    """
    from radar import complementar as regra
    from radar.servico import complementar as acervo

    termos = {m: [regra.procurar(x) for x in ts if x]
              for m, ts in acervo.carregar_termos().items()}

    def sugerir(q):
        texto = regra.normalizar(
            (q.enunciado or "") + " "
            + " ".join(str(v) for v in (q.alternativas or {}).values()))
        for m, lista in termos.items():
            if any(b.search(texto) for b in lista):
                return m
        return None

    return sugerir


def _blocos_do_pedido(lista) -> tuple[list[str], dict[str, str]]:
    """O texto de cada questao no pedido e {codigo: chave}, uma por chave."""
    from radar.servico.classificacoes import chave_de

    blocos, codigos, ja_no_lote = [], {}, set()
    for q in lista:
        chave = chave_de(q)
        # A MESMA questao em dois cadernos (a FEPESE reaproveita) e uma
        # questao so para a classificacao, que trabalha por chave:
        # mandar as duas seria pedir o mesmo trabalho duas vezes.
        if chave in ja_no_lote:
            continue
        ja_no_lote.add(chave)
        codigo = _codigo(q)
        # Duas provas do mesmo ano no mesmo lote (acontece no
        # complementar) dariam o mesmo codigo, e a resposta ficaria
        # ambigua: um sufixo da prova desempata.
        if codigo in codigos:
            codigo = f"{codigo}-{sum(map(ord, q.prova_url)) % 1000:03d}"
        # Duas provas com o mesmo sufixo (as outras bancas tem dezenas de
        # cadernos no mesmo ano): um contador desempata, e o codigo nunca
        # aponta para duas questoes.
        base, extra = codigo, 2
        while codigo in codigos:
            codigo, extra = f"{base}-{extra}", extra + 1
        codigos[codigo] = chave
        marca = " (ANULADA pela banca: classifique assim mesmo)" if q.anulada else ""
        # No Certo/Errado a afirmacao que se julga vem no fim do enunciado: o
        # corte do exemplo de estilo a levava (PMSC-19). Vai inteiro.
        inteira = questoes_certo_errado.e_certo_errado(q.alternativas)
        blocos.append(f"[{codigo}]{marca}\n{gerador._questao_por_extenso(q, inteira=inteira)}")
    return blocos, codigos


def _pedido_generico_de_outras_bancas(questoes, conferidas, caminhos, do_edital,
                                      taxonomia) -> dict:
    """Outras bancas cujo caderno nao diz a materia (o Cebraspe, decisao 169).

    Um pedido por CADERNO, com a arvore de todas as materias do edital: a
    materia e resposta, como no bloco generico da FEPESE. Sem o termo para
    sugerir lote - aqui o caderno ja vem so com as questoes de lei (a entrada
    no config le so elas).
    """
    from radar import conteudos as arvore
    from radar.servico import evidencia
    from radar.servico.classificacoes import chave_de

    por_prova: dict[str, list] = {}
    for q in questoes:
        if chave_de(q) in conferidas:
            continue
        no = (arvore.achar(caminhos, q.materia)
              or arvore.achar(caminhos, taxonomia.materia_do_texto(q.materia)))
        if no is None:
            por_prova.setdefault(q.prova_url, []).append(q)

    materias = sorted(do_edital)
    dela = [c for c in caminhos
            if any(c == m or c.startswith(m + arvore.SEPARADOR) for m in materias)]
    elementos = list(dict.fromkeys(e for m in materias
                                   for e in taxonomia.elementos_da_materia(m)))
    pedidos = []
    for numero, (_prova, lista) in enumerate(por_prova.items(), start=1):
        blocos, codigos = _blocos_do_pedido(lista)
        rotulo = f"{lista[0].banca} {lista[0].ano} - {lista[0].cargo or 'sem cargo'}"
        pedidos.append({
            "id": f"c{numero}", "materia": rotulo, "fora_do_edital": False,
            "questoes": codigos, "assuntos_do_edital": [], "arvore": dela,
            "elementos": elementos, "tipos_de_questao": taxonomia.tipos_de_questao,
            "evidencia": evidencia.FORA, "bloco_generico": True,
            "outras_materias_do_edital": do_edital,
            "instrucao": INSTRUCAO_CLASSIFICACAO_GENERICA_OUTRAS_BANCAS,
            "pedido": (f"CADERNO: {rotulo} (o caderno nao diz a materia)\n\n"
                       "QUESTOES\n\n" + "\n\n".join(blocos)),
        })
    return _novo_lote("classificacao", pedidos)


def pedido_de_classificacao(materia: str | list[str] | None = None,
                            de_evidencia: str | None = None,
                            genericos: bool = False,
                            so_novas: bool = False,
                            banca: str | None = None,
                            nao_aceitas: bool = False) -> dict:
    """Um pedido por materia, com as questoes e a arvore dela.

    `de_evidencia` diz de onde vem a questao: `alvo` (o padrao: as 170 de
    2013 e 2019), `complementar` (as provas FEPESE aceitas no
    `data/acervo_complementar.json`; prova nao aceita nao e classificada) ou
    `fora` (as outras bancas, decisao 166: so treinam e medem o meu acerto).
    As tres nunca se misturam num lote, e o que a classificacao do
    complementar ou das outras bancas produz nunca entra na conta do alvo.

    Vao todas, anuladas inclusive (marcadas). Fica de fora so a que eu ja
    conferi - a conferencia e minha e nao se refaz por cima. A materia do
    caderno encontra o no pela regra dos textos antigos (igual, ou pelo
    sinonimo do config/taxonomia.yml).

    `banca` limita as questoes as daquela banca (as outras bancas: o Cebraspe
    sem a IESES, decisao 169).

    `nao_aceitas` (PRF-81, so no complementar) pede, em vez das aceitas, a
    multipla escolha das provas que o acervo NAO aceitou (a do proprio
    Cebraspe: PC/RO, PC/PB, MPs). O no serve so para o treino de "Outras
    bancas" (`outras_bancas.estoque`): a estatistica - composicao,
    incidencia, simulado - continua lendo so as aceitas.

    `so_novas` pede so a questao sem classificacao principal nenhuma: as
    provas novas do acervo (decisao 167), sem refazer o que ja foi
    classificado e ainda espera a minha conferencia.

    `genericos` inverte a seleção no complementar: em vez das questoes cujo
    caderno declara uma materia minha, pede as de BLOCO GENERICO - o caderno
    so diz "Conhecimentos Especificos" -, agrupadas pela materia que os termos
    do `config/complementar.yml` sugerem. Nelas, a materia tambem e pergunta:
    o pedido vai marcado `bloco_generico` e leva a arvore inteira, e a
    resposta diz em que materia a questao cai (ou que nao cai em nenhuma).
    """
    from sqlalchemy import select

    from radar import conteudos as arvore
    from radar.models import Classificacao, Conteudo, QuestaoDeProva
    from radar.servico import complementar as acervo
    from radar.servico import evidencia

    de_evidencia = de_evidencia or evidencia.ALVO
    if nao_aceitas and de_evidencia != evidencia.COMPLEMENTAR:
        raise ValueError("--nao-aceitas só existe no complementar")
    if de_evidencia not in evidencia.EVIDENCIAS:
        raise ValueError(f"evidência {de_evidencia!r}: use alvo, complementar ou fora")
    so_estas = ([materia] if isinstance(materia, str) else list(materia or [])) or None

    taxonomia = arvore.carregar_taxonomia()
    criar_tabelas()
    with sessao() as s:
        nos = list(s.scalars(select(Conteudo)))
        conferidas = set(s.scalars(
            select(Classificacao.chave)
            .where(Classificacao.principal.is_(True))
            .where(Classificacao.conferida_em.is_not(None))))
        if so_novas:
            conferidas |= set(s.scalars(
                select(Classificacao.chave).where(Classificacao.principal.is_(True))))
        consulta = (select(QuestaoDeProva)
                    .where(QuestaoDeProva.evidencia == de_evidencia)
                    .order_by(QuestaoDeProva.ano, QuestaoDeProva.numero))
        if banca:
            consulta = consulta.where(QuestaoDeProva.banca.ilike(banca))
        questoes = list(s.scalars(consulta))
        if de_evidencia == evidencia.COMPLEMENTAR and nao_aceitas:
            aceitas = acervo.provas_aceitas()
            questoes = [q for q in questoes if q.prova_url not in aceitas
                        and not questoes_certo_errado.e_certo_errado(q.alternativas)]
        elif de_evidencia == evidencia.COMPLEMENTAR:
            # Prova fora do acervo nao e classificada: seria dar a ela um
            # lugar na estatistica que a validacao negou. A excecao e o
            # Certo/Errado (decisao PMSC-19): recusado de toda conta, ele so
            # precisa do no para a tela de conferir o assunto.
            aceitas = acervo.provas_aceitas()
            questoes = [q for q in questoes if q.prova_url in aceitas
                        or questoes_certo_errado.e_certo_errado(q.alternativas)]

    if genericos and de_evidencia == evidencia.ALVO:
        raise ValueError("bloco genérico só existe no complementar e nas outras bancas")

    caminhos = [n.caminho for n in nos]
    fora = {n.caminho for n in nos if n.nivel == "materia" and n.fora_do_edital}
    do_edital = {n.caminho: [x.nome for x in nos
                             if x.pai == n.caminho and x.origem == "edital"]
                 for n in nos if n.nivel == "materia" and not n.fora_do_edital}
    if genericos and de_evidencia == evidencia.FORA:
        return _pedido_generico_de_outras_bancas(questoes, conferidas, caminhos,
                                                 do_edital, taxonomia)

    from radar.servico.classificacoes import chave_de

    por_materia: dict[str, list] = {}
    sugerida = _materia_sugerida_por_termo() if genericos else {}
    for q in questoes:
        if chave_de(q) in conferidas:
            continue
        no = (arvore.achar(caminhos, q.materia)
              or arvore.achar(caminhos, taxonomia.materia_do_texto(q.materia)))
        if genericos:
            # Aqui interessa justamente a questao SEM materia minha no
            # caderno; o termo so diz em que lote ela entra, e nao onde ela
            # sera pendurada - isso quem decide e a classificacao.
            if no is not None:
                continue
            no = sugerida(q)
            if no is None:
                continue
        elif no is None:
            continue
        if so_estas and no not in so_estas:
            continue
        por_materia.setdefault(no, []).append(q)

    pedidos = []
    for numero, (no, lista) in enumerate(por_materia.items(), start=1):
        blocos, codigos = _blocos_do_pedido(lista)
        dela = [c for c in caminhos if c == no or c.startswith(no + arvore.SEPARADOR)]
        item = {
            "id": f"c{numero}", "materia": no, "fora_do_edital": no in fora,
            "questoes": codigos,
            "assuntos_do_edital": do_edital.get(no, []),
            "arvore": dela,
            "elementos": taxonomia.elementos_da_materia(no),
            "tipos_de_questao": taxonomia.tipos_de_questao,
            "evidencia": de_evidencia,
            "bloco_generico": genericos,
            "instrucao": (INSTRUCAO_CLASSIFICACAO_GENERICA if genericos else
                          INSTRUCAO_CLASSIFICACAO
                          if de_evidencia == evidencia.ALVO
                          else INSTRUCAO_CLASSIFICACAO_OUTRAS_BANCAS
                          if de_evidencia == evidencia.FORA
                          else INSTRUCAO_CLASSIFICACAO_COMPLEMENTAR),
            "pedido": f"MATERIA: {no}\n\nQUESTOES\n\n" + "\n\n".join(blocos),
        }
        if no in fora or genericos:
            item["outras_materias_do_edital"] = do_edital
        if genericos:
            # O caderno nao diz a materia: o nome do lote e so a SUSPEITA que
            # o termo levantou, e o pedido avisa isso.
            item["materia_sugerida_pelo_termo"] = no
            item["pedido"] = ("BLOCO GENÉRICO (o caderno não diz a matéria). "
                              f"Termo sugeriu: {no}\n\nQUESTOES\n\n"
                              + "\n\n".join(blocos))
        pedidos.append(item)
    return _novo_lote("classificacao", pedidos)


def pedido_de_fichas(materia: str | None = None, desde=None,
                     refazer: bool = False) -> dict:
    """Um pedido por tema do cronograma que ainda nao tem ficha (Etapa 6B).

    O pedido leva o que o Claude Code precisa para escrever SEM inventar: as
    faixas do tema com o detalhe do plano, os artigos-chave do dia, a arvore da
    materia com quantas questoes reais o acervo tem em cada no (alvo e
    complementar separados, nunca somados), os tipos de elemento e o link da
    lei. `refazer` inclui o tema cuja ficha eu ainda nao conferi; a conferida
    nunca volta.
    """
    from radar import conteudos as arvore
    from radar import cronograma as plano_de_estudo
    from radar import fichas
    from radar import incidencia
    from radar.servico import conteudos as servico_conteudos
    from radar.servico import cronograma as diario
    from radar.servico import fichas as servico_fichas
    from radar.servico import incidencia as servico_incidencia

    plano = plano_de_estudo.carregar()
    desde = desde or diario.hoje_local()
    escritas = servico_fichas.carregar()
    if refazer:
        conferidas = {(e.chave, e.materia) for e in escritas if e.conferida_em}
        temas = [t for t in fichas.temas_do_plano(plano, desde)
                 if (fichas.chave_do_tema(t.tema), t.materia) not in conferidas]
    else:
        temas = servico_fichas.sem_ficha(plano, desde, escritas)
    if materia:
        temas = [t for t in temas if t.materia == materia]

    nos = servico_conteudos.nos()
    mapa = {linha.caminho: len(linha.questoes)
            for m in incidencia.montar(nos, servico_incidencia.ocorrencias())
            for linha in m.linhas}
    complementar = incidencia.complementar_por_no(
        nos, servico_incidencia.ocorrencias_complementares())
    taxonomia = arvore.carregar_taxonomia()

    pedidos = []
    for numero, tema in enumerate(temas, start=1):
        faixas = [{"data": f.data.isoformat(), "bloco": f.bloco, "tipo": f.faixa.tipo,
                   "titulo": f.faixa.titulo, "questoes": f.faixa.questoes,
                   "detalhe": f.faixa.detalhe, "filtro": f.faixa.filtro,
                   "link": f.faixa.link}
                  for f in tema.faixas]
        artigos = []
        estudo = tema.estudo()
        if estudo is not None and estudo.faixa.tipo == "teoria":
            dia = plano.dia(estudo.data)
            if dia is not None and dia.essencial is not None:
                artigos = [{"artigos": a.artigos, "porque": a.porque}
                           for a in dia.essencial.chave + dia.essencial.apoio]
        da_materia = [n for n in nos if n.caminho == tema.materia
                      or n.caminho.startswith(tema.materia + arvore.SEPARADOR)]
        arvore_do_pedido = [
            {"caminho": n.caminho, "nivel": n.nivel,
             "alvo": mapa.get(n.caminho, 0),
             "complementar": complementar[n.caminho].questoes
             if n.caminho in complementar else 0}
            for n in da_materia]
        lei = leis.da_materia(tema.materia)
        corpo = [f"TEMA: {tema.tema}", f"MATERIA: {tema.materia}", "", "FAIXAS"]
        for f in faixas:
            corpo.append(f"- {f['data']} ({f['tipo']}): {f['titulo']}"
                         + (f" | {f['questoes']} questoes" if f["questoes"] else "")
                         + (f"\n  {f['detalhe']}" if f["detalhe"] else ""))
        if artigos:
            corpo += ["", "ARTIGOS-CHAVE DO DIA (selecao do plano, nao incidencia)"]
            corpo += [f"- {a['artigos']}: {a['porque']}" for a in artigos]
        corpo += ["", "ARVORE (alvo / complementar)"]
        corpo += [f"- {n['caminho']} [{n['nivel']}] ({n['alvo']} / {n['complementar']})"
                  for n in arvore_do_pedido]
        pedidos.append({
            "id": f"f{numero}", "tema": tema.tema, "materia": tema.materia,
            "faixas": faixas, "artigos_chave": artigos,
            "arvore": arvore_do_pedido,
            "elementos": taxonomia.elementos_da_materia(tema.materia),
            "lei": {"titulo": lei.titulo, "url": lei.url} if lei else None,
            "instrucao": INSTRUCAO_FICHA,
            "pedido": "\n".join(corpo),
        })
    return _novo_lote("fichas", pedidos)


#: Quantas questoes do complementar vao no pedido do resumo: bastam para
#: mostrar o jeito da banca, e o pedido continua lendo-se de uma vez. Eram 8;
#: na copia PMSC o complementar e a unica fonte do "como cobra", e com 10
#: provas da AOCP um tema chega a 26 questoes - as 8 primeiras deixavam de
#: fora as do nucleo do tema (24/10: o ANPP perdia as da PC-PA).
COMPLEMENTARES_NO_RESUMO = 20


def pedido_de_resumos(ids: list[str] | None = None, desde=None,
                      refazer: bool = False) -> dict:
    """Um pedido de RESUMO por tema (R2). Sem `ids`, os temas do cronograma
    de `desde` (padrao: o comeco do plano) em diante que ainda nao tem
    resumo; `refazer` inclui o que tem resumo que eu ainda nao conferi.

    O pedido leva o que o resumo precisa para nao inventar: a ficha, o que as
    provas do alvo mostram do tema (a frase e prova a prova), as questoes
    reais do tema inteiras, com o gabarito oficial, e as do complementar,
    separadas; os artigos-chave do dia; e a lista dos codigos que o resumo
    pode citar - que a importacao confere.
    """
    from radar import fichas
    from radar.servico import fichas as servico_fichas

    ctx = servico_fichas.contexto()
    plano = ctx.plano
    if ids:
        escolhidas = [e for e in (servico_fichas.achar(i, ctx.escritas) for i in ids) if e]
    else:
        desde = desde or plano.inicio
        temas = fichas.temas_do_plano(plano, desde)
        por_chave = {(e.chave, e.materia): e for e in ctx.escritas}
        escolhidas = [por_chave[(fichas.chave_do_tema(t.tema), t.materia)] for t in temas
                      if (fichas.chave_do_tema(t.tema), t.materia) in por_chave]
    if not refazer:
        escolhidas = [e for e in escolhidas if not e.resumo]
    else:
        escolhidas = [e for e in escolhidas
                      if not (e.resumo and e.resumo.get("conferido_em"))]

    def questao(q) -> str:
        alternativas = "\n".join(f"   ({letra}) {texto}" for letra, texto in q.alternativas)
        extra = ""
        if q.como == "pendente":
            extra = " [classificação pendente: o artigo gravado é do tema]"
        elif q.como == "artigo":
            extra = " [contada pelo artigo gravado na classificação]"
        partes = [f"- {fichas.codigo_citavel(q)}{extra} · gabarito oficial: "
                  f"{(q.resposta or '?').upper()}",
                  f"   {q.enunciado}", alternativas]
        if q.pegadinha:
            partes.append(f"   pegadinha (classificação): {q.pegadinha}")
        for mud in q.mudancas:
            partes.append(f"   a lei mudou depois desta prova: {mud.tema} ({mud.lei})")
        return "\n".join(p for p in partes if p)

    pedidos = []
    for numero, escrita in enumerate(escolhidas, start=1):
        ficha = fichas.montar(escrita, ctx)
        exige = servico_fichas.exigencias_do_resumo(ficha)
        compl = [q for q in ficha.questoes_reais if q.evidencia == "complementar"
                 and fichas.codigo_citavel(q) in exige["codigos"]][:COMPLEMENTARES_NO_RESUMO]
        citaveis = {fichas.codigo_citavel(q): exige["codigos"][fichas.codigo_citavel(q)]
                    for q in list(ficha.exemplos) + compl
                    if fichas.codigo_citavel(q) in exige["codigos"]}
        caiu = ficha.caiu
        corpo = [f"TEMA: {escrita.tema}", f"MATERIA: {escrita.materia}",
                 "CAMINHO: " + " > ".join(ficha.caminho_exibido), "",
                 f"AS PROVAS DO MEU CARGO ({alvo.nome_na_tela()}, {alvo.provas_na_tela()})",
                 f"- {caiu.frase}"]
        if not caiu.sem_contagem:
            corpo.append(f"- prova a prova: {caiu.por_prova}")
        corpo += [f"- {n}" for n in caiu.notas]
        corpo.append("- O TEMA " + ("CAIU: não escreva 'basico'." if exige["caiu"] else
                                    ("NÃO CAIU nas provas que bastam: escreva 'basico'."
                                     if exige["basico_obrigatorio"] else
                                     "não tem base para dizer que caiu ou não: "
                                     "'basico' é opcional.")))
        corpo += ["", "A FICHA (texto de IA, por conferir)",
                  f"- ler exatamente: {escrita.ler_exatamente}"]
        corpo += [f"- entender: {t}" for t in escrita.entender]
        corpo += [f"- memorizar: {t}" for t in escrita.memorizar]
        corpo += [f"- confusão comum: {t}" for t in escrita.pegadinhas]
        if ficha.artigos_chave:
            corpo += ["", "ARTIGOS-CHAVE DO DIA (seleção do plano)"]
            corpo += [f"- {a.artigos}: {a.porque}" for a in ficha.artigos_chave]
        corpo += ["", f"QUESTÕES REAIS DO TEMA — {alvo.principal().get('nome') or 'o meu cargo'}"]
        corpo += [questao(q) for q in ficha.exemplos] or ["- nenhuma"]
        corpo += ["", f"QUESTÕES DE OUTRAS PROVAS {alvo.banca_com_artigo('de').upper()} "
                  "(complementar aceito; "
                  "nunca somadas às do meu cargo)"]
        corpo += [questao(q) for q in compl] or ["- nenhuma"]
        corpo += ["", "CÓDIGOS QUE O RESUMO PODE CITAR: "
                  + (", ".join(citaveis) or "nenhum (o tema não tem questão real: "
                     "'como_cobra' é a frase de evidência insuficiente)")]
        pedidos.append({
            "id": f"r{numero}", "tema": escrita.tema, "materia": escrita.materia,
            "ficha": escrita.id, "codigos": citaveis, "caiu": exige["caiu"],
            "basico_obrigatorio": exige["basico_obrigatorio"],
            "exige_artigo": exige["exige_artigo"],
            "instrucao": INSTRUCAO_RESUMO, "pedido": "\n".join(corpo),
        })
    return _novo_lote("resumos", pedidos)


def pedido_de_traducoes(tema: str | None = None, materia: str | None = None,
                        refazer: bool = False) -> dict:
    """Um pedido de TRADUCAO por ficha de materia de lei (decisao 161): as que
    o config/leis.yml nao poe em `sem_lei` e que ja tem resumo. Sem `tema` nem
    `materia`, todas as que ainda nao tem traducao; `refazer` inclui a que tem
    traducao que eu ainda nao conferi (a conferida nunca e sobrescrita).

    O pedido leva o perfil do config/linguagem.yml (na instrucao); por ficha,
    as frases de cada artigo como estao, os artigos que o tema cobre (titulo e
    "ler exatamente"), como a banca cobrou e as pegadinhas, para o "na prova"
    mirar no que a banca troca; os codigos que o "na prova" pode citar; e os
    termos que o glossario ja tem, para nao repetir.
    """
    from radar import fichas, leis, traducao
    from radar.regioes import normalizar
    from radar.servico import fichas as servico_fichas

    ctx = servico_fichas.contexto()
    escolhidas = [e for e in ctx.escritas if leis.exige_artigo(e.materia) and e.resumo]
    if tema:
        achada = servico_fichas.achar(tema, ctx.escritas)
        escolhidas = [e for e in escolhidas if achada is not None and e.id == achada.id]
    if materia:
        escolhidas = [e for e in escolhidas if normalizar(e.materia) == normalizar(materia)]
    if refazer:
        escolhidas = [e for e in escolhidas
                      if not (e.traducao and e.traducao.get("conferido_em"))]
    else:
        escolhidas = [e for e in escolhidas if not e.traducao]

    instrucao = INSTRUCAO_TRADUCAO.replace("{perfil}", texto_do_perfil(traducao.perfil()))
    no_glossario = [t["termo"] for t in servico_fichas.carregar_glossario()]

    def frase(f: dict) -> str:
        return f"  - {f['texto']} [fonte: {'; '.join(f['fontes'])}]"

    pedidos = []
    for escrita in escolhidas:
        cobre = servico_fichas.artigos_do_tema(escrita)
        if not cobre:
            continue          # sem artigo do tema, nao ha o que traduzir
        ficha = fichas.montar(escrita, ctx)
        codigos = servico_fichas.exigencias_do_resumo(ficha)["codigos"]
        enxuto = fichas.resumo_enxuto(escrita.resumo.get("partes"), escrita.materia)
        partes = escrita.resumo.get("partes") or {}
        faixas = traducao.faixas_para_o_pedido(cobre)
        corpo = [f"TEMA: {escrita.tema}", f"MATERIA: {escrita.materia}",
                 f"LER EXATAMENTE (a ficha): {escrita.ler_exatamente}",
                 "OS ARTIGOS QUE O TEMA COBRE (pelo titulo, pelo 'ler exatamente' e pelos "
                 "blocos do resumo): "
                 # As faixas sem repetir (o titulo e o "ler" dizem a mesma).
                 + "; ".join(f.rotulo for f in traducao.faixas_do_pedido(faixas)),
                 "", "AS FRASES DO RESUMO, POR ARTIGO (como estao; traduza cada um destes "
                     "artigos)"]
        for bloco in enxuto.blocos:
            corpo.append(bloco.rotulo)
            corpo += [frase({"texto": f.texto, "fontes": f.fontes}) for f in bloco.frases]
        if not enxuto.blocos:
            corpo.append("  - nenhum artigo tem frase só dele no resumo")
        corpo += ["", "AS FRASES QUE CITAM VARIOS ARTIGOS, OU DOUTRINA (contexto)"]
        corpo += [frase({"texto": f.texto, "fontes": f.fontes}) for f in enxuto.dominar] \
            or ["  - nenhuma"]
        corpo += ["", "COMO A BANCA COBROU (para o 'na prova' mirar no que a banca troca)"]
        corpo += [frase(f) for f in partes.get("como_cobra") or []] or ["  - nada"]
        corpo += ["", "AS PEGADINHAS"]
        corpo += [frase(f) for f in partes.get("pegadinhas") or []] or ["  - nenhuma"]
        corpo += ["", "QUESTOES QUE O NA PROVA PODE CITAR (codigo e gabarito oficial): "
                  + ("; ".join(f"{c} (gabarito {l.upper()})" for c, l in codigos.items())
                     or "nenhuma - o 'na prova' cita so artigo do tema ou sumula"),
                  "", "TERMOS JA NO GLOSSARIO (nao repita): "
                  + (", ".join(no_glossario) or "nenhum ainda")]
        pedidos.append({
            "id": f"t{len(pedidos) + 1}", "tema": escrita.tema, "materia": escrita.materia,
            "ficha": escrita.id, "codigos": codigos, "artigos_do_tema": faixas,
            "instrucao": instrucao, "pedido": "\n".join(corpo),
        })
    return _novo_lote("traducoes", pedidos)


def pedido_de_dicas(hoje=None) -> dict:
    """Um pedido de DICA por ficha (PRF-102): as frases do resumo que citam uma
    questao guardada para o diagnostico ou o fechamento (a reserva de `hoje`)
    e ainda nao tem dica. Junto vai o que o resumo ja diz dos artigos e das
    regras: a dica so pode usar isso e a propria frase."""
    from radar import fichas
    from radar.servico import cronograma as diario
    from radar.servico import fichas as servico_fichas

    escritas = servico_fichas.carregar()
    reservados = servico_fichas.codigos_reservados(hoje or diario.hoje_local())
    faltam = servico_fichas.frases_sem_dica(escritas, reservados)

    def linha(frase: dict) -> str:
        return (f"{fichas.texto_de_referencia(frase)} "
                f"[fonte: {'; '.join(frase.get('fontes') or [])}]")

    pedidos = []
    for escrita in escritas:
        if escrita.id not in faltam:
            continue
        frases = [{"id": f"f{n}", "onde": onde, "original": fichas.texto_de_referencia(frase),
                   "fontes": list(frase.get("fontes") or [])}
                  for n, (onde, frase) in enumerate(faltam[escrita.id], start=1)]
        partes = (escrita.resumo or {}).get("partes") or {}
        ja_diz = [linha(f) for chave in ("artigos", "dominar", "basico")
                  for f in partes.get(chave) or []]
        corpo = [f"TEMA: {escrita.tema}", f"MATERIA: {escrita.materia}", "",
                 "AS FRASES ESCONDIDAS (uma dica para cada uma, pelo id)"]
        corpo += [f"  {f['id']} [{f['onde']}] {linha({'texto': f['original'], 'fontes': f['fontes']})}"
                  for f in frases]
        corpo += ["", "O QUE O RESUMO JA DIZ (os artigos e as regras do tema)"]
        corpo += [f"  - {t}" for t in ja_diz] or ["  - nada além das frases acima"]
        if escrita.memorizar:
            corpo += ["", "O QUE A FICHA MANDA MEMORIZAR"]
            corpo += [f"  - {t}" for t in escrita.memorizar]
        pedidos.append({"id": f"d{len(pedidos) + 1}", "tema": escrita.tema,
                        "materia": escrita.materia, "ficha": escrita.id, "frases": frases,
                        "instrucao": INSTRUCAO_DICA, "pedido": "\n".join(corpo)})
    return _novo_lote("dicas", pedidos)


def _importar_fichas(lote: dict, respostas: list[dict], modelo: str) -> dict:
    from radar.servico import fichas as servico_fichas

    return servico_fichas.importar_respostas(lote["pedidos"], respostas, modelo)


def pedido_de_associados(materia: str | list[str] | None = None) -> dict:
    """O pedido dos conceitos ASSOCIADOS (§14, item 7): para cada questao do
    alvo que ja tem a classificacao principal (e nao pendente), os outros nos
    que ela tambem cobra. Um pedido por materia da principal, com a arvore
    inteira - o associado pode morar noutra materia.

    A conferida entra: o associado nao mexe na principal, que e o que a
    conferencia protege.
    """
    from sqlalchemy import select

    from radar import conteudos as arvore
    from radar.models import Classificacao, Conteudo, QuestaoDeProva
    from radar.servico import evidencia
    from radar.servico.classificacoes import PENDENTE, chave_de

    so_estas = ([materia] if isinstance(materia, str) else list(materia or [])) or None
    criar_tabelas()
    with sessao() as s:
        caminhos = sorted(s.scalars(select(Conteudo.caminho)))
        principais = {c.chave: c.conteudo for c in s.scalars(
            select(Classificacao).where(Classificacao.principal.is_(True))
            .where(Classificacao.status != PENDENTE))}
        questoes = list(s.scalars(
            select(QuestaoDeProva).where(QuestaoDeProva.evidencia == evidencia.ALVO)
            .order_by(QuestaoDeProva.ano, QuestaoDeProva.numero)))

    por_materia: dict[str, list] = {}
    for q in questoes:
        principal = principais.get(chave_de(q))
        if principal is None:
            continue
        da_materia = arvore.partes(principal)[0]
        if so_estas and da_materia not in so_estas:
            continue
        por_materia.setdefault(da_materia, []).append((q, principal))

    pedidos = []
    for numero, (da_materia, lista) in enumerate(sorted(por_materia.items()), start=1):
        blocos, codigos, principal_de, ja = [], {}, {}, set()
        for q, principal in lista:
            chave = chave_de(q)
            if chave in ja:
                continue          # a mesma questao em dois cadernos e uma so
            ja.add(chave)
            codigo = _codigo(q)
            if codigo in codigos:
                codigo = f"{codigo}-{sum(map(ord, q.prova_url)) % 1000:03d}"
            codigos[codigo] = chave
            principal_de[codigo] = principal
            blocos.append(f"[{codigo}] PRINCIPAL: {principal}\n"
                          f"{gerador._questao_por_extenso(q)}")
        pedidos.append({
            "id": f"a{numero}", "materia": da_materia,
            "questoes": codigos, "principais": principal_de,
            "arvore": caminhos,
            "instrucao": INSTRUCAO_ASSOCIADOS,
            "pedido": f"MATERIA: {da_materia}\n\nQUESTOES\n\n" + "\n\n".join(blocos),
        })
    return _novo_lote("associados", pedidos)


def _importar_associados(lote: dict, respostas: list[dict], modelo: str) -> dict:
    from radar.servico import classificacoes

    por_id = {p["id"]: p for p in lote["pedidos"]}
    gravadas, recusas, vistas = 0, [], set()
    for resposta in respostas:
        pedido = por_id.get(resposta.get("id"))
        if pedido is None:
            recusas.append(f"{resposta.get('id')}: nao existe esse pedido no lote")
            continue
        for item in resposta.get("associados") or []:
            if not isinstance(item, dict):
                continue
            codigo = item.get("questao")
            if (pedido["id"], codigo) in vistas:
                recusas.append(f"{pedido['id']}/{codigo}: respondida duas vezes")
                continue
            vistas.add((pedido["id"], codigo))
            try:
                gravadas += classificacoes.aplicar_associados(item, pedido, modelo)
            except classificacoes.PropostaRecusada as erro:
                recusas.append(str(erro))
    if gravadas:
        classificacoes.exportar()
    return {"gravadas": gravadas, "repetidas": 0, "recusas": recusas}


def _importar_classificacao(lote: dict, respostas: list[dict], modelo: str) -> dict:
    from radar.servico import classificacoes

    por_id = {p["id"]: p for p in lote["pedidos"]}
    gravadas, recusas, vistas = 0, [], set()
    sem_materia = []
    for resposta in respostas:
        pedido = por_id.get(resposta.get("id"))
        if pedido is None:
            recusas.append(f"{resposta.get('id')}: nao existe esse pedido no lote")
            continue
        for item in resposta.get("classificacoes") or []:
            if not isinstance(item, dict):
                continue
            # O codigo ("2024-q29") so e unico DENTRO de um pedido: dois
            # lotes podem ter questoes diferentes com o mesmo ano e numero,
            # vindas de provas diferentes. A repeticao se conta por pedido.
            codigo = item.get("questao")
            if (pedido["id"], codigo) in vistas:
                recusas.append(f"{pedido['id']}/{codigo}: classificada duas vezes na resposta")
                continue
            vistas.add((pedido["id"], codigo))
            try:
                classificacoes.aplicar_proposta(item, pedido, modelo)
                gravadas += 1
            except classificacoes.PendenteSemMateria as fora:
                sem_materia.append(str(fora))
            except classificacoes.PropostaRecusada as erro:
                recusas.append(str(erro))
    if gravadas:
        classificacoes.exportar()
    return {"gravadas": gravadas, "repetidas": 0, "recusas": recusas,
            "fora_do_edital": sem_materia}


def salvar_pedido(lote: dict, caminho: Path | None = None) -> Path:
    destino = caminho or caminho_do_pedido()
    destino.parent.mkdir(parents=True, exist_ok=True)
    gravar_texto(destino,
        json.dumps(lote, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return destino


# --- ler a resposta de volta ------------------------------------------------

# "art. 41", "arts. 5º e 6º", "artigo 112", "Súmula Vinculante 56" - e "regra
# 12.1": as Regras de Mandela, que o edital cobra em Direitos Humanos, nao tem
# artigo, e se citam pela regra (decisao 76). Sem o numero, nao serve: "conforme
# as Regras de Mandela" continua recusado, como "conforme a doutrina".
# "§ 5" sozinho tambem cita: a Declaracao de Viena (1993) e numerada por
# paragrafo, e nao por artigo - chamar o § 5 de "art. 5º" para passar aqui
# seria citar errado (R2, a mesma ideia da "regra 12" de Mandela, decisao 76).
# "item 7.2" tambem cita (PRF-40): a Parte Geral do MBFT (Res. CONTRAN 985/2022)
# e os anexos das resolucoes do CONTRAN sao numerados por item, e nao por artigo.
CITA_ARTIGO = re.compile(
    r"(?i)\bart(?:igo)?s?\.?\s*\d|\bs[uú]mula\b|\bregras?\s+\d|§\s*\d|\bite(?:m|ns)\s+\d")


def fonte_serve(fonte: str | None, materia: str | None) -> bool:
    fonte = " ".join((fonte or "").split())
    if not fonte:
        return False
    return bool(CITA_ARTIGO.search(fonte)) if leis.exige_artigo(materia) else True


def _ler_json(texto: str) -> dict:
    """O JSON da resposta, mesmo cercado de crase tripla ou de uma frase."""
    achado = re.search(r"\{.*\}", texto or "", re.DOTALL)
    if not achado:
        raise ValueError("a resposta nao tem JSON nenhum")
    try:
        return json.loads(achado.group(0))
    except json.JSONDecodeError as erro:
        raise ValueError(f"a resposta nao e um JSON valido ({erro})") from erro


def _fora_do_escopo(pedido: dict, item: dict, conferida: dict,
                    caminhos: set[str] | None = None) -> str | None:
    """Por que esta questao nao entra. None quando ela esta dentro.

    As recusas do roteiro da Etapa 5, e as duas da auditoria de 04/10:

      * **o no declarado nao esta dentro do escopo pedido.** E a recusa
        principal: ela e o que faz a §8 ("nenhuma questao fora do escopo") ser
        verificavel, e nao uma promessa. **Com elemento pedido, o escopo sao
        os elementos**, e nao o subassunto de cima: pedi o art. 26 e a
        questao declara o art. 24, irmao dele, esta fora - mesmo citando o
        numero 26. Para elemento que nao e artigo (regra, tratado), e so isto
        que separa o pedido do vizinho;
      * **o no declarado tem de existir na arvore** (`caminhos`). Um caminho
        que comeca certo e termina num no inventado gravaria um vinculo que
        nao existe (regra inviolavel 9);
      * **com dispositivo pedido, o artigo citado tem de bater.** Pedi o art.
        119 e a questao cita o 112: nao serve, ainda que o assunto seja o mesmo;
      * **`origem_impressao` so se a questao real estava no pedido** - a §9
        proibe inventar vinculo com questao real;
      * **`do_zero` so com a marca "sem questao real de referencia"**, que aqui
        e `evidencia_da_base: nenhuma`.

    Pedido sem escopo (o simulado amplo de sempre) nao passa por nada disto: ele
    nao fechou escopo nenhum, e inventar um agora mudaria o que eu pedi.
    """
    from radar import conteudos as arvore

    escopo = pedido.get("escopo")

    # As duas recusas que valem com escopo ou sem ele: elas sao sobre a BASE.
    if pedido["modo"] == "variacao" and not pedido.get("origem_impressao"):
        return "variacao sem a questao real de base no pedido"
    if pedido["modo"] == "do_zero":
        if pedido.get("origem_impressao"):
            return "do_zero com vinculo a questao real, que o pedido nao tinha"
        if escopo and pedido.get("evidencia_da_base") != "nenhuma":
            return ("do_zero sem a marca \"sem questao real de referencia\" "
                    "(evidencia_da_base)")

    if not escopo:
        return None

    declarado = " ".join((item.get("conteudo") or "").split())
    if not declarado:
        return "a questao nao declarou o conteudo dela"
    dispositivos = pedido.get("escopo_dispositivos") or []
    # A mesma regra do `Escopo.dentro`: com elemento pedido valem os
    # elementos (e o que houver abaixo deles); sem elemento, o no e tudo abaixo.
    alvos = dispositivos or [escopo]
    dentro = any(declarado == alvo or declarado.startswith(alvo + arvore.SEPARADOR)
                 for alvo in alvos)
    if not dentro:
        if dispositivos:
            nomes = "; ".join(arvore.partes(d)[-1] for d in dispositivos)
            return (f"o conteudo declarado {declarado!r} nao e nenhum dos "
                    f"elementos pedidos: {nomes}")
        return f"o conteudo declarado {declarado!r} esta fora de {escopo!r}"
    if caminhos is not None and declarado not in caminhos:
        return f"o conteudo declarado {declarado!r} nao existe na arvore"

    if dispositivos:
        citado = normalizar(conferida.get("artigo") or "")
        nomes = [arvore.partes(d)[-1] for d in dispositivos]
        # Bate quando o numero do dispositivo aparece no artigo citado: a IA
        # escreve "LEP, art. 119" ou "art. 119 da Lei 7.210/1984", e as duas
        # formas sao a mesma coisa. O que nao vale e citar outro artigo.
        if not any(_mesmo_dispositivo(nome, citado) for nome in nomes):
            return (f"o artigo citado ({conferida.get('artigo') or 'nenhum'}) "
                    f"nao e nenhum dos pedidos: {'; '.join(nomes)}")
    return None


#: "LEP, art. 119" -> "119"; "CP, art. 2º" -> "2". E o numero que identifica o
#: dispositivo: o resto e como cada um escreve o nome da lei.
_NUMERO_DO_ARTIGO = re.compile(r"art\.?\s*([0-9]+)\s*(?:-\s*([a-z]))?", re.I)


def _mesmo_dispositivo(pedido: str, citado: str) -> bool:
    """O artigo citado e o pedido? Compara pelo NUMERO, nao pelo texto."""
    do_pedido = _NUMERO_DO_ARTIGO.search(normalizar(pedido))
    if not do_pedido:
        # Elemento que nao e artigo (regra gramatical, tipo de problema): a
        # conferencia pelo numero nao se aplica, e o no declarado ja garantiu
        # o escopo.
        return True
    numero = do_pedido.group(1)
    letra = do_pedido.group(2)
    for achado in _NUMERO_DO_ARTIGO.finditer(citado):
        if achado.group(1) == numero and (achado.group(2) or None) == (letra or None):
            return True
    return False


def _importar_questoes(lote: dict, respostas: list[dict], modelo: str,
                       mesmo_com_chute: bool = False) -> dict:
    por_id = {p["id"]: p for p in lote["pedidos"]}
    aceitas, recusas = [], []
    from radar.servico import conteudos as servico_conteudos

    # A arvore, lida uma vez: so e preciso quando algum pedido fechou escopo.
    caminhos = (set(servico_conteudos.caminhos())
                if any(p.get("escopo") for p in lote["pedidos"]) else None)

    for resposta in respostas:
        pedido = por_id.get(resposta.get("id"))
        if pedido is None:
            recusas.append(f"{resposta.get('id')}: nao existe esse pedido no lote")
            continue
        itens = [i for i in resposta.get("questoes") or [] if isinstance(i, dict)]
        # O Certo/Errado do Cebraspe (PRF-40): outra forma, e a explicacao
        # obrigatoria - o item "Errado" sozinho nao diz o que foi trocado.
        certo_errado = pedido.get("formato") == "certo_errado"
        dos_exemplos = {e.get("impressao") for e in pedido.get("exemplos") or []}
        for posicao, item in enumerate(itens, start=1):
            onde = f"{pedido['id']}, questao {posicao}"
            if posicao > pedido["quantas"]:
                recusas.append(f"{onde}: o pedido era de {pedido['quantas']}")
                continue
            conferida = (gerador.conferir_certo_errado(item) if certo_errado
                         else gerador._conferir(item))
            if conferida is None:
                recusas.append(f"{onde}: sem resposta c ou e" if certo_errado
                               else f"{onde}: sem as 5 alternativas ou sem gabarito valido")
                continue
            if not fonte_serve(conferida["artigo"], pedido.get("materia")):
                recusas.append(f"{onde}: sem o artigo da lei em que se apoia")
                continue
            explicacao = " ".join(str(item.get("explicacao") or "").split()) or None
            if certo_errado and not explicacao:
                recusas.append(f"{onde}: sem a explicacao do certo ou do errado")
                continue
            # A pegadinha e, no item errado, como ele ficaria certo (PRF-51):
            # o pedido novo (`com_partes`) exige as duas; o de antes, nao.
            pegadinha = " ".join(str(item.get("pegadinha") or "").split()) or None
            como_ficaria_certo = (" ".join(str(item.get("como_ficaria_certo") or "").split())
                                  or None) if conferida["resposta"] == "e" else None
            if certo_errado and pedido.get("com_partes"):
                if not pegadinha:
                    recusas.append(f"{onde}: sem a pegadinha")
                    continue
                if conferida["resposta"] == "e" and not como_ficaria_certo:
                    recusas.append(f"{onde}: item errado sem o como ficaria certo")
                    continue
            if impressao_de(conferida["enunciado"]) in dos_exemplos:
                recusas.append(f"{onde}: e a copia de um item real de exemplo")
                continue
            # "A banca costuma trocar..." e previsao: o padrao da banca sai do
            # acervo, com o numero (PRF-101, auditoria P-47; a explicacao das
            # reais ja recusava desde a PRF-83).
            previsao = fichas.PREVISAO_DA_BANCA.search(" ".join(
                t for t in (conferida["enunciado"], explicacao, pegadinha,
                            como_ficaria_certo) if t))
            if previsao:
                recusas.append(f"{onde}: texto com cara de previsao ({previsao.group(0)!r})")
                continue

            # As recusas de ESCOPO (Etapa 5). A garantia da §8 e esta: a IA
            # DECLARA o no e o dispositivo, e aqui se confere o que ela
            # declarou. Nada e corrigido para caber - o que saiu do escopo e
            # recusado e contado na saida.
            fora = _fora_do_escopo(pedido, item, conferida, caminhos)
            if fora:
                recusas.append(f"{onde}: {fora}")
                continue

            # O nivel (decisao 151): so quando o pedido o tinha - a resposta
            # de um pedido de antes dele continua entrando, sem nivel.
            do_nivel = {}
            if pedido.get("niveis"):
                nivel, por_que, motivo = niveis.ler_da_resposta(item)
                if motivo:
                    recusas.append(f"{onde}: {motivo}")
                    continue
                do_nivel = {"nivel": nivel, "por_que_o_nivel": por_que,
                            "nivel_procedencia": modelo}

            aceitas.append(gerador.QuestaoNova(
                modo=pedido["modo"], materia=pedido.get("materia"),
                assunto=pedido.get("assunto"),
                origem_impressao=pedido.get("origem_impressao"),
                origem_chave=pedido.get("origem_chave"),
                modelo=modelo,
                modo_do_pedido=pedido.get("modo_do_pedido"),
                conteudo=item.get("conteudo") or pedido.get("conteudo"),
                escopo=pedido.get("escopo"),
                base=pedido.get("base"),
                evidencia_da_base=pedido.get("evidencia_da_base"),
                explicacao=explicacao if certo_errado else None,
                pegadinha=pegadinha if certo_errado else None,
                como_ficaria_certo=como_ficaria_certo if certo_errado else None,
                **conferida,
                **do_nivel,
            ))

    # A quase repetida (PRF-101, auditoria P-50): o item de C/E com 95% ou mais
    # das palavras de outro de mesmo gabarito (ja gravado ou deste lote) e o
    # mesmo item - recusado; de 90% a 95%, entra com aviso, para eu conferir.
    from radar.servico import qualidade_das_geradas
    quase_iguais = []
    if lote.get("tipo") == "certo_errado" and aceitas:
        ja = qualidade_das_geradas.existentes_para_comparar()
        sem_repetir = []
        for posicao, nova in enumerate(aceitas, start=1):
            texto = qualidade_das_geradas.palavras(nova.enunciado)
            valor, qual = qualidade_das_geradas.mais_parecida(texto, nova.resposta, ja)
            # O item deste lote vai como ("lote", posicao); a gerada, pelo id.
            onde = (f"o {qual[1]}º item aceito deste lote" if isinstance(qual, tuple)
                    else f"a gerada {qual}")
            comeco = f"“{nova.enunciado[:60]}…”"
            if valor >= qualidade_das_geradas.IGUAL:
                recusas.append(f"{comeco}: {round(100 * valor)}% igual a {onde}")
                continue
            if valor >= qualidade_das_geradas.QUASE_IGUAL:
                quase_iguais.append(f"{comeco}: {round(100 * valor)}% parecido com {onde}")
            ja.append((("lote", posicao), texto, nova.resposta))
            sem_repetir.append(nova)
        aceitas = sem_repetir
    # O indice de chute do lote (PRF-94, O-06): o tamanho entrega o gabarito?
    # No limite ou acima, o lote NAO entra (PRF-101, auditoria P-12): treinar
    # nele ensina uma regra que nao vale na prova. `mesmo_com_chute` grava.
    indice = (qualidade_das_geradas.do_lote(aceitas)
              if lote.get("tipo") == "certo_errado" else None)
    recusado_pelo_chute = (indice is not None and indice >= qualidade_das_geradas.LIMITE
                           and not mesmo_com_chute)
    if recusado_pelo_chute:
        recusas.append(f"o lote inteiro: indice de chute pelo tamanho de {indice}% "
                       f"(o limite e {qualidade_das_geradas.LIMITE}%)")
        aceitas_do_lote, aceitas = aceitas, []
    # Repetida dentro da resposta, ou ja gerada antes: nao entra duas vezes.
    gravadas = geradas.gravar(aceitas)
    repetidas = len(aceitas) - gravadas
    if gravadas:
        from radar import acervo

        acervo.exportar_geradas()
    resultado = {"gravadas": gravadas, "repetidas": repetidas, "recusas": recusas}
    if lote.get("tipo") == "certo_errado":
        # Quantos certos e quantos errados entraram: a instrucao pede metade
        # de cada, e o Cebraspe chega perto disso (PRF-28).
        resultado["certos"] = sum(1 for q in aceitas if q.resposta == "c")
        resultado["errados"] = sum(1 for q in aceitas if q.resposta == "e")
        # A tela de Gerar questoes mostra o indice do banco inteiro.
        resultado["indice_de_chute"] = indice
        resultado["recusado_pelo_chute"] = recusado_pelo_chute
        resultado["quase_iguais"] = quase_iguais
        if recusado_pelo_chute:
            resultado["certos"] = sum(1 for q in aceitas_do_lote if q.resposta == "c")
            resultado["errados"] = sum(1 for q in aceitas_do_lote if q.resposta == "e")
    if any(p.get("niveis") for p in lote["pedidos"]):
        # A mistura e conferida e contada, nunca completada (decisao 151):
        # "pedi 3/4/3, veio 5/3/2". Conta as que passaram nas recusas.
        pedi = {chave: sum((p.get("niveis") or {}).get(chave, 0) for p in lote["pedidos"])
                for chave in niveis.NIVEIS}
        veio = {chave: sum(1 for q in aceitas if q.nivel == chave) for chave in niveis.NIVEIS}
        resultado["niveis"] = {"pedi": pedi, "veio": veio}
    return resultado


#: Itens reais num pedido de macete, no maximo: o assunto maior (interpretacao
#: de texto) tem 176, e 60 bastam para achar o que se repete. Os da prova da
#: PRF entram primeiro; depois os do complementar, do mais novo ao mais velho.
ITENS_POR_PEDIDO_DE_MACETE = 60


def pedido_de_macetes_por_assunto(materia: str | None = None) -> dict:
    """Um pedido por assunto do edital, com os itens reais de Certo/Errado da
    banca do alvo: a prova da PRF e o complementar aceito (PRF-114, P-30).

    O assunto e o 2º nivel da arvore; o subassunto com itens bastantes
    (`amostra.yml`, `itens_do_macete`) vira pedido proprio - sem isso, o CTB
    inteiro daria 3 macetes. O que tem menos itens que o minimo nao vira
    pedido: nao ha padrao para tirar macete. Ficam de fora a anulada, a de
    multipla escolha, a de classificacao pendente (fora do treino, ou sem no)
    e a guardada para o diagnostico e o fechamento: o macete aparece na
    questao e na ficha, e contaria a pegadinha dela (P-22).
    """
    from collections import Counter

    from radar import amostra, textos_de_lei
    from radar import conteudos as arvore
    from radar.models import Classificacao
    from radar.servico import composicao
    from radar.servico import cronograma as servico_cronograma
    from radar.servico.classificacoes import PENDENTE, chave_de
    from radar.servico.fichas import _codigo_da_prova
    from sqlalchemy import select

    minimos = amostra.carregar()
    criar_tabelas()
    with sessao() as s:
        do_alvo = geradas._reais_do_alvo(s, materia)
        do_complementar = geradas._do_complementar_aceito(s, materia)
        principal = {c.chave: (c.conteudo, c.status) for c in s.scalars(
            select(Classificacao).where(Classificacao.principal.is_(True)))}
    guardadas = composicao.reserva_das_que_medem(servico_cronograma.hoje_local()).chaves

    itens, vistas = [], set()
    ordem = ([(q, "alvo") for q in sorted(do_alvo, key=lambda q: (-(q.ano or 0), q.numero))]
             + [(q, "complementar") for q in sorted(do_complementar,
                                                    key=lambda q: (-(q.ano or 0), q.numero))])
    for q, evidencia in ordem:
        if not questoes_certo_errado.e_certo_errado(q.alternativas):
            continue
        chave = chave_de(q)
        no, status = principal.get(chave, (None, None))
        if chave in vistas or chave in guardadas or not no or status == PENDENTE:
            continue
        vistas.add(chave)
        itens.append((q, evidencia, arvore.partes(no)))

    do_subassunto = Counter(arvore.SEPARADOR.join(p[:3]) for _q, _e, p in itens if len(p) >= 3)
    grupos: dict[str, list] = {}
    for q, evidencia, partes in itens:
        sub = arvore.SEPARADOR.join(partes[:3]) if len(partes) >= 3 else None
        grupo = (sub if sub and do_subassunto[sub] >= minimos.itens_do_macete
                 else arvore.SEPARADOR.join(partes[:2]))
        grupos.setdefault(grupo, []).append((q, evidencia))

    bancas = alvo.bancas_do_principal()
    instrucao = INSTRUCAO_MACETE_CE % (minimos.citadas_por_macete, MACETES_POR_MATERIA)
    pedidos = []
    for grupo, lista in sorted(grupos.items()):
        if len(lista) < minimos.itens_do_macete:
            continue
        citaveis, blocos, textos = {}, [], {}
        for q, evidencia in lista[:ITENS_POR_PEDIDO_DE_MACETE]:
            # O mesmo codigo das fichas: o do caderno no alvo, e com o
            # prefixo da banca e a sigla da prova no complementar.
            codigo = (_codigo_da_prova(q.ano, q.numero) if evidencia == "alvo"
                      else fichas.prefixo_do_complementar()
                      + _codigo_da_prova(q.ano, q.numero, q.prova_url))
            codigo = _codigo_unico(codigo, citaveis)
            citaveis[codigo] = {"prova_url": q.prova_url, "numero": q.numero,
                                "impressao": q.impressao, "ano": q.ano}
            blocos.append(_item_do_macete(codigo, q, textos))
        partes = arvore.partes(grupo)
        lei = textos_de_lei.do_no(grupo)
        apoio = "".join(f"[{id_}]\n{texto}\n\n" for texto, id_ in textos.items())
        corpo = (f"ASSUNTO: {grupo}\n\n"
                 + (f"TEXTOS DE APOIO (os itens dizem sobre qual)\n\n{apoio}" if apoio else "")
                 + f"ITENS REAIS ({len(blocos)} de {len(lista)})\n\n" + "\n\n".join(blocos)
                 + f"\n\nEscreva ate {MACETES_POR_MATERIA} macetes.")
        pedidos.append({
            "id": f"m{len(pedidos) + 1}", "materia": partes[0], "assunto": partes[-1],
            "no": grupo, "banca": bancas[0] if bancas else None,
            "minimo_de_citadas": minimos.citadas_por_macete,
            **({"onde_ler": lei.arquivo} if lei is not None else {}),
            "instrucao": instrucao, "pedido": corpo, "citaveis": citaveis,
        })
    return _novo_lote("macetes", pedidos)


def _item_do_macete(codigo: str, questao, textos: dict[str, str]) -> str:
    """O item de C/E inteiro no pedido de macete, com o gabarito.

    Inteiro de proposito: o exemplo do pedido de questoes corta em 600 letras,
    e no C/E o comando e a situacao vem antes - o corte levava a afirmacao,
    que e o que se julga. O texto de apoio vai uma vez so por pedido (`textos`,
    {texto: id}), e o item diz sobre qual."""
    paragrafos = [" ".join(p.split()) for p in (questao.enunciado or "").split("\n\n")]
    sobre = ""
    texto_base = " ".join((getattr(questao, "texto_base", None) or "").split())
    if texto_base:
        sobre = f" (sobre o texto {textos.setdefault(texto_base, f'T{len(textos) + 1}')})"
    gabarito = {"c": "Certo", "e": "Errado"}.get(questao.resposta, questao.resposta)
    return f"[{codigo}]{sobre}\n" + "\n".join(p for p in paragrafos if p) + (
        f"\nGABARITO OFICIAL: {gabarito}")


def _impressao_do_macete(materia: str, regra: str) -> str:
    return hashlib.md5(
        f"{normalizar(materia)}|{normalizar(regra)}".encode("utf-8")
    ).hexdigest()


def carregar_macetes(caminho: Path | None = None) -> list[dict]:
    origem = caminho or caminho_dos_macetes()
    if not origem.exists():
        return []
    return json.loads(origem.read_text(encoding="utf-8")) or []


def gravar_macetes(novos: list[dict], caminho: Path | None = None) -> int:
    """Junta os macetes novos ao arquivo. Devolve quantos entraram.

    A mesma trava da questao gerada: macete sem `modelo` e `criado_em` nao
    entra, e o lote inteiro para.
    """
    if any(not m.get("modelo") or not m.get("criado_em") for m in novos):
        raise ValueError("macete sem procedencia nao e gravado: diga de onde veio")

    destino = caminho or caminho_dos_macetes()
    existentes = carregar_macetes(destino)
    vistos = {m.get("impressao") for m in existentes}
    entraram = 0
    for macete in novos:
        if macete["impressao"] in vistos:
            continue
        vistos.add(macete["impressao"])
        existentes.append(macete)
        entraram += 1

    existentes.sort(key=lambda m: (m.get("materia") or "", m.get("criado_em") or ""))
    destino.parent.mkdir(parents=True, exist_ok=True)
    gravar_texto(destino,
        json.dumps(existentes, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return entraram


def _importar_macetes(lote: dict, respostas: list[dict], modelo: str) -> dict:
    por_id = {p["id"]: p for p in lote["pedidos"]}
    aceitos, recusas = [], []
    quando = agora().isoformat()

    for resposta in respostas:
        pedido = por_id.get(resposta.get("id"))
        if pedido is None:
            recusas.append(f"{resposta.get('id')}: nao existe esse pedido no lote")
            continue
        itens = [i for i in resposta.get("macetes") or [] if isinstance(i, dict)]
        for posicao, item in enumerate(itens, start=1):
            onde = f"{pedido['id']} ({pedido['materia']}), macete {posicao}"
            if posicao > MACETES_POR_MATERIA:
                recusas.append(f"{onde}: o pedido era de ate {MACETES_POR_MATERIA}")
                continue
            regra = " ".join(str(item.get("regra") or "").split())
            fonte = " ".join(str(item.get("fonte") or "").split())
            codigos = [str(c) for c in item.get("questoes") or []]
            if len(regra) < 20:
                recusas.append(f"{onde}: sem regra")
                continue
            if not fonte_serve(fonte, pedido["materia"]):
                recusas.append(f"{onde}: sem a fonte (o artigo da lei)")
                continue
            # A pegadinha vira link para as questoes reais. Codigo que nao
            # foi enviado seria um link para uma questao que nao existe.
            citaveis = pedido.get("citaveis") or {}
            if not codigos or any(c not in citaveis for c in codigos):
                recusas.append(f"{onde}: cita questao que nao estava no pedido")
                continue
            # O macete do Cebraspe (PRF-114) se apoia em mais de um item: a
            # pegadinha e o que se repete nos itens, e nao o que um so mostra.
            minimo = int(pedido.get("minimo_de_citadas") or 1)
            if len(set(codigos)) < minimo:
                recusas.append(f"{onde}: cita {len(set(codigos))} item(ns); o minimo e {minimo}")
                continue
            pegadinha = " ".join(str(item.get("pegadinha") or "").split()) or None
            # "O Cebraspe costuma..." e previsao: o padrao e o que os itens
            # citados mostram, com o numero (P-47, a mesma regra das geradas).
            previsao = fichas.PREVISAO_DA_BANCA.search(f"{regra} {pegadinha or ''}")
            if previsao:
                recusas.append(f"{onde}: texto com cara de previsao ({previsao.group(0)!r})")
                continue
            aceitos.append({
                "materia": pedido["materia"],
                "assunto": (" ".join(str(item.get("assunto") or "").split())
                            or pedido.get("assunto") or None),
                "regra": regra,
                "fonte": fonte,
                "pegadinha": pegadinha,
                "questoes": [{"codigo": c, **citaveis[c]} for c in codigos],
                # A banca das questoes em que ele se apoia, e o no do pedido
                # (PRF-114): e por ela que a tela diz "de prova de outra banca".
                **({"banca": pedido["banca"]} if pedido.get("banca") else {}),
                **({"no": pedido["no"]} if pedido.get("no") else {}),
                "modelo": modelo,
                "criado_em": quando,
                "impressao": _impressao_do_macete(pedido["materia"], regra),
            })

    gravados = gravar_macetes(aceitos) if aceitos else 0
    return {"gravadas": gravados, "repetidas": len(aceitos) - gravados,
            "recusas": recusas}


def carregar_explicacoes(caminho: Path | None = None) -> dict[str, dict]:
    """{impressao: explicacao} - so as que dizem a fonte e de onde vieram.

    O arquivo e editavel a mao, e a tela nao confia nele: explicacao sem
    `fonte` ou sem procedencia nao aparece, como o macete.
    """
    origem = caminho or caminho_das_explicacoes()
    if not origem.exists():
        return {}
    linhas = json.loads(origem.read_text(encoding="utf-8")) or []
    return {
        # A origem do selo (Etapa 7A): explicacao e texto de IA.
        e["impressao"]: {**e, "origem": IA} for e in linhas
        if e.get("impressao") and (e.get("fonte") or "").strip()
        and (e.get("modelo") or "").strip() and e.get("criado_em")
    }


def _uma_linha(valor) -> str:
    return " ".join(str(valor or "").split())


def _partes_do_certo_errado(item: dict, gabarito: str) -> tuple[dict, list[str]]:
    """As partes da explicacao do Certo/Errado (PRF-31), e o que foi
    descartado. O trecho da lei so fica se estiver no texto oficial do
    projeto, palavra por palavra; o "como ficaria certo" so no item Errado."""
    from radar.servico.explicacoes import trecho_na_lei

    partes = {campo: _uma_linha(item.get(campo)) or None
              for campo in ("o_que_cobra", "dispositivo", "pegadinha", "como_ficaria_certo")}
    avisos = []
    if gabarito != "e" and partes["como_ficaria_certo"]:
        partes["como_ficaria_certo"] = None
        avisos.append("o 'como ficaria certo' de item Certo foi descartado")
    trecho = _uma_linha(item.get("trecho_da_lei"))
    lei = trecho_na_lei(trecho) if trecho else None
    if trecho and lei is None:
        avisos.append("o trecho da lei nao esta no texto oficial do projeto: descartado")
    partes["trecho_da_lei"] = trecho if lei else None
    partes["lei_do_trecho"] = lei
    return partes, avisos


def _importar_explicacoes(lote: dict, respostas: list[dict], modelo: str) -> dict:
    por_id = {p["id"]: p for p in lote["pedidos"]}
    destino = caminho_das_explicacoes()
    existentes = (json.loads(destino.read_text(encoding="utf-8")) or []
                  if destino.exists() else [])
    # A explicacao nova se acha pela chave; a antiga, pela impressao.
    ja = {e.get("chave") or e.get("impressao") for e in existentes}
    quando = agora().isoformat()
    gravadas = repetidas = 0
    recusas, avisos_do_lote = [], []

    for resposta in respostas:
        pedido = por_id.get(resposta.get("id"))
        if pedido is None:
            recusas.append(f"{resposta.get('id')}: nao existe esse pedido no lote")
            continue
        item = resposta.get("explicacao") or {}
        onde = f"{pedido['id']} ({pedido.get('materia')})"
        certo_errado = pedido.get("formato") == "certo_errado"
        texto = _uma_linha(item.get("veredito") if certo_errado and item.get("veredito")
                           else item.get("explicacao"))
        fonte = _uma_linha(item.get("fonte"))
        correta = str(item.get("correta") or "").strip().lower()[:1]
        gabarito = (pedido.get("gabarito") or "").lower()
        # O gabarito oficial manda. Explicacao que defende outra letra
        # ensinaria o erro com cara de certeza.
        if correta != gabarito:
            recusas.append(f"{onde}: explica a letra {correta or '?'}, e o "
                           f"gabarito oficial e {pedido.get('gabarito')}")
            continue
        if len(texto) < 40:
            recusas.append(f"{onde}: sem explicacao")
            continue
        if not fonte_serve(fonte, pedido.get("materia")):
            recusas.append(f"{onde}: sem a fonte (o artigo da lei)")
            continue
        # "O Cebraspe costuma trocar..." e previsao: o padrao da banca sai do
        # acervo, nao da IA (PRF-83; antes so a ficha e a traducao recusavam).
        previsao = fichas.PREVISAO_DA_BANCA.search(
            " ".join(_uma_linha(v) for v in item.values() if isinstance(v, str)))
        if previsao:
            recusas.append(f"{onde}: texto com cara de previsao ({previsao.group(0)!r})")
            continue
        identidade = pedido.get("chave") or pedido["impressao"]
        if identidade in ja:
            repetidas += 1
            continue
        ja.add(identidade)
        linha = {
            "impressao": pedido["impressao"], "materia": pedido.get("materia"),
            "correta": correta, "explicacao": texto, "fonte": fonte,
            "modelo": modelo, "criado_em": quando,
        }
        if pedido.get("chave"):
            linha["chave"] = pedido["chave"]
        if certo_errado:
            partes, avisos = _partes_do_certo_errado(item, gabarito)
            linha.update({k: v for k, v in partes.items() if v})
            linha["veredito"] = texto
            avisos_do_lote += [f"{onde}: {aviso}" for aviso in avisos]
        existentes.append(linha)
        gravadas += 1

    if gravadas:
        existentes.sort(key=lambda e: (e.get("impressao") or "", e.get("chave") or ""))
        destino.parent.mkdir(parents=True, exist_ok=True)
        gravar_texto(destino,
            json.dumps(existentes, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    return {"gravadas": gravadas, "repetidas": repetidas, "recusas": recusas,
            "avisos": avisos_do_lote}


def importar(resposta: Path, pedido: Path | None = None,
             quando: datetime | None = None, mesmo_com_chute: bool = False) -> dict:
    """Le a resposta, confere contra o lote do pedido, e grava o que presta.

    Devolve {"tipo", "gravadas", "repetidas", "recusas"}. Levanta ValueError
    quando nada pode ser lido: sem pedido, JSON quebrado, ou resposta de
    OUTRO lote - aplicar a resposta de um pedido velho sobre o pedido novo
    poria a variacao de uma questao em cima de outra.
    """
    origem_do_pedido = pedido or caminho_do_pedido()
    if not origem_do_pedido.exists():
        raise ValueError(f"nao achei o pedido em {origem_do_pedido}")
    lote = json.loads(origem_do_pedido.read_text(encoding="utf-8"))
    corpo = _ler_json(resposta.read_text(encoding="utf-8"))

    if corpo.get("lote") != lote.get("lote"):
        raise ValueError(
            f"a resposta e do lote {corpo.get('lote')!r} e o pedido e do lote "
            f"{lote.get('lote')!r}"
        )
    respostas = [r for r in corpo.get("respostas") or [] if isinstance(r, dict)]
    modelo = procedencia(quando, corpo.get("modelo") if isinstance(corpo.get("modelo"), str)
                         else None)

    if lote.get("tipo") in ("redacao_correcao", "redacao_ideias", "redacao_reescrita"):
        # A aba Redacao da copia PMSC (decisao PMSC-5): vai para
        # data/redacoes.json, com a nota calculada pelo radar; a reescrita do
        # paragrafo mais fraco vai para a redacao de origem (decisao PMSC-22).
        from radar.servico import redacao

        importar_do_tipo = {"redacao_correcao": redacao.importar_correcao,
                            "redacao_ideias": redacao.importar_ideias,
                            "redacao_reescrita": redacao.importar_reescrita}[lote["tipo"]]
        resultado = importar_do_tipo(lote, respostas, modelo)
    elif lote.get("tipo") == "novidades":
        # A pesquisa das carreiras da aba Acompanhando (decisao 141): vai para
        # data/acompanhamentos.json, e nunca para o banco.
        from radar.servico import acompanhamentos

        resultado = acompanhamentos.importar_novidades(lote, respostas, modelo)
    elif lote.get("tipo") == "resumos":
        from radar.servico import fichas as servico_fichas

        resultado = servico_fichas.importar_resumos(lote["pedidos"], respostas, modelo)
    elif lote.get("tipo") == "traducoes":
        from radar.servico import fichas as servico_fichas

        resultado = servico_fichas.importar_traducoes(lote["pedidos"], respostas, modelo)
    elif lote.get("tipo") == "dicas":
        from radar.servico import fichas as servico_fichas

        resultado = servico_fichas.importar_dicas(lote["pedidos"], respostas, modelo)
    elif lote.get("tipo") == "classificacao":
        resultado = _importar_classificacao(lote, respostas, modelo)
    elif lote.get("tipo") == "associados":
        resultado = _importar_associados(lote, respostas, modelo)
    elif lote.get("tipo") == "fichas":
        resultado = _importar_fichas(lote, respostas, modelo)
    elif lote.get("tipo") == "macetes":
        resultado = _importar_macetes(lote, respostas, modelo)
    elif lote.get("tipo") == "explicacoes":
        resultado = _importar_explicacoes(lote, respostas, modelo)
    elif lote.get("tipo") == "niveis":
        resultado = _importar_niveis(lote, respostas, modelo)
    elif lote.get("tipo") == "partes_das_geradas":
        resultado = _importar_partes(lote, respostas, modelo)
    else:
        resultado = _importar_questoes(lote, respostas, modelo, mesmo_com_chute)
    return {"tipo": lote.get("tipo"), "modelo": modelo, **resultado}
