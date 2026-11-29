"""A conferencia pelo uso (PRF-95, auditoria de 29/11/2026, O-16).

Conferir a classificacao de uma questao real, ou o artigo de uma gerada, era
tarefa a parte (a tela de conferencia), e ninguem fazia: no dia da auditoria,
0 classificacoes conferidas por mim. Mas a questao ja esta aberta na hora de
corrigir, com a explicacao do lado: um toque ali confere sem tarefa nova.

  * Real: "o assunto esta certo?". Sim marca a classificacao principal como
    conferida por mim - a mesma `classificacoes.conferir` da tela de
    conferencia. Nao a deixa PENDENTE, com o motivo: ela sai do treino por
    assunto (decisao 171) ate eu escolher o no certo na conferencia.
  * Gerada: "conferi na lei". Grava a data em `conferida_na_lei_em`. Diz so
    que eu li o artigo e o gabarito bateu: a gerada continua treinando e
    nunca medindo (regra 1). Se nao bateu, o botao e o "esta errada".
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select

from radar.db import criar_tabelas, sessao
from radar.models import Classificacao, QuestaoGerada, agora
from radar.servico import classificacoes

#: O motivo que o "Nao" grava na pendente: diz de onde veio.
MOTIVO_DO_NAO = "marcado ao corrigir a questão: o assunto não confere"


@dataclass(frozen=True)
class AssuntoDaReal:
    """A classificacao principal de uma questao real, para o "esta certo?"."""

    chave: str
    conteudo: str
    status: str
    conferida_em: datetime | None
    #: Quem conferiu, quando nao fui eu (a reanalise as cegas, decisao 104).
    conferida_por: str | None

    @property
    def conferida_por_mim(self) -> bool:
        return self.conferida_em is not None and not self.conferida_por

    @property
    def pendente(self) -> bool:
        return self.status == classificacoes.PENDENTE


def assunto_da_real(questao) -> AssuntoDaReal | None:
    """A classificacao principal da questao real; None sem classificacao."""
    chave = classificacoes.chave_de(questao)
    criar_tabelas()
    with sessao() as s:
        linha = s.scalar(select(Classificacao)
                         .where(Classificacao.chave == chave)
                         .where(Classificacao.principal.is_(True)))
        if linha is None:
            return None
        return AssuntoDaReal(chave, linha.conteudo, linha.status,
                             linha.conferida_em, linha.conferida_por)


def responder_assunto(chave: str, confere: bool) -> None:
    """O "Sim" confirma; o "Nao" deixa pendente com o motivo. As duas gravam
    o arquivo versionado das classificacoes, como a tela de conferencia."""
    if confere:
        classificacoes.conferir(chave)
    else:
        classificacoes.conferir(chave, pendente=MOTIVO_DO_NAO)
    classificacoes.exportar()


def conferir_gerada(questao_id: int, quando: datetime | None = None) -> bool:
    """O "conferi na lei" da gerada. False se ela nao existe ou foi rejeitada
    (a rejeitada ja disse que estava errada)."""
    criar_tabelas()
    with sessao() as s:
        questao = s.get(QuestaoGerada, questao_id)
        if questao is None or questao.rejeitada:
            return False
        questao.conferida_na_lei_em = quando or agora()
        return True


@dataclass(frozen=True)
class Contagem:
    classificacoes_conferidas: int
    geradas_conferidas: int


def contagem() -> Contagem:
    """Quanto ja foi conferido por mim: as classificacoes principais (sem a
    reanalise as cegas) e as geradas na lei, sem as rejeitadas."""
    criar_tabelas()
    with sessao() as s:
        reais = s.scalar(select(func.count()).select_from(Classificacao)
                         .where(Classificacao.principal.is_(True))
                         .where(Classificacao.conferida_em.is_not(None))
                         .where(Classificacao.conferida_por.is_(None)))
        geradas = s.scalar(select(func.count()).select_from(QuestaoGerada)
                           .where(QuestaoGerada.conferida_na_lei_em.is_not(None))
                           .where(QuestaoGerada.rejeitada.is_(False)))
    return Contagem(reais or 0, geradas or 0)
