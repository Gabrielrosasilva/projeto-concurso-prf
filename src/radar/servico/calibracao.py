"""A calibracao (PRF-93, auditoria de 29/11/2026, O-03): o quanto eu acerto
quando digo, antes da letra, "sei", "acho" ou "vou no chute".

No Certo/Errado do Cebraspe a errada tira um ponto: responder rende, em
media, 2p - 1 ponto por item, com p a chance de acertar - so compensa com p
acima de 50%. O mesmo conhecimento vale mais ou menos pontos conforme a
decisao de responder ou deixar em branco, e o que decide e o MEU p: o
"acho" de quem acerta 70% deve responder; o de quem acerta 45%, deixar em
branco. Esta conta diz qual e o meu, nivel por nivel e materia por materia.

So o que eu marquei conta (a confianca e opcional), e so a primeira resposta
de cada item em cada dia: refazer logo depois do gabarito nao e julgamento,
e lembranca (PRF-92). O em branco nao entra: nao tem acerto. As reais medem;
o C/E da IA vem a parte, nunca somado (regra 1). O minimo de respostas e o
veredito com a margem de 95% sao os da regra do chute (`certo_errado`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select

from radar import amostra as regua
from radar.db import criar_tabelas, sessao
from radar.models import QuestaoDeProva, QuestaoGerada, RespostaDeSimulado
from radar.origem import AUTOMATICO
from radar.questoes_certo_errado import EM_BRANCO, e_certo_errado
from radar.servico.certo_errado import margem_de_95
from radar.servico.simulado import CONFIANCAS
from radar.util import para_local

ROTULOS = {"sei": "Sei", "acho": "Acho", "chute": "Vou no chute"}


@dataclass(frozen=True)
class Nivel:
    """Uma confianca e o que eu acertei nela."""

    origem = AUTOMATICO

    confianca: str
    respostas: int = 0
    certos: int = 0
    minimo: int = 30

    @property
    def rotulo(self) -> str:
        return ROTULOS.get(self.confianca, self.confianca)

    @property
    def porcentagem(self) -> int | None:
        return round(100 * self.certos / self.respostas) if self.respostas else None

    @property
    def pontos_por_item(self) -> float | None:
        """O que responder rende, em media, por item: 2p - 1."""
        if not self.respostas:
            return None
        return 2 * self.certos / self.respostas - 1

    @property
    def veredito(self) -> str:
        """"poucos", "responda" (acima dos 50% alem da margem), "em_branco"
        (abaixo) ou "empate" (a margem cobre os 50%)."""
        if self.respostas < self.minimo:
            return "poucos"
        exato = 100 * self.certos / self.respostas
        margem = margem_de_95(self.certos, self.respostas)
        if exato - margem > 50:
            return "responda"
        if exato + margem < 50:
            return "em_branco"
        return "empate"


@dataclass
class Calibracao:
    #: Sei, acho e chute nas questoes reais de Certo/Errado.
    niveis: list[Nivel] = field(default_factory=list)
    #: [(materia, Nivel do "acho")]: e o "acho" que decide responder ou nao.
    acho_por_materia: list[tuple[str, Nivel]] = field(default_factory=list)
    #: O mesmo no C/E da IA, a parte (treino).
    da_ia: list[Nivel] = field(default_factory=list)
    minimo: int = 30

    @property
    def marcadas(self) -> int:
        return sum(n.respostas for n in self.niveis)

    @property
    def marcadas_da_ia(self) -> int:
        """A conta mora aqui: template nenhum soma (CLAUDE.md)."""
        return sum(n.respostas for n in self.da_ia)


def _primeiras_do_dia(respostas) -> list:
    """A primeira resposta de cada item em cada dia, na ordem."""
    vistas, saida = set(), []
    for r in respostas:
        quando = para_local(r.respondida_em)
        chave = (r.gerada, r.questao_id, quando.date() if quando else None)
        if chave in vistas:
            continue
        vistas.add(chave)
        saida.append(r)
    return saida


def _niveis(respostas, minimo: int) -> list[Nivel]:
    return [Nivel(c, respostas=sum(1 for r in respostas if r.confianca == c),
                  certos=sum(1 for r in respostas if r.confianca == c and r.acertou),
                  minimo=minimo)
            for c in CONFIANCAS]


def montar() -> Calibracao:
    from radar.servico import metricas

    minimo = regua.carregar().chutes
    criar_tabelas()
    with sessao() as s:
        respostas = _primeiras_do_dia(s.scalars(
            select(RespostaDeSimulado)
            .where(RespostaDeSimulado.confianca.is_not(None))
            .where(RespostaDeSimulado.escolhida.is_not(None))
            .where(RespostaDeSimulado.escolhida != EM_BRANCO)
            .order_by(RespostaDeSimulado.respondida_em, RespostaDeSimulado.id)))
        ids_reais = {r.questao_id for r in respostas if not r.gerada}
        ids_ia = {r.questao_id for r in respostas if r.gerada}
        reais = {q.id: q for q in s.scalars(select(QuestaoDeProva).where(
            QuestaoDeProva.id.in_(list(ids_reais))))} if ids_reais else {}
        ia = {q.id: q for q in s.scalars(select(QuestaoGerada).where(
            QuestaoGerada.id.in_(list(ids_ia))))} if ids_ia else {}

    nome = metricas._nome_da_materia()
    das_reais, por_materia = [], {}
    for r in respostas:
        if r.gerada:
            continue
        q = reais.get(r.questao_id)
        # So o Certo/Errado real que mede: a multipla escolha e a anulada nao
        # tem nada a ver com a decisao de deixar em branco no Cebraspe.
        if q is None or q.anulada or not e_certo_errado(q.alternativas) or metricas.so_treina(q):
            continue
        das_reais.append(r)
        if r.confianca == "acho":
            por_materia.setdefault(nome(q.materia), []).append(r)
    da_ia = [r for r in respostas if r.gerada and r.questao_id in ia
             and e_certo_errado(ia[r.questao_id].alternativas)]

    acho = sorted(((m, _niveis(lista, minimo)[CONFIANCAS.index("acho")])
                   for m, lista in por_materia.items()),
                  key=lambda par: (-par[1].respostas, par[0]))
    return Calibracao(niveis=_niveis(das_reais, minimo), acho_por_materia=acho,
                      da_ia=_niveis(da_ia, minimo), minimo=minimo)
