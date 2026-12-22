"""Exportar e importar o banco como JSON.

Por que isto existe: a coleta diaria roda no GitHub Actions e precisa guardar
o resultado em algum lugar. Commitar o arquivo .db do SQLite funcionaria, mas
git guarda uma copia inteira de cada arquivo binario a cada commit — em um ano
seriam 365 copias do banco dentro do repositorio.

O JSON resolve os dois lados: e texto, entao o git guarda so a diferenca, e o
diff do commit diario fica legivel — da para abrir e ver exatamente quais
concursos entraram naquele dia.

Fluxo no Actions:  importar -> coletar -> exportar -> commit do JSON
"""
import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from radar import config
from radar.util import gravar_texto, ler_json
from radar.db import criar_tabelas, sessao
from radar.questoes import chave_da_questao
from radar.models import (
    Concurso,
    DataHoraUTC,
    ErroAnotado,
    EstadoDoDia,
    EstudoExtra,
    NotaDaSemana,
    Evento,
    QuestaoDeProva,
    QuestaoGerada,
    RegistroDoDia,
    RespostaDeSimulado,
    Simulado,
)

log = logging.getLogger(__name__)

# Colunas exportadas, em ordem fixa. Ordem fixa e chave ordenada deixam o
# arquivo estavel: mudou o diff, mudou o dado de verdade.
COLUNAS = [c.name for c in Concurso.__table__.columns if c.name != "id"]

# Quais delas sao data, perguntado ao PROPRIO modelo.
#
# Isto ja foi uma lista escrita a mao, e ela envelheceu calada: `avisado_em`
# entrou na fase 2 e `detalhado_em` na 2.5, nenhuma das duas foi acrescentada
# ali, e o `radar importar` passou a quebrar com "'str' object has no attribute
# 'tzinfo'" - a data voltava do JSON como texto. Na minha maquina isso nao
# aparecia, porque o banco ja existia; no GitHub Actions, que comeca sem banco
# todo dia, a coleta diaria falhava.
COLUNAS_DE_DATA = frozenset(
    c.name for c in Concurso.__table__.columns if isinstance(c.type, DataHoraUTC)
)


# O mesmo para a linha do tempo. Ela vive em arquivo proprio porque e outra
# coisa: `concursos.json` e o AGORA de cada concurso, e este aqui e o caminho
# que ele percorreu. Juntar os dois num arquivo so faria cada evento novo
# reescrever a linha do concurso inteira no diff.
COLUNAS_DE_EVENTO = [c.name for c in Evento.__table__.columns if c.name != "id"]

DATAS_DE_EVENTO = frozenset(
    c.name for c in Evento.__table__.columns if isinstance(c.type, DataHoraUTC)
)

# Como se reconhece que dois eventos sao o mesmo. O `id` nao serve: ele e
# autoincremental e cada maquina numera do seu jeito, entao o meu evento 7 e o
# do robo sao coisas diferentes. Estes quatro campos juntos sao o que descreve
# o acontecimento - e eventos gerados pela mesma coleta em maquinas diferentes
# coincidem nos quatro.
CHAVE_DO_EVENTO = ("concurso_url", "tipo", "data", "descricao")


def caminho_padrao() -> Path:
    return config.diretorio_dados() / "concursos.json"


def caminho_dos_eventos() -> Path:
    return config.diretorio_dados() / "eventos.json"


def _serializar(valor: Any) -> Any:
    return valor.isoformat() if isinstance(valor, datetime) else valor


def _desserializar(coluna: str, valor: Any, datas=None) -> Any:
    if valor is None:
        return None
    if coluna in (COLUNAS_DE_DATA if datas is None else datas):
        return datetime.fromisoformat(valor)
    return valor


def exportar(caminho: Path | None = None) -> int:
    """Escreve o banco inteiro no JSON. Devolve quantos registros gravou."""
    criar_tabelas()
    destino = caminho or caminho_padrao()

    with sessao() as s:
        # ordenado pela url para o diff nao embaralhar a cada execucao
        concursos = list(s.scalars(select(Concurso).order_by(Concurso.url)))
        linhas = [
            {coluna: _serializar(getattr(c, coluna)) for coluna in COLUNAS}
            for c in concursos
        ]

    destino.parent.mkdir(parents=True, exist_ok=True)
    gravar_texto(destino,
        json.dumps(linhas, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return len(linhas)


# Estes dois campos tem DONO, e o dono e esta maquina. So eu mexo neles, pela
# web ou pela CLI; o robo do GitHub nunca escreve um favorito nem uma nota -
# ele so carrega os meus de um lado para o outro.
#
# Por isso o importar nao os atualiza: em concurso que ja existe aqui, o que
# esta no banco e a verdade, e o JSON e uma copia possivelmente velha. A
# primeira versao desta regra era mais fraca - "valor vazio nao apaga" - e
# tornava IMPOSSIVEL desmarcar: eu tirava a estrela, o sincronizar importava o
# JSON que ainda a tinha, e ela voltava.
#
# Eles sao escritos numa unica situacao: quando o concurso nao existe no banco
# local. E o computador novo, ou a reinstalacao - ali o JSON e tudo que existe,
# e e dele que os meus favoritos voltam.
CAMPOS_SO_MEUS = ("interesse", "notas")

# Estes dois tambem sao meus, mas eles acompanham um campo que a coleta
# escreve - o salario e o municipio. Para eles continua valendo a regra mais
# fraca: valor vazio no JSON nao apaga a marca que esta no banco.
CAMPOS_MEUS = ("salario_manual", "municipio_confirmado")

#: O que conta como "o JSON nao trouxe nada aqui".
VAZIOS = (None, "", False)


def importar(caminho: Path | None = None) -> int:
    """Recria o banco a partir do JSON. Devolve quantos registros leu.

    Nao apaga o que ja existe: casa pela url e atualiza. Rodar duas vezes da
    no mesmo resultado.

    O favorito e a nota (`CAMPOS_SO_MEUS`) so entram em concurso que AINDA NAO
    existe aqui - computador novo, ou reinstalacao. Em concurso que ja existe,
    o banco local manda e o JSON nao encosta: e isso que permite desmarcar.
    """
    origem = caminho or caminho_padrao()
    if not origem.exists():
        return 0

    criar_tabelas()
    linhas = json.loads(origem.read_text(encoding="utf-8"))

    with sessao() as s:
        for linha in linhas:
            concurso = s.scalar(select(Concurso).where(Concurso.url == linha["url"]))
            ja_existia = concurso is not None
            if concurso is None:
                concurso = Concurso(url=linha["url"])
                s.add(concurso)

            for coluna in COLUNAS:
                if coluna == "url" or coluna not in linha:
                    continue

                # Favorito e nota de concurso que ja esta aqui: o banco manda.
                if coluna in CAMPOS_SO_MEUS and ja_existia:
                    continue

                valor = _desserializar(coluna, linha[coluna])

                # Campo meu com o JSON vazio: o que esta no banco fica.
                if (
                    coluna in CAMPOS_MEUS
                    and valor in VAZIOS
                    and getattr(concurso, coluna) not in VAZIOS
                ):
                    continue
                setattr(concurso, coluna, valor)

    return len(linhas)


def exportar_eventos(caminho: Path | None = None) -> int:
    """Escreve a linha do tempo inteira no JSON. Devolve quantos gravou.

    Existe porque o robo do GitHub reconstroi o banco a partir do JSON a cada
    execucao: sem este arquivo ele nasce sem linha do tempo nenhuma, e nao tem
    como saber o que ja mudou - nem o que ja avisou.
    """
    criar_tabelas()
    destino = caminho or caminho_dos_eventos()

    with sessao() as s:
        # A ordem e a da leitura: por concurso, e dentro dele do mais antigo
        # para o mais novo. Ordem fixa faz o diff do commit diario mostrar so
        # as linhas que entraram.
        eventos = list(s.scalars(
            select(Evento).order_by(Evento.concurso_url, Evento.data, Evento.id)
        ))
        linhas = [
            {coluna: _serializar(getattr(e, coluna)) for coluna in COLUNAS_DE_EVENTO}
            for e in eventos
        ]

    destino.parent.mkdir(parents=True, exist_ok=True)
    gravar_texto(destino,
        json.dumps(linhas, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return len(linhas)


def _chave(linha: dict) -> tuple:
    """A identidade do evento, para saber se ele ja esta no banco."""
    return tuple(
        _desserializar(coluna, linha.get(coluna), DATAS_DE_EVENTO)
        for coluna in CHAVE_DO_EVENTO
    )


def importar_eventos(caminho: Path | None = None) -> int:
    """Traz a linha do tempo do JSON. Devolve quantos eventos ENTRARAM.

    Evento que ja existe nao entra de novo - a comparacao e pelos quatro
    campos de `CHAVE_DO_EVENTO`, e nao pelo id, que cada maquina numera do
    seu jeito. Rodar duas vezes da no mesmo resultado.

    Do que ja existe, uma coisa e aproveitada: o `avisado_em`. Se o outro lado
    ja mandou aquele evento no Telegram e eu ainda nao, a marca dele vale -
    e assim que a fila de avisos passa a ser uma so em vez de duas.
    """
    origem = caminho or caminho_dos_eventos()
    if not origem.exists():
        return 0

    criar_tabelas()
    linhas = json.loads(origem.read_text(encoding="utf-8"))
    novos = 0

    with sessao() as s:
        existentes = {
            tuple(getattr(e, coluna) for coluna in CHAVE_DO_EVENTO): e
            for e in s.scalars(select(Evento))
        }

        for linha in linhas:
            ja_tenho = existentes.get(_chave(linha))
            if ja_tenho is not None:
                avisado = _desserializar(
                    "avisado_em", linha.get("avisado_em"), DATAS_DE_EVENTO
                )
                if avisado and ja_tenho.avisado_em is None:
                    ja_tenho.avisado_em = avisado
                continue

            evento = Evento(**{
                coluna: _desserializar(coluna, linha.get(coluna), DATAS_DE_EVENTO)
                for coluna in COLUNAS_DE_EVENTO
            })
            s.add(evento)
            existentes[_chave(linha)] = evento
            novos += 1

    return novos


# --- o assunto pago (etapa 14) ----------------------------------------------
#
# Este e o unico dado do projeto que custou dinheiro para existir. Ate aqui ele
# morava so no banco local: refazer o banco, ou trocar de computador, e eu
# pagaria de novo pela mesma questao. O arquivo existe para isso nao acontecer
# nunca - pago uma vez na vida por enunciado.
#
# A chave e a IMPRESSAO do enunciado, e nao o id nem a url da prova. O id muda
# quando o banco e reconstruido, e a mesma pergunta aparece em varios cadernos:
# a impressao e o que diz que duas questoes sao a mesma pergunta, e e por ela
# que uma classificacao paga rotula todas as copias.

def caminho_dos_assuntos() -> Path:
    return config.diretorio_dados() / "assuntos.json"


def exportar_assuntos(caminho: Path | None = None) -> int:
    """Grava o assunto pago de cada enunciado, com a procedencia. Quantos."""
    criar_tabelas()
    destino = caminho or caminho_dos_assuntos()

    with sessao() as s:
        achados = s.execute(
            select(
                QuestaoDeProva.impressao,
                QuestaoDeProva.assunto,
                QuestaoDeProva.materia,
                QuestaoDeProva.assunto_modelo,
                QuestaoDeProva.assunto_em,
            )
            .where(QuestaoDeProva.assunto.is_not(None))
            .where(QuestaoDeProva.assunto_modelo.is_not(None))
            .distinct()
        ).all()

    # Um enunciado, um assunto. Ordenado para o diff do commit ficar estavel, e
    # com o primeiro vencendo se o banco discordar de si mesmo - duas execucoes
    # tem que escrever o mesmo arquivo.
    por_enunciado: dict[str, dict] = {}
    for impressao, assunto, materia, modelo, quando in sorted(
        achados, key=lambda linha: linha[0]
    ):
        por_enunciado.setdefault(impressao, {
            "impressao": impressao,
            "assunto": assunto,
            "materia": materia,
            "modelo": modelo,
            "classificado_em": _serializar(quando),
        })

    linhas = list(por_enunciado.values())
    destino.parent.mkdir(parents=True, exist_ok=True)
    gravar_texto(destino,
        json.dumps(linhas, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return len(linhas)


def _tem_origem(linha: dict) -> bool:
    """A linha do arquivo diz de onde o assunto veio?

    Precisa das duas coisas: QUAL modelo classificou e QUANDO. Uma so nao
    serve - "claude-haiku" sem data nao diz se foi uma chamada ou uma
    lembranca, e uma data sem modelo nao diz nada.
    """
    return bool(linha.get("modelo")) and bool(linha.get("classificado_em"))


def assuntos_sem_origem(caminho: Path | None = None) -> list[str]:
    """As impressoes do arquivo que nao dizem de onde vieram.

    Existe para a CLI poder contar em voz alta quantas foram recusadas, em vez
    de importar menos do que o arquivo tem e ficar quieta.
    """
    origem = caminho or caminho_dos_assuntos()
    if not origem.exists():
        return []

    linhas = json.loads(origem.read_text(encoding="utf-8")) or []
    return [
        linha.get("impressao") or "?"
        for linha in linhas
        if linha.get("assunto") and not _tem_origem(linha)
    ]


def importar_assuntos(caminho: Path | None = None) -> int:
    """Devolve ao banco o assunto ja pago. Quantas linhas do banco mudaram.

    Vale para TODAS as questoes de mesmo enunciado, como na hora de gravar: o
    que foi pago uma vez rotula todas as copias daquela pergunta no acervo.

    O arquivo manda: ele e o registro do que foi comprado, e o banco local
    pode ter sido refeito do zero minutos atras.

    **Linha sem procedencia e RECUSADA.** Em 24/09/2026 este arquivo carregava
    93 assuntos que nunca passaram pela API, e nada no formato deixava isso
    aparecer. Agora deixa: sem `modelo` e `classificado_em`, a linha nao entra
    no banco - nem que alguem a escreva a mao e faca commit.
    """
    origem = caminho or caminho_dos_assuntos()
    if not origem.exists():
        return 0

    criar_tabelas()
    linhas = json.loads(origem.read_text(encoding="utf-8"))
    if not linhas:
        return 0

    mudadas = 0
    recusadas = 0
    antigas = []
    with sessao() as s:
        for linha in linhas:
            impressao, assunto = linha.get("impressao"), linha.get("assunto")
            if not impressao or not assunto:
                continue
            if not _tem_origem(linha):
                recusadas += 1
                continue

            quando = _desserializar(
                "classificado_em", linha.get("classificado_em"),
                {"classificado_em"},
            )
            for questao in s.scalars(
                select(QuestaoDeProva).where(QuestaoDeProva.impressao == impressao)
            ):
                if questao.assunto != assunto:
                    questao.assunto = assunto
                    questao.assunto_modelo = linha.get("modelo")
                    questao.assunto_em = quando
                    mudadas += 1
            antigas.append((impressao, linha.get("materia"), assunto,
                            linha.get("modelo"), quando))

    # O formato antigo vira tambem classificacao (Etapa 2): o que casa com um
    # no da arvore e ligado, o resto fica pendente na materia. Importado aqui
    # dentro porque o `servico` ja depende deste arquivo.
    # O arquivo antigo e pela impressao do enunciado; a classificacao, pela
    # chave da questao inteira: vale para cada questao daquele enunciado.
    from radar.servico import classificacoes
    for impressao, materia, assunto, modelo, quando in antigas:
        for chave in classificacoes.chaves_da_impressao(impressao):
            classificacoes.do_texto_antigo(chave, materia, assunto, modelo, quando)

    if recusadas:
        log.warning(
            "%d assunto(s) recusados: o arquivo nao diz de onde vieram", recusadas
        )
    return mudadas


# --- as questoes que a IA escreveu ------------------------------------------
#
# Arquivo proprio, versionado, pelo mesmo motivo do assunto pago: elas
# custaram dinheiro e moravam so no banco local, que e reconstruivel e
# descartavel. Perder o arquivo e pagar de novo pela mesma questao.
#
# A chave e a IMPRESSAO do enunciado, e nao o id: o id muda quando o banco e
# refeito, e a impressao e o que diz que duas perguntas sao a mesma pergunta.
#
# O `rejeitada` vai junto de proposito. Ele e meu, nao da IA: e o registro de
# que eu li aquela questao e disse que estava errada. Sem ele no arquivo, um
# banco refeito me devolveria ao sorteio tudo que eu ja tinha descartado.

COLUNAS_DE_GERADA = [
    c.name for c in QuestaoGerada.__table__.columns if c.name != "id"
]

DATAS_DE_GERADA = frozenset(
    c.name for c in QuestaoGerada.__table__.columns
    if isinstance(c.type, DataHoraUTC)
)


def caminho_das_geradas() -> Path:
    return config.diretorio_dados() / "questoes_geradas.json"


def exportar_geradas(caminho: Path | None = None) -> int:
    """Grava as questoes geradas no JSON. Devolve quantas gravou."""
    criar_tabelas()
    destino = caminho or caminho_das_geradas()

    with sessao() as s:
        questoes = list(s.scalars(
            select(QuestaoGerada).order_by(QuestaoGerada.impressao)
        ))
        linhas = [
            {coluna: _serializar(getattr(q, coluna)) for coluna in COLUNAS_DE_GERADA}
            for q in questoes
        ]

    destino.parent.mkdir(parents=True, exist_ok=True)
    gravar_texto(destino,
        json.dumps(linhas, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return len(linhas)


def importar_geradas(caminho: Path | None = None) -> int:
    """Devolve ao banco as questoes que ja foram geradas. Quantas entraram.

    O arquivo manda: ele e o registro do que foi comprado, e o banco local
    pode ter sido refeito do zero minutos atras. Questao que ja existe aqui
    tem so o `rejeitada` atualizado - o resto do texto nao muda mais depois de
    escrito, e reescrever seria arriscar perder o que esta na tela.
    """
    origem = caminho or caminho_das_geradas()
    if not origem.exists():
        return 0

    criar_tabelas()
    linhas = json.loads(origem.read_text(encoding="utf-8"))
    if not linhas:
        return 0

    novas = 0
    with sessao() as s:
        existentes = {
            q.impressao: q for q in s.scalars(select(QuestaoGerada))
        }
        for linha in linhas:
            impressao = linha.get("impressao")
            if not impressao or not linha.get("enunciado"):
                continue
            # A mesma porta do assunto pago: sem dizer quem escreveu e
            # quando, a linha nao entra - nem escrita a mao no arquivo.
            if not linha.get("modelo") or not linha.get("criada_em"):
                log.warning("questao gerada sem procedencia recusada: %s", impressao)
                continue

            ja = existentes.get(impressao)
            if ja is not None:
                if linha.get("rejeitada") and not ja.rejeitada:
                    ja.rejeitada = True
                # A ligacao ao no da arvore (Etapa 2) chega depois do texto:
                # e a unica outra coisa que a linha do arquivo pode trazer.
                if linha.get("conteudo") and not ja.conteudo:
                    ja.conteudo = linha["conteudo"]
                # A conferencia na lei (PRF-95) tambem: so preenche o vazio.
                if linha.get("conferida_na_lei_em") and ja.conferida_na_lei_em is None:
                    ja.conferida_na_lei_em = _desserializar(
                        "conferida_na_lei_em", linha["conferida_na_lei_em"], DATAS_DE_GERADA)
                # O nivel tambem chega depois (decisao 151): a classificacao
                # das antigas feita em outra maquina. So preenche o vazio.
                if not ja.nivel:
                    for coluna, valor in _nivel_da_linha(linha, impressao).items():
                        if valor is not None:
                            setattr(ja, coluna, valor)
                continue

            valores = {
                coluna: _desserializar(coluna, linha.get(coluna), DATAS_DE_GERADA)
                for coluna in COLUNAS_DE_GERADA
            }
            valores.update(_nivel_da_linha(linha, impressao))
            s.add(QuestaoGerada(**valores))
            novas += 1

    return novas


COLUNAS_DO_NIVEL = ("nivel", "por_que_o_nivel", "nivel_procedencia", "suspeita")


def _nivel_da_linha(linha: dict, impressao: str) -> dict:
    """As quatro colunas do nivel, como o arquivo traz - ou todas vazias.

    O JSON antigo nao tem a chave, e ai a questao fica "sem nivel". Nivel fora
    da lista (escrito a mao no arquivo) tambem: aproximar seria inventar o que
    a IA nao declarou. A suspeita vale sozinha, porque e sobre a questao.
    """
    from radar import niveis

    vazio = {coluna: None for coluna in COLUNAS_DO_NIVEL}
    vazio["suspeita"] = linha.get("suspeita") or None
    cru = linha.get("nivel")
    if not cru:
        return vazio
    chave = niveis.normalizar(cru)
    if chave is None:
        log.warning("questao gerada %s com nivel fora da lista (%r): fica sem nivel",
                    impressao, cru)
        return vazio
    return {"nivel": chave,
            "por_que_o_nivel": linha.get("por_que_o_nivel") or None,
            "nivel_procedencia": linha.get("nivel_procedencia") or None,
            "suspeita": vazio["suspeita"]}


# --- o meu historico de treino ----------------------------------------------
#
# Das seis tabelas, estas duas eram as unicas que viviam SO no radar.db local:
# todo simulado que eu fiz, e cada resposta que dei, sem copia nenhuma. O
# banco e reconstruivel para tudo o mais - concurso vem da coleta, questao vem
# do PDF - mas o que eu marquei numa questao nao vem de lugar nenhum. Perder o
# arquivo .db era perder a unica medida de se eu estou melhorando.
#
# O `id` nao serve de chave, nem do simulado nem da questao: ele muda quando o
# banco e refeito. O simulado se reconhece pelo `criado_em`, e a questao pelo
# que a identifica de verdade - o caderno e o numero, na questao de prova; a
# impressao, na gerada (que nao tem caderno).

def caminho_dos_simulados() -> Path:
    return config.diretorio_dados() / "simulados.json"


def _resposta_como_linha(resposta: RespostaDeSimulado, s) -> dict:
    """Uma resposta com a questao nomeada pelo que nao muda entre bancos."""
    linha = {
        "ordem": resposta.ordem,
        "gerada": bool(resposta.gerada),
        "escolhida": resposta.escolhida,
        "acertou": resposta.acertou,
        "respondida_em": _serializar(resposta.respondida_em),
    }
    # So quando ha o que dizer: a chave em toda linha mudaria o arquivo
    # inteiro, e a resposta antiga nao tem "nao chutei" - tem "nao se sabe".
    if resposta.chutou is not None:
        linha["chutou"] = resposta.chutou
    # O motivo do erro (decisao 174), pela mesma regra: so quando eu disse.
    if resposta.motivo is not None:
        linha["motivo"] = resposta.motivo
    # A confianca antes da letra (PRF-93), pela mesma regra: so quando marquei.
    if resposta.confianca is not None:
        linha["confianca"] = resposta.confianca
    if resposta.gerada:
        linha["impressao"] = s.scalar(
            select(QuestaoGerada.impressao)
            .where(QuestaoGerada.id == resposta.questao_id)
        )
    else:
        questao = s.get(QuestaoDeProva, resposta.questao_id)
        linha["prova_url"] = questao.prova_url if questao else None
        linha["numero"] = questao.numero if questao else None
        # A chave (enunciado + alternativas) e quem diz QUAL questao foi: o
        # numero muda quando o caderno e relido (decisao 95 viu 26 casos), e
        # refazer o banco ligaria a resposta a outra questao (auditoria de
        # 04/10). O par prova + numero fica de reserva, para arquivo antigo.
        linha["chave"] = (chave_da_questao(questao.enunciado, questao.alternativas)
                          if questao else None)
    return linha


def exportar_simulados(caminho: Path | None = None) -> int:
    """Grava os simulados e as respostas no JSON. Devolve quantos simulados.

    O arquivo so cresce. Simulado que esta no arquivo e nao esta no banco
    FICA no arquivo: e o caso do computador novo, em que o importar ainda nao
    conseguiu trazer a rodada porque as questoes dela nao foram extraidas.
    Exportar ali por cima apagaria o unico lugar em que ela existe.
    """
    criar_tabelas()
    destino = caminho or caminho_dos_simulados()

    with sessao() as s:
        do_banco = {}
        for simulado in s.scalars(select(Simulado)):
            respostas = s.scalars(
                select(RespostaDeSimulado)
                .where(RespostaDeSimulado.simulado_id == simulado.id)
                .order_by(RespostaDeSimulado.ordem)
            )
            criado = _serializar(simulado.criado_em)
            do_banco[criado] = {
                "criado_em": criado,
                "finalizado_em": _serializar(simulado.finalizado_em),
                "filtros": simulado.filtros or {},
                "respostas": [_resposta_como_linha(r, s) for r in respostas],
            }

    # Estragado, o espelho e guardado ao lado e refeito do banco (PRF-96, P-36):
    # antes, o JSON cortado fazia todo "encerrar" dar erro 500.
    ja_no_arquivo = {linha["criado_em"]: linha for linha in ler_json(destino, [])}

    # O banco manda no que ele tem; o arquivo guarda o que o banco nao tem.
    juntos = {**ja_no_arquivo, **do_banco}
    linhas = [juntos[chave] for chave in sorted(juntos)]

    destino.parent.mkdir(parents=True, exist_ok=True)
    gravar_texto(destino,
        json.dumps(linhas, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return len(linhas)


def _id_da_questao(s, linha: dict) -> int | None:
    """O id que a questao da resposta tem NESTE banco, ou None."""
    if linha.get("gerada"):
        return s.scalar(
            select(QuestaoGerada.id)
            .where(QuestaoGerada.impressao == linha.get("impressao"))
        )
    chave = linha.get("chave")
    if chave:
        # Pela chave (decisao 103), primeiro no mesmo caderno: a mesma
        # questao reaparece em cadernos de outros cargos, e a resposta foi
        # dada neste.
        mesmo_caderno = s.scalars(
            select(QuestaoDeProva)
            .where(QuestaoDeProva.prova_url == linha.get("prova_url")))
        for questao in mesmo_caderno:
            if chave_da_questao(questao.enunciado, questao.alternativas) == chave:
                return questao.id
    # Arquivo de antes da chave, ou texto relido depois da exportacao: o par
    # prova + numero, como sempre foi.
    return s.scalar(
        select(QuestaoDeProva.id)
        .where(QuestaoDeProva.prova_url == linha.get("prova_url"))
        .where(QuestaoDeProva.numero == linha.get("numero"))
    )


def importar_simulados(caminho: Path | None = None) -> tuple[int, int]:
    """Devolve ao banco o historico de treino. (entraram, ficaram de fora).

    Simulado novo so entra INTEIRO. Se uma questao dele nao existe neste banco
    - computador novo, antes do `radar questoes` - ele fica de fora e e
    contado, em vez de entrar pela metade: meia rodada mediria um acerto que
    eu nao tive. Ele continua no arquivo e entra no proximo importar.

    Simulado que ja existe aqui nao e reescrito, so completado: a resposta
    que o banco nao tem e o arquivo tem entra, e nada que o banco ja tem e
    apagado. Rodar duas vezes da no mesmo resultado.
    """
    origem = caminho or caminho_dos_simulados()
    if not origem.exists():
        return 0, 0

    criar_tabelas()
    linhas = json.loads(origem.read_text(encoding="utf-8")) or []
    datas = {"criado_em", "finalizado_em", "respondida_em"}

    novos = de_fora = 0
    with sessao() as s:
        existentes = {
            _serializar(sim.criado_em): sim for sim in s.scalars(select(Simulado))
        }
        for linha in linhas:
            respostas = [
                (_id_da_questao(s, r), r) for r in linha.get("respostas") or []
            ]
            simulado = existentes.get(linha["criado_em"])

            if simulado is None:
                if any(questao_id is None for questao_id, _ in respostas):
                    de_fora += 1
                    continue
                simulado = Simulado(
                    criado_em=_desserializar("criado_em", linha["criado_em"], datas),
                    finalizado_em=_desserializar(
                        "finalizado_em", linha.get("finalizado_em"), datas
                    ),
                    filtros=linha.get("filtros") or {},
                )
                s.add(simulado)
                s.flush()          # precisa do id para as respostas
                existentes[linha["criado_em"]] = simulado
                novos += 1
            elif simulado.finalizado_em is None and linha.get("finalizado_em"):
                simulado.finalizado_em = _desserializar(
                    "finalizado_em", linha["finalizado_em"], datas
                )

            for questao_id, r in respostas:
                if questao_id is None:
                    continue
                gerada = bool(r.get("gerada"))
                minha = s.scalar(
                    select(RespostaDeSimulado)
                    .where(RespostaDeSimulado.simulado_id == simulado.id)
                    .where(RespostaDeSimulado.questao_id == questao_id)
                    .where(RespostaDeSimulado.gerada == gerada)
                )
                if minha is None:
                    # A rodada encerrada no meio (decisao 185) nao ganha de
                    # volta a questao sem resposta que saiu dela.
                    if simulado.finalizado_em is not None and not r.get("escolhida"):
                        continue
                    minha = RespostaDeSimulado(
                        simulado_id=simulado.id, questao_id=questao_id,
                        gerada=gerada, ordem=r.get("ordem"),
                    )
                    s.add(minha)
                if minha.escolhida is None and r.get("escolhida"):
                    minha.escolhida = r["escolhida"]
                    minha.acertou = r.get("acertou")
                    minha.respondida_em = _desserializar(
                        "respondida_em", r.get("respondida_em"), datas
                    )
                if minha.chutou is None and r.get("chutou") is not None:
                    minha.chutou = r["chutou"]
                # O arquivo antigo nao tem a chave, e a resposta fica sem
                # motivo; o banco que ja tem um nao e trocado pelo arquivo.
                if minha.motivo is None and r.get("motivo"):
                    minha.motivo = r["motivo"]
                if minha.confianca is None and r.get("confianca"):
                    minha.confianca = r["confianca"]

    if de_fora:
        log.warning(
            "%d simulado(s) ficaram de fora: questao que este banco nao tem",
            de_fora,
        )
    return novos, de_fora


def esquecer_simulados(criados_em: list, caminho: Path | None = None) -> int:
    """Tira do arquivo os simulados descartados. Devolve quantos saíram.

    O `exportar_simulados` so deixa o arquivo crescer - e de proposito, para
    um computador novo nao apagar o historico. Por isso descartar precisa
    passar aqui: sem isso, a rodada apagada do banco continuaria no arquivo e
    o proximo `importar` a traria de volta.
    """
    origem = caminho or caminho_dos_simulados()
    if not origem.exists():
        return 0
    chaves = {_serializar(c) for c in criados_em}
    linhas = json.loads(origem.read_text(encoding="utf-8")) or []
    ficam = [linha for linha in linhas if linha.get("criado_em") not in chaves]
    if len(ficam) != len(linhas):
        gravar_texto(origem,
            json.dumps(ficam, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    return len(linhas) - len(ficam)


# --- o diario do cronograma --------------------------------------------------
# O mesmo caminho do historico de treino: so existe nesta maquina, e sem o
# arquivo morreria junto com o radar.db. A chave e a DATA do dia, e quando os
# dois lados tem a mesma data, vale a anotacao mais recente (`anotado_em`) -
# e o caso de eu corrigir no notebook um dia que marquei no outro computador.

def caminho_dos_registros() -> Path:
    return config.diretorio_dados() / "registro_estudo.json"


def _registro_como_linha(registro: RegistroDoDia) -> dict:
    return {
        "data": registro.data.isoformat(),
        "meta": registro.meta,
        "questoes_feitas": registro.questoes_feitas,
        "acertos": registro.acertos,
        "anotacao": registro.anotacao,
        "anotado_em": _serializar(registro.anotado_em),
    }


def _mais_recente(a: dict | None, b: dict, campo: str = "anotado_em") -> dict:
    """Das duas linhas da mesma data, a de `campo` (a hora da mudanca) mais novo."""
    if a is None:
        return b
    if datetime.fromisoformat(b[campo]) > datetime.fromisoformat(a[campo]):
        return b
    return a


def _ler_registros(origem: Path) -> list[dict]:
    if not origem.exists():
        return []
    return json.loads(origem.read_text(encoding="utf-8")) or []


def _gravar_registros(destino: Path, linhas: list[dict]) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    gravar_texto(destino,
        json.dumps(linhas, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def exportar_registros(caminho: Path | None = None) -> int:
    """Grava o diario no JSON. Devolve quantos dias.

    Como o dos simulados, o arquivo so cresce: dia que esta no arquivo e nao
    esta no banco fica no arquivo.
    """
    criar_tabelas()
    destino = caminho or caminho_dos_registros()

    juntos = {}
    for linha in _ler_registros(destino):
        juntos[linha["data"]] = linha
    with sessao() as s:
        for registro in s.scalars(select(RegistroDoDia)):
            linha = _registro_como_linha(registro)
            juntos[linha["data"]] = _mais_recente(juntos.get(linha["data"]), linha)

    _gravar_registros(destino, [juntos[chave] for chave in sorted(juntos)])
    return len(juntos)


def importar_registros(caminho: Path | None = None) -> int:
    """Traz o diario do JSON para o banco. Devolve quantos dias mudaram.

    Dia que o banco nao tem entra; dia que os dois tem so e reescrito se a
    linha do arquivo for mais recente. Rodar duas vezes da no mesmo.
    """
    origem = caminho or caminho_dos_registros()
    linhas = _ler_registros(origem)
    if not linhas:
        return 0

    criar_tabelas()
    mudaram = 0
    with sessao() as s:
        for linha in linhas:
            data = date.fromisoformat(linha["data"])
            anotado_em = datetime.fromisoformat(linha["anotado_em"])
            registro = s.scalar(
                select(RegistroDoDia).where(RegistroDoDia.data == data)
            )
            if registro is not None and registro.anotado_em >= anotado_em:
                continue
            if registro is None:
                registro = RegistroDoDia(data=data)
                s.add(registro)
            registro.meta = linha["meta"]
            registro.questoes_feitas = linha.get("questoes_feitas")
            registro.acertos = linha.get("acertos")
            registro.anotacao = linha.get("anotacao")
            registro.anotado_em = anotado_em
            mudaram += 1
    return mudaram


def registros_no_arquivo(caminho: Path | None = None) -> dict[str, dict]:
    """O diario como esta no JSON, pela data (AAAA-MM-DD). E o que a
    conferencia dos dias (Etapa 1D) compara com o banco."""
    return {linha["data"]: linha
            for linha in _ler_registros(caminho or caminho_dos_registros())}


def esquecer_registros(datas: list, caminho: Path | None = None) -> int:
    """Tira do arquivo os dias apagados. Devolve quantos sairam."""
    origem = caminho or caminho_dos_registros()
    linhas = _ler_registros(origem)
    chaves = {d.isoformat() for d in datas}
    ficam = [linha for linha in linhas if linha["data"] not in chaves]
    if len(ficam) != len(linhas):
        _gravar_registros(origem, ficam)
    return len(linhas) - len(ficam)


# --- os checks das faixas ------------------------------------------------------
# O mesmo molde do diario: data/estado_do_dia.json, chave pela DATA, e quando
# os dois lados tem o mesmo dia vale o de `atualizado_em` mais recente.

def caminho_dos_estados() -> Path:
    return config.diretorio_dados() / "estado_do_dia.json"


def _estado_como_linha(estado: EstadoDoDia) -> dict:
    linha = {
        "data": estado.data.isoformat(),
        "faixas_feitas": list(estado.faixas_feitas or []),
        "plano_b": estado.plano_b,
        "atualizado_em": _serializar(estado.atualizado_em),
    }
    # So no dia que tem nota (decisao 142): a chave vazia em todo dia mudaria
    # o arquivo inteiro sem nada novo nele.
    if estado.notas_das_faixas:
        linha["notas_das_faixas"] = list(estado.notas_das_faixas)
    # A anotacao do dia (PRF-122), pela mesma regra: so no dia que tem.
    if estado.anotacao_do_dia:
        linha["anotacao_do_dia"] = estado.anotacao_do_dia
    return linha


def exportar_estados(caminho: Path | None = None) -> int:
    """Grava os checks no JSON. Devolve quantos dias. O arquivo so cresce."""
    criar_tabelas()
    destino = caminho or caminho_dos_estados()

    juntos = {}
    for linha in _ler_registros(destino):
        juntos[linha["data"]] = linha
    with sessao() as s:
        for estado in s.scalars(select(EstadoDoDia)):
            linha = _estado_como_linha(estado)
            juntos[linha["data"]] = _mais_recente(
                juntos.get(linha["data"]), linha, "atualizado_em")

    _gravar_registros(destino, [juntos[chave] for chave in sorted(juntos)])
    return len(juntos)


def importar_estados(caminho: Path | None = None) -> int:
    """Traz os checks do JSON para o banco. Devolve quantos dias mudaram.

    Dia que o banco nao tem entra; dia que os dois tem so e reescrito se a
    linha do arquivo for mais recente. Rodar duas vezes da no mesmo.
    """
    origem = caminho or caminho_dos_estados()
    linhas = _ler_registros(origem)
    if not linhas:
        return 0

    criar_tabelas()
    mudaram = 0
    with sessao() as s:
        for linha in linhas:
            data = date.fromisoformat(linha["data"])
            atualizado_em = datetime.fromisoformat(linha["atualizado_em"])
            estado = s.scalar(select(EstadoDoDia).where(EstadoDoDia.data == data))
            if estado is not None and estado.atualizado_em >= atualizado_em:
                continue
            if estado is None:
                estado = EstadoDoDia(data=data)
                s.add(estado)
            estado.faixas_feitas = list(linha.get("faixas_feitas") or [])
            estado.notas_das_faixas = list(linha.get("notas_das_faixas") or []) or None
            estado.anotacao_do_dia = linha.get("anotacao_do_dia") or None
            estado.plano_b = linha.get("plano_b")
            estado.atualizado_em = atualizado_em
            mudaram += 1
    return mudaram


def estados_no_arquivo(caminho: Path | None = None) -> dict[str, dict]:
    """Os checks como estao no JSON, pela data (AAAA-MM-DD)."""
    return {linha["data"]: linha
            for linha in _ler_registros(caminho or caminho_dos_estados())}


def esquecer_estados(datas: list, caminho: Path | None = None) -> int:
    """Tira do arquivo os dias apagados. Devolve quantos sairam."""
    origem = caminho or caminho_dos_estados()
    linhas = _ler_registros(origem)
    chaves = {d.isoformat() for d in datas}
    ficam = [linha for linha in linhas if linha["data"] not in chaves]
    if len(ficam) != len(linhas):
        _gravar_registros(origem, ficam)
    return len(linhas) - len(ficam)


# --- o caderno de erros --------------------------------------------------------
# O mesmo molde do diario: data/caderno_erros.json, e quando os dois lados tem
# o mesmo erro vale o de `atualizado_em` mais recente. So a CHAVE e outra: o
# erro nao tem data unica (num dia eu anoto cinco), entao ela e o `criado_em`,
# que tem microssegundo - dois erros criados no mesmo microssegundo nao existem.

def caminho_dos_erros() -> Path:
    return config.diretorio_dados() / "caderno_erros.json"


def _erro_como_linha(erro: ErroAnotado) -> dict:
    return {
        "criado_em": _serializar(erro.criado_em),
        "data_estudo": erro.data_estudo.isoformat(),
        "materia": erro.materia,
        "assunto": erro.assunto,
        "conteudo": erro.conteudo,
        "motivo": erro.motivo,
        "regra": erro.regra,
        "fonte": erro.fonte,
        "referencia": erro.referencia,
        "etapa": erro.etapa,
        "proxima_revisao": (erro.proxima_revisao.isoformat()
                            if erro.proxima_revisao else None),
        "historico": list(erro.historico or []),
        "arquivado": bool(erro.arquivado),
        "atualizado_em": _serializar(erro.atualizado_em),
    }


def exportar_erros(caminho: Path | None = None) -> int:
    """Grava o caderno de erros no JSON. Devolve quantos erros.

    Como o diario, o arquivo so cresce: erro que esta no arquivo e nao esta no
    banco fica no arquivo. Ele e a unica copia do caderno fora do radar.db.
    """
    criar_tabelas()
    destino = caminho or caminho_dos_erros()

    juntos = {}
    for linha in _ler_registros(destino):
        juntos[linha["criado_em"]] = linha
    with sessao() as s:
        for erro in s.scalars(select(ErroAnotado)):
            linha = _erro_como_linha(erro)
            juntos[linha["criado_em"]] = _mais_recente(
                juntos.get(linha["criado_em"]), linha, "atualizado_em")

    _gravar_registros(destino, [juntos[chave] for chave in sorted(juntos)])
    return len(juntos)


def importar_erros(caminho: Path | None = None) -> int:
    """Traz o caderno do JSON para o banco. Devolve quantos erros mudaram.

    Erro que o banco nao tem entra; erro que os dois tem so e reescrito se a
    linha do arquivo for mais recente. Rodar duas vezes da no mesmo.
    """
    origem = caminho or caminho_dos_erros()
    linhas = _ler_registros(origem)
    if not linhas:
        return 0

    criar_tabelas()
    mudaram = 0
    with sessao() as s:
        for linha in linhas:
            criado_em = datetime.fromisoformat(linha["criado_em"])
            atualizado_em = datetime.fromisoformat(linha["atualizado_em"])
            erro = s.scalar(
                select(ErroAnotado).where(ErroAnotado.criado_em == criado_em)
            )
            if erro is not None and erro.atualizado_em >= atualizado_em:
                continue
            if erro is None:
                erro = ErroAnotado(criado_em=criado_em)
                s.add(erro)
            erro.data_estudo = date.fromisoformat(linha["data_estudo"])
            erro.materia = linha["materia"]
            erro.assunto = linha.get("assunto")
            erro.conteudo = linha.get("conteudo")
            erro.motivo = linha["motivo"]
            erro.regra = linha["regra"]
            erro.fonte = linha.get("fonte") or "outro"
            erro.referencia = linha.get("referencia")
            erro.etapa = int(linha.get("etapa") or 1)
            proxima = linha.get("proxima_revisao")
            erro.proxima_revisao = date.fromisoformat(proxima) if proxima else None
            erro.historico = list(linha.get("historico") or [])
            erro.arquivado = bool(linha.get("arquivado"))
            erro.atualizado_em = atualizado_em
            mudaram += 1
    return mudaram


# --- o estudo extra ------------------------------------------------------------
# O mesmo molde do caderno de erros: a chave e o `criado_em`, porque num dia eu
# anoto varios, e quando os dois lados tem o mesmo vale o `atualizado_em` mais
# recente.

def caminho_dos_extras() -> Path:
    return config.diretorio_dados() / "estudo_extra.json"


def _extra_como_linha(extra: EstudoExtra) -> dict:
    return {
        "criado_em": _serializar(extra.criado_em),
        "data": extra.data.isoformat(),
        "o_que": extra.o_que,
        "materia": extra.materia,
        "assunto": extra.assunto,
        "conteudo": extra.conteudo,
        "minutos": extra.minutos,
        "questoes": extra.questoes,
        "acertos": extra.acertos,
        "consulta": bool(extra.consulta),
        "onde": extra.onde,
        "anotacao": extra.anotacao,
        "atualizado_em": _serializar(extra.atualizado_em),
    }


def exportar_extras(caminho: Path | None = None) -> int:
    """Grava o estudo extra no JSON. Devolve quantos. O arquivo so cresce."""
    criar_tabelas()
    destino = caminho or caminho_dos_extras()

    juntos = {}
    for linha in _ler_registros(destino):
        juntos[linha["criado_em"]] = linha
    with sessao() as s:
        for extra in s.scalars(select(EstudoExtra)):
            linha = _extra_como_linha(extra)
            juntos[linha["criado_em"]] = _mais_recente(
                juntos.get(linha["criado_em"]), linha, "atualizado_em")

    _gravar_registros(destino, [juntos[chave] for chave in sorted(juntos)])
    return len(juntos)


def importar_extras(caminho: Path | None = None) -> int:
    """Traz o estudo extra do JSON para o banco. Devolve quantos mudaram."""
    origem = caminho or caminho_dos_extras()
    linhas = _ler_registros(origem)
    if not linhas:
        return 0

    criar_tabelas()
    mudaram = 0
    with sessao() as s:
        for linha in linhas:
            criado_em = datetime.fromisoformat(linha["criado_em"])
            atualizado_em = datetime.fromisoformat(linha["atualizado_em"])
            extra = s.scalar(
                select(EstudoExtra).where(EstudoExtra.criado_em == criado_em)
            )
            if extra is not None and extra.atualizado_em >= atualizado_em:
                continue
            if extra is None:
                extra = EstudoExtra(criado_em=criado_em)
                s.add(extra)
            extra.data = date.fromisoformat(linha["data"])
            extra.o_que = linha["o_que"]
            extra.materia = linha.get("materia")
            extra.assunto = linha.get("assunto")
            extra.conteudo = linha.get("conteudo")
            extra.minutos = int(linha.get("minutos") or 0)
            extra.questoes = linha.get("questoes")
            extra.acertos = linha.get("acertos")
            extra.consulta = bool(linha.get("consulta"))
            extra.onde = linha.get("onde") or "outro"
            extra.anotacao = linha.get("anotacao")
            extra.atualizado_em = atualizado_em
            mudaram += 1
    return mudaram


# --- a reflexao de cada semana -------------------------------------------------
# O molde do diario: a chave e a SEGUNDA da semana (numero de semana reinicia no
# Ciclo 2; data nao reinicia), e vale o `atualizado_em` mais recente.

def caminho_das_notas() -> Path:
    return config.diretorio_dados() / "notas_semana.json"


def _nota_como_linha(nota: NotaDaSemana) -> dict:
    return {
        "inicio": nota.inicio.isoformat(),
        "funcionou": nota.funcionou,
        "ajustar": nota.ajustar,
        "atualizado_em": _serializar(nota.atualizado_em),
    }


def exportar_notas(caminho: Path | None = None) -> int:
    """Grava as reflexoes no JSON. Devolve quantas. O arquivo so cresce."""
    criar_tabelas()
    destino = caminho or caminho_das_notas()

    juntos = {}
    for linha in _ler_registros(destino):
        juntos[linha["inicio"]] = linha
    with sessao() as s:
        for nota in s.scalars(select(NotaDaSemana)):
            linha = _nota_como_linha(nota)
            juntos[linha["inicio"]] = _mais_recente(
                juntos.get(linha["inicio"]), linha, "atualizado_em")

    _gravar_registros(destino, [juntos[chave] for chave in sorted(juntos)])
    return len(juntos)


def importar_notas(caminho: Path | None = None) -> int:
    """Traz as reflexoes do JSON para o banco. Devolve quantas mudaram."""
    origem = caminho or caminho_das_notas()
    linhas = _ler_registros(origem)
    if not linhas:
        return 0

    criar_tabelas()
    mudaram = 0
    with sessao() as s:
        for linha in linhas:
            inicio = date.fromisoformat(linha["inicio"])
            atualizado_em = datetime.fromisoformat(linha["atualizado_em"])
            nota = s.scalar(select(NotaDaSemana).where(NotaDaSemana.inicio == inicio))
            if nota is not None and nota.atualizado_em >= atualizado_em:
                continue
            if nota is None:
                nota = NotaDaSemana(inicio=inicio)
                s.add(nota)
            nota.funcionou = linha.get("funcionou")
            nota.ajustar = linha.get("ajustar")
            nota.atualizado_em = atualizado_em
            mudaram += 1
    return mudaram
