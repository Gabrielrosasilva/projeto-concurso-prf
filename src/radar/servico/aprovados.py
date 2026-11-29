"""A distancia dos aprovados (analise pedida pelo Gabriel em 25/11/2026, PRF-34): a minha
nota liquida em cada bloco da objetiva, ao lado da dos aprovados da PRF 2021.

Os numeros dos aprovados moram em `data/aprovados_prf.json`: so agregados (nenhum nome,
nenhuma inscricao), com a fonte (os editais do Cebraspe) e a procedencia; como sairam
esta em `docs/aprovados_prf.md`. A minha nota e a do `metricas` (a nota liquida do
Certo/Errado, PRF-28), separada pelo bloco da materia de cada questao. As contas moram
aqui; a tela so desenha.
"""
import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select

from radar import amostra, config
from radar.db import criar_tabelas, sessao
from radar.models import QuestaoDeProva
from radar.origem import ACERVO
from radar.servico import metricas
from radar.servico.metricas import NotaLiquida, nota_liquida


def _caminho() -> Path:
    return config.diretorio_dados() / "aprovados_prf.json"


def carregar(caminho: Path | None = None) -> dict | None:
    """O arquivo dos aprovados; None sem ele (a tela simplesmente nao mostra)."""
    arquivo = caminho or _caminho()
    if not arquivo.exists():
        return None
    return json.loads(arquivo.read_text(encoding="utf-8"))


def _porcento(nota: float, itens: int) -> int:
    return round(100 * nota / itens)


def metas_liquidas(dados: dict | None = None) -> dict[str, int]:
    """{materia: meta em nota liquida, em %} - a mediana das 1.500 maiores
    notas da PRF 2021 no bloco da materia (PRF-92, P-05): 56% no bloco I, 90%
    no II e 74% no III. E a meta que Meu rendimento compara com a minha nota
    liquida; a do cronograma e em certos (2019) e nao serve para isso. Vazio
    sem o arquivo dos aprovados."""
    dados = dados if dados is not None else carregar()
    if not dados:
        return {}
    das_1500 = dados["2021"]["as_1500"]
    saida = {}
    for bloco, materias in dados["blocos"].items():
        linha = das_1500[f"bloco_{bloco}"]
        for materia in materias:
            saida[materia] = _porcento(linha["mediana"], linha["itens"])
    return saida


@dataclass
class NotaDoBloco:
    """Um bloco da objetiva numa rodada: a minha nota liquida nele e o minimo
    do edital na proporcao dos itens (PRF-92, auditoria de 29/11/2026, P-19).
    Numa rodada menor que a prova, a comparacao e uma estimativa: o edital
    elimina por pontos na prova inteira, e nao por porcentagem."""

    origem = ACERVO

    bloco: str                  # "I", "II", "III" ou "total"
    itens_na_prova: int
    minimo: int | None          # pontos de nota liquida (edital 2021, 9.12.4)
    nota: NotaLiquida

    @property
    def minimo_em_porcentagem(self) -> int | None:
        if self.minimo is None or not self.itens_na_prova:
            return None
        return round(100 * self.minimo / self.itens_na_prova)

    @property
    def abaixo_do_minimo(self) -> bool:
        return (self.minimo_em_porcentagem is not None and self.nota.porcentagem is not None
                and self.nota.porcentagem < self.minimo_em_porcentagem)


def _somar(notas: list[NotaLiquida]) -> NotaLiquida:
    return NotaLiquida(certos=sum(n.certos for n in notas),
                       errados=sum(n.errados for n in notas),
                       em_branco=sum(n.em_branco for n in notas),
                       chutes_certos=sum(n.chutes_certos for n in notas),
                       chutes_errados=sum(n.chutes_errados for n in notas))


def notas_por_bloco(notas_por_materia: list, dados: dict | None = None) -> list[NotaDoBloco]:
    """A nota liquida de uma rodada por bloco (I, II, III) e a da rodada
    inteira ("total"), cada uma com o minimo do edital (`alvo.minimos_da_objetiva`).
    `notas_por_materia` e o `metricas.notas_da_rodada_por_materia`. Vazio sem o
    arquivo dos aprovados, que e quem diz o bloco de cada materia."""
    from radar import alvo
    from radar.servico.materias import _achar

    dados = dados if dados is not None else carregar()
    if not dados or not notas_por_materia:
        return []
    minimos = alvo.minimos_da_objetiva()
    itens = {bloco: dados["2021"]["as_1500"][f"bloco_{bloco}"]["itens"]
             for bloco in dados["blocos"]}
    do_bloco: dict[str, list] = {}
    for materia, nota in notas_por_materia:
        bloco = next((b for b, materias in dados["blocos"].items()
                      if _achar(materia, materias)), None)
        if bloco is not None:
            do_bloco.setdefault(bloco, []).append(nota)
    linhas = [NotaDoBloco(bloco, itens[bloco], minimos.get(bloco), _somar(do_bloco[bloco]))
              for bloco in dados["blocos"] if bloco in do_bloco]
    todas = [nota for _materia, nota in notas_por_materia]
    linhas.append(NotaDoBloco("total", sum(itens.values()), minimos.get("total"), _somar(todas)))
    return linhas


@dataclass
class LinhaDoBloco:
    """Um bloco da objetiva: a minha nota liquida e a dos aprovados de 2021."""

    #: Os numeros dos aprovados sao do acervo (contados nos editais), nao da banca.
    origem = ACERVO

    bloco: str
    itens: int
    minha: NotaLiquida
    #: Menos itens respondidos que o minimo da materia (config/amostra.yml):
    #: a porcentagem aparece, mas com o aviso.
    pouca_amostra: bool
    #: A mediana da lista geral (todos com a discursiva corrigida na ampla) e
    #: a das 1.500 maiores notas, em porcentagem do bloco.
    mediana_geral: int
    mediana_das_1500: int

    @property
    def falta(self) -> int | None:
        """Quantos pontos percentuais faltam para a mediana das 1.500. None sem
        item respondido; zero ou negativo quando ja cheguei."""
        if self.minha.porcentagem is None:
            return None
        return self.mediana_das_1500 - self.minha.porcentagem


@dataclass
class Distancia:
    """O cartao inteiro: os tres blocos e o que vale para a prova toda."""

    origem = ACERVO

    linhas: list[LinhaDoBloco]
    corte_da_ampla: float
    mediana_objetiva_das_1500: float
    mediana_discursiva_das_1500: float
    cairam_na_discursiva: int
    corrigidas: int
    #: Quantos estao na lista geral (a da ampla), de onde sai a mediana dela.
    na_lista_geral: int

    def frase(self) -> str:
        """O resto do quadro, por extenso e no formato brasileiro."""
        corrigidas = f"{self.corrigidas:,}".replace(",", ".")
        na_geral = f"{self.na_lista_geral:,}".replace(",", ".")
        discursiva = f"{self.mediana_discursiva_das_1500:.2f}".replace(".", ",")
        return (f"Lista geral: a mediana dos {na_geral} da ampla concorrência, entre "
                f"{corrigidas} discursivas corrigidas; o corte da ampla para ter a "
                f"discursiva corrigida foi "
                f"{self.corte_da_ampla:.0f} de 120. As 1.500: objetiva com mediana "
                f"{self.mediana_objetiva_das_1500:.0f} e discursiva com mediana "
                f"{discursiva} de 20. {self.cairam_na_discursiva} caíram na discursiva "
                f"(abaixo de 10).")


def distancia(dados: dict | None = None) -> Distancia | None:
    """A minha nota liquida por bloco ao lado da dos aprovados de 2021. None
    sem o arquivo dos aprovados."""
    dados = dados if dados is not None else carregar()
    if not dados:
        return None
    bloco_da_materia = {m: bloco for bloco, materias in dados["blocos"].items() for m in materias}
    criar_tabelas()
    with sessao() as s:
        # A resposta que vale hoje de cada item, e nao o historico (P-15).
        respostas = metricas.certo_errado_que_vale(s)
        ids = {r.questao_id for r in respostas}
        materias = dict(s.execute(select(QuestaoDeProva.id, QuestaoDeProva.materia)
                                  .where(QuestaoDeProva.id.in_(ids))).all()) if ids else {}
    por_bloco: dict[str, list] = {bloco: [] for bloco in dados["blocos"]}
    for r in respostas:
        bloco = bloco_da_materia.get(materias.get(r.questao_id))
        if bloco:
            por_bloco[bloco].append(r)
    minimo = amostra.carregar().do_nivel("materia")
    ano = dados["2021"]
    linhas = []
    for bloco, respostas_do_bloco in por_bloco.items():
        geral, das_1500 = ano["lista_geral"][f"bloco_{bloco}"], ano["as_1500"][f"bloco_{bloco}"]
        minha = nota_liquida(respostas_do_bloco)
        linhas.append(LinhaDoBloco(
            bloco=bloco, itens=geral["itens"], minha=minha, pouca_amostra=minha.itens < minimo,
            mediana_geral=_porcento(geral["mediana"], geral["itens"]),
            mediana_das_1500=_porcento(das_1500["mediana"], das_1500["itens"])))
    return Distancia(linhas=linhas, corte_da_ampla=ano["corte_da_ampla"],
                     mediana_objetiva_das_1500=ano["as_1500"]["objetiva"]["mediana"],
                     mediana_discursiva_das_1500=ano["as_1500"]["discursiva"]["mediana"],
                     cairam_na_discursiva=ano["cairam_na_discursiva"], corrigidas=ano["corrigidas"],
                     na_lista_geral=ano["lista_geral"].get("n", 0))
