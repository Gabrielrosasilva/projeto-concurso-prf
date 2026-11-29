"""O treino com questoes reais de OUTRAS BANCAS, dentro do radar (decisao 166).

A FEPESE nao tem questao bastante em varios temas (a aplicacao da lei penal,
por exemplo), e o simulado da semana manda fazer questoes que eu nao acho no
Qconcursos. As provas de outras bancas - baixadas do site oficial de cada uma
- entram aqui: "sobre este assunto, responda esta questao", no radar.

O que vale, e por que:

- **a questao e de evidencia `fora`** (o `servico/evidencia.py`: toda banca
  que nao e a FEPESE), classificada no no da arvore pela chave, como as
  outras. O estoque daqui nao mistura com o da FEPESE: as reais da FEPESE
  ficam para a faixa de Portugues do radar (decisao 107) e para as rodadas que
  medem, que nao repetem questao (decisao 145);
- **e a multipla escolha do Cebraspe que o complementar nao aceitou** (PRF-81:
  PC/RO, PC/PB, MPs): so treina aqui, e o numero dela e o da multipla escolha,
  ao lado da nota liquida do Certo/Errado e nunca somado;
- **o que eu respondo aqui mede o MEU acerto no no**: a resposta e de questao
  real, e entra no `metricas` e no `desempenho_por_conteudo` como as outras,
  com a origem ao lado. **E nunca entra no que a FEPESE cobra**: a incidencia,
  os padroes e a composicao so leem o alvo e o complementar aceito;
- **so questao com gabarito, sem anulada e com as alternativas inteiras**: a
  menor prova de multipla escolha do acervo tem quatro (a IESES, de a a d).
  Menos que isso e caderno mal lido - ou Certo/Errado, que so treina e ainda
  nao tem leitura (pendencia O, etapa B);
- **as nunca feitas primeiro, e depois as ja feitas** (PRF-66, pedido do
  Gabriel em 27/11, como era na decisao 142; na PRF-48 eram so as nunca
  feitas): feitas todas, o botao traz de novo as que eu ja fiz;
- **a mesma questao em outro caderno e uma so** (`mesma_questao`): a IESES
  embaralha as alternativas entre os cargos, e o PDF parte a palavra em lugar
  diferente em cada um ("senti do"). A chave da classificacao leva a letra e o
  espaco, e cada versao seria uma questao nova no treino.

A rodada guarda a faixa de onde saiu (`da_faixa`), e o "Fiz hoje" ja conta o
que eu respondi nela: a faixa avisa para nao anotar de novo.
"""
from __future__ import annotations

import functools
import hashlib
import random
import re
import unicodedata
from dataclasses import dataclass, field

from sqlalchemy import select

from radar import cache
from radar import conteudos as arvore
from radar.db import criar_tabelas, sessao
from radar.models import Classificacao, QuestaoDeProva, RespostaDeSimulado, Simulado
from radar.servico import evidencia, metricas
from radar.servico.classificacoes import PENDENTE, chave_de

#: O nome da rodada em `Simulado.filtros`.
RODADA = "outras_bancas"

#: A menor prova de multipla escolha do acervo: a IESES, de a a d.
MINIMO_DE_ALTERNATIVAS = 4

#: O teto de uma rodada, o mesmo do treino de geradas.
MAXIMO_DA_RODADA = 30


@dataclass
class Candidata:
    """Uma questao real de outra banca, que pode entrar no treino."""

    id: int
    chave: str
    conteudo: str
    banca: str
    #: A mesma questao em qualquer caderno (`mesma_questao`).
    mesma: str


def _so_letras(texto: str | None) -> str:
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]", "", texto)


def mesma_questao(questao: QuestaoDeProva) -> str:
    """A identidade da questao em qualquer caderno da banca: o texto sem
    espaco, sem acento e sem pontuacao, e as alternativas sem a letra e em
    ordem. Duas versoes embaralhadas, ou com a palavra partida em outro lugar,
    dao o mesmo valor; duas questoes diferentes, nao."""
    return _identidade(questao.enunciado or "", tuple((questao.alternativas or {}).values()))


@functools.cache
def _identidade(enunciado: str, alternativas: tuple[str, ...]) -> str:
    """A conta da `mesma_questao`, guardada pelo TEXTO (PRF-96, auditoria
    P-35): a Hoje a fazia 6.700 vezes por abertura (1,7 s). O mesmo texto da
    sempre a mesma identidade, entao guardar nao muda resultado nenhum."""
    partes = [_so_letras(enunciado)] + sorted(_so_letras(texto) for texto in alternativas)
    return hashlib.sha256("|".join(partes).encode()).hexdigest()[:32]


def _dentro(conteudo: str, nos: list[str]) -> bool:
    return any(conteudo == no or conteudo.startswith(no + arvore.SEPARADOR) for no in nos)


def _questoes_do_treino(s, ids: set[int] | None = None) -> list[QuestaoDeProva]:
    """As questoes que este treino usa (so as de `ids`, quando vem), na ordem
    do id: as de outra banca
    (`fora`) e, PRF-81, as do complementar que o acervo nao aceitou - a
    multipla escolha do proprio Cebraspe (PC/RO, PC/PB, MPs...). Pela regra do
    CLAUDE.md ela treina o conteudo e nao mede o padrao do Cebraspe: aqui ela
    treina, com o numero da multipla escolha separado (`metricas`), e fica
    fora do botao CEBRASPE, do simulado e da incidencia, que so leem as
    aceitas. O Certo/Errado nao aceito nao entra: `serve` pede alternativas."""
    from radar.servico import complementar

    aceitas = complementar.provas_aceitas()
    consulta = (select(QuestaoDeProva)
                .where(QuestaoDeProva.evidencia.in_((evidencia.FORA, evidencia.COMPLEMENTAR)))
                .order_by(QuestaoDeProva.id))
    if ids is not None:
        consulta = consulta.where(QuestaoDeProva.id.in_(ids))
    questoes = s.scalars(consulta)
    return [q for q in questoes if q.evidencia == evidencia.FORA or q.prova_url not in aceitas]


def serve(questao: QuestaoDeProva) -> bool:
    """A questao pode ser respondida e corrigida: tem gabarito entre as
    alternativas, nao foi anulada e tem as alternativas inteiras."""
    alternativas = questao.alternativas or {}
    return (not questao.anulada and questao.resposta is not None
            and questao.resposta in alternativas
            and len(alternativas) >= MINIMO_DE_ALTERNATIVAS)


def estoque(nos: list[str]) -> list[Candidata]:
    """As questoes de outras bancas classificadas DENTRO dos nos, uma por
    questao (`mesma_questao`), na ordem do id. Sem no, nada: o treino e
    sempre de um tema."""
    nos = [n for n in nos if n]
    if not nos:
        return []
    saida, vistas = [], set()
    for candidata in _todas_que_servem():
        if not _dentro(candidata.conteudo, nos) or candidata.mesma in vistas:
            continue
        vistas.add(candidata.mesma)
        saida.append(candidata)
    return saida


@cache.por_requisicao
def _todas_que_servem() -> list[Candidata]:
    """Toda questao de outra banca classificada, que serve, na ordem do id. A
    leitura e uma por abertura de tela (pedido de 22/10): a Hoje a fazia uma
    vez por faixa; cada faixa so filtra pelos nos dela."""
    criar_tabelas()
    with sessao() as s:
        principais = {c.chave: c.conteudo for c in s.scalars(
            select(Classificacao).where(Classificacao.principal.is_(True))
            .where(Classificacao.status != PENDENTE))}
        questoes = _questoes_do_treino(s)
    saida = []
    for q in questoes:
        chave = chave_de(q)
        conteudo = principais.get(chave)
        if not conteudo or not serve(q):
            continue
        saida.append(Candidata(id=q.id, chave=chave, conteudo=conteudo,
                               banca=q.banca or "sem banca", mesma=mesma_questao(q)))
    return saida


def respondidas() -> set[str]:
    """As questoes de outras bancas que eu ja respondi, em qualquer rodada e
    em qualquer versao do caderno (`mesma_questao`)."""
    criar_tabelas()
    with sessao() as s:
        ids = set(metricas.ultimas_respostas_reais(s))
        if not ids:
            return set()
        return {mesma_questao(q) for q in _questoes_do_treino(s, ids)}


def escolher(candidatas: list[Candidata], feitas_antes: set[str], quantidade: int,
             sorteio: random.Random | None = None) -> list[Candidata]:
    """As nunca feitas primeiro e, se faltar, as que eu ja fiz (PRF-66); cada
    grupo embaralhado; no maximo `quantidade`."""
    sorteio = sorteio or random.Random()
    novas = [c for c in candidatas if c.mesma not in feitas_antes]
    feitas = [c for c in candidatas if c.mesma in feitas_antes]
    sorteio.shuffle(novas)
    sorteio.shuffle(feitas)
    return (novas + feitas)[:max(quantidade, 0)]


@dataclass
class OutrasBancasDaFaixa:
    """O que a tela Hoje mostra numa faixa: quantas questoes de outras bancas
    o tema tem, quantas eu ja fiz, e de quais bancas."""

    nos: list[str]
    no_acervo: int
    feitas: int
    bancas: list[str] = field(default_factory=list)
    #: O numero da faixa, para a rodada ja vir do tamanho dela.
    questoes_da_faixa: int | None = None

    @property
    def novas(self) -> int:
        return max(self.no_acervo - self.feitas, 0)

    @property
    def sugeridas(self) -> int:
        """Quantas a rodada traz se eu nao mudar: o numero da faixa, sem passar
        das do tema nem do teto. As ja feitas contam (PRF-66)."""
        quantas = self.questoes_da_faixa or 10
        return min(quantas, self.no_acervo, MAXIMO_DA_RODADA)


def da_faixa(nos: list[str], questoes_da_faixa: int | None = None,
             feitas_antes: set[str] | None = None) -> OutrasBancasDaFaixa:
    """O resumo de uma faixa. O tema sem questao de outra banca tambem volta,
    com zero: a faixa diz "ainda nao ha" (pedido de 17/10)."""
    candidatas = estoque(nos)
    if not candidatas:
        return OutrasBancasDaFaixa(nos=list(nos), no_acervo=0, feitas=0,
                                   questoes_da_faixa=questoes_da_faixa)
    if feitas_antes is None:
        feitas_antes = respondidas()
    return OutrasBancasDaFaixa(
        nos=list(nos), no_acervo=len(candidatas),
        feitas=sum(1 for c in candidatas if c.mesma in feitas_antes),
        bancas=sorted({c.banca for c in candidatas}),
        questoes_da_faixa=questoes_da_faixa)


def das_faixas(geradas_das_faixas: dict, pedidas: dict | None = None) -> dict:
    """{(bloco, indice): OutrasBancasDaFaixa} das faixas de treino do dia,
    pelos nos que a faixa ja diz (os das geradas, `fichas.onde_na_arvore`).
    `pedidas` e o `cronograma.pedidas_das_faixas`: a rodada traz o que falta
    da faixa (decisao 185); sem ele, o numero dela."""
    com_nos = {chave: gf for chave, gf in (geradas_das_faixas or {}).items()
               if not gf.sem_no and gf.nos}
    if not com_nos:
        return {}
    feitas_antes = respondidas()
    pedidas = pedidas or {}
    return {chave: da_faixa([n.no for n in gf.nos],
                            pedidas[chave].quantas if chave in pedidas else gf.questoes,
                            feitas_antes)
            for chave, gf in com_nos.items()}


def criar_rodada(nos: list[str], quantidade: int, da_faixa_do_dia: dict | None = None,
                 sorteio: random.Random | None = None) -> Simulado | None:
    """A rodada de treino com questoes de outras bancas dos nos. None sem
    questao nenhuma (a tela diz que o tema ainda nao tem)."""
    nos = [n for n in nos if n]
    candidatas = estoque(nos)
    if not candidatas:
        return None
    quantidade = max(1, min(quantidade, MAXIMO_DA_RODADA))
    escolhidas = escolher(candidatas, respondidas(), quantidade, sorteio)
    if not escolhidas:
        return None
    filtros = {
        "quantidade": len(escolhidas),
        "rodada": RODADA,
        "nos": nos,
        "bancas": sorted({c.banca for c in escolhidas}),
    }
    if da_faixa_do_dia:
        # A mesma chave das rodadas de geradas abertas pela faixa: e por ela
        # que o `metricas.no_radar_por_faixa` acha estas respostas.
        filtros["da_faixa"] = da_faixa_do_dia
    criar_tabelas()
    with sessao() as s:
        simulado = Simulado(filtros=filtros)
        s.add(simulado)
        s.flush()
        for ordem, candidata in enumerate(escolhidas, start=1):
            s.add(RespostaDeSimulado(simulado_id=simulado.id,
                                     questao_id=candidata.id, ordem=ordem))
    return simulado
