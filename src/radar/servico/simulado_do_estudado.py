"""O Simulado do que ja estudei (PRF-123, Etapa 2 do plano de 22/12/2026).

O Simulado da tela Simulado (`simulado_avulso`) tira questao de todas as
materias do edital, inclusive da que eu ainda nao estudei: errar o que nunca
vi nao diz nada. Este so tira questao dos TEMAS QUE EU JA FIZ.

O tema feito e o da "tag verde" (respostas do Gabriel de 22/12): o circulo
marcado na Hoje numa faixa do tema - a teoria, a Fixacao ou a Aprendizagem.
Basta uma delas. A revisao (R+7, R+30), a Manutencao do Ciclo 2 e o
Portugues de todo dia nao acrescentam tema: elas revisam o que ja entrou. O
tema de dia passado sem nenhum circulo marcado e PENDENTE: nao entra, e a tela
lista para eu rever depois. A lista nao e gravada: sai dos circulos, toda vez.

A regra, em cada materia estudada:

  1. as do Cebraspe que eu nunca fiz;
  2. as do Cebraspe que eu errei, deixei em branco ou chutei da ultima vez;
  3. acabando o Cebraspe, as de OUTRAS BANCAS do tema (pedido do Gabriel de
     23/12): as que eu nunca fiz e depois as que eu errei. Treinam o
     conteudo, mas nao o padrao do Cebraspe: o numero delas aparece a parte
     e fica fora da nota liquida (multipla escolha nao tem a regra do item
     errado anular um certo);
  4. as reais que eu acertei, a de mais tempo primeiro (repetir e o ultimo
     recurso: mede em parte a memoria);
  5. so quando as reais do tema acabaram, o Certo/Errado da IA (🟣, fora da
     nota): o que eu nunca fiz e, depois, o que eu errei.

A do Cebraspe e a que mede (Certo/Errado, alvo e complementar aceito, uma
por chave) e nunca a guardada para o diagnostico ou o fechamento.

O tamanho e meu (30 a 120). As questoes se dividem entre as materias
estudadas na proporcao dos itens da prova (o bloco `materias` do plano), com
um minimo por materia (`config/amostra.yml`, `simulado_do_estudado`): uma
questao so de uma materia nao e desempenho. A tela mostra ANTES quantas serao
novas, a rever, de outras bancas, repetidas e da IA, e eu confirmo. O que o acervo nao tem
fica faltando, dito na tela: nao passa para outra materia, que desfiguraria o
peso.

Treina, e nao mede a prova inteira: cobre so parte do conteudo e sai mais
alto que a prova. Por isso fica fora da prontidao (`rodadas_do_estudado`), e o
relatorio mostra, alem da nota de tudo, a das questoes que eram de 1a vez e o
historico das que eu ja tinha feito.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select

from radar import conteudos as arvore
from radar import cronograma as plano_de_estudo
from radar import fichas
from radar.db import criar_tabelas, sessao
from radar.models import EstadoDoDia, QuestaoDeProva, RespostaDeSimulado, Simulado
from radar.servico import (compilado, composicao, cronograma, metricas, outras_bancas,
                           reais_do_tema, simulado_avulso, simulado_da_semana)
from radar.servico import fichas as servico_fichas
from radar.servico.faixa_no_radar import nos_da_faixa

#: O nome da rodada em `Simulado.filtros`.
RODADA = "simulado_do_estudado"

#: O tamanho que eu escolho (respostas do Gabriel de 22/12).
QUANTIDADE_MINIMA, QUANTIDADE_PADRAO, QUANTIDADE_MAXIMA = 30, 60, 120

#: As faixas cujo circulo marca o tema como feito: a teoria (e o estudo de
#: Portugues e de Raciocinio, que fazem o papel dela) e as de questoes do tema
#: (Fixacao, Aprendizagem). A revisao fica fora: revisa o que ja entrou.
TIPOS_QUE_MARCAM = ("teoria", "portugues", "raciocinio", "questoes")

CEBRASPE, OUTRA_BANCA, GERADA = (simulado_avulso.CEBRASPE, simulado_avulso.OUTRA_BANCA,
                                 simulado_avulso.GERADA)


@dataclass(frozen=True)
class TemaEstudado:
    tema: str
    materia: str
    nos: tuple
    #: O primeiro dia em que marquei um circulo do tema.
    feito_em: date


@dataclass(frozen=True)
class TemaPendente:
    tema: str
    materia: str
    #: O dia da faixa de estudo do tema, que ficou sem circulo.
    data: date


# --- os temas feitos --------------------------------------------------------------

def marca_o_tema(faixa) -> bool:
    """O circulo desta faixa diz que o tema foi feito?"""
    if getattr(faixa, "desligada", False) or faixa.tipo not in TIPOS_QUE_MARCAM:
        return False
    # O Portugues de todo dia e a materia inteira: nao e tema.
    return not getattr(faixa, "materia_inteira", False)


def separar_temas(temas, feitas_por_dia: dict, hoje: date, materias: set[str],
                  nos_do_tema) -> tuple[list[TemaEstudado], list[TemaPendente]]:
    """Os temas do plano em feitos e pendentes. A conta pura: `temas` sao os
    `fichas.TemaDoPlano`, `feitas_por_dia` e {data: {(bloco, indice)}} dos
    circulos marcados, `nos_do_tema(tema)` diz os nos de um tema.

    Tema de materia que nao cai na prova (a Redacao) fica fora dos dois. O de
    hoje sem circulo ainda nao e pendente: o dia nao acabou."""
    feitos, pendentes = [], []
    for tema in temas:
        if tema.materia not in materias:
            continue
        marcadas = sorted(f.data for f in tema.faixas
                          if f.data <= hoje and marca_o_tema(f.faixa)
                          and (f.bloco, f.indice) in feitas_por_dia.get(f.data, set()))
        if marcadas:
            nos = tuple(nos_do_tema(tema))
            if nos:
                feitos.append(TemaEstudado(tema.tema, tema.materia, nos, marcadas[0]))
            continue
        estudo = tema.estudo() or (tema.faixas[0] if tema.faixas else None)
        if estudo is not None and estudo.data < hoje:
            pendentes.append(TemaPendente(tema.tema, tema.materia, estudo.data))
    feitos.sort(key=lambda t: (t.feito_em, t.tema))
    pendentes.sort(key=lambda t: (t.data, t.tema))
    return feitos, pendentes


def _feitas_por_dia(plano, ate: date) -> dict[date, set]:
    """{data: {(bloco, indice)}} dos circulos marcados ate `ate`, so os que
    ainda batem com o titulo da faixa do plano (`cronograma.faixas_feitas`)."""
    criar_tabelas()
    with sessao() as s:
        estados = list(s.scalars(select(EstadoDoDia).where(EstadoDoDia.data <= ate)))
        return {e.data: cronograma.faixas_feitas(plano.dia(e.data), e) for e in estados}


def temas(hoje: date | None = None, plano=None) -> tuple[list[TemaEstudado], list[TemaPendente]]:
    """Os temas que eu ja fiz e os pendentes, pelos circulos da Hoje."""
    hoje = hoje or cronograma.hoje_local()
    plano = plano or plano_de_estudo.carregar()
    escritas = servico_fichas.carregar()

    def nos_do_tema(tema) -> list[str]:
        # Os nos da ficha do tema, como o botao CEBRASPE da faixa
        # (`faixa_no_radar.nos_da_faixa`); sem ficha, os do plano.
        for f in tema.faixas:
            nos = nos_da_faixa(f.faixa, fichas.da_faixa(f.faixa, escritas))
            if nos:
                return nos
        return []

    return separar_temas(fichas.temas_do_plano(plano), _feitas_por_dia(plano, hoje), hoje,
                         set(simulado_avulso.pesos_do_edital()), nos_do_tema)


# --- a divisao --------------------------------------------------------------------

def minimo_por_materia() -> int:
    """O minimo de questoes de cada materia na rodada (`config/amostra.yml`)."""
    from radar import amostra as regua

    return regua.carregar().minimo_no_simulado_do_estudado


def cotas(pesos: dict[str, int], quantidade: int, minimo: int) -> dict[str, int] | None:
    """{materia: quantas}, pelo peso na prova, com o minimo em cada uma. None
    quando a quantidade nao da o minimo para todas."""
    if not pesos or minimo * len(pesos) > quantidade:
        return None
    saida = compilado.distribuir(pesos, quantidade)
    # A que ficou abaixo do minimo tira da que tem mais (a de mais peso no
    # empate): o peso continua mandando, so o piso muda.
    for materia in sorted(pesos, key=lambda m: (pesos[m], m)):
        while saida[materia] < minimo:
            doadora = max((m for m in saida if saida[m] > minimo),
                          key=lambda m: (saida[m], pesos[m]))
            saida[doadora] -= 1
            saida[materia] += 1
    return saida


def quantidade_valida(quantas) -> int:
    """O tamanho pedido, dentro de 30 a 120; o padrao quando nao veio."""
    try:
        quantas = int(quantas)
    except (TypeError, ValueError):
        return QUANTIDADE_PADRAO
    return max(QUANTIDADE_MINIMA, min(quantas, QUANTIDADE_MAXIMA))


# --- as filas ---------------------------------------------------------------------

def _dentro(conteudo: str | None, nos) -> bool:
    return bool(conteudo) and any(conteudo == no or conteudo.startswith(no + arvore.SEPARADOR)
                                  for no in nos)


def fila_da_materia(materia: str, nos: list[str], *, estoque: dict, reserva, geradas: list,
                    feitas_reais: set[str], feitas_geradas: set[int], rever, quando: dict,
                    sorteio: random.Random, outras: list = (),
                    feitas_outras: set[str] = frozenset()) -> list[simulado_avulso.Escolhida]:
    """As candidatas da materia, na ordem da regra (o docstring do modulo).
    Cada grupo embaralhado; as repetidas, a de mais tempo primeiro. `outras`
    sao as `outras_bancas.Candidata` (a mesma questao pela `mesma`)."""
    E = simulado_avulso.Escolhida
    reais = [c for c in reais_do_tema.do_tema(nos, estoque) if c.chave not in reserva.chaves]
    novas = [E(c.id, CEBRASPE, materia, False) for c in reais
             if c.impressao not in feitas_reais and c.impressao not in rever.impressoes]
    a_rever = [E(c.id, CEBRASPE, materia, True) for c in reais if c.impressao in rever.impressoes]
    de_outras = [c for c in outras if _dentro(c.conteudo, nos)]
    outras_novas = [E(c.id, OUTRA_BANCA, materia, False) for c in de_outras
                    if c.mesma not in feitas_outras and c.mesma not in rever.mesmas]
    outras_a_rever = [E(c.id, OUTRA_BANCA, materia, True) for c in de_outras
                      if c.mesma in rever.mesmas]
    da_ia = [i for i, no in geradas if _dentro(no, nos)]
    ia_nova = [E(i, GERADA, materia, False) for i in da_ia
               if i not in feitas_geradas and i not in rever.geradas]
    ia_a_rever = [E(i, GERADA, materia, True) for i in da_ia if i in rever.geradas]
    for grupo in (novas, a_rever, outras_novas, outras_a_rever, ia_nova, ia_a_rever):
        sorteio.shuffle(grupo)
    # As que eu acertei, o Cebraspe e as outras juntas, a de mais tempo primeiro.
    acertadas = ([(quando.get(c.impressao), E(c.id, CEBRASPE, materia, False, True))
                  for c in reais
                  if c.impressao in feitas_reais and c.impressao not in rever.impressoes]
                 + [(quando.get(c.mesma), E(c.id, OUTRA_BANCA, materia, False, True))
                    for c in de_outras
                    if c.mesma in feitas_outras and c.mesma not in rever.mesmas])
    sorteio.shuffle(acertadas)
    acertadas.sort(key=lambda par: (par[0] is None, par[0] or 0))
    return (novas + a_rever + outras_novas + outras_a_rever + [e for _q, e in acertadas]
            + ia_nova + ia_a_rever)


def _tirar(fila: list, quantas: int, vistas: set[int]) -> list:
    """As primeiras `quantas` da fila, sem repetir id na rodada (a resposta e
    gravada por (rodada, questao_id): real e gerada de mesmo id nao cabem)."""
    saida = []
    for e in fila:
        if len(saida) >= quantas:
            break
        if e.questao_id in vistas:
            continue
        vistas.add(e.questao_id)
        saida.append(e)
    return saida


# --- a previa e a rodada -------------------------------------------------------------

@dataclass
class LinhaDaPrevia:
    materia: str
    peso: int
    cota: int
    temas: list[str]
    novas: int = 0
    a_rever: int = 0
    repetidas: int = 0
    #: As de outra banca (multipla escolha): treinam, fora da nota liquida.
    outras: int = 0
    de_ia: int = 0

    @property
    def reais(self) -> int:
        return self.novas + self.a_rever + self.repetidas + self.outras

    @property
    def entram(self) -> int:
        return self.reais + self.de_ia

    @property
    def falta(self) -> int:
        """O que nem as reais nem a IA cobrem."""
        return max(self.cota - self.entram, 0)


@dataclass
class Previa:
    """O que a tela mostra antes de eu confirmar."""

    pedidas: int
    minimo: int
    estudados: list[TemaEstudado]
    pendentes: list[TemaPendente]
    linhas: list[LinhaDaPrevia] = field(default_factory=list)
    #: Por que nao da para montar (sem tema feito, ou o minimo nao cabe).
    recusa: str | None = None
    #: As escolhidas, na ordem da rodada (so para o `criar`).
    escolhidas: list = field(default_factory=list, repr=False)

    def _soma(self, campo: str) -> int:
        return sum(getattr(linha, campo) for linha in self.linhas)

    @property
    def novas(self) -> int:
        return self._soma("novas")

    @property
    def a_rever(self) -> int:
        return self._soma("a_rever")

    @property
    def repetidas(self) -> int:
        return self._soma("repetidas")

    @property
    def outras(self) -> int:
        return self._soma("outras")

    @property
    def de_ia(self) -> int:
        return self._soma("de_ia")

    @property
    def total(self) -> int:
        return self._soma("entram")

    @property
    def falta(self) -> int:
        return self._soma("falta")


def montar(quantidade: int, *, hoje: date | None = None, plano=None,
           sorteio: random.Random | None = None) -> Previa:
    """A previa: os temas, a divisao e, por materia, quantas de cada grupo."""
    hoje = hoje or cronograma.hoje_local()
    quantidade = quantidade_valida(quantidade)
    minimo = minimo_por_materia()
    estudados, pendentes = temas(hoje, plano)
    previa = Previa(quantidade, minimo, estudados, pendentes)
    if not estudados:
        previa.recusa = ("Nenhum tema com o círculo marcado na Hoje ainda: marque a teoria, "
                         "a Fixação ou a Aprendizagem do tema que você fez.")
        return previa

    pesos_da_prova = simulado_avulso.pesos_do_edital()
    nos_por_materia: dict[str, list[str]] = {}
    temas_por_materia: dict[str, list[str]] = {}
    for t in estudados:
        nos_por_materia.setdefault(t.materia, []).extend(n for n in t.nos
                                                          if n not in nos_por_materia.get(t.materia, []))
        temas_por_materia.setdefault(t.materia, []).append(t.tema)
    pesos = {m: pesos_da_prova[m] for m in pesos_da_prova if m in nos_por_materia}
    divisao = cotas(pesos, quantidade, minimo)
    if divisao is None:
        previa.recusa = (f"Com {quantidade} questões não cabe o mínimo de {minimo} em cada uma "
                         f"das {len(pesos)} matérias estudadas: peça pelo menos "
                         f"{minimo * len(pesos)}.")
        return previa

    sorteio = sorteio or random.Random()
    rever = simulado_da_semana.a_rever()
    todos_os_nos = [n for nos in nos_por_materia.values() for n in nos]
    contexto = dict(
        estoque=composicao.estoque_real(), reserva=composicao.reserva_das_que_medem(hoje),
        outras=outras_bancas.estoque(todos_os_nos), feitas_outras=outras_bancas.respondidas(),
        geradas=simulado_avulso._geradas_de_certo_errado(),
        feitas_reais=composicao.ja_respondidas(),
        feitas_geradas=set(metricas.ultimas_das_geradas()), rever=rever,
        quando=simulado_avulso._quando_respondi(), sorteio=sorteio)
    vistas: set[int] = set()
    # A ordem da prova: a materia de mais peso primeiro.
    for materia in sorted(pesos, key=lambda m: (-pesos[m], m)):
        fila = fila_da_materia(materia, nos_por_materia[materia], **contexto)
        tiradas = _tirar(fila, divisao[materia], vistas)
        linha = LinhaDaPrevia(materia, pesos[materia], divisao[materia],
                              temas_por_materia[materia])
        for e in tiradas:
            if e.origem == GERADA:
                linha.de_ia += 1
            elif e.origem == OUTRA_BANCA:
                linha.outras += 1
            elif e.repetida:
                linha.repetidas += 1
            elif e.a_rever:
                linha.a_rever += 1
            else:
                linha.novas += 1
        previa.linhas.append(linha)
        previa.escolhidas.extend(tiradas)
    if not previa.escolhidas:
        previa.recusa = ("Os temas estudados não têm questão real nem de IA no radar "
                         "(fora as guardadas para o diagnóstico e o fechamento).")
    return previa


def criar(quantidade: int, *, hoje: date | None = None, plano=None,
          sorteio: random.Random | None = None) -> tuple[Simulado | None, Previa]:
    """A rodada, montada de novo na hora do clique (o sorteio e outro, os
    numeros da previa sao os mesmos). None com a recusa na previa."""
    previa = montar(quantidade, hoje=hoje, plano=plano, sorteio=sorteio)
    if previa.recusa or not previa.escolhidas:
        return None, previa
    escolhidas = previa.escolhidas
    filtros = {
        "rodada": RODADA,
        "quantidade": len(escolhidas),
        "pedidas": previa.pedidas,
        "por_materia": {linha.materia: linha.entram for linha in previa.linhas if linha.entram},
        "cebraspe": sum(1 for e in escolhidas if e.origem == CEBRASPE),
        # A mesma chave do Simulado avulso: as de outra banca contam a parte.
        "outras": previa.outras,
        # A mesma chave dos outros simulados: o relatorio mostra as reais e
        # as geradas lado a lado, nunca somadas.
        "geradas_na_rodada": previa.de_ia,
        # So o Cebraspe nestes tres: a de outra banca esta em "outras".
        "novas": previa.novas,
        "a_rever": previa.a_rever,
        "repetidas": previa.repetidas,
        # As reais que eu ja tinha feito: o relatorio separa a nota delas da
        # das de 1a vez e mostra o historico de cada uma.
        "ja_feitas": [e.questao_id for e in escolhidas
                      if e.origem == CEBRASPE and (e.a_rever or e.repetida)],
        "temas_estudados": len(previa.estudados),
        "temas_pendentes": len(previa.pendentes),
        "materias_estudadas": [linha.materia for linha in previa.linhas],
        **({"faltaram": previa.pedidas - len(escolhidas)}
           if len(escolhidas) < previa.pedidas else {}),
    }
    criar_tabelas()
    with sessao() as s:
        simulado = Simulado(filtros=filtros)
        s.add(simulado)
        s.flush()
        for ordem, e in enumerate(escolhidas, start=1):
            s.add(RespostaDeSimulado(simulado_id=simulado.id, questao_id=e.questao_id,
                                     ordem=ordem, gerada=e.origem == GERADA))
    return simulado, previa


# --- o resultado ----------------------------------------------------------------------

def do_estudado(simulado) -> bool:
    return (getattr(simulado, "filtros", None) or {}).get("rodada") == RODADA


def rodadas_do_estudado(s) -> set[int]:
    """Os ids das rodadas deste simulado: a prontidao as deixa de fora."""
    return {i for i, f in s.execute(select(Simulado.id, Simulado.filtros)).all()
            if (f or {}).get("rodada") == RODADA}


@dataclass(frozen=True)
class Passagem:
    """Uma resposta anterior a uma questao: o dia e o que deu."""

    dia: date | None
    resultado: str          # "certo", "errado" ou "branco"


@dataclass(frozen=True)
class Historico:
    """Uma questao que eu ja tinha feito, com o que deu antes e agora."""

    ordem: int
    questao_id: int
    materia: str
    antes: tuple            # (Passagem, ...), a mais antiga primeiro
    agora: str | None       # "certo", "errado", "branco" ou None (sem resposta)

    @property
    def frase(self) -> str:
        """Errou de novo, acertou e depois errou..."""
        if self.agora is None or not self.antes:
            return "sem resposta agora" if self.agora is None else ""
        ultima = self.antes[-1].resultado
        if self.agora == "certo":
            return "acertou de novo" if ultima == "certo" else "errou antes, acertou agora"
        if ultima == "certo":
            return "acertou antes e errou agora" if self.agora == "errado" else "acertou antes, em branco agora"
        return "errou de novo" if self.agora == "errado" else "de novo sem acertar (em branco)"


def _resultado(resposta) -> str:
    from radar.questoes_certo_errado import EM_BRANCO

    if resposta.escolhida == EM_BRANCO:
        return "branco"
    return "certo" if resposta.acertou else "errado"


@dataclass
class ResultadoDoEstudado:
    """O que o relatorio desta rodada mostra a mais."""

    #: A nota das reais que eram de 1a vez e a das que eu ja tinha feito.
    primeira_vez: metricas.NotaLiquida
    ja_feitas: metricas.NotaLiquida
    historico: list[Historico]
    temas_estudados: int
    temas_pendentes: int


def resultado(simulado) -> ResultadoDoEstudado:
    """A nota separada (1a vez x ja feitas) e o historico de cada ja feita.
    A conta e a do `metricas.nota_liquida`, so com as reais de C/E."""
    filtros = simulado.filtros or {}
    ja_feitas = set(filtros.get("ja_feitas") or [])
    criar_tabelas()
    with sessao() as s:
        respostas = list(s.scalars(select(RespostaDeSimulado)
                                   .where(RespostaDeSimulado.simulado_id == simulado.id)
                                   .order_by(RespostaDeSimulado.ordem)))
        reais = [r for r in respostas if not r.gerada]
        de_ce = metricas.ids_de_certo_errado(s, {r.questao_id for r in reais})
        reais = [r for r in reais if r.questao_id in de_ce]
        # As respostas de antes desta rodada, a mesma questao pela CHAVE (o
        # mesmo item em outro caderno e a mesma questao).
        todas = metricas.respostas_reais(s)
        chaves = metricas._chaves_das_questoes(s, {r.questao_id for r in todas}
                                               | {r.questao_id for r in reais})
        materias = (dict(s.execute(select(QuestaoDeProva.id, QuestaoDeProva.materia)
                                   .where(QuestaoDeProva.id.in_(list(de_ce)))).all())
                    if de_ce else {})
    nome = metricas._nome_da_materia()
    respondidas = [r for r in reais if r.escolhida is not None]
    primeira = metricas.nota_liquida([r for r in respondidas if r.questao_id not in ja_feitas])
    repetidas = metricas.nota_liquida([r for r in respondidas if r.questao_id in ja_feitas])

    por_chave: dict = {}
    for r in todas:
        if r.simulado_id == simulado.id:
            continue
        # So o que veio ANTES desta rodada: o que eu fiz depois nao e historico dela.
        if simulado.criado_em and r.respondida_em and r.respondida_em >= simulado.criado_em:
            continue
        por_chave.setdefault(chaves.get(r.questao_id, r.questao_id), []).append(r)
    historico = []
    for r in reais:
        if r.questao_id not in ja_feitas:
            continue
        antes = por_chave.get(chaves.get(r.questao_id, r.questao_id), [])
        historico.append(Historico(
            r.ordem, r.questao_id, nome(materias.get(r.questao_id)),
            tuple(Passagem(metricas._dia_local(a), _resultado(a)) for a in antes),
            _resultado(r) if r.escolhida is not None else None))
    return ResultadoDoEstudado(primeira, repetidas, historico,
                               filtros.get("temas_estudados", 0),
                               filtros.get("temas_pendentes", 0))

