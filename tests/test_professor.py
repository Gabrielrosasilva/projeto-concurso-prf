"""O "Me explique de outro jeito" (PRF-98, O-14): o radar so monta o pedido,
com o item, o gabarito, a minha resposta e o trecho da lei conferido.
Dado fixo; nada vai a internet.
"""
from types import SimpleNamespace

from radar.questoes_certo_errado import EM_BRANCO
from radar.servico import professor

ITEM = SimpleNamespace(enunciado="O condutor que dirige sem CNH comete infracao gravissima.",
                       alternativas={"c": "Certo", "e": "Errado"}, resposta="c")


def _painel(trecho=None, gerada=False, dispositivo=None):
    explicacao = SimpleNamespace(trecho_da_lei=trecho, lei_do_trecho="ctb-lei-9503-1997-camara.html",
                                 veredito="O art. 162, I, diz que e gravissima.")
    return SimpleNamespace(gabarito="Certo", gerada=gerada, dispositivo=dispositivo,
                           explicacao=explicacao)


def test_o_pedido_leva_o_item_a_minha_resposta_e_o_trecho_conferido():
    texto = professor.pedido(ITEM, "e", _painel(trecho="Art. 162. Dirigir veiculo: I - sem possuir CNH"))

    assert "Responda SO com base no item e no trecho" in texto
    assert "me faca UMA pergunta" in texto
    assert ITEM.enunciado in texto and "GABARITO: Certo" in texto
    assert "EU RESPONDI: Errado" in texto
    assert "TRECHO DA LEI (conferido no texto oficial do projeto, ctb-lei-9503-1997-camara.html)" in texto
    assert "O art. 162, I, diz que e gravissima." in texto


def test_sem_trecho_o_pedido_diz_que_nao_foi_conferido_e_a_gerada_se_anuncia():
    texto = professor.pedido(ITEM, EM_BRANCO, _painel(gerada=True, dispositivo="CTB, art. 162"))

    assert "EU RESPONDI: deixei em branco" in texto
    assert "(escrito por IA, sem gabarito oficial)" in texto
    assert "o projeto nao tem o trecho conferido para este item (o item cita CTB, art. 162)" in texto
    assert "Diga que a explicacao nao foi conferida na lei." in texto


def test_a_multipla_escolha_leva_as_alternativas():
    me = SimpleNamespace(enunciado="Qual a natureza?", alternativas={"a": "leve", "b": "grave"},
                         resposta="b")
    texto = professor.pedido(me, "a", SimpleNamespace(gabarito="b", gerada=False,
                                                     dispositivo=None, explicacao=None))
    assert "(a) leve" in texto and "(b) grave" in texto and "EU RESPONDI: a" in texto
