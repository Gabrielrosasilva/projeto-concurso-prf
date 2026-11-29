"""A calibracao (PRF-93, O-03): "sei / acho / chute" antes da letra, e o
acerto de cada um - e o "acho" que decide responder ou deixar em branco.

Datas fixas e banco temporario: nada aqui depende do dia nem da internet.
"""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from radar.db import sessao
from radar.models import QuestaoDeProva, RespostaDeSimulado, Simulado
from radar.servico import calibracao
from radar.servico import simulado as rodadas
from radar.web.app import app

CERTO_ERRADO = {"c": "Certo", "e": "Errado"}


def _rodada(n: int) -> tuple[int, list[int]]:
    """Uma rodada de treino com `n` itens de C/E (gabarito Certo)."""
    with sessao() as s:
        ids = []
        for numero in range(1, n + 1):
            q = QuestaoDeProva(prova_url="https://cebraspe.test/p.pdf", banca="CEBRASPE",
                               numero=numero, materia="Direito Penal",
                               enunciado=f"item {numero}", alternativas=CERTO_ERRADO,
                               resposta="c", impressao=f"i{numero}")
            s.add(q)
            s.flush()
            ids.append(q.id)
        sim = Simulado(filtros={})
        s.add(sim)
        s.flush()
        for ordem, qid in enumerate(ids, start=1):
            s.add(RespostaDeSimulado(simulado_id=sim.id, questao_id=qid, ordem=ordem,
                                     gerada=False))
        return sim.id, ids


def _resposta(simulado_id: int, questao_id: int) -> RespostaDeSimulado:
    with sessao() as s:
        return s.query(RespostaDeSimulado).filter_by(simulado_id=simulado_id,
                                                     questao_id=questao_id).one()


def test_a_tela_grava_a_confianca_e_o_chute_marca_o_chutou(banco_temporario):
    rodada, (um, dois, tres) = _rodada(3)
    cliente = TestClient(app)

    cliente.post(f"/simulado/{rodada}/responder",
                 data={"questao_id": um, "letra": "c", "confianca": "acho"})
    cliente.post(f"/simulado/{rodada}/responder",
                 data={"questao_id": dois, "letra": "e", "confianca": "chute"})
    cliente.post(f"/simulado/{rodada}/responder",
                 data={"questao_id": tres, "letra": "c", "confianca": "qualquer"})

    assert (_resposta(rodada, um).confianca, _resposta(rodada, um).chutou) == ("acho", False)
    assert (_resposta(rodada, dois).confianca, _resposta(rodada, dois).chutou) == ("chute", True)
    # Palavra que nao e confianca e ignorada: a resposta vale, sem confianca.
    assert _resposta(rodada, tres).confianca is None


def test_a_calibracao_conta_o_acerto_de_cada_nivel(banco_temporario):
    rodada, ids = _rodada(5)
    for qid, (letra, confianca) in zip(ids, [("c", "sei"), ("c", "sei"), ("c", "acho"),
                                             ("e", "acho"), ("e", "chute")]):
        rodadas.responder(rodada, qid, letra, confianca=confianca)

    resultado = calibracao.montar()
    por_nivel = {n.confianca: (n.respostas, n.certos) for n in resultado.niveis}

    assert por_nivel == {"sei": (2, 2), "acho": (2, 1), "chute": (1, 0)}
    assert resultado.marcadas == 5
    (materia, acho) = resultado.acho_por_materia[0]
    assert (acho.respostas, acho.certos) == (2, 1)


def test_o_veredito_usa_o_minimo_e_a_margem():
    assert calibracao.Nivel("acho", respostas=10, certos=9, minimo=30).veredito == "poucos"
    assert calibracao.Nivel("acho", respostas=60, certos=48, minimo=30).veredito == "responda"
    assert calibracao.Nivel("acho", respostas=60, certos=18, minimo=30).veredito == "em_branco"
    assert calibracao.Nivel("acho", respostas=60, certos=31, minimo=30).veredito == "empate"
    assert calibracao.Nivel("acho", respostas=60, certos=48).pontos_por_item == pytest.approx(0.6)


def test_o_espelho_do_historico_leva_a_confianca(banco_temporario):
    from radar import acervo

    rodada, (um,) = _rodada(1)
    rodadas.responder(rodada, um, "c", confianca="sei")
    with sessao() as s:
        linha = acervo._resposta_como_linha(_resposta(rodada, um), s)
    assert linha["confianca"] == "sei"


def test_o_entendi_vem_ao_lado_da_nota_medida_no_tema(banco_temporario, monkeypatch):
    """P-33: disse "Entendi", e a nota medida nos nos da ficha ficou abaixo de
    50% - o aviso aparece. O que eu escrevo nunca entra na conta."""
    from types import SimpleNamespace

    from radar.servico import desempenho_por_conteudo, notas_da_faixa
    from radar.servico import fichas as servico_fichas
    from radar.servico.classificacoes import chave_de

    rodada, ids = _rodada(6)
    for qid, letra in zip(ids, ["c", "c", "e", "e", "e", "e"]):
        rodadas.responder(rodada, qid, letra)
    with sessao() as s:
        chaves = {chave_de(s.get(QuestaoDeProva, qid)) for qid in ids}
    monkeypatch.setattr(desempenho_por_conteudo, "nos_das_questoes",
                        lambda: {c: "Direito Penal > Crimes" for c in chaves})
    monkeypatch.setattr(servico_fichas, "carregar",
                        lambda: [SimpleNamespace(tema="Crimes", nos=("Direito Penal > Crimes",))])
    grupo = notas_da_faixa.NotasDoTema("Crimes", "Direito Penal",
                                       [SimpleNamespace(entendi="sim")])

    (com_medido,) = notas_da_faixa.com_o_medido([grupo])

    assert (com_medido.medido.nota, com_medido.medido.itens) == (-2, 6)
    assert com_medido.disse_e_nao_mediu
