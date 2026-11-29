"""A revisao por ITEM (PRF-93, auditoria de 29/11/2026, O-02).

A revisao 1-7-30 do `estudo.py` e por TEMA (o no da arvore): um acerto
qualquer no no avanca a etapa, errar de novo nao recomeca, e depois do D+30 o
prazo acaba - o que eu aprendo em dezembro nao volta em 2027, que e quando a
prova deve ser. E o item que errei, deixei em branco ou chutei nunca voltava
sozinho (P-10 e P-21).

Aqui a unidade e a QUESTAO, e a regra e a da repeticao espacada (a de maior
evidencia depois de testar-se: Cepeda et al. 2006 e 2008; Dunlosky et al.
2013, conferidos no docs/metodo.md):

  * entra na fila o item que eu ERREI, deixei EM BRANCO ou CHUTEI - certo ou
    errado, o chute nao e saber (PRF-28);
  * ele volta depois de 1, 3, 7, 21, 60 e 120 dias; acertar firme NA DATA ou
    depois sobe uma etapa; antes da data e treino, e nao muda nada;
  * errar, deixar em branco ou chutar de novo volta ao comeco (1 dia);
  * a ultima etapa repete a cada 120 dias, sem fim: a fila nao "acaba".

**Nada disso mora numa tabela: sai do historico das respostas**, como o
1-7-30 (o `espacada.py`). Em cada dia vale a PRIMEIRA resposta (PRF-92):
refazer no mesmo dia e treino. Entram as questoes reais (uma por CHAVE: o
mesmo item em dois cadernos e um so) e as geradas pela IA - revisar a gerada
e treino, e o acerto dela nunca entra no das reais (regra 1). Ficam fora a
anulada, a real que saiu do treino (classificacao pendente, decisao 171), a
guardada para uma rodada que mede e a gerada marcada como errada.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select

from radar.db import criar_tabelas, sessao
from radar.models import (
    Classificacao,
    QuestaoDeProva,
    QuestaoGerada,
    RespostaDeSimulado,
    Simulado,
)
from radar.questoes import chave_da_questao
from radar.questoes_certo_errado import EM_BRANCO
from radar.util import para_local

#: Os intervalos, em dias, um por etapa. A ultima se repete sem fim.
INTERVALOS = (1, 3, 7, 21, 60, 120)

#: O nome da rodada em `Simulado.filtros`.
RODADA = "revisao_por_item"

#: Quantos itens a rodada traz: cabe numa pausa, e a fila anda todo dia.
POR_RODADA = 20

ERREI, BRANCO, CHUTEI = "errei", "deixei em branco", "chutei"


@dataclass(frozen=True)
class ItemParaRevisar:
    questao_id: int
    gerada: bool
    #: A etapa em que o item esta (0 = acabou de falhar, 1 dia).
    etapa: int
    vence_em: date
    #: Por que ele entrou na fila da ultima vez: errei, em branco ou chutei.
    porque: str
    falhou_em: date


def _dia(resposta) -> date | None:
    quando = para_local(resposta.respondida_em)
    return quando.date() if quando else None


def situacao(respostas) -> tuple[int, date, str, date] | None:
    """(etapa, vence_em, porque, falhou_em) de UM item, pelas respostas dele
    na ordem em que dei; None quando ele nunca falhou (nao esta na fila).

    Em cada dia, so a primeira resposta conta: refazer no mesmo dia e treino.
    """
    etapa = vence = porque = falhou = None
    ultimo_dia = None
    for resposta in respostas:
        dia = _dia(resposta)
        if dia is None or dia == ultimo_dia:
            continue
        ultimo_dia = dia
        if resposta.escolhida == EM_BRANCO or resposta.chutou or not resposta.acertou:
            etapa, falhou = 0, dia
            porque = (BRANCO if resposta.escolhida == EM_BRANCO
                      else CHUTEI if resposta.chutou else ERREI)
            vence = dia + timedelta(days=INTERVALOS[0])
        elif etapa is not None and dia >= vence:
            etapa = min(etapa + 1, len(INTERVALOS) - 1)
            vence = dia + timedelta(days=INTERVALOS[etapa])
    if etapa is None:
        return None
    return etapa, vence, porque, falhou


def todos(reserva_chaves: set[str] | None = None) -> list[ItemParaRevisar]:
    """Todo item na fila, vencido ou nao, o que vence primeiro primeiro."""
    from radar.servico.classificacoes import PENDENTE

    criar_tabelas()
    with sessao() as s:
        respostas = list(s.scalars(
            select(RespostaDeSimulado)
            .where(RespostaDeSimulado.escolhida.is_not(None))
            .where(RespostaDeSimulado.respondida_em.is_not(None))
            .order_by(RespostaDeSimulado.respondida_em, RespostaDeSimulado.id)))
        ids_reais = {r.questao_id for r in respostas if not r.gerada}
        ids_geradas = {r.questao_id for r in respostas if r.gerada}
        reais = {q.id: q for q in s.scalars(
            select(QuestaoDeProva).where(QuestaoDeProva.id.in_(list(ids_reais))))} if ids_reais else {}
        geradas = {q.id: q for q in s.scalars(
            select(QuestaoGerada).where(QuestaoGerada.id.in_(list(ids_geradas))))} if ids_geradas else {}
        fora_do_treino = set(s.scalars(
            select(Classificacao.chave).where(Classificacao.principal.is_(True))
            .where(Classificacao.status == PENDENTE)))

    chave_do_id = {i: chave_da_questao(q.enunciado, q.alternativas) for i, q in reais.items()}
    por_item: dict[tuple, list] = {}
    for resposta in respostas:
        if resposta.gerada:
            questao = geradas.get(resposta.questao_id)
            if questao is None or questao.rejeitada:
                continue
            item = ("g", resposta.questao_id)
        else:
            questao = reais.get(resposta.questao_id)
            chave = chave_do_id.get(resposta.questao_id)
            if (questao is None or questao.anulada or chave in fora_do_treino
                    or chave in (reserva_chaves or set())):
                continue
            item = ("r", chave)
        por_item.setdefault(item, []).append(resposta)

    fila = []
    for (tipo, _), lista in por_item.items():
        achado = situacao(lista)
        if achado is None:
            continue
        etapa, vence, porque, falhou = achado
        fila.append(ItemParaRevisar(questao_id=lista[-1].questao_id, gerada=tipo == "g",
                                    etapa=etapa, vence_em=vence, porque=porque,
                                    falhou_em=falhou))
    fila.sort(key=lambda i: (i.vence_em, i.falhou_em, i.gerada, i.questao_id))
    return fila


def vencidos(hoje: date, reserva_chaves: set[str] | None = None) -> list[ItemParaRevisar]:
    """Os itens que vencem ate `hoje`, o mais atrasado primeiro."""
    return [i for i in todos(reserva_chaves) if i.vence_em <= hoje]


@dataclass
class Resumo:
    """O que o cartao "Revisar hoje" mostra da revisao por item."""

    vencidos: int = 0
    #: {"errei": 5, "deixei em branco": 2, "chutei": 1}, so o que tem.
    por_porque: dict = field(default_factory=dict)
    na_rodada: int = 0
    #: Sem nada vencido hoje, quando o proximo vence (None: fila vazia).
    proximo: date | None = None
    na_fila: int = 0


def resumo(hoje: date, reserva_chaves: set[str] | None = None) -> Resumo:
    fila = todos(reserva_chaves)
    hoje_ = [i for i in fila if i.vence_em <= hoje]
    por_porque: dict[str, int] = {}
    for item in hoje_:
        por_porque[item.porque] = por_porque.get(item.porque, 0) + 1
    futuros = [i.vence_em for i in fila if i.vence_em > hoje]
    return Resumo(vencidos=len(hoje_), por_porque=por_porque,
                  na_rodada=min(len(hoje_), POR_RODADA),
                  proximo=min(futuros) if futuros else None, na_fila=len(fila))


def criar_rodada(hoje: date, reserva_chaves: set[str] | None = None,
                 limite: int = POR_RODADA) -> Simulado | None:
    """A rodada da revisao por item: os mais atrasados primeiro, ate `limite`.
    None sem item vencido. Corrige na hora, como todo treino.

    A rodada guarda a resposta por (rodada, questao_id): uma real e uma
    gerada de mesmo id nao cabem juntas - a segunda fica para a proxima."""
    escolhidos, ids = [], set()
    for item in vencidos(hoje, reserva_chaves):
        if len(escolhidos) >= limite:
            break
        if item.questao_id in ids:
            continue
        ids.add(item.questao_id)
        escolhidos.append(item)
    if not escolhidos:
        return None
    criar_tabelas()
    with sessao() as s:
        simulado = Simulado(filtros={
            "rodada": RODADA,
            "quantidade": len(escolhidos),
            # A marca que o `metricas.rodada_que_revisa` le: e revisao.
            "revisao_por_item": [{"id": i.questao_id, "gerada": i.gerada, "etapa": i.etapa,
                                  "porque": i.porque} for i in escolhidos],
            "reais": sum(1 for i in escolhidos if not i.gerada),
            # As geradas lado a lado com as reais no relatorio, nunca somadas.
            "geradas_na_rodada": sum(1 for i in escolhidos if i.gerada),
        })
        s.add(simulado)
        s.flush()
        for ordem, item in enumerate(escolhidos, start=1):
            s.add(RespostaDeSimulado(simulado_id=simulado.id, questao_id=item.questao_id,
                                     ordem=ordem, gerada=item.gerada))
        return simulado
