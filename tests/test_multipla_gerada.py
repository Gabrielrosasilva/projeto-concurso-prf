"""A multipla escolha gerada por IA (PRF-101, auditoria P-26 e P-51).

O que estes testes seguram:

  * as alternativas sao embaralhadas e a letra certa acompanha o texto - a IA
    punha a certa no "a" em 47% das vezes;
  * a alternativa que depende da posicao ("todas as anteriores") nao deixa
    embaralhar, nem o Certo/Errado;
  * na PRF a multipla escolha gerada nao entra no sorteio nem na contagem do
    no (`multipla_escolha_gerada_treina: nao` no alvo.yml); sem a chave, entra.
"""
import json
from collections import Counter

from radar import alvo
from radar.questoes_certo_errado import ALTERNATIVAS
from radar.servico import geradas, manual
from tests.test_certo_errado_gerado import lote  # noqa: F401
from tests.test_treino_sem_repetir import INFRACOES, _gerada, _ids_da_rodada


def test_a_letra_certa_acompanha_o_texto_e_sai_espalhada():
    alternativas = {"a": "certa", "b": "dois", "c": "tres", "d": "quatro", "e": "cinco"}
    letras = Counter()
    for n in range(200):
        novas, resposta = geradas.embaralhar_alternativas(alternativas, "a", f"semente{n}")
        assert novas[resposta] == "certa"
        assert sorted(novas.values()) == sorted(alternativas.values())
        letras[resposta] += 1
    # Sem vies: cada letra fica com a sua parte (40 de 200, com folga).
    assert set(letras) == set("abcde") and min(letras.values()) >= 20
    # A mesma semente da sempre a mesma ordem.
    assert (geradas.embaralhar_alternativas(alternativas, "a", "x")
            == geradas.embaralhar_alternativas(alternativas, "a", "x"))


def test_o_que_depende_da_posicao_e_o_certo_errado_ficam_como_estao():
    com_anteriores = {"a": "um", "b": "dois", "c": "três", "d": "Todas as anteriores."}
    assert geradas.embaralhar_alternativas(com_anteriores, "d", "s") == (com_anteriores, "d")
    citando = {"a": "um", "b": "dois", "c": "As alternativas A e B estão corretas."}
    assert geradas.embaralhar_alternativas(citando, "c", "s") == (citando, "c")
    assert geradas.embaralhar_alternativas(dict(ALTERNATIVAS), "c", "s") == (dict(ALTERNATIVAS), "c")
    sem_gabarito = {"a": "um", "b": "dois", "c": "três"}
    assert geradas.embaralhar_alternativas(sem_gabarito, None, "s") == (sem_gabarito, None)


def test_na_prf_a_multipla_escolha_gerada_nao_treina(banco_temporario, monkeypatch):
    multipla = [_gerada(n, resposta="a", certo_errado=False) for n in (10, 11)]
    ce = [_gerada(n) for n in (20, 21)]

    # Sem a chave (a PP e a PMSC): as duas entram no sorteio e na conta.
    assert alvo.multipla_escolha_gerada_treina()
    assert geradas.contagem_por_no([INFRACOES]) == {INFRACOES: 4}

    monkeypatch.setattr(alvo, "principal",
                        lambda: {"multipla_escolha_gerada_treina": "nao"})
    assert not alvo.multipla_escolha_gerada_treina()
    rodada = geradas.criar_simulado(quantidade=10, conteudo=INFRACOES)
    assert sorted(_ids_da_rodada(rodada)) == ce
    assert not set(_ids_da_rodada(rodada)) & set(multipla)
    # A faixa e o seletor contam o que o sorteio traz.
    assert geradas.contagem_por_no([INFRACOES]) == {INFRACOES: 2}
    assert dict((c, n) for c, _nivel, n in geradas.conteudos_para_treinar())[INFRACOES] == 2


# --- a previsao da banca nas geradas (P-47) ----------------------------------------

def test_a_gerada_que_diz_a_banca_costuma_e_recusada(lote, tmp_path):
    from tests.test_certo_errado_gerado import _importar, _item

    resultado = _importar(lote, [
        _item(pegadinha="A banca costuma trocar gravíssima por grave."),
        _item(enunciado="Quem dirige sem CNH comete infração gravíssima, punida com multa.",
              pegadinha="A troca a vigiar é gravíssima por grave.")], tmp_path)
    assert resultado["gravadas"] == 1
    assert any("previsao" in r and "banca costuma" in r for r in resultado["recusas"])


# --- o lote que o tamanho entrega nao entra (P-12) ---------------------------------

def test_o_lote_em_que_o_tamanho_entrega_o_gabarito_nao_e_gravado(lote, tmp_path):
    from tests.test_certo_errado_gerado import _importar, _item

    lote_, pedido = lote
    lote_["pedidos"][0]["quantas"] = 30
    pedido.write_text(json.dumps(lote_), encoding="utf-8")
    # 15 certos compridos e 15 errados curtos: "mais comprido = Certo" acerta 100%.
    itens = ([_item(enunciado=f"Item certo número {n}, " + "com um texto bem comprido " * 4,
                    resposta="c") for n in range(15)]
             + [_item(enunciado=f"Item errado número {n}, curto.", resposta="e",
                      explicacao="Errado: o art. 162, V, diz outra coisa.",
                      como_ficaria_certo="O item certo.") for n in range(15)])
    recusado = _importar(lote, itens, tmp_path)
    assert recusado["gravadas"] == 0 and recusado["recusado_pelo_chute"]
    assert recusado["indice_de_chute"] == 100
    assert any("indice de chute" in r for r in recusado["recusas"])

    resposta = tmp_path / "resposta.json"
    gravado = manual.importar(resposta, pedido, mesmo_com_chute=True)
    assert gravado["gravadas"] == 30 and not gravado["recusado_pelo_chute"]


# --- a quase repetida (P-50) -------------------------------------------------------

def test_o_item_quase_igual_e_recusado_e_o_parecido_entra_com_aviso(lote, tmp_path):
    from radar.servico import qualidade_das_geradas as q
    from tests.test_certo_errado_gerado import _importar, _item

    base = ("Quem dirige com a CNH vencida há mais de trinta dias comete infração "
            "gravíssima, punida com multa e retenção do veículo até a apresentação de "
            "condutor habilitado, conforme o Código de Trânsito Brasileiro")
    resultado = _importar(lote, [
        _item(enunciado=base + "."),
        _item(enunciado=base + " vigente."),                           # o mesmo item
        _item(enunciado=base.replace("trinta", "quarenta e cinco") + "."),  # parecido
        _item(enunciado=base.replace("trinta", "sessenta") + ".", resposta="e",
              como_ficaria_certo="O certo."),                          # outro gabarito
    ], tmp_path)
    assert resultado["gravadas"] == 3
    assert any("igual a o 1º item aceito deste lote" in r for r in resultado["recusas"])
    assert len(resultado["quase_iguais"]) == 1
    # O sinal conta: "A ∪ B" e "A − B" nao sao o mesmo item.
    assert q.semelhanca(q.palavras("se A ∪ B = A, então B ⊂ A"),
                        q.palavras("se A − B = A, então B ⊂ A")) < q.IGUAL
