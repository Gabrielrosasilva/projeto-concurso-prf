"""A prontidao para a prova (PRF-94, auditoria de 29/11/2026, O-01): a nota
liquida que eu faria hoje na objetiva, projetada pelo peso de cada materia.

O radar ja dizia a nota liquida por materia e por bloco, mas nao respondia "e
na prova, quanto daria?". Esta conta responde, com tres cuidados:

  * so questao REAL de Certo/Errado que mede (a gerada treina; a multipla
    escolha nao e o formato da prova), uma vez por item (a CHAVE);
  * duas leituras, que dao a faixa honesta: "na primeira vez" (a primeira
    resposta a cada item - o item nunca visto, como na prova) e "pelo que sei
    hoje" (a resposta que vale: a primeira do ultimo dia, PRF-92). O item
    visto antes e mais facil; a verdade fica entre as duas;
  * cada materia pesa o que pesa na prova (os itens dela no plano: Transito
    30, Portugues 18...), e so entra a materia com o minimo de respostas do
    `config/amostra.yml`. A projecao diz quantos dos 120 itens ela cobre, e
    vem com o intervalo de 95% (a variancia de cada materia, somada).

Os minimos do edital (15, 10, 10 e 50, item 9.12.4) e as notas de 2021 (o
corte para ter a discursiva corrigida, 73; a mediana das 1.500, 83) entram
como REFERENCIA historica - o edital novo pode mudar tudo. E estimativa, nao
previsao: a tela diz isso.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from sqlalchemy import select

from radar import amostra as regua
from radar import cronograma as plano_de_estudo
from radar.db import criar_tabelas, sessao
from radar.models import QuestaoDeProva
from radar.origem import AUTOMATICO
from radar.questoes_certo_errado import EM_BRANCO

#: O z do intervalo de 95%.
Z_95 = 1.96


@dataclass(frozen=True)
class Projecao:
    """A projecao de um conjunto de itens: a media por item (de -1 a +1), a
    variancia e quantos itens da prova ela representa."""

    respostas: int
    media: float              # pontos por item: certo +1, errado -1, branco 0
    variancia: float          # da pontuacao de um item
    itens_na_prova: int

    @property
    def pontos(self) -> float:
        return self.media * self.itens_na_prova

    @property
    def margem(self) -> float:
        """Meia largura do intervalo de 95%, em pontos da prova."""
        if not self.respostas:
            return float(self.itens_na_prova)
        return Z_95 * self.itens_na_prova * math.sqrt(self.variancia / self.respostas)


def _projecao(pontos_dos_itens: list[int], itens_na_prova: int) -> Projecao:
    n = len(pontos_dos_itens)
    if not n:
        return Projecao(0, 0.0, 0.0, itens_na_prova)
    media = sum(pontos_dos_itens) / n
    variancia = sum(p * p for p in pontos_dos_itens) / n - media * media
    return Projecao(n, media, max(variancia, 0.0), itens_na_prova)


@dataclass
class LinhaDaMateria:
    materia: str
    itens_na_prova: int
    bloco: str | None
    primeira: Projecao
    hoje: Projecao
    minimo: int

    @property
    def entra(self) -> bool:
        """A materia entra na projecao: tem o minimo de respostas."""
        return self.hoje.respostas >= self.minimo


@dataclass
class Faixa:
    """A soma de varias materias: pontos, margem e quantos itens cobre."""

    pontos: float = 0.0
    variancia_dos_pontos: float = 0.0
    itens_cobertos: int = 0

    @property
    def margem(self) -> float:
        return Z_95 * math.sqrt(self.variancia_dos_pontos)

    def somar(self, p: Projecao) -> None:
        self.pontos += p.pontos
        if p.respostas:
            self.variancia_dos_pontos += (p.itens_na_prova ** 2) * p.variancia / p.respostas
        self.itens_cobertos += p.itens_na_prova


@dataclass
class LinhaDoBloco:
    bloco: str                # "I", "II", "III" ou "total"
    itens_na_prova: int
    minimo: int | None        # pontos (edital 2021, 9.12.4)
    primeira: Faixa = field(default_factory=Faixa)
    hoje: Faixa = field(default_factory=Faixa)

    @property
    def completo(self) -> bool:
        return self.hoje.itens_cobertos >= self.itens_na_prova

    @property
    def situacao(self) -> str:
        """"incompleto" (falta materia com amostra), "acima", "abaixo" ou
        "incerto" - o intervalo das DUAS leituras contra o minimo."""
        if not self.completo or self.minimo is None:
            return "incompleto"
        baixo = min(self.primeira.pontos - self.primeira.margem,
                    self.hoje.pontos - self.hoje.margem)
        alto = max(self.primeira.pontos + self.primeira.margem,
                   self.hoje.pontos + self.hoje.margem)
        if baixo >= self.minimo:
            return "acima"
        if alto < self.minimo:
            return "abaixo"
        return "incerto"


@dataclass
class Prontidao:
    origem = AUTOMATICO

    materias: list[LinhaDaMateria] = field(default_factory=list)
    blocos: list[LinhaDoBloco] = field(default_factory=list)
    minimo: int = 20
    #: As referencias de 2021, do arquivo dos aprovados (None sem ele).
    corte_2021: float | None = None
    mediana_2021: float | None = None

    @property
    def total(self) -> LinhaDoBloco | None:
        return next((b for b in self.blocos if b.bloco == "total"), None)


def _pontos(resposta) -> int:
    if resposta.escolhida == EM_BRANCO:
        return 0
    return 1 if resposta.acertou else -1


def montar(plano=None) -> Prontidao:
    from radar import alvo
    from radar.servico import aprovados, metricas, simulado_do_estudado
    from radar.servico.materias import _achar

    plano = plano or plano_de_estudo.carregar()
    minimo = regua.carregar().do_nivel("materia")
    criar_tabelas()
    with sessao() as s:
        # O Simulado do que ja estudei fica fora (PRF-123): so tem os temas que
        # eu ja fiz, e sai mais alto que a prova inteira.
        fora = simulado_do_estudado.rodadas_do_estudado(s)
        todas = [r for r in metricas.respostas_de_certo_errado(s) if r.simulado_id not in fora]
        chaves = metricas._chaves_das_questoes(s, {r.questao_id for r in todas})
        hoje = metricas.as_que_valem(todas, chaves)
        ids = list({r.questao_id for r in todas})
        materias = (dict(s.execute(select(QuestaoDeProva.id, QuestaoDeProva.materia)
                                   .where(QuestaoDeProva.id.in_(ids))).all()) if ids else {})
    # A primeira resposta de cada item (pela chave), a do item nunca visto.
    primeiras: dict = {}
    for r in todas:
        primeiras.setdefault(chaves.get(r.questao_id, r.questao_id), r)

    nome = metricas._nome_da_materia()
    nomes = [m.nome for m in plano.materias]
    dados = aprovados.carregar()
    bloco_de = {}
    if dados:
        for bloco, lista in dados["blocos"].items():
            for materia in lista:
                achada = _achar(materia, nomes)
                if achada:
                    bloco_de[achada] = bloco

    def por_materia(respostas) -> dict[str, list[int]]:
        saida: dict[str, list[int]] = {}
        for r in respostas:
            materia = _achar(nome(materias.get(r.questao_id)), nomes)
            if materia:
                saida.setdefault(materia, []).append(_pontos(r))
        return saida

    da_primeira = por_materia(primeiras.values())
    de_hoje = por_materia(hoje.values())
    linhas = [LinhaDaMateria(m.nome, m.questoes, bloco_de.get(m.nome),
                             _projecao(da_primeira.get(m.nome, []), m.questoes),
                             _projecao(de_hoje.get(m.nome, []), m.questoes), minimo)
              for m in plano.materias if m.questoes]

    minimos = alvo.minimos_da_objetiva()
    itens_do_bloco: dict[str, int] = {}
    for linha in linhas:
        if linha.bloco:
            itens_do_bloco[linha.bloco] = itens_do_bloco.get(linha.bloco, 0) + linha.itens_na_prova
    blocos = [LinhaDoBloco(b, itens_do_bloco[b], minimos.get(b)) for b in sorted(itens_do_bloco)]
    total = LinhaDoBloco("total", sum(itens_do_bloco.values()), minimos.get("total"))
    for linha in linhas:
        if not linha.entra:
            continue
        for alvo_da_soma in [b for b in blocos if b.bloco == linha.bloco] + [total]:
            alvo_da_soma.primeira.somar(linha.primeira)
            alvo_da_soma.hoje.somar(linha.hoje)
    linhas.sort(key=lambda l: (-l.itens_na_prova, l.materia))
    referencia = (dados or {}).get("2021") or {}
    return Prontidao(materias=linhas, blocos=blocos + [total], minimo=minimo,
                     corte_2021=referencia.get("corte_da_ampla"),
                     mediana_2021=((referencia.get("as_1500") or {}).get("objetiva") or {}).get("mediana"))
