"""A medida da PRF (PRF-92, auditoria de 29/11/2026): o que entra no acerto
que orienta o estudo, a meta na mesma conta da nota e a nota por bloco
contra o minimo do edital.

Os testes rodam com o config/ da raiz (a PP, de multipla escolha): o
formato da prova da PRF entra por monkeypatch, e sem ele tudo fica como era.
Nada aqui depende do dia: as respostas tem data fixa.
"""
from datetime import datetime, timezone

import pytest

from radar import alvo
from radar.db import sessao
from radar.models import QuestaoDeProva, QuestaoGerada, RespostaDeSimulado, Simulado
from radar.servico import aprovados, metricas, rendimento

CERTO_ERRADO = {"c": "Certo", "e": "Errado"}
MULTIPLA = {"a": "um", "b": "dois", "c": "tres", "d": "quatro"}
QUANDO = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)

#: Os aprovados de 2021 so com o que a conta usa (data/aprovados_prf.json).
DADOS = {
    "blocos": {"I": ["Língua Portuguesa"], "II": ["Legislação de Trânsito"],
               "III": ["Direito Penal"]},
    "2021": {"as_1500": {"bloco_I": {"itens": 55, "mediana": 31.0},
                         "bloco_II": {"itens": 30, "mediana": 27.0},
                         "bloco_III": {"itens": 35, "mediana": 26.0}}},
}


@pytest.fixture
def prf(monkeypatch):
    """A prova do alvo e toda de Certo/Errado, como na PRF."""
    monkeypatch.setattr(alvo, "formato_da_prova", lambda: alvo.CERTO_ERRADO)


def _questao(numero: int, alternativas: dict, resposta: str,
             materia: str = "Direito Penal") -> int:
    with sessao() as s:
        q = QuestaoDeProva(prova_url="https://cebraspe.test/prova.pdf", banca="CEBRASPE",
                           numero=numero, materia=materia, enunciado=f"item {numero}",
                           alternativas=alternativas, resposta=resposta,
                           impressao=f"i{numero}")
        s.add(q)
        s.flush()
        return q.id


def _rodada(*respostas) -> int:
    """Uma rodada com as respostas dadas: (questao_id, escolhida, acertou, gerada)."""
    with sessao() as s:
        rodada = Simulado(filtros={})
        s.add(rodada)
        s.flush()
        for ordem, (questao_id, escolhida, acertou, gerada) in enumerate(respostas, 1):
            s.add(RespostaDeSimulado(simulado_id=rodada.id, questao_id=questao_id,
                                     ordem=ordem, escolhida=escolhida, acertou=acertou,
                                     gerada=gerada, respondida_em=QUANDO))
        return rodada.id


def _uma_de_cada():
    ce = _questao(1, CERTO_ERRADO, "c")
    me = _questao(2, MULTIPLA, "a")
    return _rodada((ce, "c", True, False), (me, "b", False, False))


# --- P-06: a multipla escolha fora do acerto que orienta ---------------------

def test_na_prf_a_multipla_escolha_fica_fora_do_acumulado(banco_temporario, prf):
    _uma_de_cada()

    total = metricas.acumulado()
    numeros = metricas.acumulado_por(lambda q: ["todas"])["todas"]

    assert (total.respondidas, total.acertos) == (1, 1)
    assert (numeros.multipla, numeros.multipla_acertos) == (1, 0)
    assert "1 de múltipla escolha à parte (0%)" in numeros.origem_ao_lado()


def test_sem_o_formato_a_multipla_escolha_mede_como_antes(banco_temporario):
    """A PP e a PMSC (sem `formato_da_prova`): decisao 166, tudo mede."""
    _uma_de_cada()

    total = metricas.acumulado()
    assert (total.respondidas, total.acertos) == (2, 1)


def test_meu_rendimento_conta_a_multipla_escolha_a_parte(banco_temporario, prf):
    _uma_de_cada()

    (linha,) = metricas.rendimento_por_materia().values()

    assert linha.bruto.medidas == 1 and linha.bruto.multipla == 1
    assert linha.nota.itens == 1


# --- P-05: a meta na mesma conta da medida ------------------------------------

def test_as_metas_liquidas_sao_a_mediana_das_1500_no_bloco():
    assert aprovados.metas_liquidas(DADOS) == {
        "Língua Portuguesa": 56, "Legislação de Trânsito": 90, "Direito Penal": 74}


def test_a_meta_do_rendimento_e_em_nota_liquida_quando_ha_certo_errado():
    """27 certos e 3 errados em 30 eram nota 80% contra uma meta em certos de
    90%: vermelho para quem estava na mediana dos aprovados."""
    com_ce = rendimento.LinhaDoRendimento(
        "Legislação de Trânsito", 30, 27, 20, meta_liquida=90,
        numeros=metricas.RendimentoDaMateria(
            "Legislação de Trânsito", nota=metricas.NotaLiquida(certos=27, errados=3)))
    so_multipla = rendimento.LinhaDoRendimento("Língua Portuguesa", 18, 13, 20, meta_liquida=56)

    assert com_ce.meta_em_porcentagem == 90 and com_ce.meta_e_liquida
    assert com_ce.bruto == 90 and com_ce.bruto_de == 30
    assert so_multipla.meta_em_porcentagem == round(100 * 13 / 18)
    assert not so_multipla.meta_e_liquida


# --- P-19: a nota por bloco contra o minimo do edital -------------------------

def test_a_nota_por_bloco_compara_com_o_minimo_proporcional(monkeypatch):
    monkeypatch.setattr(alvo, "minimos_da_objetiva",
                        lambda: {"I": 15, "II": 10, "III": 10, "total": 50})
    notas = [("Legislação de Trânsito", metricas.NotaLiquida(certos=5, errados=4, em_branco=1)),
             ("Direito Penal", metricas.NotaLiquida(certos=8, errados=1, em_branco=1))]

    bloco_ii, bloco_iii, total = aprovados.notas_por_bloco(notas, DADOS)

    assert (bloco_ii.bloco, bloco_ii.nota.nota, bloco_ii.minimo_em_porcentagem) == ("II", 1, 33)
    assert bloco_ii.abaixo_do_minimo
    assert bloco_iii.bloco == "III" and not bloco_iii.abaixo_do_minimo
    assert (total.bloco, total.nota.itens, total.minimo_em_porcentagem) == ("total", 20, 42)


# --- P-07: a rodada que mistura real e IA --------------------------------------

def test_a_rodada_mista_nao_leva_o_selo_da_ia_nem_soma_as_contas(banco_temporario, prf):
    ce = _questao(1, CERTO_ERRADO, "c")
    me = _questao(2, MULTIPLA, "a")
    with sessao() as s:
        # Id proprio: real e gerada de mesmo id nao cabem na mesma rodada
        # (`simulado_avulso.escolher` ja evita).
        gerada = QuestaoGerada(id=999, modo="do_zero", enunciado="item da IA",
                               alternativas=CERTO_ERRADO, resposta="e",
                               impressao="g1", rejeitada=False, criada_em=QUANDO)
        s.add(gerada)
        s.flush()
        gerada_id = gerada.id
    rodada = _rodada((ce, "c", True, False), (me, "a", True, False),
                     (gerada_id, "c", False, True))

    resumo = metricas.resumo_do_simulado(rodada)
    reais, geradas = metricas.placar_separado(rodada)

    assert resumo["origem"] == metricas.AUTOMATICO
    assert resumo["media_das_reais"] == 100.0
    # "Reais" na PRF e so o Certo/Errado; a multipla escolha vem a parte.
    assert (reais.respondidas, reais.acertos) == (1, 1)
    assert (geradas.respondidas, geradas.acertos) == (1, 0)
    assert [m for m, _nota in metricas.notas_da_rodada_por_materia(rodada)] == [
        metricas._nome_da_materia()("Direito Penal")]
