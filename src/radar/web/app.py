"""Interface web minima: uma pagina com filtros.

Roda so em 127.0.0.1 de proposito (veja cli.web). Nao ha login porque nao ha
outro usuario, e por isso mesmo ela nao deve ficar exposta na rede.
"""
import time
from html import escape
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlparse, urlsplit

from fastapi import FastAPI, Form, Query, Request
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from markupsafe import Markup

from radar import acompanhando as meus_favoritos
from radar import alvo
from radar import amostra
from radar import eventos as linha_do_tempo
from radar import foco as foco_do_alvo
from radar import auditoria
from radar import automacao
from radar import config
from radar import cache
from radar import conteudos as arvore_de_conteudos
from radar import cronograma
from radar import destaques
from radar import fichas as fichas_puras
from radar import leis
from radar import macetes as macetes_puros
from radar import niveis
from radar import onde_estudar
from radar import origem
from radar import qconcursos
from radar import questoes as leitor_de_questoes
from radar.questoes_certo_errado import EM_BRANCO, e_certo_errado
from radar import regioes
from radar import servico
from radar.util import (
    converter_valor,
    dias_ate,
    formatar_data,
    para_local,
    separar_campos_grudados,
)
try:                                    # fastapi>=0.115 traz o Jinja2Templates
    from fastapi.templating import Jinja2Templates
except ImportError:                     # pragma: no cover
    from starlette.templating import Jinja2Templates

app = FastAPI(title="Radar de Concursos")

# O ciclo de vida do concurso, na ordem. A tela mostra ate onde ele chegou:
# tudo antes da etapa atual ja aconteceu, por definicao da sequencia.
# "nucleo" e jargao do codigo; na tela vale o que a pessoa entende.
# As cores continuam as mesmas: quem le "Perto" ve o mesmo verde de antes.
# O nome do campo e cru (vai para o banco); na tela vira gente.
# Mora em eventos.py porque a linha do tempo usa os mesmos nomes na frase.
SITUACAO_LEGIVEL = linha_do_tempo.NOME_DA_SITUACAO

ROTULO_DO_ANEL = {
    "nucleo": "Perto",
    "proximo": "Próximo",
    "estadual": "Estadual SC",
    "remoto": "Longe",
    "indefinida": "A confirmar",
}

# Faixas de remuneracao como atalho: e mais rapido clicar do que digitar, e
# tira a duvida de qual valor usar. (rotulo, minimo, maximo)
FAIXAS_DE_SALARIO = [
    ("até R$ 2.000", None, 2000),
    ("R$ 2.100 a R$ 5.000", 2100, 5000),
    ("R$ 5.000 a R$ 10.000", 5000, 10000),
    ("acima de R$ 10.000", 10000, None),
]


def _para_campo(valor: float | None) -> str:
    """O numero como ele deve aparecer no campo do formulario."""
    if valor is None:
        return ""
    return str(int(valor)) if valor == int(valor) else str(valor)


def _faixa_ativa(minimo: float | None, maximo: float | None) -> str | None:
    """Qual faixa esta selecionada agora, para destacar o botao."""
    for rotulo, faixa_min, faixa_max in FAIXAS_DE_SALARIO:
        if minimo == faixa_min and maximo == faixa_max:
            return rotulo
    return None


ETAPAS = [
    ("prevista", "previsto"),
    ("autorizado", "autorizado"),
    ("banca_definida", "banca contratada"),
    ("edital_publicado", "edital publicado"),
    ("inscricoes_abertas", "inscrições abertas"),
    ("encerrado", "encerrado"),
]
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


@app.middleware("http")
async def uma_conta_por_abertura(request: Request, call_next):
    """Dentro de uma abertura de tela (GET), a mesma conta pesada e feita uma
    vez so (`radar.cache`, pedido de 22/10). O POST grava, e por isso roda sem
    nada guardado: a conta depois dele ve o que ele gravou."""
    if request.method not in ("GET", "HEAD"):
        return await call_next(request)
    with cache.requisicao():
        return await call_next(request)


def de_outro_site(origem: str | None, host: str | None) -> bool:
    """O formulario veio de uma pagina de OUTRO site? (auditoria P-55, CSRF)

    Uma pagina qualquer da internet, aberta neste PC, pode mandar um
    formulario escondido para o 127.0.0.1:8002 - e o navegador manda. O que a
    denuncia e o `Origin` (ou, sem ele, o `Referer`) que o navegador poe no
    POST: o endereco da pagina de onde ele saiu. Igual ao `Host` do pedido, o
    formulario e do proprio radar. Sem nenhum dos dois (o `curl`, os testes)
    nao ha navegador a enganar: passa. O "null" e o que o navegador manda
    quando esconde a origem - de pagina do radar ele nao vem.
    """
    if not origem:
        return False
    if origem.strip() == "null":
        return True
    return urlsplit(origem).netloc.lower() != (host or "").lower()


@app.middleware("http")
async def so_formulario_do_proprio_radar(request: Request, call_next):
    """Recusa o POST que veio de pagina de outro site (`de_outro_site`)."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return await call_next(request)
    origem = request.headers.get("origin") or request.headers.get("referer")
    if de_outro_site(origem, request.headers.get("host")):
        return HTMLResponse("<p>Não gravei: o pedido veio de uma página de outro site. "
                            "Grave pelas telas do próprio radar.</p>", status_code=403)
    return await call_next(request)

# O design system (design.css) e servido como arquivo, e nao colado em cada
# pagina: um lugar so para a cor e o espaco, e o navegador guarda em cache.
from fastapi.staticfiles import StaticFiles  # noqa: E402 - junto de quem usa

app.mount(
    "/estatico",
    StaticFiles(directory=str(Path(__file__).parent / "static")),
    name="estatico",
)
# Deixa formatar_data disponivel dentro do HTML, para o template nao precisar
# saber nada de fuso horario.
templates.env.filters["data"] = formatar_data
templates.env.filters["dias"] = dias_ate
# A FEPESE as vezes cola os campos do titulo sem separador. Isto e so
# exibicao: o titulo gravado continua o que a fonte mandou.
templates.env.filters["titulo"] = separar_campos_grudados
# O municipio sai do banco com a grafia da fonte, que quase sempre vem sem
# acento. A grafia certa e a de config/regioes.yml, e e ela que a tela
# mostra - sem precisar reescrever o que ja esta gravado.
templates.env.filters["municipio"] = regioes.nome_canonico
# A descricao do evento sai do banco como a coleta gravou ("Situacao:
# inscricoes_abertas -> encerrado"); na tela vira frase. Banco nao muda.
templates.env.filters["evento"] = linha_do_tempo.para_tela
templates.env.filters["tipo_do_evento"] = linha_do_tempo.rotulo_do_tipo
# A linha "N questoes = acertos + erros + ..." sai do servico.metricas, a
# fonte unica: a tela e o `radar hoje` escrevem a mesma frase.
templates.env.globals["frase_da_conta"] = servico.metricas.frase_da_conta
templates.env.globals["frase_da_ia"] = servico.metricas.frase_da_ia
templates.env.globals["frase_das_reais"] = servico.metricas.frase_das_reais
templates.env.globals["faltaram_no_compilado"] = servico.compilado.faltaram_na_rodada
templates.env.globals["NOME_DO_NIVEL"] = arvore_de_conteudos.NOME_DO_NIVEL
# O link do Qconcursos do tema (decisao 140): o template so pergunta pelo tema.
templates.env.globals["link_do_qconcursos"] = qconcursos.do_tema
templates.env.globals["qconcursos_da_faixa"] = qconcursos.da_faixa
# Numero com virgula, como se escreve em portugues. A mesma funcao que monta a
# frase de conclusao do "Onde estudar primeiro", para o grafico e o texto ao
# lado dele nunca arredondarem diferente.
templates.env.filters["numero"] = onde_estudar.numero


def com_destaques(texto, questao, campo: str) -> Markup:
    """O campo da questao com o sublinhado e o negrito do caderno (decisao 178).

    "O termo sublinhado pode ser substituido por" so se responde vendo o
    termo. As marcas e os cortes saem do `radar/destaques.py`; aqui so se
    escapa cada pedaco e se poe a marca. Questao sem marca (a gerada, o
    caderno sem o traco) sai como o texto de sempre.
    """
    marcas = (questao.get("destaques") if isinstance(questao, dict)
              else getattr(questao, "destaques", None))
    html = []
    for pedaco, tipos in destaques.partes(str(texto or ""), marcas, campo):
        trecho = escape(pedaco)
        if destaques.NEGRITO in tipos:
            trecho = f"<strong>{trecho}</strong>"
        if destaques.SUBLINHADO in tipos:
            trecho = f'<u class="sublinhado">{trecho}</u>'
        html.append(trecho)
    return Markup("".join(html))


templates.env.filters["destacado"] = com_destaques
# O "IA · N" do botao rapido da faixa (decisao 180): a soma e do servico.
templates.env.globals["geradas_no_estoque"] = servico.geradas.no_estoque
# Os minimos de resposta, para a tela dizer "2 de 20" com o mesmo numero que
# faz a conta - e nao com um numero escrito no template. Os dois saem do
# config/amostra.yml (Etapa 4): um lugar so para as telas e para as contas.
templates.env.globals["MINIMO_NA_MATERIA"] = amostra.carregar().do_nivel("materia")
templates.env.globals["MINIMO_NO_ASSUNTO"] = amostra.carregar().do_nivel("assunto")
# E o "base pequena": com menos provas que isto, o que sai delas leva o
# aviso. Mesmo arquivo, para o 3 nao ficar escrito em tres templates.
templates.env.globals["PROVAS_PARA_TENDENCIA"] = amostra.carregar().provas_para_tendencia
# Os nomes do caderno de erros (motivo, fonte, o que a lista mostra) e a
# pergunta "este erro esta vencido?". Vem do servico para nao existir um
# "Pegadinha" escrito no HTML e outro no banco.
templates.env.globals["MOTIVOS_DO_ERRO"] = servico.erros.MOTIVOS
templates.env.globals["FONTES_DO_ERRO"] = servico.erros.FONTES
templates.env.globals["SITUACOES_DO_ERRO"] = servico.erros.SITUACOES
templates.env.globals["ESTA_PARA_REVER"] = servico.erros.esta_para_rever
# Os selos e as duas frases que nao podem variar (Etapa 7A): moram no
# radar/origem.py, e a tela, a ficha e o terminal leem de la. O "Amostra
# insuficiente" e o estado do radar/amostra.py, o mesmo do desempenho.
templates.env.globals["SELOS"] = origem.SELOS
templates.env.globals["FRASE_SEM_EVIDENCIA"] = origem.FRASE_SEM_EVIDENCIA
templates.env.globals["FRASE_DA_QUESTAO_DE_IA"] = origem.FRASE_DA_QUESTAO_DE_IA
# A banca do alvo no texto da tela: "AOCP" na PMSC, "FEPESE" na PP (o config).
templates.env.globals["banca_do_alvo"] = alvo.banca_na_tela
# "o Cebraspe", "do Cebraspe": o artigo certo da banca (PRF-83).
templates.env.globals["banca_com_artigo"] = alvo.banca_com_artigo
# O nome do alvo e as provas dele: "PMSC Soldado" na PMSC, "Polícia Penal SC
# (2013 e 2019)" na PP.
templates.env.globals["alvo_na_tela"] = alvo.nome_na_tela
templates.env.globals["provas_do_alvo"] = alvo.provas_na_tela
# O nivel da gerada (decisao 151): o texto do selo e o rotulo moram no
# radar/niveis.py; o template so desenha.
templates.env.globals["rotulo_do_selo_da_gerada"] = niveis.rotulo_do_selo
templates.env.globals["rotulo_do_nivel"] = niveis.rotulo
# Os passos de gerar pelo Claude Code (R6): os textos moram no radar.fichas, e
# a faixa, a ficha e a tela de gerar mostram os mesmos.
templates.env.globals["PASSO_NO_CLAUDE_CODE"] = fichas_puras.PASSO_NO_CLAUDE_CODE
# A letra da questao que eu ainda nao respondi no radar fica escondida no
# resumo (P05, decisao 148); o dado continua com ela.
templates.env.filters["sem_gabarito"] = fichas_puras.esconder_gabarito
# A frase que cita questao guardada para uma rodada que mede (PRF-91, P-22).
templates.env.globals["cita_reservada"] = fichas_puras.cita_reservada
# A ficha com jurisprudencia de memoria, por conferir (PRF-93, P-32).
templates.env.globals["jurisprudencia_por_conferir"] = fichas_puras.jurisprudencia_por_conferir
# Os 8 motivos de rejeitar uma gerada (PRF-94, O-06).
templates.env.globals["MOTIVOS_DA_REJEICAO"] = servico.qualidade_das_geradas.MOTIVOS_DA_REJEICAO
# O codigo que o resumo cita ("AOCP-2023-PMDF-q46"), o mesmo na lista de
# questoes da ficha: o "2023-q46" curto nao dizia de qual prova.
templates.env.globals["codigo_citavel"] = fichas_puras.codigo_citavel
templates.env.globals["COMANDO_DE_IMPORTAR"] = fichas_puras.COMANDO_DE_IMPORTAR
templates.env.globals["AVISO_DO_PEDIDO"] = fichas_puras.AVISO_DO_PEDIDO
templates.env.globals["TROQUE_O_NIVEL"] = fichas_puras.TROQUE_O_NIVEL
# O minimo de itens novos da IA por tema (PRF-48), na frase do pedido.
templates.env.globals["MINIMO_DE_CERTO_ERRADO_DA_IA"] = servico.geradas.MINIMO_DE_CERTO_ERRADO_DA_IA
# As opcoes dos seletores de nivel, na ordem: a misturada primeiro (o padrao).
templates.env.globals["OPCOES_DE_NIVEL"] = [(c, niveis.rotulo(c)) for c in niveis.OPCOES]
templates.env.globals["PARTES_DO_RESUMO"] = fichas_puras.PARTES_DO_RESUMO
templates.env.globals["GABARITO_ESCONDIDO"] = fichas_puras.GABARITO_ESCONDIDO
templates.env.globals["AMOSTRA_INSUFICIENTE"] = amostra.INSUFICIENTE


# --- o tema (claro ou escuro) -----------------------------------------------
# Escuro e o padrao; claro e escolha minha, guardada no cookie `tema`. O
# `?cor=` da URL vence o cookie: serve para comparar os dois sem trocar a
# escolha. Um lugar so decide - toda pagina chama tema_da_pagina no <html>.
# O parametro era `?tema=` ate 04/10, e esbarrava no filtro "Materia ou tema"
# dos Macetes: `/macetes?tema=claro` pintava a tela E procurava "claro".
TEMAS = ("claro", "escuro")
TEMA_PADRAO = "escuro"
PARAMETRO_DA_COR = "cor"
# Dez anos: a escolha e minha e so muda quando eu clicar de novo.
VALIDADE_DO_COOKIE_DE_TEMA = 10 * 365 * 24 * 3600


def tema_da_pagina(request: Request) -> str:
    """O tema desta pagina: o da URL (`?cor=`), senao o do cookie, senao o escuro."""
    for escolha in (request.query_params.get(PARAMETRO_DA_COR), request.cookies.get("tema")):
        if escolha in TEMAS:
            return escolha
    return TEMA_PADRAO


def link_de_trocar_tema(request: Request) -> str:
    """O link do botao ☀️/🌙: pede o outro tema e volta para esta pagina.

    O `cor` sai da volta de proposito: se ficasse, o `?cor=` da URL venceria
    o cookie recem-gravado e o clique pareceria nao fazer nada. O resto da URL
    fica - inclusive o `tema` do filtro dos Macetes.
    """
    outro = "claro" if tema_da_pagina(request) == "escuro" else "escuro"
    resto = [(k, v) for k, v in request.query_params.multi_items()
             if k != PARAMETRO_DA_COR]
    volta = request.url.path + (f"?{urlencode(resto)}" if resto else "")
    return f"/tema?{urlencode({'valor': outro, 'volta': volta})}"


def _volta_interna(volta: str) -> str:
    """So caminho deste site. "//outro.site" e "/\\outro.site" comecam com
    barra, mas o navegador os le como outro endereco - por isso a recusa."""
    if not volta.startswith("/") or volta.startswith("//") or volta.startswith("/\\"):
        return "/"
    return volta


templates.env.globals["tema_da_pagina"] = tema_da_pagina
templates.env.globals["link_de_trocar_tema"] = link_de_trocar_tema


# --- a tela Hoje (o cronograma) ---------------------------------------------
# Os nomes que a tela mostra. O cru (qconcursos, nao_fiz) e o do arquivo e do
# banco; aqui ele vira gente.
ONDE_LEGIVEL = {"qconcursos": "Qconcursos", "radar": "Radar", "videoaula": "Videoaula"}
META_LEGIVEL = {"ideal": "Ideal", "reduzida": "Reduzida", "minima": "Mínima",
                "nao_fiz": "Não fiz"}
# (valor, emoji, rotulo, explicacao) dos quatro botoes do "Como foi o dia".
OPCOES_DE_META = [
    ("ideal", "✅", "Ideal", "dia completo"),
    ("reduzida", "🟦", "Reduzida", "manhã + parte da noite"),
    ("minima", "🟨", "Mínima", "Plano B"),
    ("nao_fiz", "❌", "Não fiz", "o dia zerou"),
]
# O detalhe destas faixas e o que estudar, artigo por artigo: fica aberto. O
# das outras (questoes, correcao...) e instrucao, e fica num "ver detalhe".
DETALHE_ABERTO = {"teoria", "lei_seca", "portugues", "raciocinio"}
DIAS_LONGOS = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")


# O botao do link da lei diz ONDE ela abre: o Planalto (lei federal) ou a
# ALESC (lei de SC). Pelo endereco, e nao por um campo a mais no YAML - o
# link ja diz de onde e.
SITES_DA_LEI = (("planalto.gov.br", "Ler no Planalto"), ("alesc.sc.gov.br", "Ler na ALESC"))


def tempo_do_plano_b(minutos: int) -> str:
    """"30 min", "1 hora", "2 horas": como o botao e o resumo dizem o tempo."""
    if minutos % 60:
        return f"{minutos} min"
    horas = minutos // 60
    return "1 hora" if horas == 1 else f"{horas} horas"


# As faixas em que eu respondo questao - e, portanto, as que ganham o botao
# "Anotar erro". A Revisao semanal fica de fora: ela nao tem materia e ganha,
# no lugar, o link para os erros da semana.
TIPOS_QUE_ANOTAM = {"questoes", "revisao", "simulado", "diagnostico"}


def link_de_anotar_erro(data, materia, assunto, volta: str, nos=(), plano=None) -> str:
    """O endereco do formulario com a faixa ja preenchida, e a volta para ela.

    Monta com urlencode de proposito: titulo de faixa tem "&", ":" e acento, e
    colar isso na mao no endereco quebra o pre-preenchimento em silencio.

    `nos` sao os nos da faixa (`estudo.nos_do_erro`, U21): com um so, o erro
    ja chega ligado a ele. A faixa mista (os Diagnosticos) nao preenche a
    materia: "Diagnósticos" nao e materia, e o caderno nao a acharia (P36) -
    a materia certa vem de cada erro do relatorio da rodada.
    """
    if plano is not None and materia and plano.e_mista(materia):
        materia = ""
    return "/erros/novo?" + urlencode([
        ("data", data.isoformat()),
        ("materia", materia or ""),
        ("assunto", assunto or ""),
        *(("no", no) for no in nos),
        ("volta", volta),
    ])


def link_de_anotar_erro_da_questao(simulado_id: int, materia, assunto, referencia: str,
                                   motivo: str | None, conteudo: str | None,
                                   questao_id: int | None = None) -> str:
    """O "Anotar erro" de uma questao da rodada: na correcao na hora (decisao
    142) e em cada erro do relatorio (U21), com o no da questao e o motivo do
    erro ja escolhido (decisao 174). A rodada e a questao vao junto: o motivo
    que eu trocar no caderno volta para a resposta, e o erro tem um motivo so."""
    return "/erros/novo?" + urlencode([
        ("materia", materia or ""),
        ("assunto", assunto or ""),
        ("fonte", "radar"),
        ("referencia", referencia),
        ("motivo", motivo or ""),
        *([("no", conteudo)] if conteudo else []),
        *([("simulado", simulado_id), ("questao", questao_id)] if questao_id else []),
        ("volta", f"/simulado/{simulado_id}"),
    ])


def _filhos_na_tela(materia: str | None, assunto: str | None = None) -> list[str]:
    """Os nomes que nascem direto debaixo daquele no, para o seletor da tela.

    Vazio quando o pai nao foi escolhido ainda: a tela nao oferece assunto de
    materia nenhuma, nem subassunto de assunto nenhum.
    """
    from radar import conteudos as arvore

    if not materia:
        return []
    pai = materia if not assunto else arvore.SEPARADOR.join([materia, assunto])
    caminhos = servico.conteudos.caminhos()
    if pai not in caminhos:
        return []
    comeco = pai + arvore.SEPARADOR
    return sorted(
        c[len(comeco):] for c in caminhos
        if c.startswith(comeco) and arvore.SEPARADOR not in c[len(comeco):]
    )


def opcoes_de_conteudo(raiz: str | None = None) -> list[tuple[str, str]]:
    """[(caminho, rotulo recuado)] para o seletor de conteudo (Etapa 4).

    Um `select` so, com o caminho inteiro no valor e o nome recuado no rotulo,
    em vez de tres caixas encadeadas: encadear precisaria de JavaScript, e o
    cronometro continua sendo o unico JS do projeto. O recuo ja mostra a
    hierarquia materia > assunto > subassunto > elemento.

    Com `raiz`, so aquele no e os de baixo dele - e o caso da faixa, que nao
    deixa anotar fora do ramo dela.
    """
    from radar import conteudos as arvore

    caminhos = sorted(servico.conteudos.caminhos())
    if raiz:
        caminhos = [c for c in caminhos
                    if c == raiz or c.startswith(raiz + arvore.SEPARADOR)]
        corte = len(arvore.partes(raiz)) - 1
    else:
        corte = 0
    saida = []
    for caminho in caminhos:
        nomes = arvore.partes(caminho)
        recuo = " " * 3 * max(0, len(nomes) - 1 - corte)
        saida.append((caminho, f"{recuo}{nomes[-1]}"))
    return saida


def rotulo_da_lei(link: str) -> str:
    """"Ler no Planalto", "Ler na ALESC" ou, de qualquer outro site, "Ler a lei"."""
    site = (urlparse(link).hostname or "").lower()
    for dominio, rotulo in SITES_DA_LEI:
        if site == dominio or site.endswith("." + dominio):
            return rotulo
    return "Ler a lei"

templates.env.globals.update(
    OPCOES_DE_CONTEUDO=opcoes_de_conteudo,
    linha_do_grafico=servico.materias.linha_do_grafico,
    GRAFICO_LARGURA=servico.materias.LARGURA,
    GRAFICO_ALTURA=servico.materias.ALTURA,
    MINIMO_DA_EVOLUCAO=amostra.carregar().evolucao,
    O_QUE_DO_EXTRA=servico.extra.O_QUE, ONDE_DO_EXTRA=servico.extra.ONDE,
    ONDE_SEM_QUESTOES=servico.extra.ONDE_SEM_QUESTOES,
    TEM_ACERTO=cronograma.tem_acerto,
    CONSULTA_POR_PADRAO=cronograma.consulta_por_padrao,
    duracao=cronograma.duracao_legivel,
    ONDE_LEGIVEL=ONDE_LEGIVEL, META_LEGIVEL=META_LEGIVEL,
    OPCOES_DE_META=OPCOES_DE_META, DETALHE_ABERTO=DETALHE_ABERTO,
    DIAS_LONGOS=DIAS_LONGOS, MESES=cronograma.MESES,
    TIPO_LEGIVEL=cronograma.TIPO_LEGIVEL, ICONE_DO_TIPO=cronograma.ICONE_DO_TIPO,
    FRASE_DO_ANKI_DESATIVADO=cronograma.FRASE_DO_ANKI_DESATIVADO,
    duracao_legivel=cronograma.duracao_legivel,
    rotulo_da_lei=rotulo_da_lei,
    tempo_do_plano_b=tempo_do_plano_b,
    TIPOS_QUE_ANOTAM=TIPOS_QUE_ANOTAM,
    link_de_anotar_erro=link_de_anotar_erro,
    link_de_anotar_erro_da_questao=link_de_anotar_erro_da_questao,
)


def _dia_mes(valor) -> str:
    """'2026-09-28' ou date -> '28/09'. A origem da revisao vem como texto."""
    if isinstance(valor, str):
        valor = date.fromisoformat(valor)
    return valor.strftime("%d/%m")


templates.env.filters["dia_mes"] = _dia_mes


def _hora(valor) -> str:
    """datetime -> '14:32' no relogio de Florianopolis. A ultima verificacao
    da aba Acompanhando e gravada em UTC, como todo o resto."""
    local = para_local(valor)
    return local.strftime("%H:%M") if local else ""


templates.env.filters["hora"] = _hora


def _url_base_sem(request: Request, *parametros: str) -> str:
    """A URL atual sem certos parametros, pronta para receber outros.

    Termina em "?" ou "&" de proposito: quem monta o link so acrescenta o que
    quer, sem precisar saber se ja havia pergunta na URL.
    """
    restante = [
        f"{chave}={valor}"
        for chave, valor in request.query_params.multi_items()
        if chave not in parametros
    ]
    base = request.url.path
    return base + "?" + ("&".join(restante) + "&" if restante else "")


def _url_sem(request, parametro: str) -> str:
    """A URL atual sem um parametro. Usado para fechar o campo de edicao."""
    if isinstance(request, str):
        # Ja e uma URL montada: tira o parametro dela do jeito mais simples.
        caminho, _, consulta = request.partition("?")
        restante = [
            pedaco for pedaco in consulta.split("&")
            if pedaco and not pedaco.startswith(parametro + "=")
        ]
        return caminho + ("?" + "&".join(restante) if restante else "")

    restante = [
        f"{chave}={valor}"
        for chave, valor in request.query_params.multi_items()
        if chave != parametro
    ]
    return request.url.path + ("?" + "&".join(restante) if restante else "")


def _url_com(request: Request, parametro: str) -> str:
    """Prefixo pronto para receber o id: .../?...&editar=

    O parametro que ja estiver na URL sai antes, senao clicar em "anotar" com
    um campo de salario aberto deixaria os dois abertos ao mesmo tempo.
    """
    base = _url_sem(_url_sem_pedido(request, "editar", "anotar"), parametro)
    return base + ("&" if "?" in base else "?") + parametro + "="


def _url_sem_pedido(request: Request, *parametros: str):
    """A URL de agora sem nenhum dos parametros dados, como objeto de consulta."""
    restante = [
        (chave, valor)
        for chave, valor in request.query_params.multi_items()
        if chave not in parametros
    ]
    return request.url.path + (
        "?" + "&".join(f"{c}={v}" for c, v in restante) if restante else ""
    )


# Quantos cartoes a lista mostra de uma vez, e de quanto em quanto ela
# cresce no "ver mais". A lista inteira de uma vez chegava a 200 cartoes numa
# rolagem so, e o que interessa esta sempre nos primeiros.
CARTOES_POR_VEZ = 30


@app.get("/concursos", response_class=HTMLResponse)
def concursos(
    request: Request,
    uf: str | None = None,
    banca: str | None = None,
    termo: str | None = None,
    situacao: str | None = None,
    relevancia: str | None = None,
    todos: bool = False,
    abertas: bool = False,
    favoritos: bool = False,
    noticias: bool = False,
    salario_min: str | None = None,
    salario_max: str | None = None,
    editar: str | None = None,
    anotar: str | None = None,
    mostrar: int = CARTOES_POR_VEZ,
):
    """Os campos numericos chegam como TEXTO de proposito.

    Formulario HTML manda todo campo, inclusive o vazio: filtrar so pela banca
    enviava `salario_min=`, e o FastAPI tentava converter "" para float e
    devolvia 422 - o que quebrava a pagina inteira, nao so o campo. Chegando
    como texto, a conversao fica com `converter_valor`, que ja sabe devolver
    None para vazio e para o que nao e numero.
    """
    minimo = converter_valor(salario_min)
    maximo = converter_valor(salario_max)
    cartao_em_edicao = int(editar) if (editar or "").strip().isdigit() else None
    cartao_anotando = int(anotar) if (anotar or "").strip().isdigit() else None

    # Um a mais do que vai para a tela: e assim que se sabe se ha proxima
    # pagina sem fazer uma segunda consulta so para contar.
    mostrar = max(CARTOES_POR_VEZ, mostrar)
    if noticias:
        # A aba de noticias nao filtra nada: quem procura "PM" quer saber de
        # qualquer concurso de policia militar, onde quer que seja e na fase
        # em que estiver.
        itens = servico.buscar_noticias(termo=termo, limite=mostrar + 1)
    else:
        itens = servico.listar(
            uf=uf, banca=banca, termo=termo, situacao=situacao,
            relevancia=relevancia, todas_relevancias=todos, abertas=abertas,
            favoritos=favoritos, salario_min=minimo, salario_max=maximo,
            limite=mostrar + 1,
        )

    tem_mais = len(itens) > mostrar
    itens = itens[:mostrar]
    contagem = servico.contar_por_relevancia()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "itens": itens,
            "contagem": contagem,
            "perto": contagem["nucleo"] + contagem["proximo"],
            "total_geral": sum(contagem.values()),
            "uf": uf or "",
            "banca": banca or "",
            "termo": termo or "",
            "situacao": situacao or "",
            "relevancia": relevancia or "",
            "todos": todos,
            "abertas": abertas,
            "n_abertas": servico.contar_abertas(),
            "favoritos": favoritos,
            "n_favoritos": servico.contar_favoritos(),
            "salario_min": _para_campo(minimo),
            "salario_max": _para_campo(maximo),
            "faixas": FAIXAS_DE_SALARIO,
            "faixa_ativa": _faixa_ativa(minimo, maximo),
            # Com filtro ligado e zero resultado, a tela precisa dizer que foi
            # o FILTRO que nao achou nada - e nao que nao ha concurso perto,
            # que e outra coisa e leva a conclusao errada.
            "noticias": noticias,
            "fases": servico.contar_por_fase(termo) if noticias else {},
            "ordem_das_fases": list(servico.ORDEM_DAS_FASES),
            "filtro_ativo": any([uf, banca, termo, situacao,
                                 minimo is not None, maximo is not None]),
            "url_sem_salario": _url_base_sem(request, "salario_min", "salario_max"),
            "url_sem_termo": _url_base_sem(request, "termo").rstrip("?&") or "/",
            "n_sem_salario": (
                servico.contar_sem_salario()
                if (minimo is not None or maximo is not None) else 0
            ),
            "favorito": servico.FAVORITO,
            "etapas": ETAPAS,
            # Qual cartao esta com o campo de salario aberto.
            "editar": cartao_em_edicao,
            # A URL de agora, com e sem o parametro `editar`: uma abre o campo
            # no cartao certo, a outra fecha e volta para a lista limpa.
            "url_com_editar": _url_com(request, "editar"),
            "url_sem_editar": _url_sem_pedido(request, "editar", "anotar"),
            "anotar": cartao_anotando,
            "url_com_anotar": _url_com(request, "anotar"),
            "url_atual": str(request.url.path) + (
                "?" + str(request.url.query) if request.url.query else ""
            ),
            "rotulo_anel": ROTULO_DO_ANEL,
            "rotulo_situacao": SITUACAO_LEGIVEL,
            # Paginacao: quantos cabem agora, e para onde vai o "ver mais".
            "tem_mais": tem_mais,
            "por_vez": CARTOES_POR_VEZ,
            "url_ver_mais": (
                _url_base_sem(request, "mostrar")
                + f"mostrar={mostrar + CARTOES_POR_VEZ}"
            ),
            # Um filtro escondido continua valendo, e a tela precisa dizer
            # isso: senao a lista parece curta sem motivo.
            "filtros_avancados_ativos": any(
                [uf, banca, minimo is not None, maximo is not None, situacao]
            ),
        },
    )


@app.post("/favoritar")
def favoritar(concurso_id: int = Form(...), voltar: str = Form("/concursos")):
    """Liga ou desliga o favorito e devolve para a pagina de onde veio.

    E POST, e nao um link: o navegador pre-carrega link ao passar o mouse, e
    isso favoritaria concurso sozinho. Depois vem um redirecionamento 303,
    que e o que impede o F5 de repetir a acao.
    """
    servico.alternar_favorito(concurso_id)
    # so aceita caminho interno: nao vira redirecionador para fora
    # So caminho deste site: "//outro.site" comeca com barra (PRF-92, P-55).
    destino = _volta_interna(voltar)
    return RedirectResponse(destino, status_code=303)


@app.post("/salario")
def salario(
    concurso_id: int = Form(...),
    salario: str = Form(""),
    voltar: str = Form("/concursos"),
):
    """Grava a remuneracao que eu digitei.

    Campo vazio - ou texto que nao vira numero - limpa o valor e devolve o
    campo ao classificador.
    """
    servico.definir_salario(concurso_id, converter_valor(salario))
    # So caminho deste site: "//outro.site" comeca com barra (PRF-92, P-55).
    destino = _volta_interna(voltar)
    return RedirectResponse(destino, status_code=303)


@app.post("/notas")
def notas(
    concurso_id: int = Form(...),
    notas: str = Form(""),
    voltar: str = Form("/concursos"),
):
    """Grava a minha anotacao. Campo vazio apaga a nota."""
    servico.definir_notas(concurso_id, notas)
    # So caminho deste site: "//outro.site" comeca com barra (PRF-92, P-55).
    destino = _volta_interna(voltar)
    return RedirectResponse(destino, status_code=303)


@app.post("/coletar")
def coletar():
    """Dispara a coleta pela web. Devolve o resumo por fonte."""
    return [
        {
            "fonte": r.fonte,
            "novos": r.novos,
            "atualizados": r.atualizados,
            "erro": r.erro,
        }
        for r in servico.coletar_tudo()
    ]


@app.get("/tema")
def trocar_tema(valor: str = TEMA_PADRAO, volta: str = "/"):
    """O botao ☀️/🌙: grava a escolha no cookie e volta para onde eu estava.
    E um link simples, sem JavaScript - por isso GET."""
    if valor not in TEMAS:
        valor = TEMA_PADRAO
    resposta = RedirectResponse(_volta_interna(volta), status_code=303)
    resposta.set_cookie("tema", valor, max_age=VALIDADE_DO_COOKIE_DE_TEMA,
                        httponly=True, samesite="lax")
    return resposta


# --- o icone da aba (etapa 12) ----------------------------------------------
#
# Um radar: o circulo, o anel de dentro, a varredura e o ponto que ela achou.
# Vai inline, como texto, para nao precisar de pasta de estatico nem de
# dependencia nova - sao 500 bytes.
#
# O fundo e solido de proposito: aba clara e aba escura mostram o mesmo
# desenho, e um SVG so com traco azul some no tema escuro.
FAVICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="14" fill="#1d4ed8"/>
  <g fill="none" stroke="#ffffff" stroke-width="3.5" opacity=".85">
    <circle cx="32" cy="32" r="19"/>
    <circle cx="32" cy="32" r="9.5"/>
  </g>
  <path d="M32 32 L32 11 A21 21 0 0 1 50 22 Z" fill="#ffffff" opacity=".55"/>
  <circle cx="44" cy="22" r="5" fill="#4ade80"/>
</svg>"""


@app.get("/favicon.svg", include_in_schema=False)
def favicon_svg():
    """O icone da aba. SVG porque escala sozinho e cabe no proprio arquivo."""
    return Response(FAVICON, media_type="image/svg+xml")


@app.get("/favicon.ico", include_in_schema=False)
def favicon_ico():
    """O navegador pede este endereco por conta propria, mesmo com o <link>
    do SVG na pagina - e sem resposta ele registrava 404 no console a cada
    visita. 204 quer dizer "nao tenho, e esta tudo bem"."""
    return Response(status_code=204)


# --- simulado (fase 5) ------------------------------------------------------

def _pagina_do_simulado(request: Request, simulado=None, **extra):
    """Monta o contexto da tela de simulado, seja qual for o estado dela."""
    contexto = {
        "simulado": simulado,
        "materias": servico.materias_disponiveis(),
        # O Simulado de 60 (PRF-53): as materias do edital, com os itens de
        # cada uma na prova, e quantas a rodada traz se eu nao mudar.
        "materias_do_simulado": list(servico.simulado_avulso.pesos_do_edital().items()),
        "quantidade_do_simulado": servico.simulado_avulso.QUANTIDADE_PADRAO,
        "maximo_do_simulado": servico.simulado_avulso.QUANTIDADE_MAXIMA,
        "total_de_questoes": servico.contar_questoes(),
        "desempenho_geral": servico.desempenho(),
        # O segundo numero, sempre do lado e nunca somado ao primeiro.
        # O treino de IA pela 1a vez em cada gerada, com a revisao e a
        # amostra (decisao 152): a conta e do metricas.
        "treino_ia_por_materia": servico.metricas.treino_ia_por_materia(),
        # As rodadas, cada uma com o botao de descartar.
        "rodadas": servico.listar_simulados(),
        # Os dois cadernos da fase 4: os meus erros, e o compilado pelos
        # pesos do edital - um plano por tamanho, para a tabela mostrar o
        # que cada um vai pedir antes de eu clicar.
        "erradas": len(servico.questoes_erradas()),
        "planos_compilados": [
            p for p in (servico.compilado.planejar(n)
                        for n in servico.compilado.TAMANHOS) if p
        ],
        "tamanhos": servico.compilado.TAMANHOS,
        # O Simulado do que ja estudei (PRF-123): os temas com o circulo
        # marcado na Hoje e os pendentes.
        "do_estudado": _temas_do_estudado(),
        "estudado_padrao": servico.simulado_do_estudado.QUANTIDADE_PADRAO,
        "estudado_minimo": servico.simulado_do_estudado.QUANTIDADE_MINIMA,
        "estudado_maximo": servico.simulado_do_estudado.QUANTIDADE_MAXIMA,
    }
    contexto.update(extra)
    return templates.TemplateResponse(
        request=request, name="simulado.html", context=contexto
    )


def _temas_do_estudado():
    """(feitos, pendentes); dois vazios quando o cronograma nao abre - a tela
    Simulado nao cai por causa do cartao."""
    try:
        return servico.simulado_do_estudado.temas()
    except (cronograma.ErroNoCronograma, OSError):
        return [], []


@app.get("/simulado", response_class=HTMLResponse)
def simulado_inicio(request: Request):
    """A tela de comecar, com o acumulado de acertos por materia."""
    return _pagina_do_simulado(request)


# As rotas do Simulado do que ja estudei vem antes de /simulado/{simulado_id}:
# "estudado" nao e numero, e a rota de cima recusaria o endereco.
@app.get("/simulado/estudado", response_class=HTMLResponse)
def simulado_estudado_previa(request: Request, quantidade: str = ""):
    """A previa (PRF-123): o que vai entrar, antes de eu confirmar - por
    materia, quantas novas, a rever, repetidas e da IA, e os temas pendentes."""
    estudado = servico.simulado_do_estudado
    previa = estudado.montar(estudado.quantidade_valida(converter_valor(quantidade) or None))
    return _tela_da_previa(request, previa)


def _tela_da_previa(request: Request, previa):
    estudado = servico.simulado_do_estudado
    return templates.TemplateResponse(
        request=request, name="simulado_estudado.html",
        context={"previa": previa, "minima": estudado.QUANTIDADE_MINIMA,
                 "maxima": estudado.QUANTIDADE_MAXIMA},
    )


@app.post("/simulado/estudado")
def simulado_estudado_criar(request: Request, quantidade: str = Form("")):
    """Monta a rodada confirmada e manda para a primeira questao. Recusada
    (sem tema feito, minimo que nao cabe), volta para a previa com o motivo."""
    estudado = servico.simulado_do_estudado
    simulado, previa = estudado.criar(estudado.quantidade_valida(converter_valor(quantidade) or None))
    if simulado is None:
        return _tela_da_previa(request, previa)
    return RedirectResponse(f"/simulado/{simulado.id}", status_code=303)


@app.post("/simulado/{simulado_id}/descartar")
def simulado_descartar(simulado_id: int):
    """Apaga a rodada e as respostas dela, do banco e do backup.

    So chega aqui pelo segundo botao - o de confirmar, dentro do <details> da
    tela. Rodada que nao existe mais (F5 depois de apagar) volta sem erro.
    """
    servico.descartar_simulado(simulado_id)
    return RedirectResponse("/simulado?descartado=1", status_code=303)


@app.post("/simulado/compilado")
def simulado_compilado(
    tamanho: int = Form(40),
    materias: list[str] = Form([]),
):
    """Monta o compilado pelos pesos do edital e vai para a primeira questao.

    Sem materia marcada, valem todas as do quadro - e o que "a prova" quer
    dizer. Tamanho fora da lista cai no primeiro dela.
    """
    if tamanho not in servico.compilado.TAMANHOS:
        tamanho = servico.compilado.TAMANHOS[0]
    montado = servico.compilado.criar_simulado_compilado(tamanho, materias or None)
    if montado is None:
        return RedirectResponse("/simulado", status_code=303)
    return RedirectResponse(f"/simulado/{montado[0].id}", status_code=303)


@app.post("/simulado/novo")
def simulado_novo(
    materia: str = Form(""),
    quantidade: str = Form(""),
    modo: str = Form(""),
):
    """Monta a rodada e manda para a primeira questao.

    `modo` "real" e o Simulado real (PRF-55): so questao real, e quando elas
    acabam repete as que eu acertei, as de mais tempo primeiro.

    O Simulado da PRF (PRF-53): 60 questoes se eu nao mudar; as reais que eu
    errei primeiro, depois as que nunca fiz (Cebraspe antes das outras
    bancas), e o Certo/Errado da IA onde as reais acabaram. Sem materia, as
    do edital, na proporcao da prova (`servico.simulado_avulso`)."""
    padrao = servico.simulado_avulso.QUANTIDADE_PADRAO
    quantas = converter_valor(quantidade)
    quantas = (int(quantas) if quantas and 1 <= quantas <= servico.simulado_avulso.QUANTIDADE_MAXIMA
               else padrao)

    modo = (servico.simulado_avulso.REAL if modo.strip() == servico.simulado_avulso.REAL
            else servico.simulado_avulso.TREINO)
    novo = servico.simulado_avulso.criar(quantidade=quantas, materia=materia.strip() or None,
                                         modo=modo)
    if novo is None:
        return RedirectResponse("/simulado", status_code=303)
    return RedirectResponse(f"/simulado/{novo.id}", status_code=303)


@app.get("/simulado/{simulado_id}", response_class=HTMLResponse)
def simulado_questao(request: Request, simulado_id: int, ver: int | None = None):
    """A proxima questao sem resposta, ou o resultado quando acabou.

    `ver` e a questao que acabei de responder: no treino a tela volta com ela
    corrigida e o "Proxima" (decisao 142). Na rodada que mede, nao - la o
    resultado so aparece no fim, e o `ver` e ignorado.
    """
    simulado = servico.buscar_simulado(simulado_id)
    if simulado is None:
        return RedirectResponse("/simulado", status_code=303)

    resumo = servico.resumo_do_simulado(simulado_id)
    de_ia = bool((simulado.filtros or {}).get("geradas"))

    if ver is not None and servico.corrige_na_hora(simulado):
        respondida = servico.questao_respondida(simulado_id, ver)
        if respondida is not None:
            return _questao_corrigida(request, simulado, resumo, de_ia, *respondida)

    atual = servico.questao_atual(simulado_id)

    if atual is None:
        # Rodada de questao gerada tem o acerto medido pelo outro lado: o
        # `desempenho` comum nao enxerga a tabela das geradas, e devolveria
        # uma tabela vazia no lugar do resultado.
        da_rodada = (
            servico.desempenho_das_geradas(simulado_id) if de_ia
            else servico.desempenho(simulado_id)
        )
        revisao = servico.revisao_do_simulado(simulado_id)
        # A nota liquida das reais de C/E por materia e por bloco, com o
        # minimo do edital (PRF-92, P-15 e P-19): a mesma conta do topo.
        notas_por_materia = ([] if de_ia
                             else servico.metricas.notas_da_rodada_por_materia(simulado_id))
        return templates.TemplateResponse(
            request=request,
            name="relatorio.html",
            context={
                "simulado": simulado,
                "resumo": resumo,
                "de_ia": de_ia,
                "desempenho_da_rodada": da_rodada,
                "notas_por_materia": notas_por_materia,
                "notas_por_bloco": servico.aprovados.notas_por_bloco(notas_por_materia),
                # A materia com menos itens que o minimo sai com "amostra
                # pequena" (PRF-123): o numero fica, a conclusao nao.
                "minimo_da_materia": amostra.carregar().do_nivel("materia"),
                # O Simulado do que ja estudei (PRF-123): 1a vez x ja feitas e
                # o historico de cada ja feita.
                "estudado": (servico.simulado_do_estudado.resultado(simulado)
                             if servico.simulado_do_estudado.do_estudado(simulado) else None),
                # A Revisao do simulado (PRF-31): o placar por grupo e a
                # trilha; cada questao, com o painel, na tela da revisao.
                "revisao": revisao,
                "grupos": GRUPOS_DA_REVISAO,
                # Quanto do estoque de geradas dos nos eu ja fiz, e o pedido
                # de mais quando esta acabando (decisao 142).
                "estoque": servico.geradas.estoque_da_rodada(simulado) if de_ia else [],
                # A rodada do botao "IA" (PRF-48): o Certo/Errado que resta, e
                # o comando de gerar mais.
                "ia_certo_errado": servico.geradas.ia_da_rodada(simulado) if de_ia else None,
                # O "so havia N" e o acerto por nivel (decisao 151): as contas
                # sao do servico; o template so desenha.
                "falta": servico.geradas.falta_da_rodada(simulado) if de_ia else None,
                "acerto_por_nivel": (servico.metricas.acerto_das_geradas_por_nivel(simulado_id)
                                     if de_ia else []),
                # As que eu ja tinha feito antes: revisao, ao lado do nivel.
                "revisao_da_rodada": (servico.metricas.revisao_da_rodada(simulado_id)
                                      if de_ia else (0, 0)),
                # O Simulado da semana com geradas onde falta real (PMSC-25):
                # o resultado geral sao as reais e as geradas lado a lado.
                "placar_separado": (servico.metricas.placar_separado(simulado_id)
                                    if (simulado.filtros or {}).get("geradas_na_rodada")
                                    else None),
            },
        )

    resposta, questao = atual
    # A rodada que mistura real e gerada (o Simulado PMSC, decisao PMSC-9):
    # quem diz se ESTA questao e gerada e a linha da resposta, e nao a rodada.
    gerada_aqui = de_ia or bool(resposta.gerada)
    return templates.TemplateResponse(
        request=request,
        name="questao.html",
        context={
            "simulado": simulado,
            "resposta": resposta,
            "questao": questao,
            "resumo": resumo,
            "de_ia": gerada_aqui,
            "na_hora": servico.corrige_na_hora(simulado),
            "andamento": servico.metricas.andamento_da_rodada(simulado.id),
            "falta": servico.geradas.falta_da_rodada(simulado) if de_ia else None,
            # O selo precisa dos dois: em que questao real ela se baseia, e
            # onde eu leio o artigo que ela diz estar cobrando.
            "origem": servico.geradas.origem_de(questao) if gerada_aqui else None,
            "lei": (leis.do_assunto(questao.materia, questao.assunto)
                    if gerada_aqui else None),
            "lacunas_perdidas": _lacunas_perdidas(resposta, questao),
            # O item de Certo/Errado ganha o "Deixar em branco" (PRF-28).
            "de_certo_errado": e_certo_errado(questao.alternativas),
            "em_branco": EM_BRANCO,
        },
    )


#: Os grupos da Revisao do simulado (PRF-31), na ordem do servico: o nome e
#: o sinal de cada um na tela.
GRUPOS_DA_REVISAO = {
    "errei": ("Errei", "✗"), "chutei": ("Chutei", "🎲"),
    "branco": ("Em branco", "○"), "acertei": ("Acertei", "✓"),
}


@app.get("/simulado/{simulado_id}/revisao", response_class=HTMLResponse)
def revisao_do_simulado(request: Request, simulado_id: int, q: int | None = None):
    """A Revisao do simulado (PRF-31): depois da ultima questao, uma por vez,
    na ordem errei, chutei, em branco, acertei - cada uma com o painel da
    explicacao aberto, e a errada com o "por que errei" e o caderno.

    So com a rodada acabada: na que mede, ver a correcao no meio entregaria o
    gabarito das que faltam."""
    simulado = servico.buscar_simulado(simulado_id)
    if simulado is None:
        return RedirectResponse("/simulado", status_code=303)
    revisao = servico.revisao_do_simulado(simulado_id)
    if servico.questao_atual(simulado_id) is not None or not revisao.itens:
        return RedirectResponse(f"/simulado/{simulado_id}", status_code=303)

    posicao = revisao.posicao(q)
    item = revisao.itens[posicao - 1]
    respondida = servico.questao_respondida(simulado_id, item.questao_id)
    questao = respondida[1] if respondida else None
    # A gerada tem o mesmo painel, com o que a IA escreveu (PRF-48).
    painel = (None if questao is None
              else servico.explicacoes.painel_da_gerada(questao) if item.gerada
              else servico.explicacoes.painel(questao))
    chave = f"{item.prova_url}#{item.numero}"
    return templates.TemplateResponse(
        request=request,
        name="revisao.html",
        context={
            "simulado": simulado,
            "revisao": revisao,
            "item": item,
            "posicao": posicao,
            "total": len(revisao.itens),
            "painel": painel,
            # O "Me explique de outro jeito" (PRF-98, O-14): so o pedido.
            "pedido_ao_professor": (servico.professor.pedido(
                questao, respondida[0].escolhida, painel) if respondida and painel else None),
            "macetes": [] if item.gerada else _macetes_por_questao().get(chave, []),
            "grupos": GRUPOS_DA_REVISAO,
            "volta": f"/simulado/{simulado_id}/revisao?q={posicao}",
            "de_certo_errado": e_certo_errado(item.alternativas),
            # A conferencia pelo uso (PRF-95, O-16): a real com o "assunto
            # certo?", a gerada com o "conferi na lei".
            "questao": questao,
            "assunto_da_real": (servico.conferencia_pelo_uso.assunto_da_real(questao)
                                if questao is not None and not item.gerada else None),
        },
    )


def _lacunas_perdidas(resposta, questao) -> int:
    """Quantas lacunas a leitura do caderno nao mostra (decisao 165). A gerada
    nao vem de caderno: o texto dela e o que a IA escreveu."""
    if resposta.gerada:
        return 0
    return leitor_de_questoes.lacunas_perdidas(questao.enunciado, questao.alternativas,
                                               getattr(questao, "texto_base", None))


def _questao_corrigida(request: Request, simulado, resumo: dict, de_ia: bool,
                       resposta, questao):
    """A mesma tela da questao, agora com a letra gravada: o verde, o
    vermelho, a explicacao e os macetes que o relatorio do fim ja mostra, e o
    "Proxima". A letra nao muda mais - o servico recusa a segunda."""
    gerada = bool(resposta.gerada)
    chave = f"{getattr(questao, 'prova_url', None)}#{getattr(questao, 'numero', None)}"
    if gerada:
        referencia = "questão criada por IA"
    else:
        referencia = f"{questao.banca} {questao.ano}, questão {questao.numero}"
    painel = (servico.explicacoes.painel_da_gerada(questao) if gerada
              else servico.explicacoes.painel(questao))
    return templates.TemplateResponse(
        request=request,
        name="questao.html",
        context={
            "simulado": simulado,
            "resposta": resposta,
            "questao": questao,
            "resumo": resumo,
            "de_ia": de_ia,
            "na_hora": True,
            "corrigida": True,
            "andamento": servico.metricas.andamento_da_rodada(simulado.id),
            "ainda_falta": servico.questao_atual(simulado.id) is not None,
            "origem": servico.geradas.origem_de(questao) if gerada else None,
            "lei": (leis.do_assunto(questao.materia, questao.assunto) if gerada
                    else leis.da_materia(questao.materia)),
            # O painel depois da resposta (PRF-31), aberto no acerto e no erro;
            # a gerada no mesmo desenho, com o que a IA escreveu (PRF-48).
            "painel": painel,
            # O "Me explique de outro jeito" (PRF-98, O-14): so o pedido.
            "pedido_ao_professor": servico.professor.pedido(questao, resposta.escolhida, painel),
            "macetes": [] if gerada else _macetes_por_questao().get(chave, []),
            # A lei que mudou depois da prova (decisao 171): so depois da
            # resposta, como o gabarito (decisao 148). A questao de outra banca
            # so aparece aqui - a ficha e os Macetes mostram so a FEPESE.
            "mudancas": [] if gerada else leis.mudancas_da_questao(
                questao.ano, questao.materia,
                " ".join([questao.enunciado or ""] + list((questao.alternativas or {}).values())),
                questao.prova_url),
            "lacunas_perdidas": _lacunas_perdidas(resposta, questao),
            # O caderno de erros ja abre com o que a tela sabe: errar e anotar
            # na mesma hora, sem digitar de novo - com o no da questao (U21).
            "anotar_erro": link_de_anotar_erro_da_questao(
                simulado.id, questao.materia, questao.assunto, referencia,
                servico.erros.motivo_do_erro(resposta), servico.no_da_questao(questao, gerada),
                questao.id),
            # Os botoes do "por que errei" (decisao 174): o marcado e o meu,
            # ou "Chutei" pelo "vou no chute".
            "motivo_do_erro": servico.erros.motivo_do_erro(resposta),
            # O em branco nao e erro, e o chute errado fica fora do caderno de
            # erros (PRF-28): a tela nao oferece o motivo nem o "Anotar".
            "deixou_em_branco": resposta.escolhida == EM_BRANCO,
            "erro_para_o_caderno": resposta.acertou is False and not resposta.chutou,
            # A conferencia pelo uso (PRF-95, O-16): o "assunto certo?" da real.
            "assunto_da_real": (None if gerada
                                else servico.conferencia_pelo_uso.assunto_da_real(questao)),
        },
    )


def _macetes_por_questao() -> dict[str, list]:
    """{"<caderno>#<numero>": [macete, ...]} dos macetes que podem aparecer.

    A mesma regra dos cartoes: macete sem fonte ou sem procedencia nao sai.
    """
    por_questao: dict[str, list] = {}
    for m in servico.manual.carregar_macetes():
        if not servico.cartoes._macete_aparece(m):
            continue
        for q in m.get("questoes") or []:
            chave = f"{q.get('prova_url')}#{q.get('numero')}"
            por_questao.setdefault(chave, []).append(
                {**m, "origem": origem.IA,
                 "de_outra_banca": servico.cartoes.de_outra_banca(m)})
    return por_questao


@app.post("/simulado/{simulado_id}/encerrar")
def simulado_encerrar(simulado_id: int):
    """O "Encerrar aqui" da rodada de treino (decisao 185): as respondidas
    ficam, as outras voltam ao estoque, e a tela vai para o resultado delas."""
    try:
        servico.encerrar(simulado_id)
    except servico.EncerrarRecusado as recusa:
        return HTMLResponse(f"<p>Não encerrei: {escape(str(recusa))}</p>", status_code=400)
    return RedirectResponse(f"/simulado/{simulado_id}", status_code=303)


@app.post("/simulado/{simulado_id}/motivo")
def simulado_motivo(
    simulado_id: int,
    questao_id: int = Form(...),
    motivo: str = Form(""),
    volta: str = Form(""),
):
    """Um dos cinco botoes do "por que errei" (decisao 174): grava o motivo na
    resposta errada e volta para onde eu estava - a correcao da questao ou o
    relatorio. Clicar em outro troca; nao muda acerto nenhum."""
    try:
        servico.marcar_motivo(simulado_id, questao_id, motivo)
    except servico.MotivoRecusado as recusa:
        return HTMLResponse(f"<p>Não gravei: {escape(str(recusa))}</p>", status_code=400)
    return RedirectResponse(
        _volta_interna(volta or f"/simulado/{simulado_id}?ver={questao_id}"), status_code=303)


@app.post("/simulado/{simulado_id}/responder")
def simulado_responder(
    simulado_id: int,
    questao_id: int = Form(...),
    letra: str = Form(...),
    chutei: str = Form(""),
    confianca: str = Form(""),
):
    """Grava a resposta e volta para a mesma URL.

    O redirecionamento 303 e o que impede o F5 de responder de novo - alem da
    trava no servico, que ignora questao ja respondida. No treino a volta leva
    o `ver`, e a tela mostra a correcao antes da proxima (decisao 142).
    """
    servico.responder(simulado_id, questao_id, letra, chutou=bool(chutei),
                      confianca=confianca or None)
    simulado = servico.buscar_simulado(simulado_id)
    if simulado is not None and servico.corrige_na_hora(simulado):
        return RedirectResponse(f"/simulado/{simulado_id}?ver={questao_id}",
                                status_code=303)
    return RedirectResponse(f"/simulado/{simulado_id}", status_code=303)


# --- questoes geradas pela IA (etapa 15) ------------------------------------
#
# Tela propria para GERAR, e a mesma tela de sempre para RESPONDER. Duas
# coisas diferentes: escrever questao de treino nao e o mesmo que treinar, mas
# uma segunda tela de responder questao seria so uma copia pior da primeira.

# O que cada recado de volta quer dizer. Vem pela URL porque o caminho passa
# por um redirecionamento - e sem isso o F5 mandaria gerar de novo.
RECADOS_DAS_GERADAS = {
    "sem_chave": (
        "Falta a chave da Anthropic. Ponha RADAR_ANTHROPIC_KEY no .env e "
        "recarregue - o passo a passo está em COMO_LIGAR_A_IA.txt."
    ),
    "sem_base": (
        "Não há questão real do meu cargo para variar nesta matéria."
    ),
    "nada": (
        "A IA não devolveu nenhuma questão aproveitável desta vez. Nada foi "
        "guardado; se houve chamada, ela foi cobrada do mesmo jeito."
    ),
    "errada": (
        "Marcada como errada. Ela saiu do sorteio para sempre, e as respostas "
        "dela saíram da conta do meu acerto."
    ),
    "nao_achei": "Não achei essa questão gerada: nada foi marcado.",
    "nada_no_no": (
        "Não há questão gerada para treinar neste conteúdo. Escolha outro, ou "
        "gere pelo nó na ficha do tema."
    ),
}


@app.get("/geradas", response_class=HTMLResponse)
def geradas(
    request: Request,
    materia: str = "",
    assunto: str = "",
    subassunto: str = "",
    quantas: int = 5,
    modo: str = "",
    recado: str = "",
    treinar: str = "",
    nivel: str = niveis.MISTURADA,
    nos_da_falta: list[str] = Query([], alias="no"),
    pedidas: int = 0,
):
    """A tela de gerar questao, com o custo antes do botao.

    `treinar` e o no ja escolhido no "Treinar com as que ja tenho" - e por
    onde a ficha do tema manda treinar so as geradas dela.

    O filtro hierarquico e o MESMO do terminal (Etapa 5): o escopo sai do
    `radar.conteudos`, e nome que a arvore nao tem vira recado na tela, sem
    gerar nada - a §7 proibe gerar de outra coisa.
    """
    from radar import conteudos as arvore
    from radar import gerador

    escolhida = materia.strip() or None
    quantas = quantas if 1 <= quantas <= 30 else 5
    nivel = nivel if nivel in niveis.OPCOES else niveis.MISTURADA

    escopo = erro_do_escopo = None
    try:
        escopo = arvore.resolver_escopo(
            servico.conteudos.caminhos(), escolhida,
            assunto.strip() or None, subassunto.strip() or None,
        )
    except arvore.EscopoInvalido as erro:
        erro_do_escopo = str(erro)

    try:
        plano = servico.geradas.preparar(
            escolhida, quantas, escopo=escopo,
            modo=modo.strip() or None, nivel=nivel,
        )
    except (arvore.EscopoInvalido, ValueError) as erro:
        erro_do_escopo = erro_do_escopo or str(erro)
        plano = servico.geradas.preparar(escolhida, quantas, nivel=nivel)

    # Os 3 passos sem API do topo (decisao 151): o comando sai da mesma
    # `comando_de_gerar`, com o no escolhido - so a materia e o simulado - e
    # o nivel do seletor. Sem materia, ou com escopo que nao existe, nada.
    comando_do_topo = None
    if escolhida and not erro_do_escopo:
        no = escopo.no if escopo is not None else escolhida
        comando_do_topo = fichas_puras.comando_de_gerar(no, quantas, nivel)

    # O treino que pediu um nivel e nao achou nenhuma (decisao 151): o aviso,
    # com os 3 passos daquele nivel, no lugar da rodada.
    falta = None
    if recado == "sem_do_nivel" and nivel in niveis.NIVEIS:
        falta = fichas_puras.FaltaDeGeradas(nivel=nivel, pedidas=max(pedidas, 1),
                                            havia=0, nos=tuple(n for n in nos_da_falta if n))

    real = {d.materia: d for d in servico.desempenho()}
    # Nas geradas, a 1a vez de cada uma (decisao 152), com a revisao ao lado.
    gerado = dict(servico.metricas.treino_ia_por_materia())

    return templates.TemplateResponse(
        request=request,
        name="geradas.html",
        context={
            "plano": plano,
            "assunto": assunto,
            "subassunto": subassunto,
            "modo": modo,
            "erro_do_escopo": erro_do_escopo,
            # Os assuntos e subassuntos da materia escolhida, para o seletor
            # nao oferecer nome que nao existe.
            "assuntos": _filhos_na_tela(escolhida),
            "subassuntos": _filhos_na_tela(escolhida, assunto.strip() or None),
            "materias": servico.geradas.materias_para_gerar(),
            "para_treinar": servico.geradas.conteudos_para_treinar(),
            # Os nos das faixas do cronograma (dias passados e os proximos 7),
            # os com zero gerada tambem, com os 3 passos (R6).
            "nos_do_cronograma": servico.geradas.nos_do_cronograma(),
            "treinar": treinar.strip(),
            "resumo": servico.geradas.contar(),
            # A qualidade das geradas (PRF-94, O-06): o indice de chute e os
            # defeitos marcados.
            "indices": servico.qualidade_das_geradas.indices(),
            "defeitos": servico.qualidade_das_geradas.rejeitadas(),
            "motivos_da_rejeicao": servico.qualidade_das_geradas.MOTIVOS_DA_REJEICAO,
            "materia": escolhida,
            "quantas": quantas,
            "nivel": nivel,
            "comando_do_topo": comando_do_topo,
            "falta": falta,
            "cambio": config.CAMBIO_DE_REFERENCIA,
            "modelo": gerador.MODELO,
            "recado": RECADOS_DAS_GERADAS.get(recado),
            "desempenho_real": real,
            "desempenho_gerado": gerado,
            # A uniao das duas, para a tabela ter uma linha por materia mesmo
            # quando so um dos lados tem numero.
            "materias_com_acerto": sorted(set(real) | set(gerado)),
        },
    )


@app.post("/geradas/gerar")
def geradas_gerar(materia: str = Form(""), quantas: str = Form("5"),
                  nivel: str = Form(niveis.MISTURADA)):
    """Gera de verdade - isto GASTA - e cai direto na rodada com as novas.

    A rodada leva so o que acabou de nascer, e nao o acervo de geradas
    inteiro: eu cliquei para treinar estas, e nao para rever as de ontem.
    """
    pedidas = converter_valor(quantas)
    pedidas = int(pedidas) if pedidas and 1 <= pedidas <= 30 else 5
    escolhida = materia.strip() or None

    nivel = nivel if nivel in niveis.OPCOES else niveis.MISTURADA
    resultado = servico.geradas.gerar(materia=escolhida, quantas=pedidas, nivel=nivel)

    if resultado.get("erro"):
        return RedirectResponse(
            f"/geradas?recado={resultado['erro'].replace(' ', '_')}",
            status_code=303,
        )

    novas = resultado.get("impressoes") or []
    rodada = servico.geradas.criar_simulado(
        quantidade=len(novas), impressoes=novas
    ) if novas else None

    if rodada is None:
        return RedirectResponse("/geradas?recado=nada", status_code=303)
    return RedirectResponse(f"/simulado/{rodada.id}", status_code=303)


@app.post("/geradas/treinar")
def geradas_treinar(
    materia: str = Form(""), conteudo: str = Form(""), quantidade: str = Form("5"),
    data: str = Form(""), bloco: str = Form(""), indice: str = Form(""),
    titulo: str = Form(""), conteudos: list[str] = Form([]),
    nivel: str = Form(niveis.MISTURADA), so_certo_errado: str = Form(""),
):
    """Uma rodada com o que ja foi gerado antes. Nao gasta nada.

    `so_certo_errado` e o botao "IA" da faixa (PRF-48): so o Certo/Errado do
    Cebraspe, e so o que eu nunca fiz. Sem nenhum, volta para a faixa, que ja
    diz que acabou e da o comando de gerar mais.

    `conteudo` e o no da arvore - materia, assunto ou subassunto - e pega
    tudo que esta abaixo dele; `materia` continua valendo para quem ja
    mandava so ela. `conteudos` (repetido) sao varios nos misturados: o
    "Treinar geral" da faixa. Vinda do botao de uma faixa da Hoje, a rodada
    guarda a faixa (data, bloco, indice e titulo), para a faixa avisar que
    estas ja contam no "Fiz hoje".
    """
    quantas = converter_valor(quantidade)
    quantas = int(quantas) if quantas and 1 <= quantas <= 30 else 5

    da_faixa = None
    try:
        dia = date.fromisoformat(data) if data else None
    except ValueError:
        dia = None
    if dia and bloco and titulo and indice.strip().isdigit():
        # A mesma identidade do `composicao.identidade_da_faixa`.
        da_faixa = {"data": dia.isoformat(), "bloco": bloco,
                    "indice": int(indice), "titulo": titulo}

    nivel = nivel if nivel in niveis.OPCOES else niveis.MISTURADA
    nos = [c.strip() for c in conteudos if c.strip()]
    do_botao_ia = bool(so_certo_errado)
    rodada = servico.geradas.criar_simulado(
        quantidade=quantas, materia=materia.strip() or None,
        conteudo=conteudo.strip() or None, da_faixa=da_faixa,
        conteudos=nos or None, nivel=nivel,
        so_certo_errado=do_botao_ia, sem_repetir=do_botao_ia,
    )
    if rodada is None:
        if do_botao_ia:
            return RedirectResponse(f"/hoje?data={dia.isoformat()}" if dia else "/hoje",
                                    status_code=303)
        if nivel in niveis.NIVEIS:
            # Nenhuma daquele nivel: nunca completa com outro (decisao 151).
            nos = nos or [n for n in (conteudo.strip(), materia.strip()) if n][:1]
            consulta = urlencode([("recado", "sem_do_nivel"), ("nivel", nivel),
                                  ("pedidas", quantas), *[("no", n) for n in nos]])
            return RedirectResponse(f"/geradas?{consulta}#treinar", status_code=303)
        return RedirectResponse("/geradas?recado=nada_no_no", status_code=303)
    return RedirectResponse(f"/simulado/{rodada.id}", status_code=303)


@app.post("/fepese/treinar")
def fepese_treinar(
    conteudos: list[str] = Form([]), quantidade: str = Form("10"),
    data: str = Form(""), bloco: str = Form(""), indice: str = Form(""),
    titulo: str = Form(""), so_certo_errado: str = Form(""),
):
    """O "Gerar questao real" da faixa (decisao 167): as questoes reais da
    FEPESE do tema, sem as que a rodada que mede ainda vai usar e sem as que
    eu ja fiz (PRF-48). Com `so_certo_errado`, o botao "Certo ou Errado": so
    os itens de Certo/Errado, para responder (antes, uma lista com o gabarito)."""
    quantas = converter_valor(quantidade)
    quantas = int(quantas) if quantas and 1 <= quantas <= 30 else 10
    try:
        dia = date.fromisoformat(data) if data else None
    except ValueError:
        dia = None
    da_faixa = None
    if dia and bloco and titulo and indice.strip().isdigit():
        da_faixa = {"data": dia.isoformat(), "bloco": bloco,
                    "indice": int(indice), "titulo": titulo}
    nos = [c.strip() for c in conteudos if c.strip()]
    rodada = servico.reais_do_tema.criar_rodada(
        nos, quantas, dia or servico.cronograma.hoje_local(), da_faixa,
        so_certo_errado=bool(so_certo_errado))
    if rodada is None:
        destino = f"/hoje?data={dia.isoformat()}" if dia else "/hoje"
        return RedirectResponse(destino, status_code=303)
    return RedirectResponse(f"/simulado/{rodada.id}", status_code=303)


@app.post("/outras-bancas/treinar")
def outras_bancas_treinar(
    conteudos: list[str] = Form([]), quantidade: str = Form("10"),
    data: str = Form(""), bloco: str = Form(""), indice: str = Form(""),
    titulo: str = Form(""),
):
    """Uma rodada com questoes reais de outras bancas dos nos da faixa
    (decisao 166). Mede o meu acerto no no; nunca o que a FEPESE cobra."""
    quantas = converter_valor(quantidade)
    quantas = int(quantas) if quantas and 1 <= quantas <= 30 else 10

    da_faixa = None
    try:
        dia = date.fromisoformat(data) if data else None
    except ValueError:
        dia = None
    if dia and bloco and titulo and indice.strip().isdigit():
        # A mesma identidade do `composicao.identidade_da_faixa`.
        da_faixa = {"data": dia.isoformat(), "bloco": bloco,
                    "indice": int(indice), "titulo": titulo}

    nos = [c.strip() for c in conteudos if c.strip()]
    rodada = servico.outras_bancas.criar_rodada(nos, quantas, da_faixa)
    if rodada is None:
        destino = f"/hoje?data={dia.isoformat()}" if dia else "/hoje"
        return RedirectResponse(destino, status_code=303)
    return RedirectResponse(f"/simulado/{rodada.id}", status_code=303)


@app.post("/geradas/{questao_id}/desfazer")
def geradas_desfazer(questao_id: int):
    """Devolve ao sorteio a gerada rejeitada por engano (PRF-94, O-06)."""
    servico.geradas.desfazer_rejeicao(questao_id)
    return RedirectResponse("/geradas#defeitos", status_code=303)


@app.post("/geradas/{questao_id}/errada")
def geradas_errada(questao_id: int, voltar: str = Form("/geradas"), motivo: str = Form("")):
    """Um clique: a questao sai do sorteio para sempre.

    Volta para onde eu estava. No meio de uma rodada isso e a proxima questao,
    porque as respostas da rejeitada saem junto - e a rodada anda.
    """
    if not servico.geradas.rejeitar(questao_id, motivo=motivo or None):
        # PRF-96 (P-59): a questao que nao existe nao responde "Marcada como errada".
        return RedirectResponse("/geradas?recado=nao_achei", status_code=303)
    # So caminho deste site: "//outro.site" comeca com barra (PRF-92, P-55).
    destino = _volta_interna(voltar)
    if destino != voltar:
        # O recusado (outro site, ou nem caminho) volta para a lista.
        destino = "/geradas"
    if destino == "/geradas":
        destino = "/geradas?recado=errada"
    return RedirectResponse(destino, status_code=303)


@app.post("/geradas/{questao_id}/conferi-na-lei")
def geradas_conferi_na_lei(questao_id: int, voltar: str = Form("/geradas")):
    """O "conferi na lei" da gerada corrigida (PRF-95, O-16): eu li o artigo e
    o gabarito bate. Ela continua so treinando (regra 1)."""
    servico.conferencia_pelo_uso.conferir_gerada(questao_id)
    return RedirectResponse(_volta_interna(voltar), status_code=303)


@app.post("/conferencia-pelo-uso/assunto")
def conferir_assunto_pelo_uso(chave: str = Form(...), confere: str = Form(""),
                              voltar: str = Form("/")):
    """O "o assunto esta certo?" da questao real corrigida (PRF-95, O-16):
    "sim" confirma a classificacao; "nao" a deixa pendente, com o motivo."""
    try:
        servico.conferencia_pelo_uso.responder_assunto(chave, confere == "sim")
    except servico.classificacoes.ClassificacaoInvalida as erro:
        return HTMLResponse(f"<p>Não gravei: {escape(str(erro))}</p>", status_code=400)
    return RedirectResponse(_volta_interna(voltar), status_code=303)


# --- previsao de abertura (fase 6) ------------------------------------------

@app.get("/")
def inicio():
    """A home e a tela Hoje (navegacao nova, etapa 2 da PRF-58)."""
    return RedirectResponse("/hoje", status_code=303)


@app.get("/foco", response_class=HTMLResponse)
def meu_foco(request: Request):
    """O antigo Meu foco: o alvo, o que estudar agora, o que revisar.

    Saiu do menu (etapa 2 da PRF-58) e saiu da raiz, que abre o Hoje; o
    endereco continua, para quem o tiver guardado.

    Tres blocos cheios em vez dos cinco da especificacao: com pouco treino, a
    evolucao e as novidades nasceriam vazias, e bloco vazio do tamanho de um
    cheio e ruido. O detalhe do edital contra as provas foi para Analises.
    """
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={
            "h": servico.inicio.montar(),
            "hoje": date.today(),
            # O cartao "Hoje no cronograma": so aparece em dia do ciclo.
            "cronograma_hoje": servico.cronograma.tela_do_dia(),
            "questoes_do_treino": foco_do_alvo.QUESTOES_DO_TREINO,
        },
    )


# --- a aba TAF (a preparacao fisica) ----------------------------------------
# Os pontos sao do `radar.taf` e os registros do `servico.preparacao_fisica`;
# aqui so se le o formulario e se escolhe o que desenhar.

RECADOS_DO_TAF = {
    "situacao": "Situação gravada.",
    "teste": "Teste gravado.",
    "treino": "Treino gravado.",
    "apagado": "Apagado.",
    "nada_apagado": "Não achei esse registro: nada foi apagado.",
}


def _numero(texto: str | None) -> float | None:
    """'12,45' ou '12.45' -> 12.45; vazio -> None. Torto vira ValueError."""
    if texto is None or not str(texto).strip():
        return None
    return float(str(texto).strip().replace(",", "."))


def _minutos(texto: str | None) -> float | None:
    """'20:30' (como o relogio mostra) ou '20,5' -> 20.5; vazio -> None."""
    if texto is None or not str(texto).strip():
        return None
    texto = str(texto).strip()
    if ":" in texto:
        partes = [int(p) for p in texto.split(":")]
        if len(partes) == 3:                       # h:mm:ss
            return partes[0] * 60 + partes[1] + partes[2] / 60
        return partes[0] + partes[1] / 60          # mm:ss
    return _numero(texto)


def _data_ou_none(texto: str | None) -> date | None:
    return date.fromisoformat(texto) if texto and texto.strip() else None


def _pagina_do_taf(request: Request, calculo: dict | None = None,
                   recado: str = "", erro: str | None = None, status: int = 200):
    from radar import taf

    pf = servico.preparacao_fisica
    regras = taf.carregar()
    dia = servico.cronograma.hoje_local()
    testes = taf.testes(regras)
    ultimos = pf.ultimos_resultados(regras)
    meta = float((regras.get("plano") or {}).get("meta_de_pontos", 5))
    # A minha meta de cada teste em resultado: "12 barras" (o plano.metas).
    metas = taf.metas(regras) if regras else {}
    corridas = [(pontos, distancia, taf.ritmo_por_km(distancia), taf.tempo_por_volta(distancia))
                for distancia, pontos in next(
                    (t.faixas for t in testes if t.chave == "corrida"), [])]
    evolucao = pf.evolucao(regras) if regras else {}
    graficos = [(t, pf.grafico(evolucao.get(t.chave, []), t, metas.get(t.chave)))
                for t in testes]
    return templates.TemplateResponse(
        request=request,
        name="taf.html",
        context={
            "regras": regras,
            "arquivo": taf.caminho(),
            "testes": testes,
            "dados": pf.ler(),
            "fase": pf.fase_atual(dia, regras),
            "treino": pf.treino_do_dia(dia, regras) if regras else None,
            "contagem": pf.contagem_do_taf(dia, regras),
            "avisos": pf.avisos(dia),
            "carga": pf.carga_semanal(dia),
            "historico": pf.historico(regras),
            "graficos": graficos,
            "ultimos": ultimos,
            "agora": taf.avaliar(ultimos, regras) if ultimos else None,
            "calculo": calculo,
            "meta": meta,
            "metas": metas,
            "corridas": corridas,
            "hoje": dia,
            "recado": RECADOS_DO_TAF.get(recado),
            "erro": erro,
        },
        status_code=status,
    )


@app.get("/taf", response_class=HTMLResponse)
def taf_pagina(request: Request, recado: str = "", barra: str = "",
               shuttle: str = "", impulsao: str = "", abdominal: str = "",
               corrida: str = ""):
    """A aba do TAF. Com valores na URL, a calculadora mostra os pontos sem
    gravar nada (o botao "Calcular" do formulario e um GET)."""
    from radar import taf

    brutos = {"barra": barra, "shuttle": shuttle, "impulsao": impulsao,
              "abdominal": abdominal, "corrida": corrida}
    calculo = None
    if any(v.strip() for v in brutos.values()):
        try:
            valores = {chave: _numero(v) for chave, v in brutos.items()}
        except ValueError:
            return _pagina_do_taf(request, erro="Número inválido na calculadora.", status=400)
        calculo = {"valores": valores,
                   "avaliacao": taf.avaliar({k: v for k, v in valores.items() if v is not None})}
    return _pagina_do_taf(request, calculo=calculo, recado=recado)


@app.get("/preparacao-fisica")
def preparacao_fisica_antiga(request: Request):
    """O primeiro nome da aba (PRF-59). Leva para /taf com o que vier na URL."""
    destino = "/taf" + (f"?{request.url.query}" if request.url.query else "")
    return RedirectResponse(destino, status_code=301)


@app.post("/taf/situacao", response_class=HTMLResponse)
def taf_situacao(request: Request, liberado_em: str = Form(""),
                 restricoes: str = Form(""), data_do_taf: str = Form("")):
    try:
        servico.preparacao_fisica.definir_situacao(
            _data_ou_none(liberado_em), restricoes, _data_ou_none(data_do_taf))
    except ValueError:
        return _pagina_do_taf(request, erro="Data inválida.", status=400)
    return RedirectResponse("/taf?recado=situacao", status_code=303)


@app.post("/taf/teste", response_class=HTMLResponse)
def taf_teste(request: Request, data: str = Form(""), tipo: str = Form("simulado"),
              observacao: str = Form(""), barra: str = Form(""),
              shuttle: str = Form(""), impulsao: str = Form(""),
              abdominal: str = Form(""), corrida: str = Form("")):
    try:
        dia = _data_ou_none(data) or servico.cronograma.hoje_local()
        resultados = {"barra": _numero(barra), "shuttle": _numero(shuttle),
                      "impulsao": _numero(impulsao), "abdominal": _numero(abdominal),
                      "corrida": _numero(corrida)}
        servico.preparacao_fisica.registrar_teste(dia, resultados, tipo, observacao)
    except ValueError as motivo:
        return _pagina_do_taf(request, erro=f"Teste não gravado: {motivo}", status=400)
    return RedirectResponse("/taf?recado=teste", status_code=303)


@app.post("/taf/treino", response_class=HTMLResponse)
def taf_treino(request: Request, data: str = Form(""), o_que: str = Form(""),
               minutos: str = Form(""), esforco: str = Form(""),
               dor: str = Form("0"), observacao: str = Form(""),
               musculacao: str = Form(""), grupo: str = Form(""),
               corrida_km: str = Form(""), corrida_tempo: str = Form(""),
               corrida_fc: str = Form(""),
               barra_series: str = Form(""),
               abdominal_series: str = Form(""), abdominal_1min: str = Form(""),
               impulsao_m: str = Form(""), shuttle_s: str = Form("")):
    """O "Como foi" do treino de hoje: o geral (minutos, esforco, dor) e os
    numeros de cada exercicio. Campo vazio e exercicio que nao fiz."""
    pf = servico.preparacao_fisica
    try:
        dia = _data_ou_none(data) or servico.cronograma.hoje_local()
        itens = {}
        if musculacao or grupo.strip():
            itens["musculacao"] = {"grupo": grupo.strip()}
        km, tempo = _numero(corrida_km), _minutos(corrida_tempo)
        if km is not None or tempo is not None:
            itens["corrida"] = {"distancia_m": round((km or 0) * 1000), "minutos": tempo or 0}
            fc = _numero(corrida_fc)
            if fc is not None:
                itens["corrida"]["fc_media"] = int(fc)
        if pf.ler_series(barra_series):
            itens["barra"] = {"series": pf.ler_series(barra_series)}
        abd = {"series": pf.ler_series(abdominal_series)}
        um_minuto = _numero(abdominal_1min)
        if um_minuto is not None:
            abd["um_minuto"] = int(um_minuto)
        if abd["series"] or "um_minuto" in abd:
            itens["abdominal"] = abd
        if _numero(impulsao_m) is not None:
            itens["impulsao"] = {"melhor_m": _numero(impulsao_m)}
        if _numero(shuttle_s) is not None:
            itens["shuttle"] = {"melhor_s": _numero(shuttle_s)}
        # Sem o total, vale o tempo da corrida (o dia so de corrida).
        total = int(_numero(minutos) or 0) or round((itens.get("corrida") or {}).get("minutos", 0))
        pf.registrar_treino(dia, o_que, total, int(esforco or 0), int(dor or 0),
                            observacao, itens)
    except ValueError as motivo:
        return _pagina_do_taf(request, erro=f"Treino não gravado: {motivo}", status=400)
    return RedirectResponse("/taf?recado=treino", status_code=303)


@app.post("/taf/apagar")
def taf_apagar(qual: str = Form(""), ident: int = Form(0)):
    if qual not in ("testes", "treinos"):
        raise HTTPException(status_code=400, detail="Nada para apagar.")
    # PRF-96 (P-59): o registro que nao existe nao responde "Apagado".
    achou = servico.preparacao_fisica.apagar(qual, ident)
    return RedirectResponse(f"/taf?recado={'apagado' if achou else 'nada_apagado'}",
                            status_code=303)


# --- a aba Redacao (copia PMSC, decisao PMSC-5) -----------------------------

#: O recado da ultima acao da aba Redacao.
RECADOS_DA_REDACAO = {
    "pedido_correcao": "Pedido de correção gravado em data/pedido_ia.json.",
    "pedido_ideias": "Pedido de ideias gravado em data/pedido_ia.json.",
    "ideias": "Ideias novas, escritas pela IA pela API.",
}


def _dia_da_redacao(data: str | None) -> date:
    try:
        return date.fromisoformat(data) if data else servico.cronograma.hoje_local()
    except ValueError:
        return servico.cronograma.hoje_local()


def _pagina_da_redacao(request: Request, data: str | None = None, recado: str = "",
                       erro: str | None = None, form: dict | None = None,
                       status: int = 200):
    from radar import redacao as regras_da_redacao

    dia = _dia_da_redacao(data)
    vez = servico.redacao.tema_da_vez(dia)
    texto = (form or {}).get("texto") or ""
    custo_correcao = servico.redacao.estimar(servico.redacao.TIPO_CORRECAO, texto)[2]
    custo_ideias = servico.redacao.estimar(servico.redacao.TIPO_IDEIAS)[2]
    return templates.TemplateResponse(
        request=request,
        name="redacao.html",
        context={
            "regras": regras_da_redacao.carregar(),
            "arquivo": regras_da_redacao.caminho(),
            "dia": dia,
            "vez": vez,
            "historico": servico.redacao.historico(),
            "evolucao": servico.redacao.evolucao(),
            "ideias": servico.redacao.ultimas_ideias(vez.tema if vez else None),
            # PRF-117: o tema de sabado so abre o "Me dá ideias" depois da correcao.
            "ideias_liberadas": servico.redacao.ideias_liberadas(vez.tema) if vez else False,
            "treino": (regras_da_redacao.carregar().get("treino") or {}),
            "temas_do_plano": servico.redacao.temas_do_plano(dia),
            "tem_api": servico.redacao.tem_api(),
            "custo_correcao": custo_correcao,
            "custo_ideias": custo_ideias,
            "cambio": config.CAMBIO_DE_REFERENCIA,
            "recado": RECADOS_DA_REDACAO.get(recado),
            "passos": (servico.redacao.passos_sem_api()
                       if recado in ("pedido_correcao", "pedido_ideias") else []),
            "erro": erro,
            "form": form or {},
        },
        status_code=status,
    )


@app.get("/redacao", response_class=HTMLResponse)
def redacao(request: Request, data: str | None = None, recado: str = ""):
    """A aba Redacao: as regras, o metodo, o tema da vez, as ideias, a
    correcao e o historico. Todo o texto sai do redacao.yml."""
    return _pagina_da_redacao(request, data, recado)


@app.post("/redacao/ideias", response_class=HTMLResponse)
def redacao_ideias(request: Request, tema: str = Form(""), data: str = Form("")):
    """Com a chave da API, pede as ideias agora; sem ela, grava o pedido."""
    dia = _dia_da_redacao(data)
    tema = tema.strip()
    if not tema:
        return _pagina_da_redacao(request, data, erro="Sem tema para pedir ideias.", status=400)
    try:
        if servico.redacao.tem_api():
            servico.redacao.ideias_pela_api(tema, dia)
            recado = "ideias"
        else:
            servico.redacao.escrever_pedido(servico.redacao.TIPO_IDEIAS, tema, dia)
            recado = "pedido_ideias"
    except ValueError as erro_da_ia:
        return _pagina_da_redacao(request, data, erro=str(erro_da_ia), status=400)
    return RedirectResponse(f"/redacao?data={dia.isoformat()}&recado={recado}", status_code=303)


@app.post("/redacao/corrigir", response_class=HTMLResponse)
def redacao_corrigir(request: Request, texto: str = Form(""), linhas: str = Form(""),
                     tema: str = Form(""), data: str = Form("")):
    """Com a chave da API, corrige agora e abre a correcao; sem ela, grava o
    pedido. O texto digitado nunca se perde: o erro volta com ele no campo."""
    dia = _dia_da_redacao(data)
    form = {"texto": texto, "linhas": linhas, "tema": tema}
    valor = converter_valor(linhas)
    if valor is None or int(valor) != valor:
        return _pagina_da_redacao(request, data, erro="Informe quantas linhas a folha teve.",
                                  form=form, status=400)
    if not tema.strip():
        return _pagina_da_redacao(request, data, erro="Sem tema para corrigir.", form=form,
                                  status=400)
    try:
        if servico.redacao.tem_api():
            registro = servico.redacao.corrigir_pela_api(texto, int(valor), tema.strip(), dia)
            return RedirectResponse(f"/redacao/{registro['id']}", status_code=303)
        servico.redacao.escrever_pedido(servico.redacao.TIPO_CORRECAO, tema.strip(), dia,
                                        texto, int(valor))
    except ValueError as erro_da_ia:
        return _pagina_da_redacao(request, data, erro=str(erro_da_ia), form=form, status=400)
    return RedirectResponse(f"/redacao?data={dia.isoformat()}&recado=pedido_correcao",
                            status_code=303)


@app.get("/redacao/{redacao_id}", response_class=HTMLResponse)
def redacao_corrigida(request: Request, redacao_id: str):
    """Uma redacao corrigida: a nota passo a passo, os criterios, os erros com
    a regra, os 3 pontos e o paragrafo reescrito."""
    registro = servico.redacao.achar(redacao_id)
    if registro is None:
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        request=request, name="redacao_corrigida.html",
        context={"r": registro, "regras": servico.redacao.regras_da_redacao.carregar(),
                 # A redacao-modelo do tema, so aqui, depois da correcao (PMSC-24).
                 "modelo": servico.redacao.modelo_do_tema(registro.get("tema")),
                 # O texto com cada erro numerado no lugar (decisao PMSC-22).
                 "anotado": servico.redacao.regras_da_redacao.texto_anotado(
                     registro.get("texto") or "", registro.get("erros") or []),
                 # A autocorrecao pelo padrao de resposta (PRF-95, O-13): os
                 # quesitos do tema e a minha nota ao lado da da IA.
                 "quesitos_da_autocorrecao": servico.redacao.quesitos_da_autocorrecao(registro),
                 "comparacao": servico.redacao.comparacao(registro),
                 "TIPOS_DE_ERRO": servico.redacao.regras_da_redacao.TIPOS_DE_ERRO},
    )


@app.post("/redacao/{redacao_id}/autocorrecao")
def redacao_autocorrecao(redacao_id: str, conceito: list[str] = Form([]),
                         apresentacao: str = Form("0"), ne: str = Form("")):
    """A minha correcao pelo padrao de resposta (PRF-95, O-13): a mesma conta
    do edital, ao lado da nota da IA e nunca misturada a ela."""
    conceitos = [converter_valor(c) for c in conceito]
    erros = converter_valor(ne)
    da_apresentacao = converter_valor(apresentacao or "0")
    if None in conceitos or erros is None or int(erros) != erros or da_apresentacao is None:
        return HTMLResponse("<p>Não gravei: um conceito para cada quesito, a apresentação "
                            "e o número de erros (inteiro).</p>", status_code=400)
    try:
        conta = servico.redacao.autocorrigir(redacao_id, conceitos, da_apresentacao, int(erros))
    except servico.redacao.regras_da_redacao.RespostaInvalida as erro:
        return HTMLResponse(f"<p>Não gravei: {escape(str(erro))}</p>", status_code=400)
    if conta is None:
        raise HTTPException(status_code=404)
    return RedirectResponse(f"/redacao/{redacao_id}#autocorrecao", status_code=303)


@app.get("/hoje/resumo", response_class=HTMLResponse)
def hoje_resumo(request: Request, data: str = "", bloco: str = "", indice: int = 0):
    """O resumo de UMA faixa da Hoje, montado so quando eu abro (PRF-98,
    auditoria O-12 e P-35). A Hoje desenhava todas as janelas do dia: 118 KB
    de 297 num dia comum, 514 de 607 no sabado. A janela abre aberta (o #id
    no endereco), e o "Fechar" volta para a faixa na Hoje."""
    try:
        dia = date.fromisoformat(data)
    except ValueError:
        raise HTTPException(status_code=404)
    tela = servico.cronograma.tela_do_dia(dia)
    if not (tela.blocos and tela.plano):
        raise HTTPException(status_code=404)
    reserva = servico.composicao.reserva_das_que_medem(tela.data, tela.plano)
    resumos = servico.fichas.resumos_do_dia(
        tela.blocos, tela.data, tela.plano,
        reservados=servico.fichas.codigos_da_reserva(reserva)).so_da_faixa(bloco, indice)
    if not resumos.temas:
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        request=request, name="resumo_da_faixa.html",
        context={"resumos": resumos, "data": tela.data,
                 "volta": f"/hoje?data={tela.data.isoformat()}#faixa-{bloco}-{indice}",
                 # A ultima anotacao de cada tema do resumo (PRF-122).
                 "historicos": servico.notas_da_faixa.historicos(tela.plano),
                 "ultima_do_tema": servico.notas_da_faixa.do_tema_com_o_dia,
                 "sem": (tela.data, bloco, indice)},
    )


@app.get("/hoje", response_class=HTMLResponse)
def hoje(request: Request, data: str | None = None):
    """O dia do cronograma: horario, materia, questoes, e onde marco como foi."""
    return _pagina_de_hoje(request, data)


def _pagina_de_hoje(request: Request, data: str | None, erro: str | None = None,
                    form: dict | None = None, status: int = 200,
                    erro_da_faixa: str | None = None,
                    erro_do_extra: str | None = None,
                    form_do_extra: dict | None = None):
    quando = erro_de_data = None
    if data:
        try:
            quando = date.fromisoformat(data)
        except ValueError:
            erro_de_data = f"Data inválida: {data!r}. Use AAAA-MM-DD; mostrando hoje."
    tela = servico.cronograma.tela_do_dia(quando)
    geradas_das_faixas = (servico.geradas.das_faixas(tela.blocos, tela.plano)
                          if tela.blocos else {})
    # O que uma rodada que mede ainda vai usar (decisao 167): contado uma vez,
    # e nenhum treino com questao real da FEPESE toca nele.
    reserva = (servico.composicao.reserva_das_que_medem(tela.data, tela.plano)
               if tela.blocos and tela.plano else None)
    no_radar = (servico.faixa_no_radar.das_faixas(tela.blocos, tela.data, reserva)
                if tela.blocos else {})
    # O que ja foi respondido no radar por cada faixa, contado uma vez: avisa na
    # faixa e diz quanto falta nela - os botoes "Treinar no radar" trazem so o
    # que falta (decisao 185).
    respondidas_no_radar = (servico.metricas.no_radar_por_faixa(tela.data)
                            if tela.blocos else {})
    estado = servico.cronograma.estado_do_dia(tela.data)
    pedidas = servico.cronograma.pedidas_das_faixas(tela.blocos, tela.feitas,
                                                    respondidas_no_radar)
    return templates.TemplateResponse(
        request=request,
        name="hoje.html",
        status_code=status,
        context={
            "t": tela,
            # A ficha de estudo de cada faixa (Etapa 6B), pelo titulo do tema.
            # So le o data/fichas.json: abrir a tela Hoje continua rapido.
            "fichas_das_faixas": servico.fichas.das_faixas(tela.blocos),
            # O assunto, o subassunto e o elemento de cada faixa, na propria
            # faixa (decisao 71): pela ficha, ou pelos nos do plano.
            "arvore_das_faixas": servico.fichas.arvore_das_faixas(tela.blocos),
            # O no a que o "Anotar erro" liga o erro (U21): so o dado meu,
            # a regra da decisao 81.
            "nos_do_erro": servico.estudo.nos_do_erro_das_faixas(tela.blocos),
            # Caiu ou nao caiu, na propria faixa (R1): a mesma conta da ficha.
            "caiu_das_faixas": servico.fichas.caiu_das_faixas(tela.blocos),
            # O resumo de cada faixa (R2): o tema, ou a lista de varios.
            # A reserva ja contada acima: a frase que cita questao guardada
            # para uma rodada que mede fica escondida (PRF-91, P-22).
            "resumos": (servico.fichas.resumos_do_dia(
                            tela.blocos, tela.data, tela.plano,
                            reservados=servico.fichas.codigos_da_reserva(reserva))
                        if tela.blocos and tela.plano else None),
            # A composicao das faixas que medem (decisao 67) e a do simulado do
            # Qconcursos (decisao 69). So conta quando o dia tem uma delas.
            "composicoes": servico.composicao.das_faixas(tela.blocos, tela.data, tela.plano),
            # O Simulado da semana dos sabados leves (decisao 170): a regra da
            # 69 em duas partes, cada tema primeiro do radar. Treina, nao mede.
            "simulados_da_semana": servico.simulado_da_semana.das_faixas(
                tela.blocos, tela.data, tela.plano),
            # A revisao semanal, o R+7 dos diagnosticos e a comparacao do
            # fechamento (decisao 70). So conta no sabado.
            "do_sabado": servico.sabado.das_faixas(tela.blocos, tela.data, tela.plano),
            # A faixa de Portugues que comeca pelas do radar (decisao 107).
            "no_radar": no_radar,
            # O "Gerar questao real" das outras materias (decisao 167): as reais
            # da FEPESE do tema, sem as reservadas para a rodada que mede.
            "fepese_das_faixas": (servico.reais_do_tema.das_faixas(
                geradas_das_faixas, tela.data, reserva, fora=set(no_radar), pedidas=pedidas)
                if reserva is not None else {}),
            # As geradas de cada faixa de treino (R6): o no, quantas ha e os
            # passos para gerar o que falta.
            "geradas_das_faixas": geradas_das_faixas,
            # As questoes reais de outras bancas dos mesmos nos (decisao 166):
            # so a faixa cujo tema tem alguma ganha a linha.
            "outras_bancas_das_faixas": servico.outras_bancas.das_faixas(
                geradas_das_faixas, pedidas),
            # O botao "IA" (PRF-48): so o Certo/Errado da IA que eu nunca fiz,
            # e o pedido de mais quando faltam. O "Certo ou Errado" real vem
            # no `fepese_das_faixas` (os itens que eu nunca fiz).
            "ia_das_faixas": servico.geradas.ia_das_faixas(geradas_das_faixas),
            # O que ja foi respondido no radar em rodada aberta pela faixa:
            # conta sozinho no "Fiz hoje", e a faixa avisa para nao anotar de novo.
            "respondidas_no_radar": respondidas_no_radar,
            # Quantas o botao de IA traz: o que falta da faixa (decisao 185).
            "pedidas_das_faixas": pedidas,
            # O treino de IA de cada tema, de qualquer dia (decisao 138): o
            # sinal de treino, num numero a parte do acerto.
            "treino_ia_das_faixas": {
                chave: servico.metricas.treino_ia_dos_nos(n.no for n in gf.nos)
                for chave, gf in geradas_das_faixas.items() if gf.nos},
            # O "como foi" de cada faixa (decisao 142), pela chave do check.
            "notas_das_faixas": (servico.notas_da_faixa.do_dia(estado) if tela.blocos else {}),
            # A anotacao do "Como foi o dia", que grava sozinha (PRF-122).
            "anotacao_do_dia": (estado.anotacao_do_dia or "") if estado else "",
            # O que eu escrevi do tema de cada faixa em outro dia ou em outra
            # faixa (PRF-122): o "Última vez" da faixa.
            "ultima_vez_das_faixas": (servico.notas_da_faixa.historico_das_faixas(
                tela.blocos, tela.data, servico.notas_da_faixa.historicos(tela.plano))
                if tela.blocos else {}),
            "ENTENDI": servico.notas_da_faixa.ENTENDI,
            "erro": erro,
            "erro_de_data": erro_de_data,
            "form": form,
            "erro_da_faixa": erro_da_faixa,
            "erro_do_extra": erro_do_extra,
            "form_do_extra": form_do_extra,
            # Quantos erros do caderno vencem hoje. Vem daqui, e nao do
            # TelaDoDia, porque o caderno ja le o cronograma - e o contrario
            # tambem faria um importar o outro.
            "erros_para_rever": servico.erros.quantos_para_rever(),
            # O cartao "Revisar hoje" (decisao 187): a fila do 1-7-30, so no
            # dia de hoje - a fila e de hoje, e montar custa meio segundo.
            "revisar_hoje": (servico.estudo.revisar_hoje(plano=tela.plano, hoje=tela.data)
                             if tela.e_hoje and tela.plano else None),
            # O vigia do edital (PRF-95): quando conferi as paginas oficiais.
            "vigia": servico.vigia.situacao() if tela.e_hoje else None,
            # A revisao por item (PRF-93): o que errei, deixei em branco ou
            # chutei, no dia de revisar. Sem a reserva das rodadas que medem.
            "revisao_por_item": (servico.revisao_por_item.resumo(
                                     tela.data, reserva.chaves if reserva else set())
                                 if tela.e_hoje else None),
            # O fechamento do dia (decisao 189): onde mais errei e amanha.
            "fechamento": (servico.fechamento.do_dia(tela.data, tela.plano)
                           if tela.blocos and tela.plano and not tela.futuro else None),
        },
    )


def _inteiro(texto: str, campo: str) -> int | None:
    """Campo numerico do formulario: vazio vira None, lixo vira recusa."""
    texto = (texto or "").strip()
    if not texto:
        return None
    try:
        return int(texto)
    except ValueError:
        raise servico.cronograma.RegistroInvalido(
            f"{campo} precisa ser um número inteiro (veio {texto!r})"
        )


@app.post("/hoje/rodada")
def hoje_rodada(data: str = Form(""), bloco: str = Form(""), indice: str = Form("")):
    """Cria a rodada da faixa que mede, ja com a composicao, e vai para ela.

    A rodada que ja existe e reaberta, e nunca recriada: o que eu respondi
    fica como foi gravado. Sem questao para compor, volta para a faixa.
    """
    try:
        quando = date.fromisoformat(data)
        posicao = int(indice)
    except ValueError:
        return RedirectResponse("/hoje", status_code=303)
    simulado = servico.composicao.criar_rodada_do_dia(quando, bloco, posicao)
    if simulado is None:
        return RedirectResponse(f"/hoje?data={quando.isoformat()}#faixa-{bloco}-{posicao}",
                                status_code=303)
    return RedirectResponse(f"/simulado/{simulado.id}", status_code=303)


@app.post("/hoje/gerar-simulado-ia")
def hoje_gerar_simulado_ia(data: str = Form(""), bloco: str = Form(""), indice: str = Form("")):
    """O GERAR SIMULADO IA do Simulado da semana (decisao PMSC-25): a mesma
    composicao, so com geradas. O que esta pela metade reabre; terminado, o
    clique gera um novo."""
    try:
        quando = date.fromisoformat(data)
        posicao = int(indice)
    except ValueError:
        return RedirectResponse("/hoje", status_code=303)
    simulado = servico.simulado_da_semana.criar_rodada_de_ia_do_dia(quando, bloco, posicao)
    if simulado is None:
        return RedirectResponse(f"/hoje?data={quando.isoformat()}#faixa-{bloco}-{posicao}",
                                status_code=303)
    return RedirectResponse(f"/simulado/{simulado.id}", status_code=303)


@app.post("/hoje/registrar")
def hoje_registrar(
    request: Request,
    data: str = Form(""),
    meta: str = Form(""),
    anotacao: str = Form(""),
):
    """Grava como foi o dia e volta para ele. Recusa aparece na tela, sem 500.

    Desde a etapa E2 os numeros nao chegam mais do formulario: eles sao a soma
    das faixas marcadas, do estudo extra e do que eu respondi no radar. O que
    chega daqui e a META, que continua sendo escolha minha.
    """
    form = {"meta": meta, "anotacao": anotacao}
    try:
        quando = date.fromisoformat(data)
    except ValueError:
        return _pagina_de_hoje(request, None, erro=f"Data inválida: {data!r}.",
                               form=form, status=400)
    try:
        if not meta:
            raise servico.cronograma.RegistroInvalido(
                "Escolha como foi o dia: Ideal, Reduzida, Mínima ou Não fiz."
            )
        # A anotacao grava sozinha desde a PRF-122 (`/hoje/anotacao-do-dia`),
        # e o formulario da meta nao a leva mais. A que chegar por aqui (de
        # uma pagina aberta antes da troca) vai para o mesmo lugar.
        if anotacao.strip():
            servico.cronograma.anotar_o_dia(quando, anotacao)
        servico.cronograma.registrar_o_dia(quando, meta)
    except servico.cronograma.RegistroInvalido as erro:
        return _pagina_de_hoje(request, data, erro=str(erro), form=form, status=400)

    cor = request.query_params.get(PARAMETRO_DA_COR)
    destino = f"/hoje?data={quando.isoformat()}" + (f"&cor={cor}" if cor else "")
    return RedirectResponse(destino, status_code=303)


def _hora_salvo() -> str:
    """A hora do "salvo às", no relogio de Florianopolis."""
    return servico.cronograma.agora_local().strftime("%H:%M")


@app.post("/hoje/anotacao-do-dia")
def hoje_anotacao_do_dia(data: str = Form(""), anotacao: str = Form("")):
    """Grava a anotacao do "Como foi o dia" enquanto eu escrevo (PRF-122), sem
    a meta. Responde JSON para a tela dizer "salvo" ou o motivo da recusa."""
    try:
        quando = date.fromisoformat(data)
        servico.cronograma.anotar_o_dia(quando, anotacao)
    # O RegistroInvalido e um ValueError: ele vem primeiro, com o recado dele.
    except servico.cronograma.RegistroInvalido as erro:
        return JSONResponse({"ok": False, "erro": str(erro)}, status_code=400)
    except ValueError:
        return JSONResponse({"ok": False, "erro": f"Data inválida: {data!r}."}, status_code=400)
    return JSONResponse({"ok": True, "salvo_as": _hora_salvo()})


@app.post("/hoje/faixa/nota/texto")
def hoje_faixa_nota_texto(
    data: str = Form(""),
    bloco: str = Form(""),
    indice: str = Form(""),
    titulo: str = Form(""),
    nota: str = Form(""),
):
    """Grava SO o texto do "como foi" da faixa enquanto eu escrevo (PRF-122).
    Os chutes, o "entendi" e os motivos continuam no botao Salvar."""
    try:
        quando = date.fromisoformat(data)
        posicao = _inteiro(indice, "A faixa")
        if posicao is None:
            raise servico.cronograma.RegistroInvalido("Faltou dizer qual faixa anotar.")
        servico.notas_da_faixa.gravar_texto(quando, bloco, posicao, titulo, nota)
    # O RegistroInvalido e um ValueError: ele vem primeiro, com o recado dele.
    except servico.cronograma.RegistroInvalido as erro:
        return JSONResponse({"ok": False, "erro": str(erro)}, status_code=400)
    except ValueError:
        return JSONResponse({"ok": False, "erro": f"Data inválida: {data!r}."}, status_code=400)
    return JSONResponse({"ok": True, "salvo_as": _hora_salvo()})


@app.post("/hoje/faixa")
def hoje_faixa(
    request: Request,
    data: str = Form(""),
    bloco: str = Form(""),
    indice: str = Form(""),
    titulo: str = Form(""),
):
    """O circulo de cada faixa: marca ou desmarca, e volta para a MESMA faixa
    (o #faixa-... no fim do endereco), para eu nao perder o lugar na tela.

    O titulo vem junto de proposito: se o cronograma.yml mudou desde que a
    tela abriu, o servico recusa em vez de marcar a faixa errada.
    """
    try:
        quando = date.fromisoformat(data)
    except ValueError:
        return _pagina_de_hoje(request, None, erro_da_faixa=f"Data inválida: {data!r}.",
                               status=400)
    try:
        posicao = _inteiro(indice, "A faixa")
        if posicao is None:
            raise servico.cronograma.RegistroInvalido("Faltou dizer qual faixa marcar.")
        servico.cronograma.marcar_faixa(quando, bloco, posicao, titulo)
    except servico.cronograma.RegistroInvalido as erro:
        return _pagina_de_hoje(request, data, erro_da_faixa=str(erro), status=400)

    # Bloco e posicao ja passaram pelo servico: o endereco so leva o que e valido.
    cor = request.query_params.get(PARAMETRO_DA_COR)
    destino = (f"/hoje?data={quando.isoformat()}" + (f"&cor={cor}" if cor else "")
               + _ancora_da_faixa(quando, bloco, posicao))
    return RedirectResponse(destino, status_code=303)


def _ancora_da_faixa(quando: date, bloco: str, posicao: int) -> str:
    """Onde a tela volta depois de marcar: a propria faixa - ou, se ela
    completou o bloco, o cabecalho dele, que agora nasce fechado (decisao
    181). Voltar para a faixa abriria o bloco de novo."""
    if servico.cronograma.bloco_completo(quando, bloco):
        return f"#bloco-{bloco}"
    return f"#faixa-{bloco}-{posicao}"


@app.post("/hoje/faixa/questoes")
def hoje_faixa_questoes(
    request: Request,
    data: str = Form(""),
    bloco: str = Form(""),
    indice: str = Form(""),
    titulo: str = Form(""),
    questoes: str = Form(""),
    acertos: str = Form(""),
    consulta: str = Form(""),
    conteudo: str = Form(""),
    desmarcar: str = Form(""),
):
    """O "fiz X, acertei Y" de uma faixa de questoes, e o botao de desmarcar.

    Volta para a MESMA faixa, como o circulo: a tela Hoje e longa, e perder o
    lugar depois de anotar um numero e o tipo de atrito que faz parar de anotar.
    """
    try:
        quando = date.fromisoformat(data)
    except ValueError:
        return _pagina_de_hoje(request, None, erro_da_faixa=f"Data inválida: {data!r}.",
                               status=400)
    try:
        posicao = _inteiro(indice, "A faixa")
        if posicao is None:
            raise servico.cronograma.RegistroInvalido("Faltou dizer qual faixa marcar.")
        if desmarcar:
            servico.cronograma.desmarcar_faixa(quando, bloco, posicao, titulo)
        else:
            servico.cronograma.anotar_faixa(
                quando, bloco, posicao, titulo,
                questoes=questoes, acertos=acertos, consulta=bool(consulta),
                conteudo=conteudo,
            )
    except servico.cronograma.RegistroInvalido as erro:
        return _pagina_de_hoje(request, data, erro_da_faixa=str(erro), status=400)

    cor = request.query_params.get(PARAMETRO_DA_COR)
    destino = (f"/hoje?data={quando.isoformat()}" + (f"&cor={cor}" if cor else "")
               + _ancora_da_faixa(quando, bloco, posicao))
    return RedirectResponse(destino, status_code=303)


@app.post("/hoje/faixa/nota")
def hoje_faixa_nota(
    request: Request,
    data: str = Form(""),
    bloco: str = Form(""),
    indice: str = Form(""),
    titulo: str = Form(""),
    chutes: str = Form(""),
    entendi: str = Form(""),
    nota: str = Form(""),
    motivo_nao_sabia: str = Form(""),
    motivo_confundi: str = Form(""),
    motivo_li_errado: str = Form(""),
    motivo_pegadinha: str = Form(""),
    motivo_chutei: str = Form(""),
):
    """O "como foi" de uma faixa (decisao 142): a nota, os chutes, o entendi
    e os erros de fora do radar por motivo (decisao 174). Tudo vazio tira a
    nota. Volta para a mesma faixa, como o "fiz"."""
    try:
        quando = date.fromisoformat(data)
    except ValueError:
        return _pagina_de_hoje(request, None, erro_da_faixa=f"Data inválida: {data!r}.",
                               status=400)
    try:
        posicao = _inteiro(indice, "A faixa")
        if posicao is None:
            raise servico.cronograma.RegistroInvalido("Faltou dizer qual faixa anotar.")
        servico.notas_da_faixa.anotar(
            quando, bloco, posicao, titulo, chutes=chutes, entendi=entendi, nota=nota,
            motivos={"nao_sabia": motivo_nao_sabia, "confundi": motivo_confundi,
                     "li_errado": motivo_li_errado, "pegadinha": motivo_pegadinha,
                     "chutei": motivo_chutei})
    except servico.cronograma.RegistroInvalido as erro:
        return _pagina_de_hoje(request, data, erro_da_faixa=str(erro), status=400)

    cor = request.query_params.get(PARAMETRO_DA_COR)
    destino = (f"/hoje?data={quando.isoformat()}" + (f"&cor={cor}" if cor else "")
               + f"#faixa-{bloco}-{posicao}")
    return RedirectResponse(destino, status_code=303)


def _volta_do_dia(request: Request, quando: date, ancora: str = "extras") -> str:
    cor = request.query_params.get(PARAMETRO_DA_COR)
    return (f"/hoje?data={quando.isoformat()}" + (f"&cor={cor}" if cor else "")
            + f"#{ancora}")


@app.post("/hoje/extra")
def hoje_extra_novo(
    request: Request,
    data: str = Form(""),
    o_que: str = Form("questoes"),
    materia: str = Form(""),
    assunto: str = Form(""),
    minutos: str = Form(""),
    questoes: str = Form(""),
    acertos: str = Form(""),
    consulta: str = Form(""),
    onde: str = Form("outro"),
    anotacao: str = Form(""),
    conteudo: str = Form(""),
):
    """Anota um estudo que eu fiz fora das faixas do plano."""
    try:
        quando = date.fromisoformat(data)
    except ValueError:
        return _pagina_de_hoje(request, None, erro_do_extra=f"Data inválida: {data!r}.",
                               status=400)
    try:
        servico.extra.anotar(
            data=quando, o_que=o_que, materia=materia, assunto=assunto,
            minutos=minutos, questoes=questoes, acertos=acertos,
            consulta=bool(consulta), onde=onde, anotacao=anotacao,
            conteudo=conteudo,
        )
    except servico.cronograma.RegistroInvalido as erro:
        return _pagina_de_hoje(request, data, erro_do_extra=str(erro),
                               form_do_extra={
                                   "o_que": o_que, "materia": materia,
                                   "assunto": assunto, "minutos": minutos,
                                   "questoes": questoes, "acertos": acertos,
                                   "consulta": consulta, "onde": onde,
                                   "anotacao": anotacao, "conteudo": conteudo},
                               status=400)
    return RedirectResponse(_volta_do_dia(request, quando), status_code=303)


@app.post("/hoje/extra/{ident}")
def hoje_extra_editar(
    request: Request,
    ident: int,
    data: str = Form(""),
    o_que: str = Form("questoes"),
    materia: str = Form(""),
    assunto: str = Form(""),
    minutos: str = Form(""),
    questoes: str = Form(""),
    acertos: str = Form(""),
    consulta: str = Form(""),
    onde: str = Form("outro"),
    anotacao: str = Form(""),
    conteudo: str = Form(""),
    apagar: str = Form(""),
):
    """Corrige ou apaga um estudo extra que eu ja tinha anotado."""
    try:
        quando = date.fromisoformat(data)
    except ValueError:
        return _pagina_de_hoje(request, None, erro_do_extra=f"Data inválida: {data!r}.",
                               status=400)
    if apagar:
        # Apagar o que nao existe mais (F5 na pagina) nao e erro: a tela
        # recarregada ja conta a verdade.
        servico.extra.apagar(ident)
        return RedirectResponse(_volta_do_dia(request, quando), status_code=303)
    try:
        servico.extra.editar(
            ident, data=quando, o_que=o_que, materia=materia, assunto=assunto,
            minutos=minutos, questoes=questoes, acertos=acertos,
            consulta=bool(consulta), onde=onde, anotacao=anotacao,
            conteudo=conteudo,
        )
    except servico.cronograma.RegistroInvalido as erro:
        return _pagina_de_hoje(request, data, erro_do_extra=str(erro), status=400)
    return RedirectResponse(_volta_do_dia(request, quando), status_code=303)


@app.get("/semanas", response_class=HTMLResponse)
def semanas(request: Request, erro: str | None = None):
    """Como eu fui em cada semana, agrupado pelos ciclos do mapa do ano.

    A conta inteira mora em `servico.semanas`; aqui so entra o que e de tela.
    """
    try:
        plano = cronograma.carregar()
    except FileNotFoundError as falta:
        return templates.TemplateResponse(
            request=request, name="semanas.html",
            context={"ciclos": [], "mensagem": f"Não achei {falta.filename}."},
        )
    except cronograma.ErroNoCronograma as problema:
        return templates.TemplateResponse(
            request=request, name="semanas.html",
            context={"ciclos": [], "mensagem": str(problema)},
        )

    hoje = servico.cronograma.hoje_local()
    return templates.TemplateResponse(
        request=request,
        name="semanas.html",
        context={
            "ciclos": servico.semanas.montar(plano, hoje),
            "plano": plano,
            "hoje": hoje,
            "erro": erro,
            "mensagem": None,
        },
    )


@app.post("/semanas/nota")
def semanas_nota(
    request: Request,
    inicio: str = Form(""),
    funcionou: str = Form(""),
    ajustar: str = Form(""),
):
    """A reflexao da semana: o que funcionou e o que ajustar."""
    try:
        quando = date.fromisoformat(inicio)
        servico.semanas.anotar(quando, funcionou, ajustar)
    except (ValueError, servico.cronograma.RegistroInvalido) as problema:
        return semanas(request, erro=str(problema))

    cor = request.query_params.get(PARAMETRO_DA_COR)
    destino = "/semanas" + (f"?cor={cor}" if cor else "")
    return RedirectResponse(f"{destino}#semana-{quando.isoformat()}", status_code=303)


@app.post("/hoje/plano-b")
def hoje_plano_b(request: Request, data: str = Form(""), minutos: str = Form("")):
    """Os botoes do Plano B: 30 ou 60 ativa; vazio volta ao plano completo."""
    try:
        quando = date.fromisoformat(data)
    except ValueError:
        return _pagina_de_hoje(request, None, erro_da_faixa=f"Data inválida: {data!r}.",
                               status=400)
    try:
        servico.cronograma.ativar_plano_b(quando, _inteiro(minutos, "O tempo do Plano B"))
    except servico.cronograma.RegistroInvalido as erro:
        return _pagina_de_hoje(request, data, erro_da_faixa=str(erro), status=400)

    cor = request.query_params.get(PARAMETRO_DA_COR)
    destino = f"/hoje?data={quando.isoformat()}" + (f"&cor={cor}" if cor else "")
    return RedirectResponse(destino, status_code=303)


@app.post("/revisao/hoje")
def revisao_de_hoje():
    """As revisoes espacadas que venceram, numa rodada so."""
    novo = servico.espacada.criar_simulado_de_revisao()
    if novo is None:
        return RedirectResponse("/", status_code=303)
    return RedirectResponse(f"/simulado/{novo.id}", status_code=303)


@app.post("/hoje/refazer-erros")
def refazer_os_erros_do_dia(data: str = Form(...)):
    """[Refazer os erros de hoje] do fechamento (decisao 189): as questoes
    reais que eu errei no dia, no radar, e que continuam erradas."""
    try:
        quando = date.fromisoformat(data)
    except ValueError:
        return RedirectResponse("/hoje", status_code=303)
    novo = servico.criar_simulado_de_erros(quantidade=None, do_dia=quando)
    if novo is None:
        return RedirectResponse(f"/hoje?data={quando.isoformat()}#como-foi", status_code=303)
    return RedirectResponse(f"/simulado/{novo.id}", status_code=303)


@app.post("/hoje/revisar-itens")
def revisar_os_itens():
    """[Revisar os itens] do cartao da tela Hoje (PRF-93): os itens que errei,
    deixei em branco ou chutei, que venceram hoje - os mais atrasados primeiro."""
    hoje = servico.cronograma.hoje_local()
    novo = servico.revisao_por_item.criar_rodada(
        hoje, reserva_chaves=servico.composicao.reserva_das_que_medem(hoje).chaves)
    if novo is None:
        return RedirectResponse("/hoje", status_code=303)
    return RedirectResponse(f"/simulado/{novo.id}", status_code=303)


@app.post("/hoje/revisar")
def revisar_pelo_cartao():
    """[Revisar agora no radar] do cartao da tela Hoje (decisao 187): uma
    questao por tema, os mais atrasados da fila primeiro."""
    novo = servico.espacada.criar_simulado_de_revisao(
        limite=servico.espacada.TEMAS_DO_CARTAO,
        por_tema=servico.espacada.POR_TEMA_DO_CARTAO)
    if novo is None:
        return RedirectResponse("/hoje", status_code=303)
    return RedirectResponse(f"/simulado/{novo.id}", status_code=303)


@app.post("/revisar")
def revisar_agora():
    """[Revisar agora]: uma rodada so com o que eu errei na ultima vez."""
    novo = servico.criar_simulado_de_erros()
    if novo is None:
        return RedirectResponse("/", status_code=303)
    return RedirectResponse(f"/simulado/{novo.id}", status_code=303)


@app.get("/analises", response_class=HTMLResponse)
def analises(request: Request):
    """Meu rendimento (navegacao nova, etapa 3 da PRF-58; PRF-63): uma linha
    por materia, com a nota liquida e o bruto ao lado, e o Estude primeiro.
    As outras telas de Analises ficam no "Ver detalhes". A conta e do
    `servico.rendimento` (que pede os numeros ao `servico.metricas`)."""
    try:
        rendimento = servico.rendimento.montar()
        # A prontidao para a prova (PRF-94, O-01): a nota projetada na objetiva.
        prontidao = servico.prontidao.montar()
        # Onde por enfase (PRF-131): a mesma decisao do JSON de leitura.
        enfase = servico.enfase.montar()
        mensagem = None
    except (FileNotFoundError, cronograma.ErroNoCronograma) as problema:
        rendimento, prontidao, enfase, mensagem = None, None, None, str(problema)
    return templates.TemplateResponse(
        request=request, name="rendimento.html",
        context={"r": rendimento, "p": prontidao, "e": enfase, "mensagem": mensagem},
    )


@app.get("/analises/edital", response_class=HTMLResponse)
def analises_edital(request: Request):
    """O que era a home ate a navegacao nova: o edital contra as provas, o
    meu acerto por materia e onde estudar primeiro, com o detalhe inteiro.
    Desde a PRF-63 mora aqui, no "Ver detalhes" do Meu rendimento."""
    painel = foco_do_alvo.montar()
    return templates.TemplateResponse(
        request=request,
        name="foco.html",
        context={
            "p": painel,
            "rotulo_situacao": SITUACAO_LEGIVEL,
            "questoes_do_treino": foco_do_alvo.QUESTOES_DO_TREINO,
            # De onde a proxima rodada vai sair, antes de eu clicar: quantas
            # questoes da prova do cargo ainda nao respondi, e quantas da
            # mesma banca nas mesmas materias esperam depois delas.
            "fontes_do_treino": servico.contar_questoes_do_alvo(),
            # As materias que cairam na prova mas nao estao no quadro do
            # edital lido. Elas nao podem sumir da tela so porque a tabela e
            # montada a partir do edital: sumir seria esconder que a prova
            # mudou de um ano para o outro.
            "fora_do_edital": sorted(
                m for m in painel.incidencia
                if m not in {x.nome for x in painel.materias_do_edital}
            ),
        },
    )


@app.get("/analises/materias", response_class=HTMLResponse)
def analises_materias(request: Request):
    """O progresso em cada materia do edital, e a projecao da prova.

    A conta inteira mora em `servico.materias`; aqui so entra o que e de tela.
    """
    try:
        plano = cronograma.carregar()
    except (FileNotFoundError, cronograma.ErroNoCronograma) as problema:
        mensagem = (f"Não achei {problema.filename}."
                    if isinstance(problema, FileNotFoundError) else str(problema))
        return templates.TemplateResponse(
            request=request, name="materias.html",
            context={"materias": [], "projecao": None, "mensagem": mensagem},
        )

    hoje = servico.cronograma.hoje_local()
    cartoes, projecao = servico.materias.montar(plano, hoje)
    return templates.TemplateResponse(
        request=request,
        name="materias.html",
        context={
            "materias": cartoes,
            "projecao": projecao,
            "plano": plano,
            "hoje": hoje,
            "mensagem": None,
        },
    )


@app.get("/fichas", response_class=HTMLResponse)
def fichas_do_cronograma(request: Request, data: str = "", ver: str = ""):
    """As fichas do DIA, por bloco (Manha, Noite, Depois das 22h), um cartao
    por tema (R1). `?ver=todas` mostra a lista do ciclo de hoje em diante, com
    a prioridade e o que falta escrever - a tela de antes, que continua."""
    hoje = servico.cronograma.hoje_local()
    if ver == "todas":
        return templates.TemplateResponse(
            request=request, name="fichas.html",
            context={"todas": True, "linhas": servico.fichas.lista(), "hoje": hoje},
        )
    try:
        quando = date.fromisoformat(data) if data else hoje
    except ValueError:
        quando = hoje
    return templates.TemplateResponse(
        request=request, name="fichas.html",
        context={"todas": False, "dia": servico.fichas.do_dia(quando), "hoje": hoje,
                 "por_extenso": cronograma.data_por_extenso(quando)},
    )


@app.get("/fichas/{ident}", response_class=HTMLResponse)
def ficha_de_estudo(request: Request, ident: str, data: str = ""):
    """A ficha inteira de um tema (secao 11): a tarefa com comeco, meio e fim.

    `data` e o dia aberto na tela Hoje, de onde vem o "por que agora". Toda a
    conta mora no `radar.fichas` e no `radar.prioridade`; aqui so a tela.
    """
    try:
        quando = date.fromisoformat(data) if data else servico.cronograma.hoje_local()
    except ValueError:
        quando = servico.cronograma.hoje_local()
    ficha = servico.fichas.ficha(ident, quando)
    if ficha is None:
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        request=request, name="ficha.html",
        context={"f": ficha, "data": quando,
                 "respondidos": servico.fichas.codigos_respondidos(),
                 # As guardadas para uma rodada que mede (PRF-91, P-22): nem a
                 # questao nem a frase do resumo que a cita aparecem.
                 "reservados": servico.fichas.codigos_reservados(quando),
                 # O resumo arrumado para a tela (decisao 161): o mesmo da janela.
                 "enxuto": servico.fichas.enxuto_da_ficha(ficha.escrita),
                 "comando_de_gerar": fichas_puras.comando_de_gerar,
                 # O sinal de treino do tema (decisao 138), fora do acerto.
                 "treino_ia": servico.metricas.treino_ia_dos_nos(ficha.nos),
                 # O "como foi" das faixas deste tema (decisao 142).
                 "notas": servico.notas_da_faixa.do_tema(ficha.tema),
                 # A ultima anotacao do tema, com as do dia (PRF-122).
                 "historico": servico.notas_da_faixa.do_tema_com_o_dia(ficha.tema)},
    )


@app.post("/fichas/{ident}/resumo/conferir")
def ficha_conferir_resumo(ident: str, data: str = Form("")):
    """Marca o resumo do tema como conferido por mim, e volta para a ficha."""
    try:
        escrita = servico.fichas.conferir_resumo(ident)
    except LookupError:
        return RedirectResponse("/fichas", status_code=303)
    volta = f"/fichas/{escrita.id}" + (f"?data={data}" if data else "") + "#resumo"
    return RedirectResponse(volta, status_code=303)


@app.post("/fichas/{ident}/traducao/conferir")
def ficha_conferir_traducao(ident: str, data: str = Form("")):
    """Marca a traducao dos artigos como conferida por mim (decisao 161)."""
    try:
        escrita = servico.fichas.conferir_traducao(ident)
    except LookupError:
        return RedirectResponse("/fichas", status_code=303)
    volta = f"/fichas/{escrita.id}" + (f"?data={data}" if data else "") + "#resumo"
    return RedirectResponse(volta, status_code=303)


@app.post("/fichas/{ident}/conferir")
def ficha_conferir(ident: str, data: str = Form("")):
    """Marca a ficha como conferida por mim, e volta para ela."""
    try:
        escrita = servico.fichas.conferir(ident)
    except LookupError:
        return RedirectResponse("/fichas", status_code=303)
    volta = f"/fichas/{escrita.id}" + (f"?data={data}" if data else "")
    return RedirectResponse(volta, status_code=303)


@app.get("/analises/desempenho", response_class=HTMLResponse)
def analises_desempenho(request: Request, materia: str = "", recorte: str = ""):
    """O meu desempenho por NO da arvore, com o estado e a amostra de cada um,
    quando eu estudei e revisei cada no (com a evolucao no assunto), o que
    voltou para revisao, o que eu nunca estudei e o que refazer.

    Toda a conta mora no `servico.desempenho_por_conteudo` e no
    `servico.estudo`; aqui so entra o que e de tela.
    """
    from radar.servico import desempenho_por_conteudo as por_conteudo

    escolhido = recorte if recorte in (por_conteudo.CICLO, por_conteudo.SEMPRE)         else por_conteudo.CICLO
    linhas = por_conteudo.tela(escolhido, materia or None)
    # Montadas uma vez so: a fila, os nao estudados e a ultima revisao saem
    # das mesmas situacoes.
    todas = servico.estudo.situacoes(recorte=escolhido)
    return templates.TemplateResponse(
        request=request, name="desempenho.html",
        context={
            "linhas": linhas,
            "materia": materia,
            "recorte": escolhido,
            "minimos": amostra.carregar(),
            # As materias da arvore, para o filtro - e nao so as que tem
            # resposta: eu preciso poder olhar uma materia vazia e ver que ela
            # esta vazia.
            "materias": sorted({no.nome for no in servico.conteudos.nos()
                                if no.nivel == "materia"}),
            "fila": servico.estudo.para_revisar(recorte=escolhido, todas=todas),
            "nao_estudados": servico.estudo.nao_estudados(todas=todas),
            "vistos": servico.estudo.estudados_ou_praticados(todas, materia or None),
            "refazer": servico.estudo.refazer(),
            # O "como foi" de cada faixa, por tema (decisao 142): a lista que
            # o Ciclo 2 le. Os que eu ainda nao entendi vem primeiro.
            "notas_por_tema": servico.notas_da_faixa.com_o_medido(
                servico.notas_da_faixa.por_tema()),
        },
    )


@app.get("/analises/certo-errado", response_class=HTMLResponse)
def analises_certo_errado(request: Request):
    """O Certo/Errado do Cebraspe (Etapa 4 da PRF, PRF-28): a pontuacao do
    edital, a minha nota liquida, a regra do chute e se a banca da mais Certo
    ou mais Errado, contado nas provas do radar. A conta e do servico."""
    gabarito = servico.certo_errado.gabarito_do_cebraspe()
    chutes = servico.certo_errado.meus_chutes()
    return templates.TemplateResponse(
        request=request, name="certo_errado_regra.html",
        context={
            "nota": servico.metricas.nota_liquida_acumulada(),
            # A distancia dos aprovados de 2021, bloco a bloco (PRF-34).
            "distancia": servico.aprovados.distancia(),
            "gabarito": gabarito,
            "chutes": chutes,
            "regra": servico.certo_errado.regra_do_chute(
                gabarito[-1] if gabarito else None, chutes),
            "numero": servico.certo_errado.numero,
            # A calibracao (PRF-93): o meu "sei / acho / chute" contra o acerto.
            "calibracao": servico.calibracao.montar(),
        },
    )


@app.get("/api/leitura/resumo.json")
def leitura_resumo():
    """A leitura do meu estudo pelo Jarvis (PRF-130): um JSON so de leitura.

    So GET (outro metodo leva 405) e nada aqui grava. Quem entra e o mesmo de
    toda tela: este PC e a Tailscale (`web/acesso.py`, PRF-126). O formato
    esta em docs/api_leitura.md; a conta, no `servico.leitura`."""
    from radar.servico import leitura

    try:
        dados = leitura.resumo()
    except (FileNotFoundError, cronograma.ErroNoCronograma):
        # Sem o caminho do arquivo na resposta: o JSON nao expoe configuracao.
        return JSONResponse({"erro": "o cronograma não abriu; veja a tela Hoje no PC"},
                            status_code=503)
    # Sem cache: o Jarvis le o numero de agora, nao o de uma hora atras.
    return JSONResponse(dados, headers={"Cache-Control": "no-store"})


@app.get("/analises/incidencia", response_class=HTMLResponse)
def analises_incidencia(request: Request, materia: str = ""):
    """O mapa de incidencia do alvo, por no da arvore, sempre com a amostra.
    Os padroes de cobranca de cada no vao junto, ou a frase da falta de
    evidencia quando a amostra nao chega ao minimo do config/amostra.yml."""
    from radar import incidencia as regra

    mapas = servico.incidencia.mapa(materia or None)
    minimos = regra.carregar_minimos()
    # Lido uma vez so: a linha e os padroes do complementar saem da mesma
    # leitura, que e a parte cara desta tela.
    do_complementar = servico.incidencia.ocorrencias_complementares()
    return templates.TemplateResponse(
        request=request, name="incidencia.html",
        context={
            "mapas": mapas, "materia": materia, "minimos": minimos,
            # A linha do acervo complementar, SEMPRE separada da do alvo.
            "complementar": servico.incidencia.linhas_complementares(do_complementar),
            "padroes": {l.caminho: regra.padroes(l, minimos)
                        for m in mapas for l in m.linhas},
            # Os do acervo complementar, so das provas com gabarito
            # definitivo, ao lado dos do alvo e nunca somados (decisao 78).
            "padroes_complementares": servico.incidencia.padroes_complementares(
                mapas, minimos, do_complementar),
            # Os conceitos que caem juntos nas questoes do alvo (§14, item 7).
            "associados": servico.incidencia.associacoes(mapas),
            "todas":[m.materia for m in servico.incidencia.mapa()] if materia else
                     [m.materia for m in mapas],
        },
    )


@app.get("/analises/conferencia", response_class=HTMLResponse)
def analises_conferencia(request: Request, materia: str = "", abertas: str = "",
                         anuladas: str = "", evidencia: str = "", amostra: str = "",
                         associados: str = "", parte: str = "", aviso: str = ""):
    """A conferencia da classificacao: enunciado, alternativas e a proposta
    lado a lado, com confirmar / corrigir / pendente. O alvo por padrao; o
    complementar aceito, as outras bancas e o lote das provas novas pelo
    filtro (decisao 173), nunca juntos. A letra do gabarito so aparece na
    questao que eu ja respondi no radar."""
    recorte = evidencia if evidencia in RECORTES_DA_CONFERENCIA else "alvo"
    tela = servico.classificacoes.conferencia(
        materia or None, so_abertas=bool(abertas), com_anuladas=bool(anuladas),
        evidencia_escolhida=recorte, so_amostra=bool(amostra),
        so_associados_abertos=bool(associados) and recorte == "alvo",
        parte=parte)
    return templates.TemplateResponse(
        request=request, name="conferencia.html",
        context={"t": tela, "materia": materia, "abertas": bool(abertas),
                 "anuladas": bool(anuladas), "evidencia": recorte,
                 "amostra": bool(amostra) and recorte == "complementar",
                 "associados": bool(associados) and recorte == "alvo",
                 "parte": tela.parte if recorte == "lote" else "",
                 "aviso": aviso,
                 # As classificacoes sem questao (PRF-96, P-40): antes sumiam calado.
                 "orfas": servico.classificacoes.orfas()},
    )


#: Os recortes da conferencia: o alvo, o complementar aceito, as outras
#: bancas e o lote das provas novas de 17/10 (decisao 173).
RECORTES_DA_CONFERENCIA = ("alvo", "complementar", "fora", "lote")


def _volta_da_conferencia(chave: str, **filtros) -> str:
    """O endereco da conferencia com os mesmos filtros, na mesma questao."""
    volta = "/analises/conferencia?" + urlencode({k: v for k, v in filtros.items() if v})
    return f"{volta}#q-{chave}" if chave else volta


@app.post("/analises/conferencia/responder")
def analises_conferencia_responder(
    chave: str = Form(""),
    materia: str = Form(""),
    abertas: str = Form(""),
    evidencia: str = Form(""),
    parte: str = Form(""),
):
    """O "Responder no radar" (decisao 173): uma rodada so com esta questao,
    como treino - a letra aparece depois de eu responder. A questao guardada
    para uma rodada que mede nao abre."""
    try:
        simulado = servico.conferencia_do_lote.criar_rodada_da_questao(chave)
    except servico.conferencia_do_lote.QuestaoGuardada as erro:
        return RedirectResponse(_volta_da_conferencia(
            "", materia=materia, abertas=abertas, evidencia=evidencia, parte=parte,
            aviso=str(erro)), status_code=303)
    if simulado is None:
        return HTMLResponse("<p>Essa questão não está no acervo.</p>", status_code=404)
    return RedirectResponse(f"/simulado/{simulado.id}", status_code=303)


@app.post("/analises/conferencia")
def analises_conferir(
    chave: str = Form(""),
    acao: str = Form(""),
    conteudo: str = Form(""),
    motivo: str = Form(""),
    materia: str = Form(""),
    abertas: str = Form(""),
    evidencia: str = Form(""),
    amostra: str = Form(""),
    associados: str = Form(""),
    parte: str = Form(""),
):
    """Grava a minha decisao sobre UMA questao e volta para o mesmo lugar.

    Os conceitos associados tem as duas acoes deles - confirmar e tirar -,
    com o no em `conteudo`; a principal nao muda com elas."""
    try:
        if acao == "associado_confirmar":
            servico.classificacoes.conferir_associado(chave, conteudo)
        elif acao == "associado_tirar":
            servico.classificacoes.tirar_associado(chave, conteudo)
        elif acao == "confirmar":
            servico.classificacoes.conferir(chave)
        elif acao == "corrigir":
            servico.classificacoes.conferir(chave, corrigir_para=conteudo)
        elif acao == "pendente":
            servico.classificacoes.conferir(chave, pendente=motivo)
        else:
            raise servico.classificacoes.ClassificacaoInvalida(f"Ação {acao!r} não existe.")
    except servico.classificacoes.ClassificacaoInvalida as erro:
        return HTMLResponse(f"<p>Não gravei: {escape(str(erro))}</p>", status_code=400)
    servico.classificacoes.exportar()
    return RedirectResponse(_volta_da_conferencia(
        chave, materia=materia, abertas=abertas, evidencia=evidencia, amostra=amostra,
        associados=associados, parte=parte), status_code=303)


@app.post("/foco/treinar")
def treinar_do_foco():
    """Sorteia uma rodada para a MINHA prova.

    Sem escolher materia: o ponto do botao e comecar a estudar em um clique,
    e a distribuicao do acervo do cargo ja e a da prova real. Primeiro as
    questoes das provas do proprio cargo; quando elas acabam, as da mesma
    banca nas mesmas materias.
    """
    novo = servico.criar_simulado_do_alvo(
        quantidade=foco_do_alvo.QUESTOES_DO_TREINO
    )
    if novo is None:
        return RedirectResponse("/simulado", status_code=303)
    return RedirectResponse(f"/simulado/{novo.id}", status_code=303)


# O que cada recado da aba Acompanhando quer dizer. Vem pela URL porque o
# caminho passa por um redirecionamento: sem isso o F5 clicava de novo.
RECADOS_DO_ACOMPANHANDO = {
    "iniciada": "Verificação iniciada. A coleta leva alguns minutos; a página "
                "se atualiza sozinha até terminar.",
    "rodando": "Já há uma verificação rodando.",
    "visto": "Marcado como visto.",
    "conferida": "Conferência anotada.",
}


@app.get("/acompanhando", response_class=HTMLResponse)
def acompanhando(request: Request, recado: str = ""):
    """As carreiras que eu acompanho, um cartao cada, e os favoritos embaixo.

    O cartao (decisao 141) e a carreira inteira - existe antes de qualquer
    noticia e junta sozinho o que a coleta trouxer dela. O bloco de favorito,
    que substituiu o mural lateral, continua como era: um item que eu marquei
    com a estrela, com a linha do tempo e a proxima acao.
    """
    cartoes = servico.acompanhamentos.cartoes()
    verificacao = servico.acompanhamentos.verificacao()
    minutos = servico.acompanhamentos.minutos_para_liberar()
    texto_do_recado = RECADOS_DO_ACOMPANHANDO.get(recado)
    if recado == "cedo":
        texto_do_recado = (f"A última verificação foi há pouco. O botão volta "
                           f"em {minutos} minuto(s).")
    return templates.TemplateResponse(
        request=request,
        name="acompanhando.html",
        context={
            "cartoes": cartoes,
            "verificacao": verificacao,
            "novidades_da_verificacao": servico.acompanhamentos.novidades_desde(
                verificacao.get("inicio"), cartoes),
            "minutos_para_liberar": minutos,
            "recado": texto_do_recado,
            "blocos": meus_favoritos.blocos(),
            "importantes": linha_do_tempo.EVENTOS_IMPORTANTES,
            "rotulo_anel": ROTULO_DO_ANEL,
            "rotulo_situacao": SITUACAO_LEGIVEL,
        },
    )


@app.post("/vigia/verificar")
def vigia_verificar():
    """[Verificar agora] do vigia do edital (PRF-95, O-10): confere as
    paginas oficiais do `vigia.yml` e volta para a Hoje, que diz o que mudou."""
    servico.vigia.verificar()
    return RedirectResponse("/hoje#vigia", status_code=303)


@app.post("/acompanhando/verificar")
def acompanhando_verificar():
    """O botao "Verificar atualizacoes": a coleta agora, em segundo plano."""
    resultado = servico.acompanhamentos.iniciar_verificacao()
    return RedirectResponse(f"/acompanhando?recado={resultado}", status_code=303)


@app.post("/acompanhando/visto")
def acompanhando_visto(nome: str = Form("")):
    """Zera o 🔔 de um cartao."""
    servico.acompanhamentos.marcar_visto(nome)
    return RedirectResponse("/acompanhando?recado=visto", status_code=303)


@app.post("/acompanhando/pesquisa/{pesquisa_id}")
def acompanhando_conferir(pesquisa_id: str, confere: str = Form("")):
    """Eu li a fonte da pesquisa: confere, nao confere - ou nao interessa,
    que tira do cartao o que nao e concurso sem dizer que esta errado."""
    if confere == "ignorar":
        servico.acompanhamentos.nao_interessa(pesquisa_id)
    else:
        servico.acompanhamentos.conferir(pesquisa_id, confere == "sim")
    return RedirectResponse("/acompanhando?recado=conferida", status_code=303)


@app.get("/estudar")
def estudar():
    """Estudar e treinar: abre no Simulado. Macetes foi para a Revisao."""
    return RedirectResponse("/simulado", status_code=303)


@app.get("/revisao", response_class=HTMLResponse)
def revisao_secao(request: Request):
    """Meus erros (navegacao nova, etapa 4 da PRF-58; PRF-64): toda questao
    real que eu errei da ultima vez entra sozinha, por materia e assunto. O
    caderno anotado a mao continua em /erros."""
    return templates.TemplateResponse(
        request=request, name="meus_erros.html",
        context={"e": servico.meus_erros.montar(),
                 # A ultima anotacao do tema de cada ficha (PRF-122).
                 "historicos": servico.notas_da_faixa.historicos(),
                 "ultima_do_tema": servico.notas_da_faixa.do_tema_com_o_dia,
                 # O treino do que eu confundi (PRF-93, O-08): os nos dos erros
                 # marcados "Confundi", numa rodada intercalada.
                 "confundidos": servico.confundi.nos_confundidos()},
    )


@app.post("/revisao/confundi")
def revisao_confundi():
    """[Treinar o que eu confundi] (PRF-93, O-08): um item de cada tema
    confundido por vez, reais nunca feitas e, onde acabam, o C/E da IA."""
    hoje = servico.cronograma.hoje_local()
    rodada = servico.confundi.criar_rodada(
        hoje, reserva_chaves=servico.composicao.reserva_das_que_medem(hoje).chaves)
    if rodada is None:
        return RedirectResponse("/revisao", status_code=303)
    return RedirectResponse(f"/simulado/{rodada.id}", status_code=303)


@app.post("/revisao/refazer")
def revisao_refazer(materia: str = Form("")):
    """O "Refazer": uma rodada com os erros da materia (ou todos). Acertou,
    a questao sai de Meus erros; errou, fica."""
    rodada = servico.meus_erros.criar_rodada(materia.strip() or None)
    if rodada is None:
        return RedirectResponse("/revisao", status_code=303)
    return RedirectResponse(f"/simulado/{rodada.id}", status_code=303)


# --- o caderno de erros -------------------------------------------------------
# A tela e o formulario. A regra da revisao (1-7-30) mora em servico/erros.py;
# aqui so entra o que e de tela: o filtro, o "volta para onde eu estava" e a
# recusa aparecendo na propria pagina em vez de num 500.


def _erro_de_data(valor: str | None) -> tuple[date | None, str | None]:
    """Data de query string: vazia vira None, lixo vira aviso na tela."""
    if not valor:
        return None, None
    try:
        return date.fromisoformat(valor), None
    except ValueError:
        return None, f"Data inválida: {valor!r}. Use AAAA-MM-DD."


@app.get("/erros", response_class=HTMLResponse)
def erros_anotados(
    request: Request,
    materia: str | None = None,
    motivo: str | None = None,
    situacao: str | None = None,
    semana: str | None = None,
):
    """O caderno de erros: o que me derruba, e o que esta para rever hoje."""
    materia = (materia or "").strip() or None
    motivo = (motivo or "").strip() or None
    situacao = (situacao or "").strip() or servico.erros.SITUACAO_PADRAO
    if situacao not in servico.erros.SITUACOES:
        situacao = servico.erros.SITUACAO_PADRAO
    da_semana, aviso = _erro_de_data(semana)

    hoje = servico.cronograma.hoje_local()
    lista = servico.erros.listar(materia=materia, motivo=motivo,
                                situacao=situacao, semana=da_semana, hoje=hoje)
    # As contagens do topo saem de TODOS os erros do recorte de materia,
    # motivo e semana - e nao do que esta vencido hoje. "O que mais te
    # derruba" e uma pergunta sobre o caderno inteiro.
    do_recorte = servico.erros.listar(materia=materia, motivo=motivo,
                                      situacao="todos", semana=da_semana, hoje=hoje)
    por_materia, por_motivo = servico.erros.o_que_mais_derruba(do_recorte)

    return templates.TemplateResponse(
        request=request,
        name="erros.html",
        context={
            "erros": lista,
            "hoje": hoje,
            "materia": materia,
            "motivo": motivo,
            "situacao": situacao,
            "semana": da_semana,
            "aviso": aviso,
            "por_materia": por_materia,
            "por_motivo": por_motivo,
            "total_do_recorte": len(do_recorte),
            "materias": servico.erros.materias_do_caderno(),
            "para_rever": servico.erros.quantos_para_rever(hoje),
            "volta": _caminho_de_volta(request),
            "semana_de_ate": servico.erros.semana_de(da_semana) if da_semana else None,
        },
    )


def _caminho_de_volta(request: Request) -> str:
    """O endereco desta pagina, para o formulario saber para onde voltar."""
    consulta = urlencode([(k, v) for k, v in request.query_params.multi_items()])
    return request.url.path + (f"?{consulta}" if consulta else "")


@app.get("/erros/novo", response_class=HTMLResponse)
def erro_novo(
    request: Request,
    data: str | None = None,
    materia: str | None = None,
    assunto: str | None = None,
    volta: str | None = None,
    fonte: str | None = None,
    referencia: str | None = None,
    motivo: str | None = None,
    no: list[str] = Query(default=[]),
    simulado: int | None = None,
    questao: int | None = None,
):
    """O formulario, aceitando tudo pre-preenchido pelo endereco.

    E assim que o botao "Anotar erro" de cada faixa da tela Hoje funciona: ele
    manda a data do dia, a materia e o assunto da faixa, e a volta com a
    ancora da propria faixa. Sem isso, anotar um erro custava tres campos
    digitados de novo - e erro que custa some.
    """
    quando, aviso = _erro_de_data(data)
    # Os nos da faixa ou da questao (U21). No fora da arvore e ignorado: o
    # endereco e texto, e o servico recusaria o erro inteiro por ele. Com um
    # no so, o erro ja chega ligado; com varios, eles vao para o topo da
    # lista e eu escolho.
    arvore = set(servico.conteudos.caminhos())
    nos = [n for n in dict.fromkeys(no) if n in arvore]
    return _formulario_de_erro(
        request,
        form={"data_estudo": (quando or servico.cronograma.hoje_local()).isoformat(),
              "materia": (materia or "").strip(),
              "assunto": (assunto or "").strip(),
              "nos_da_faixa": nos,
              **({"conteudo": nos[0]} if len(nos) == 1 else {}),
              # A questao do radar que eu acabei de errar (decisao 142).
              **({"fonte": fonte} if fonte in servico.erros.FONTES else {}),
              **({"motivo": motivo} if motivo in servico.erros.MOTIVOS else {}),
              **({"referencia": referencia.strip()} if referencia else {}),
              # A resposta do radar que eu errei (decisao 174): o motivo que
              # eu gravar aqui volta para ela.
              **({"simulado": simulado, "questao": questao}
                 if simulado and questao else {})},
        volta=volta,
        aviso=aviso,
    )


def _formulario_de_erro(request: Request, form: dict, volta: str | None,
                        erro: str | None = None, aviso: str | None = None,
                        status: int = 200):
    return templates.TemplateResponse(
        request=request,
        name="erro_novo.html",
        status_code=status,
        context={
            "form": form,
            "volta": _volta_interna(volta or "/erros"),
            "erro": erro,
            "aviso": aviso,
            "materias": servico.erros.materias_sugeridas(),
            # O dia em que este erro volta, se eu gravar agora. E a mesma
            # conta do servico, e nao um "+1" escrito no HTML.
            "volta_em": (servico.cronograma.hoje_local()
                         + timedelta(days=servico.erros.INTERVALOS[0])),
        },
    )


@app.post("/erros/novo")
def erro_gravar(
    request: Request,
    data_estudo: str = Form(""),
    materia: str = Form(""),
    assunto: str = Form(""),
    motivo: str = Form(""),
    regra: str = Form(""),
    fonte: str = Form("qconcursos"),
    referencia: str = Form(""),
    conteudo: str = Form(""),
    volta: str = Form(""),
    simulado: str = Form(""),
    questao: str = Form(""),
):
    """Grava o erro e volta para onde eu estava. Recusa aparece na tela."""
    form = {"data_estudo": data_estudo, "materia": materia, "assunto": assunto,
            "motivo": motivo, "regra": regra, "fonte": fonte,
            "referencia": referencia, "conteudo": conteudo,
            "simulado": simulado, "questao": questao}
    quando, aviso = _erro_de_data(data_estudo)
    if aviso:
        return _formulario_de_erro(request, form, volta, erro=aviso, status=400)
    try:
        servico.erros.anotar(
            data_estudo=quando, materia=materia, assunto=assunto, motivo=motivo,
            regra=regra, fonte=fonte, referencia=referencia, conteudo=conteudo,
        )
    except servico.erros.ErroInvalido as recusa:
        return _formulario_de_erro(request, form, volta, erro=str(recusa), status=400)

    # Veio de uma questao do radar (decisao 174): o motivo do caderno vale
    # tambem na resposta - vale o ultimo, e o erro tem um motivo so. O erro
    # ja esta gravado; se a resposta nao aceita (acertada, rodada que mede
    # ainda aberta), o caderno fica como esta.
    if simulado.isdigit() and questao.isdigit():
        try:
            servico.marcar_motivo(int(simulado), int(questao), motivo)
        except servico.MotivoRecusado:
            pass
    return RedirectResponse(_volta_interna(volta or "/erros"), status_code=303)


@app.post("/erros/{ident}/revisar")
def erro_revisar(
    request: Request,
    ident: int,
    resultado: str = Form(""),
    volta: str = Form(""),
):
    """Os botoes "Ja sei" e "Ainda erro" de cada erro vencido."""
    destino = _volta_interna(volta or "/erros")
    try:
        servico.erros.revisar(ident, resultado)
    except servico.erros.ErroInvalido:
        # Erro que nao existe mais (apagado noutra aba) ou botao desconhecido:
        # a lista recarregada ja conta a verdade, e 500 aqui nao ajuda ninguem.
        return RedirectResponse(destino, status_code=303)
    return RedirectResponse(destino, status_code=303)


@app.get("/mais", response_class=HTMLResponse)
def mais(request: Request):
    """Fontes e evidencias: de onde vem cada dado, e onde mudar as regras."""
    return templates.TemplateResponse(
        request=request,
        name="mais.html",
        context={
            "cobertura": servico.coleta.cobertura_do_historico(),
            "leis_conferidas": leis.mudancas_conferidas(),
            "leis_por_conferir": leis.mudancas_por_conferir(),
            "auditoria_existe": auditoria.caminho_padrao().exists(),
            "auditoria_gerada_em": auditoria.data_do_relatorio(),
            # Como foi o ultimo backup automatico. Aparece aqui, e nao na
            # home, porque backup nao e estudo: e manutencao - mas falha de
            # backup em silencio e como nao ter backup.
            "backup": automacao.ultimo_backup(),
        },
    )


@app.get("/auditoria", response_class=HTMLResponse)
def relatorio_de_auditoria(request: Request):
    """O docs/auditoria.md como esta, num <pre>: sem renderizar Markdown.

    Sem arquivo, a pagina diz como gerar - e responde 200, porque "ainda nao
    rodei a auditoria" e um estado normal, e nao um erro.
    """
    caminho = auditoria.caminho_padrao()
    texto = caminho.read_text(encoding="utf-8") if caminho.exists() else None
    return templates.TemplateResponse(
        request=request,
        name="auditoria.html",
        context={
            "texto": texto,
            "gerada_em": auditoria.data_do_relatorio(caminho),
        },
    )




@app.get("/macetes", response_class=HTMLResponse)
def macetes(
    request: Request,
    banca: str | None = None,
    cargo: str | None = None,
    tema: str | None = None,
):
    """O que a banca costuma cobrar no recorte pedido.

    Os tres campos chegam como texto, e vazio vira None: formulario HTML manda
    todo campo, inclusive o que ficou em branco.
    """
    banca = (banca or "").strip() or None
    cargo = (cargo or "").strip() or None
    tema = (tema or "").strip() or None

    # Sem banca escolhida a pagina nao calcula nada: o retrato do acervo
    # inteiro misturava bancas e nao respondia pergunta nenhuma.
    analise = (
        servico.analisar_banca(banca=banca, cargo=cargo, tema=tema)
        if banca else servico.macetes.Analise()
    )
    composicao = servico.composicao_do_caderno(banca) if banca else []

    # A pizza precisa de um TODO real: somar "questoes por caderno" de
    # materias que caem em provas diferentes daria 81 numa prova de 40. Entao
    # a fatia e a participacao no total de questoes, e o numero por prova vai
    # na legenda, que e onde ele ajuda.
    fatias_do_caderno = servico.macetes.fatias(
        [(f.materia, f.total) for f in composicao],
        extras={f.materia: f.por_caderno for f in composicao},
        provas={f.materia: f.cadernos for f in composicao},
    )
    fatias_de_assunto = (
        servico.macetes.fatias(
            [(a.nome, a.questoes) for a in analise.retrato.assuntos]
        )
        if analise.retrato else []
    )

    # Quando eu digito um cargo, a pergunta seguinte e "o acervo tem prova
    # disso?". Para Guarda Municipal e Policia Penal a resposta e nao, e a
    # tela precisa dizer isso em vez de mostrar recorte vazio.
    parecidas = servico.provas_parecidas(cargo, banca=banca) if cargo else []
    recado = servico.recado_sobre_o_cargo(cargo, parecidas) if cargo else ""

    return templates.TemplateResponse(
        request=request,
        name="macetes.html",
        context={
            # A Central de Macetes vem primeiro: e ela que fala da MINHA
            # prova. O recorte por banca, embaixo, e para explorar.
            "cartoes": servico.cartoes.cartoes(),
            "leis_conferidas": leis.mudancas_conferidas(),
            "leis_por_conferir": leis.mudancas_por_conferir(),
            "analise": analise,
            "parecidas": parecidas,
            "recado_do_cargo": recado,
            "composicao": composicao,
            "total_da_composicao": macetes_puros.total_da_composicao(composicao),
            "fatias_do_caderno": fatias_do_caderno,
            "fatias_de_assunto": fatias_de_assunto,
            "bancas": servico.bancas_com_questao(),
            "bancas_sem_acervo": servico.bancas_sem_acervo(),
            "banca": banca,
            "cargo": cargo,
            "tema": tema,
        },
    )


@app.get("/macetes/{impressao}/questoes", response_class=HTMLResponse)
def questoes_do_macete(request: Request, impressao: str):
    """[Ver questoes reais relacionadas]: o macete de IA ao lado da prova.

    E aqui que eu confiro o 🟣 contra o 🟢 - a questao como a banca escreveu,
    com o gabarito definitivo. Macete que nao existe, ou que perdeu a fonte ou
    a procedencia no arquivo, da 404: ele tambem nao aparece nos cartoes.
    """
    achado = servico.cartoes.questoes_do_macete(impressao)
    if achado is None:
        raise HTTPException(status_code=404)
    macete, relacionadas = achado
    return templates.TemplateResponse(
        request=request,
        name="macete_questoes.html",
        context={
            "macete": macete,
            "relacionadas": relacionadas,
            "lei": leis.da_materia(macete.get("materia")),
            "leis_conferidas": leis.mudancas_conferidas(),
            "leis_por_conferir": leis.mudancas_por_conferir(),
        },
    )


@app.get("/certo-errado", response_class=HTMLResponse)
def certo_errado(request: Request, no: list[str] = Query(default=[]),
                 titulo: str | None = None):
    """Os itens de Certo/Errado do tema, para conferir o assunto (decisao
    PMSC-19). So leitura: o gabarito abre no clique, e nada e gravado - o
    Certo/Errado nao mede nem entra no treino. O no fora da arvore e
    ignorado, como no formulario de erro."""
    arvore = set(servico.conteudos.caminhos())
    nos = [n for n in dict.fromkeys(no) if n in arvore]
    return templates.TemplateResponse(
        request=request,
        name="certo_errado.html",
        context={
            "titulo": (titulo or "").strip() or None,
            "nos": nos,
            "itens": servico.certo_errado.do_tema(nos),
            "leis_por_conferir": leis.mudancas_por_conferir(),
        },
    )


# --- pagina que nao existe --------------------------------------------------

# Quando este processo comecou. Serve para uma pergunta so, mas importante:
# o codigo em disco mudou depois que o servidor subiu?
SUBIU_EM = time.time()


def _codigo_mudou_depois_de_subir() -> bool:
    """Ha arquivo .py mais novo que o processo em execucao?

    O sintoma que isto explica e confuso: o link aparece na pagina mas da 404.
    O template e lido do disco a cada visita, entao o link NOVO aparece; o
    codigo Python foi carregado uma vez, na partida, entao a rota NOVA nao
    existe. Quem ve so o {"detail":"Not Found"} nao tem como adivinhar isso.
    """
    raiz = Path(__file__).resolve().parent.parent
    return any(
        arquivo.stat().st_mtime > SUBIU_EM for arquivo in raiz.rglob("*.py")
    )


@app.exception_handler(RequestValidationError)
def parametro_invalido(request: Request, excecao: RequestValidationError):
    """O endereco ou o formulario com um valor que nao serve (/simulado/abc)
    respondia JSON cru com 422 (PRF-96, auditoria P-59). No endereco, e uma
    pagina que nao existe: a mesma tela do 404. No formulario, o recado."""
    if request.method == "GET":
        return pagina_nao_encontrada(request, HTTPException(status_code=404))
    campos = ", ".join(str(erro.get("loc", ["?"])[-1]) for erro in excecao.errors())
    return HTMLResponse(f"<p>Não gravei: o campo {escape(campos)} veio com um valor que não serve. "
                        "Volte e confira.</p>", status_code=400)


@app.exception_handler(404)
def pagina_nao_encontrada(request: Request, excecao: HTTPException):
    """Explica o 404 em portugues, e diz o que fazer quando da para saber."""
    return templates.TemplateResponse(
        request=request,
        name="404.html",
        status_code=404,
        context={
            "caminho": request.url.path,
            "servidor_velho": _codigo_mudou_depois_de_subir(),
        },
    )


# --- calendario (fase 2.2) --------------------------------------------------

@app.get("/calendario", response_class=HTMLResponse)
def calendario(request: Request):
    """Explica para que serve o arquivo, e mostra o que vai entrar na agenda.

    Antes o link da barra baixava o .ics direto, e um arquivo que aparece do
    nada nao diz o que e nem o que fazer com ele.
    """
    return templates.TemplateResponse(
        request=request,
        name="calendario.html",
        context={"eventos": servico.eventos_do_calendario()},
    )


@app.get("/calendario.ics")
def calendario_ics():
    """Os prazos em formato de calendario, para assinar no celular.

    Servido como arquivo, e nao como pagina: o celular reconhece o tipo e
    oferece importar. O nome termina em .ics porque e por ele que o Android
    decide qual aplicativo abre.
    """
    from fastapi.responses import Response

    return Response(
        content=servico.calendario_ics(),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="radar.ics"'},
    )
