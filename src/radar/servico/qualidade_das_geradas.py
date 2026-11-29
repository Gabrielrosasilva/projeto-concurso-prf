"""A qualidade das questoes geradas pela IA (PRF-94, auditoria de 29/11/2026, O-06).

A auditoria conferiu na lei 103 itens sorteados e nao achou gabarito errado -
mas achou outro defeito, que conferencia de gabarito nao pega: o item da IA
era "chutavel". Dentro do mesmo assunto, responder "Certo" quando o item e
mais comprido que a mediana acertava 57-60% nas geradas e 47-49% nas reais do
Cebraspe (P-12). A nota do treino subia por pista, e o cerebro aprendia uma
regra que nao vale na prova. A palavra absoluta ("apenas", "sempre"...)
tambem entrega um pouco mais do que nas reais.

Daqui saem duas coisas:

  * o INDICE DE CHUTE: quanto acerta quem so olha o tamanho (e quem so olha a
    palavra absoluta), por assunto, ao lado do mesmo indice nas reais. Na
    importacao de um lote de C/E, o terminal avisa quando passa do limite;
  * a REJEICAO COM MOTIVO: "essa questao esta errada" grava qual dos 8
    defeitos da auditoria era (e da para desfazer), para saber que tipo de
    erro a IA mais comete e em que assunto.
"""
from __future__ import annotations

import re
import statistics
import unicodedata
from dataclasses import dataclass

from sqlalchemy import select

from radar import conteudos as arvore
from radar.db import criar_tabelas, sessao
from radar.models import QuestaoDeProva, QuestaoGerada
from radar.questoes_certo_errado import e_certo_errado

#: A regra que so olha o tamanho acerta isto ou mais: o tamanho entrega.
LIMITE = 60

#: Menos itens que isto no grupo, e a porcentagem e sorte.
MINIMO = 20

#: As palavras absolutas que a auditoria contou (sem acento e em minusculas).
ABSOLUTAS = ("sempre", "nunca", "somente", "apenas", "exclusivamente", "qualquer",
             "em nenhuma hipotese", "independentemente")

#: Os 8 motivos de rejeicao: as categorias da auditoria (Parte 3).
MOTIVOS_DA_REJEICAO = {
    "gabarito": "Erro no gabarito",
    "justificativa": "Erro na justificativa",
    "conceito": "Erro jurídico ou conceitual",
    "referencia": "Referência inexistente ou incorreta",
    "ambigua": "Ambígua",
    "fora_do_edital": "Fora do conteúdo do edital",
    "repetitiva": "Repetitiva",
    "baixa_qualidade": "Baixa qualidade (fácil, genérica, previsível)",
}


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto or "")
                   if unicodedata.category(c) != "Mn").lower()


def tem_absoluta(enunciado: str) -> bool:
    texto = _sem_acento(enunciado)
    return any(re.search(rf"\b{re.escape(p)}\b", texto) for p in ABSOLUTAS)


def acerto_do_tamanho(itens) -> tuple[int, int]:
    """(acertos, contados) da regra "mais comprido que a mediana do grupo =
    Certo". `itens` e [(grupo, tamanho, resposta)]; o item do tamanho exato
    da mediana nao conta (a regra nao decide nada nele)."""
    grupos: dict = {}
    for grupo, tamanho, resposta in itens:
        grupos.setdefault(grupo, []).append((tamanho, resposta))
    acertos = contados = 0
    for lista in grupos.values():
        mediana = statistics.median(t for t, _ in lista)
        for tamanho, resposta in lista:
            if tamanho == mediana:
                continue
            contados += 1
            acertos += int((resposta == "c") == (tamanho > mediana))
    return acertos, contados


def acerto_da_absoluta(itens) -> tuple[int, int]:
    """(acertos, contados) da regra "tem palavra absoluta = Errado".
    `itens` e [(enunciado, resposta)]; so contam os que tem a palavra."""
    com = [(e, r) for e, r in itens if tem_absoluta(e)]
    return sum(1 for _e, r in com if r == "e"), len(com)


def _porcento(acertos: int, contados: int) -> int | None:
    return round(100 * acertos / contados) if contados >= MINIMO else None


def do_lote(questoes) -> int | None:
    """O indice de chute pelo tamanho de um lote importado (`gerador.QuestaoNova`
    ou `QuestaoGerada`), por conteudo. None com poucos itens."""
    itens = [(getattr(q, "conteudo", None) or "", len(q.enunciado or ""), q.resposta)
             for q in questoes if q.resposta in ("c", "e")]
    return _porcento(*acerto_do_tamanho(itens))


@dataclass(frozen=True)
class IndiceDoAssunto:
    assunto: str
    itens: int
    tamanho: int | None           # % de acerto de "mais comprido = Certo"
    absoluta: int | None          # % de acerto de "palavra absoluta = Errado"
    tamanho_nas_reais: int | None  # o mesmo, nas reais do assunto

    @property
    def alerta(self) -> bool:
        return self.tamanho is not None and self.tamanho >= LIMITE


@dataclass(frozen=True)
class Indices:
    """O indice no banco inteiro e por assunto, as geradas ao lado das reais."""

    tamanho: int | None
    absoluta: int | None
    tamanho_nas_reais: int | None
    absoluta_nas_reais: int | None
    assuntos: list

    @property
    def em_alerta(self) -> list:
        return [a for a in self.assuntos if a.alerta]


def _assunto(caminho: str | None) -> str:
    partes = arvore.partes(caminho or "")
    return arvore.SEPARADOR.join(partes[:2]) if len(partes) >= 2 else (caminho or "")


def indices() -> Indices:
    from radar.servico.classificacoes import chave_de
    from radar.servico.desempenho_por_conteudo import nos_das_questoes

    criar_tabelas()
    with sessao() as s:
        # O indice mede a escrita da IA: os itens lidos da lei pelo radar
        # (modo "da_lei", as infracoes do CTB) ficam fora.
        geradas = [(q.conteudo, q.enunciado, q.resposta) for q in s.scalars(
            select(QuestaoGerada).where(QuestaoGerada.rejeitada.is_(False))
            .where(QuestaoGerada.modo != "da_lei"))
            if e_certo_errado(q.alternativas) and q.resposta in ("c", "e")]
        reais_brutas = [q for q in s.scalars(
            select(QuestaoDeProva).where(QuestaoDeProva.evidencia.in_(("alvo", "complementar")))
            .where(QuestaoDeProva.anulada.is_not(True)))
            if e_certo_errado(q.alternativas) and q.resposta in ("c", "e")]
    no_da_chave = nos_das_questoes()
    reais = [(no_da_chave.get(chave_de(q), ""), q.enunciado, q.resposta) for q in reais_brutas]

    def tamanho(lista):
        return acerto_do_tamanho([(_assunto(c), len(e or ""), r) for c, e, r in lista])

    def absoluta(lista):
        return acerto_da_absoluta([(e, r) for _c, e, r in lista])

    por_assunto: dict[str, list] = {}
    for item in geradas:
        por_assunto.setdefault(_assunto(item[0]), []).append(item)
    reais_por_assunto: dict[str, list] = {}
    for item in reais:
        reais_por_assunto.setdefault(_assunto(item[0]), []).append(item)
    assuntos = [IndiceDoAssunto(assunto, len(lista), _porcento(*tamanho(lista)),
                                _porcento(*absoluta(lista)),
                                _porcento(*tamanho(reais_por_assunto.get(assunto, []))))
                for assunto, lista in por_assunto.items() if assunto]
    assuntos.sort(key=lambda a: (-(a.tamanho or 0), a.assunto))
    return Indices(tamanho=_porcento(*tamanho(geradas)), absoluta=_porcento(*absoluta(geradas)),
                   tamanho_nas_reais=_porcento(*tamanho(reais)),
                   absoluta_nas_reais=_porcento(*absoluta(reais)), assuntos=assuntos)


@dataclass(frozen=True)
class Rejeitada:
    id: int
    assunto: str
    enunciado: str
    motivo: str | None


def rejeitadas(limite: int = 30) -> tuple[dict[str, int], list[Rejeitada]]:
    """({motivo: quantas}, as ultimas rejeitadas): o painel dos defeitos."""
    criar_tabelas()
    with sessao() as s:
        todas = list(s.scalars(select(QuestaoGerada).where(QuestaoGerada.rejeitada.is_(True))
                               .order_by(QuestaoGerada.id.desc())))
    contagem: dict[str, int] = {}
    for q in todas:
        chave = q.motivo_da_rejeicao or "sem_motivo"
        contagem[chave] = contagem.get(chave, 0) + 1
    return contagem, [Rejeitada(q.id, _assunto(q.conteudo), q.enunciado, q.motivo_da_rejeicao)
                      for q in todas[:limite]]
