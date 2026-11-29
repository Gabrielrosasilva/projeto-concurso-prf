"""Meu desempenho por CONTEUDO, e o estado de cada no da arvore.

A tela Minhas materias responde "como eu vou em Direito Penal". Esta responde
um andar abaixo, onde o estudo de verdade acontece: "como eu vou na progressao
de regime". E so ela pode dizer, porque e ela que junta as duas origens do meu
treino (decisao 7 da Etapa 0):

  * **medido no radar** - cada questao real que eu respondi aqui dentro,
    pela ULTIMA resposta dela (decisao de 26/09), ligada ao no pela
    classificacao da Etapa 3A. O radar e sempre sem consulta: nao ha lei
    aberta ali;
  * **anotado** - as faixas do cronograma e o estudo extra, onde eu digito
    "fiz 15, acertei 11" depois de resolver no Qconcursos, no no que eu
    escolhi ao anotar.

**Os dois nunca sao somados num numero so.** A tela escreve sempre a divisao
"radar X% em N · anotado Y% em M": eles medem de maneiras diferentes (um e
questao a questao, o outro e a minha anotacao) e um numero unico esconderia
isso. O ESTADO, sim, olha as duas - e o meu desempenho naquele conteudo, e
ignorar metade dele seria pior.

**Questao de IA nunca entra**, em volume nem em acerto: ela treina e nao mede
(regra inviolavel do CLAUDE.md). O acerto nela e um segundo numero, no
`metricas`.

**So o que foi respondido SEM CONSULTA conta para o estado.** Com a lei aberta
eu acerto o que na prova eu nao acertaria, e o estado existe para falar da
prova. O que teve consulta continua no volume, e a tela diz isso.

A questao conta no no dela E em todos os nos acima: respondi uma de
"Direito Penal > Aplicacao da lei penal > Lei penal no tempo" e isso conta nos
tres. Sem o acumulado para cima, a materia inteira ficaria eternamente abaixo
do minimo enquanto cada subassunto tivesse duas respostas.

Recorte de tempo: o CICLO em andamento, por padrao (decisao E4), com a opcao
"desde o inicio".

**Por que o arquivo nao se chama `desempenho.py`**, como o roteiro propunha:
`servico.desempenho()` ja existe na fachada, e e o desempenho por MATERIA do
simulado. Duas coisas com o mesmo nome no mesmo lugar e exatamente o que esta
etapa veio consertar em outro canto. Escreva
`servico.desempenho_por_conteudo.tela()` - e fica dito na chamada que o
recorte e o no da arvore, e nao a materia.
"""
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select

from radar import amostra as regua
from radar import conteudos as arvore
from radar import cronograma as plano_de_estudo
from radar.db import criar_tabelas, sessao
from radar.models import Classificacao, QuestaoDeProva
from radar.origem import AUTOMATICO
from radar.regioes import normalizar
from radar.servico import conteudos as servico_conteudos
from radar.servico import evidencia, metricas

#: Os nomes dos dois recortes, como a tela escreve. Os mesmos da decisao 4.
NO_RADAR = "medido no radar"
ANOTADO = "anotado"

#: O recorte de tempo. "ciclo" e o padrao (decisao E4).
CICLO, SEMPRE = "ciclo", "sempre"


@dataclass
class Metade:
    """Um dos dois recortes, num no. Nunca somado com o outro."""

    #: O que entra no estado: respondido sem consulta e com o acerto anotado.
    respostas: int = 0
    acertos: int = 0
    #: O que eu respondi COM a lei aberta: conta no volume, nao no estado.
    com_consulta: int = 0
    #: Fiz e nao anotei quantas acertei. Volume sim, acerto nao - nao e erro,
    #: foi o que aconteceu de verdade.
    sem_resultado: int = 0
    #: Em quantos dias diferentes eu respondi. Pesa no estado mais alto.
    dias: set = field(default_factory=set)
    #: Das `respostas`, quantas sao de outra banca (decisao 166): medem como
    #: as da FEPESE, e a tela diz a origem ao lado.
    de_outras_bancas: int = 0
    #: As questoes cuja ultima resposta foi no "vou no chute" (PRF-28): fora
    #: do acerto e do estado, certas ou erradas, e contadas ao lado.
    chutes: int = 0
    #: Na PRF, as de multipla escolha (PRF-92, P-06): treinam e nao medem o
    #: padrao do Cebraspe. Fora do acerto e do estado, contadas a parte.
    multipla: int = 0
    multipla_acertos: int = 0

    @property
    def porcentagem(self) -> int | None:
        """None sem resposta - e nao zero, que diria que eu errei tudo."""
        if not self.respostas:
            return None
        return round(100 * self.acertos / self.respostas)

    @property
    def volume(self) -> int:
        """Tudo o que eu fiz ali, inclusive o que nao vale para o estado."""
        return (self.respostas + self.com_consulta + self.sem_resultado + self.chutes
                + self.multipla)

    @property
    def vazio(self) -> bool:
        return not self.volume

    def somar(self, respostas: int, acertos: int, dia: date | None) -> None:
        self.respostas += respostas
        self.acertos += acertos
        if dia is not None and respostas:
            self.dias.add(dia)


@dataclass
class Desempenho:
    """Um no da arvore e o que eu fiz nele, pelos dois recortes."""
    origem = AUTOMATICO


    caminho: str
    nivel: str
    nome: str
    #: A meta da materia deste no (config/cronograma.yml), ou None.
    meta: int | None = None
    radar: Metade = field(default_factory=Metade)
    anotado: Metade = field(default_factory=Metade)

    @property
    def respostas(self) -> int:
        """As duas origens, para o ESTADO. A tela nunca mostra este numero
        sozinho: ela mostra a divisao."""
        return self.radar.respostas + self.anotado.respostas

    @property
    def acertos(self) -> int:
        return self.radar.acertos + self.anotado.acertos

    @property
    def dias(self) -> int:
        return len(self.radar.dias | self.anotado.dias)

    @property
    def com_consulta(self) -> int:
        return self.radar.com_consulta + self.anotado.com_consulta

    @property
    def sem_resultado(self) -> int:
        return self.radar.sem_resultado + self.anotado.sem_resultado

    @property
    def fora_do_estado(self) -> int:
        """O que eu fiz e nao entra no estado: com consulta ou sem acerto
        anotado. A conta e daqui, e a tela so escreve (CLAUDE.md)."""
        return self.com_consulta + self.sem_resultado

    @property
    def volume(self) -> int:
        return self.radar.volume + self.anotado.volume

    @property
    def vazio(self) -> bool:
        return self.radar.vazio and self.anotado.vazio

    @property
    def materia(self) -> str:
        return arvore.partes(self.caminho)[0]

    def estado(self, minimos: regua.Minimos | None = None) -> regua.Estado:
        return regua.estado(self.respostas, self.acertos, nivel=self.nivel,
                            meta=self.meta, dias=self.dias, minimos=minimos)

    def divisao(self) -> str:
        """"radar 70% em 10 · anotado 73% em 15": a frase da decisao 7.

        Sempre as duas metades, mesmo vazias: ver "anotado -" ao lado de
        "radar 70%" diz que eu nao anotei nada ali, e some com a divisao
        esconderia de onde o numero veio.
        """
        def lado(nome: str, metade: Metade) -> str:
            # O chute ao lado, fora da conta (PRF-28).
            chutes = (f" ({metade.chutes} no chute, fora da conta)"
                      if metade.chutes else "")
            # A multipla escolha na PRF, tambem fora da conta (PRF-92).
            if metade.multipla:
                chutes += (f" ({metade.multipla} de múltipla escolha, fora da conta: "
                           f"{round(100 * metade.multipla_acertos / metade.multipla)}%)")
            if metade.porcentagem is None:
                return f"{nome} —{chutes}"
            frase = f"{nome} {metade.porcentagem}% em {metade.respostas}"
            if metade.de_outras_bancas:
                # A origem ao lado (decisao 166): a outra banca mede, e a tela
                # nunca esconde quanto do numero veio dela.
                frase += " " + metricas.frase_da_origem(metade.respostas,
                                                        metade.de_outras_bancas)
            return frase + chutes

        return f"{lado('radar', self.radar)} · {lado('anotado', self.anotado)}"


# --- de onde vem cada coisa -----------------------------------------------------

def nos_das_questoes() -> dict[str, str]:
    """{chave da questao: caminho do no}, pela classificacao PRINCIPAL.

    Pendente entra igual: o no dela e o mais fundo que se sabe (a materia), e
    e melhor contar a resposta na materia do que em lugar nenhum. Quem precisa
    separar o pendente olha o `radar conteudos --pendentes`.
    """
    criar_tabelas()
    with sessao() as s:
        return {c.chave: c.conteudo for c in s.scalars(
            select(Classificacao).where(Classificacao.principal.is_(True))
        )}


def _metas_das_materias(plano=None) -> dict[str, int]:
    """{materia: meta em porcentagem}, do config/cronograma.yml.

    A meta do no e a da MATERIA dele: nao existe meta por assunto no
    cronograma, e inventar uma seria dar ao sistema um alvo que eu nao
    escolhi.
    """
    plano = plano or plano_de_estudo.carregar()
    metas = {}
    for m in plano.materias:
        if m.questoes:
            metas[m.nome] = round(100 * m.meta / m.questoes)
    return metas


def _janela(recorte: str, plano=None, hoje: date | None = None):
    """(inicio, fim) do recorte de tempo. `None` de inicio = desde sempre."""
    plano = plano or plano_de_estudo.carregar()
    hoje = hoje or date.today()
    fim = min(plano.fim, hoje) if plano.fim else hoje
    if recorte == SEMPRE:
        return None, hoje
    return plano.inicio, fim


def _questoes_respondidas(inicio: date | None, fim: date, todas: bool = False,
                          com_evidencia: bool = False, no_chute: bool = False,
                          so_do_acerto: bool = True, so_multipla: bool = False):
    """As ultimas respostas reais, com a chave da questao e o dia.

    [(chave, acertou, dia)]. Questao de IA fica fora; rodada nao terminada
    fica fora (o `metricas` ja filtra as duas coisas), e a questao que so
    treina tambem (`metricas.so_treina`, decisao PMSC-27). Com `todas`, cada
    resposta, e nao so a ultima de cada questao (decisao 85). Com
    `com_evidencia`, a evidencia da questao vem no fim da tupla: e ela que diz
    se a resposta e de outra banca (decisao 166).

    A resposta no chute e a em branco ficam FORA (`metricas.conta_no_acerto`,
    PRF-28): a questao cuja ultima resposta foi no chute nao conta no acerto
    do no, nem pela resposta firme de antes - o que eu sei HOJE dela e que
    precisei chutar. Com `no_chute`, a lista e a dessas respostas no chute,
    que a tela conta ao lado. Com `so_do_acerto=False`, entram todas: o
    "praticado" da revisao (`servico/estudo.py`) - chutar tambem e praticar.

    Na PRF, a multipla escolha (`metricas.fora_do_formato`) fica fora do
    acerto e do chute do no (PRF-92, P-06): treina e nao mede o padrao do
    Cebraspe. Com `so_multipla`, a lista e so a dela, que a tela conta a
    parte. No "praticado" ela entra: responder tambem e praticar. A ultima
    resposta e a que vale hoje (`metricas.as_que_valem`), uma por chave.
    """
    criar_tabelas()
    with sessao() as s:
        if todas:
            respostas = metricas.respostas_reais(s, so_as_que_medem=True)
        else:
            respostas = list(metricas.ultimas_respostas_reais(
                s, so_as_que_medem=True, por_chave=True).values())
        if not respostas:
            return []
        questoes = {q.id: q for q in s.scalars(
            select(QuestaoDeProva).where(QuestaoDeProva.id.in_(
                {r.questao_id for r in respostas}))
        )}

    from radar.servico.classificacoes import chave_de
    from radar.util import para_local

    saida = []
    for resposta in respostas:
        questao = questoes.get(resposta.questao_id)
        if questao is None or questao.anulada:
            # Anulada nao mede nada: a banca desfez a pergunta.
            continue
        dia = para_local(resposta.respondida_em).date()
        if inicio is not None and dia < inicio:
            continue
        if dia > fim:
            continue
        fora = metricas.fora_do_formato(questao)
        if so_multipla:
            if not fora or resposta.escolhida in (None, metricas.EM_BRANCO):
                continue
        elif fora and so_do_acerto:
            continue
        elif no_chute:
            if not resposta.chutou:
                continue
        elif so_do_acerto and not metricas.conta_no_acerto(resposta):
            continue
        linha = (chave_de(questao), bool(resposta.acertou), dia)
        saida.append(linha + (questao.evidencia,) if com_evidencia else linha)
    return saida


# --- a conta --------------------------------------------------------------------

def _ancestrais(caminho: str) -> list[str]:
    """O no e todos os de cima: "A > B > C" da ["A", "A > B", "A > B > C"]."""
    nomes = arvore.partes(caminho)
    return [arvore.SEPARADOR.join(nomes[:n + 1]) for n in range(len(nomes))]


@dataclass(frozen=True)
class Entrada:
    """Uma resposta (radar) ou uma anotacao (faixa, extra), no no dela.

    E a materia-prima das duas contas deste arquivo: a por no (`por_no`) e a
    de um escopo de varios nos (`do_escopo`, da ficha de estudo). As regras -
    o que e resposta do radar, o que teve consulta, o que ficou sem acerto
    anotado - moram aqui, uma vez, e as duas somam a mesma lista.
    """

    caminho: str
    origem: str               # NO_RADAR | ANOTADO
    dia: date
    respostas: int = 0        # sem consulta e com o acerto anotado
    acertos: int = 0
    com_consulta: int = 0
    sem_resultado: int = 0
    #: Das `respostas`, quantas sao de questao de outra banca (decisao 166).
    de_outras_bancas: int = 0
    #: A questao cuja ultima resposta foi no chute (PRF-28): fora do acerto.
    chutes: int = 0
    #: Na PRF, a de multipla escolha (PRF-92): fora do acerto, contada a parte.
    multipla: int = 0
    multipla_acertos: int = 0


def materias_da_arvore() -> dict[str, str]:
    """{nome da materia sem acento e sem caixa: caminho do no da materia}."""
    return {normalizar(no.caminho): no.caminho
            for no in servico_conteudos.nos() if no.nivel == "materia"}


def no_do_anotado(linha, materias: dict[str, str]) -> str | None:
    """Onde o anotado conta: o `conteudo` dele, ou, sem ele, o no da MATERIA
    (P01, decisao 147). A faixa sabe a materia; o assunto nao se sabe, e nao
    e aproximado. A materia que nao e raiz da arvore (os Diagnosticos, a
    materia digitada diferente) nao conta em no nenhum."""
    if linha.conteudo:
        return linha.conteudo
    return materias.get(normalizar(linha.materia)) if linha.materia else None


def entradas(recorte: str = CICLO, plano=None,
             hoje: date | None = None) -> list[Entrada]:
    """Tudo o que eu respondi ou anotei no recorte, cada coisa no no dela.

    Questao sem classificacao nao entra: conta no dia (o `metricas` ja a
    contou) e em no nenhum. O anotado sem conteudo conta no no da materia
    (decisao 147).
    """
    plano = plano or plano_de_estudo.carregar()
    inicio, fim = _janela(recorte, plano, hoje)
    saida: list[Entrada] = []

    # --- medido no radar ---------------------------------------------------
    de_quem = nos_das_questoes()
    for chave, acertou, dia, de_onde in _questoes_respondidas(inicio, fim,
                                                              com_evidencia=True):
        caminho = de_quem.get(chave)
        if caminho is None:
            continue
        saida.append(Entrada(caminho, NO_RADAR, dia, respostas=1,
                             acertos=1 if acertou else 0,
                             de_outras_bancas=1 if de_onde == evidencia.FORA else 0))
    # O chute fica fora do acerto e vem contado ao lado (PRF-28).
    for chave, _acertou, dia in _questoes_respondidas(inicio, fim, no_chute=True):
        caminho = de_quem.get(chave)
        if caminho is not None:
            saida.append(Entrada(caminho, NO_RADAR, dia, chutes=1))
    # Na PRF, a multipla escolha fica fora do acerto e vem a parte (PRF-92).
    for chave, acertou, dia in _questoes_respondidas(inicio, fim, so_multipla=True):
        caminho = de_quem.get(chave)
        if caminho is not None:
            saida.append(Entrada(caminho, NO_RADAR, dia, multipla=1,
                                 multipla_acertos=1 if acertou else 0))

    # --- anotado (faixas e estudo extra) ----------------------------------
    materias = materias_da_arvore()
    for linha in metricas.lancamentos(inicio or plano.inicio, fim, plano):
        if linha.origem == metricas.RADAR or not linha.questoes:
            continue
        onde = no_do_anotado(linha, materias)
        if not onde:
            continue
        if linha.consulta:
            saida.append(Entrada(onde, ANOTADO, linha.data,
                                 com_consulta=linha.questoes))
        elif linha.acertos is None:
            saida.append(Entrada(onde, ANOTADO, linha.data,
                                 sem_resultado=linha.questoes))
        else:
            saida.append(Entrada(onde, ANOTADO, linha.data,
                                 respostas=linha.questoes, acertos=linha.acertos))
    return saida


def _somar(destino: Desempenho, entrada: Entrada) -> None:
    metade = destino.radar if entrada.origem == NO_RADAR else destino.anotado
    metade.somar(entrada.respostas, entrada.acertos, entrada.dia)
    metade.com_consulta += entrada.com_consulta
    metade.sem_resultado += entrada.sem_resultado
    metade.de_outras_bancas += entrada.de_outras_bancas
    metade.chutes += entrada.chutes
    metade.multipla += entrada.multipla
    metade.multipla_acertos += entrada.multipla_acertos


def por_no(recorte: str = CICLO, plano=None,
           hoje: date | None = None) -> dict[str, Desempenho]:
    """{caminho: Desempenho} de todo no que tem alguma resposta.

    O no sem resposta nenhuma nao entra: a tela lista a arvore por conta dela
    e mostra "ainda nao treinei" onde falta. Encher o dicionario com 300 nos
    zerados so faria a tela ter de filtrar de novo.
    """
    plano = plano or plano_de_estudo.carregar()
    metas = _metas_das_materias(plano)
    niveis = {no.caminho: no.nivel for no in servico_conteudos.nos()}
    nos: dict[str, Desempenho] = {}

    def achar(caminho: str) -> Desempenho | None:
        """O Desempenho daquele no, criado na hora. None se o no nao existe."""
        if caminho in nos:
            return nos[caminho]
        if caminho not in niveis:
            # No que a arvore nao tem: a classificacao aponta para um caminho
            # que nao existe mais. Nao se inventa no para caber a resposta.
            return None
        nomes = arvore.partes(caminho)
        nos[caminho] = Desempenho(
            caminho=caminho, nivel=niveis[caminho], nome=nomes[-1],
            meta=metas.get(nomes[0]),
        )
        return nos[caminho]

    for entrada in entradas(recorte, plano, hoje):
        for ancestral in _ancestrais(entrada.caminho):
            no = achar(ancestral)
            if no is not None:
                _somar(no, entrada)
    return nos


def do_escopo(dentro, *, caminho: str, nome: str, nivel: str,
              meta: int | None, lista: list[Entrada]) -> Desempenho:
    """O meu desempenho num ESCOPO de varios nos (a ficha de estudo).

    `dentro(caminho)` diz se o no da entrada esta no escopo. Cada resposta
    conta UMA vez, mesmo que o escopo tenha dois nos: e a soma das entradas,
    e nao a soma dos nos (que contaria duas vezes a resposta de um no que
    esta debaixo de outro). As regras sao as do `por_no`, pela mesma lista.
    """
    saida = Desempenho(caminho=caminho, nivel=nivel, nome=nome, meta=meta)
    for entrada in lista:
        if dentro(entrada.caminho):
            _somar(saida, entrada)
    return saida


@dataclass
class LinhaDaTela:
    """Um no na tela "Meu desempenho", com o estado e a amostra."""
    origem = AUTOMATICO


    desempenho: Desempenho
    estado: regua.Estado

    @property
    def caminho(self) -> str:
        return self.desempenho.caminho

    @property
    def nivel(self) -> str:
        return self.desempenho.nivel

    @property
    def nome(self) -> str:
        return self.desempenho.nome

    @property
    def profundidade(self) -> int:
        return len(arvore.partes(self.caminho)) - 1

    @property
    def divisao(self) -> str:
        return self.desempenho.divisao()

    @property
    def frase(self) -> str | None:
        """O que escrever em vez de uma porcentagem em que nao se acredita."""
        if self.estado.suficiente:
            return None
        return regua.frase_da_amostra_pequena(self.estado)


def tela(recorte: str = CICLO, materia: str | None = None, plano=None,
         hoje: date | None = None) -> list[LinhaDaTela]:
    """As linhas da tela, em ordem de arvore: materia, e abaixo dela os filhos.

    `materia` filtra uma materia so. A ordem e a do caminho, e nao a do
    desempenho: a tela e um mapa do que eu estudei, e um mapa que se reordena
    sozinho nao se le.
    """
    minimos = regua.carregar()
    # Sem acento e sem caixa: "Lingua Portuguesa", digitado no terminal, e a
    # mesma materia da arvore.
    procurada = normalizar(materia) if materia else None
    linhas = []
    for caminho, no in por_no(recorte, plano, hoje).items():
        if procurada and normalizar(no.materia) != procurada:
            continue
        linhas.append(LinhaDaTela(desempenho=no, estado=no.estado(minimos)))
    linhas.sort(key=lambda l: l.caminho)
    return linhas


def do_no(caminho: str, recorte: str = CICLO, plano=None,
          hoje: date | None = None) -> LinhaDaTela | None:
    """O desempenho de um no so. None quando eu nunca respondi nada nele."""
    no = por_no(recorte, plano, hoje).get(caminho)
    if no is None:
        return None
    return LinhaDaTela(desempenho=no, estado=no.estado(regua.carregar()))


# --- o anotado, para as telas que contam por materia e por assunto --------------
#
# O Meu foco, o Onde estudar e a home contavam so o radar (decisao E2). A
# decisao 7 da Etapa 0 os manda somar tambem o anotado do Qconcursos, a partir
# desta etapa. As duas funcoes abaixo entregam o anotado no vocabulario DELES -
# (materia, assunto) e materia -, e nao em caminho de no: quem converte e
# daqui, para nenhuma tela ter de saber como a arvore e escrita.
#
# A anotacao sem conteudo escolhido conta no no da materia (decisao 147), e em
# assunto nenhum. Nada e aproximado.

@dataclass
class Anotado:
    """O recorte anotado de uma materia ou de um assunto."""

    respostas: int = 0
    acertos: int = 0
    ultima: date | None = None

    @property
    def porcentagem(self) -> int | None:
        if not self.respostas:
            return None
        return round(100 * self.acertos / self.respostas)


def _anotado(chave_do_no, recorte: str, plano=None, hoje: date | None = None) -> dict:
    """{chave: Anotado}, com `chave_do_no(caminho)` dizendo onde cada no cai.

    `chave_do_no` devolve None quando aquele no nao tem lugar na tela que
    pediu - e ai a anotacao fica de fora, nunca aproximada.

    Sem o cronograma nao ha faixa, e sem faixa nao ha o que anotar nela: a
    tela segue sem o anotado, em vez de cair (a copia PRF ate a Etapa 5).
    """
    if plano is None:
        try:
            plano = plano_de_estudo.carregar()
        except (FileNotFoundError, plano_de_estudo.ErroNoCronograma):
            return {}
    inicio, fim = _janela(recorte, plano, hoje)
    saida: dict[object, Anotado] = {}
    materias = materias_da_arvore()
    for linha in metricas.lancamentos(inicio or plano.inicio, fim, plano):
        if linha.origem == metricas.RADAR:
            continue
        # Para o ESTADO e para o acerto, so o sem consulta com acerto anotado.
        if linha.consulta or not linha.questoes or linha.acertos is None:
            continue
        onde = no_do_anotado(linha, materias)
        if not onde:
            continue
        chave = chave_do_no(onde)
        if chave is None:
            continue
        atual = saida.setdefault(chave, Anotado())
        atual.respostas += linha.questoes
        atual.acertos += linha.acertos
        if atual.ultima is None or linha.data > atual.ultima:
            atual.ultima = linha.data
    return saida


def anotado_por_materia(recorte: str = SEMPRE, plano=None,
                        hoje: date | None = None) -> dict[str, Anotado]:
    """{materia: Anotado}. A materia e o primeiro nome do caminho do no."""
    return _anotado(lambda caminho: arvore.partes(caminho)[0], recorte, plano, hoje)


def anotado_por_assunto(recorte: str = SEMPRE, plano=None,
                        hoje: date | None = None) -> dict[tuple, Anotado]:
    """{(materia, assunto): Anotado}, pelos dois primeiros nomes do caminho.

    No que para na materia ("Direito Penal", sem assunto) fica de fora: ele
    nao diz qual assunto, e distribui-lo seria inventar.
    """
    def par(caminho: str):
        nomes = arvore.partes(caminho)
        return (nomes[0], nomes[1]) if len(nomes) >= 2 else None

    return _anotado(par, recorte, plano, hoje)
