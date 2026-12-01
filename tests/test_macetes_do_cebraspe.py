"""Os macetes tirados das provas do Cebraspe, por assunto (PRF-114, auditoria P-30).

O que estes testes seguram:

  * o pedido e por assunto, e o subassunto com itens bastantes vira pedido
    proprio; o que tem menos itens que o minimo do `amostra.yml` nao vira;
  * ficam de fora a guardada para o diagnostico e o fechamento, a de
    classificacao pendente, a de multipla escolha e a repetida; o alvo vem
    antes do complementar, e o texto de apoio vai uma vez so;
  * na importacao, o macete que cita menos itens que o minimo, ou que preve a
    banca, e recusado; o que entra grava a banca e o no;
  * a tela diz "de outra banca" pela banca gravada, e nao pela fonte.

Nenhum texto de IA de verdade: a "resposta" e escrita aqui.
"""
import json
from types import SimpleNamespace

import pytest

from radar import alvo
from radar.db import sessao
from radar.models import Classificacao
from radar.questoes_certo_errado import ALTERNATIVAS
from radar.servico import cartoes, composicao, geradas, manual

CTB = "Legislação de Trânsito > CTB"
XV = f"{CTB} > Capítulo XV - Das infrações"
II = f"{CTB} > Capítulo II - Do Sistema Nacional de Trânsito"
ALVO = "https://cebraspe.test/prf2021.pdf"
OUTRO = "https://cebraspe.test/pcdf2019.pdf"


def _item(n, prova=ALVO, ano=2021, resposta="c", texto_base=None, alternativas=None):
    return SimpleNamespace(
        enunciado=f"Julgue o item.\n\nAfirmação número {n} do teste, com o detalhe {n}.",
        alternativas=alternativas or dict(ALTERNATIVAS), resposta=resposta, ano=ano,
        numero=n, prova_url=prova, impressao=f"imp{n}", texto_base=texto_base)


@pytest.fixture
def acervo(banco_temporario, monkeypatch):
    """9 itens no Capitulo XV (vira pedido proprio), 4 no Capitulo II e 4 no
    CTB (sobem para o CTB: 8 la), e os que ficam de fora."""
    do_alvo = [_item(n) for n in range(1, 10)]                       # XV: 1-9
    do_alvo += [_item(n, texto_base="O texto do grupo.") for n in (10, 11)]  # II
    do_complementar = [_item(n, prova=OUTRO, ano=2019) for n in (12, 13)]    # II
    do_complementar += [_item(n, prova=OUTRO, ano=2019) for n in range(14, 18)]  # CTB
    reservada, pendente = _item(18), _item(19)
    multipla = _item(20, alternativas={"a": "um", "b": "dois", "c": "tres"})
    repetida = _item(1, prova=OUTRO, ano=2019)                       # o mesmo texto do 1
    no = {**{n: XV for n in range(1, 10)}, **{n: II for n in range(10, 14)},
          **{n: CTB for n in range(14, 18)}, 18: XV, 19: "Legislação de Trânsito"}
    with sessao() as s:
        for n, caminho in no.items():
            s.add(Classificacao(chave=_chave(_item(n)), conteudo=caminho, principal=True,
                                status="pendente" if n == 19 else "completa",
                                procedencia="teste"))
    monkeypatch.setattr(geradas, "_reais_do_alvo",
                        lambda s, materia=None: do_alvo + [reservada, pendente, multipla])
    monkeypatch.setattr(geradas, "_do_complementar_aceito",
                        lambda s, materia=None: do_complementar + [repetida])
    monkeypatch.setattr(composicao, "reserva_das_que_medem",
                        lambda data, plano=None: SimpleNamespace(chaves={_chave(reservada)}))
    monkeypatch.setattr(alvo, "bancas_do_principal", lambda: ["CEBRASPE"])


def _chave(q):
    from radar.servico.classificacoes import chave_de
    return chave_de(q)


def test_o_pedido_e_por_assunto_com_o_alvo_primeiro_e_sem_o_que_fica_de_fora(acervo):
    lote = manual.pedido_de_macetes_por_assunto()
    por_no = {p["no"]: p for p in lote["pedidos"]}
    assert set(por_no) == {CTB, XV}
    xv, ctb = por_no[XV], por_no[CTB]
    assert len(xv["citaveis"]) == 9 and xv["assunto"] == "Capítulo XV - Das infrações"
    assert xv["materia"] == "Legislação de Trânsito" and xv["banca"] == "CEBRASPE"
    assert xv["minimo_de_citadas"] == 2 and "PELO MENOS 2 itens" in xv["instrucao"]
    # O Capitulo II (4) subiu para o CTB, com os 4 do CTB: 8, o minimo.
    assert len(ctb["citaveis"]) == 8
    codigos = list(ctb["citaveis"])
    assert codigos[:2] == ["2021-q10", "2021-q11"]           # o alvo primeiro
    assert all(c.endswith(f"2019-q{n}") for c, n in zip(codigos[2:], (12, 13, 14, 15, 16, 17)))
    # O texto de apoio vai uma vez, e os dois itens dizem qual.
    assert ctb["pedido"].count("O texto do grupo.") == 1
    assert ctb["pedido"].count("(sobre o texto T1)") == 2
    # O item inteiro, com o gabarito por extenso.
    assert "Afirmação número 10 do teste" in ctb["pedido"] and "GABARITO OFICIAL: Certo" in ctb["pedido"]
    # A guardada, a pendente, a de multipla escolha e a repetida ficam de fora.
    todos = " ".join(p["pedido"] for p in lote["pedidos"])
    for n in (18, 19, 20):
        assert f"Afirmação número {n} " not in todos
    assert todos.count("Afirmação número 1 do teste") == 1


def _importar(lote, macetes, tmp_path, id_="m1"):
    manual.salvar_pedido(lote)
    arquivo = tmp_path / "resposta.json"
    arquivo.write_text(json.dumps({"lote": lote["lote"], "respostas": [
        {"id": id_, "macetes": macetes}]}), encoding="utf-8")
    return manual.importar(arquivo)


def _macete(**mudancas):
    base = {"assunto": "Natureza", "regra": "Dirigir sem habilitação é gravíssima: o item que diz grave está errado.",
            "fonte": "CTB, art. 162, I", "pegadinha": "em 2 dos itens citados, grave no lugar de gravíssima",
            "questoes": ["2021-q1", "2021-q2"]}
    base.update(mudancas)
    return base


def test_a_importacao_pede_dois_itens_recusa_previsao_e_grava_a_banca(acervo, tmp_path):
    lote = manual.pedido_de_macetes_por_assunto()
    id_ = next(p["id"] for p in lote["pedidos"] if p["no"] == XV)
    resultado = _importar(lote, [
        _macete(questoes=["2021-q1"]),
        _macete(regra="O Cebraspe costuma trocar a natureza da infração do art. 162."),
        _macete(),
    ], tmp_path, id_)
    assert resultado["gravadas"] == 1
    assert "o minimo e 2" in resultado["recusas"][0]
    assert "previsao" in resultado["recusas"][1]
    (macete,) = manual.carregar_macetes()
    assert macete["banca"] == "CEBRASPE" and macete["no"] == XV
    assert macete["assunto"] == "Natureza"
    assert not cartoes.de_outra_banca(macete)


def test_de_outra_banca_e_pela_banca_gravada_e_nao_pela_fonte(monkeypatch):
    monkeypatch.setattr(alvo, "bancas_do_principal", lambda: ["CEBRASPE"])
    assert not cartoes.de_outra_banca({"banca": "Cebraspe", "fonte": "CTB, art. 165"})
    assert cartoes.de_outra_banca({"banca": "FEPESE", "fonte": "art. 165 do Cebraspe"})
    # O de antes da PRF-114 nao tem a banca: veio da FEPESE ou da AOCP.
    assert cartoes.de_outra_banca({"fonte": "art. 112 da Lei 7.210/1984"})
