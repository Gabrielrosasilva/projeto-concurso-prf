"""A qualidade das geradas (PRF-94, O-06): o indice de chute e a rejeicao com
motivo e desfazer. Dados fixos e banco temporario.
"""
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient

from radar.db import sessao
from radar.models import QuestaoGerada
from radar.servico import geradas, qualidade_das_geradas as qualidade
from radar.web.app import app


def test_a_regra_do_tamanho_ignora_o_item_da_mediana():
    itens = [("A", 10, "e"), ("A", 20, "c"), ("A", 30, "c"),   # mediana 20: conta 10 e 30
             ("B", 5, "c"), ("B", 50, "e")]                   # mediana 27,5: os dois erram
    assert qualidade.acerto_do_tamanho(itens) == (2, 4)


def test_a_palavra_absoluta_so_conta_quem_tem():
    itens = [("Somente o juiz pode...", "e"), ("Em nenhuma hipótese cabe...", "c"),
             ("O prazo é de dez dias.", "c")]
    assert qualidade.acerto_da_absoluta(itens) == (1, 2)
    assert qualidade.tem_absoluta("Independentemente da natureza")


def test_o_indice_do_lote_pede_o_minimo():
    poucos = [SimpleNamespace(conteudo="A", enunciado="x" * n, resposta="c") for n in range(5)]
    assert qualidade.do_lote(poucos) is None
    # 40 itens em que o comprido e sempre Certo: o tamanho entrega tudo.
    lote = [SimpleNamespace(conteudo="A", enunciado="x" * (10 + n),
                            resposta="c" if n >= 20 else "e") for n in range(40)]
    assert qualidade.do_lote(lote) == 100


def _gerada(id_: int) -> int:
    with sessao() as s:
        s.add(QuestaoGerada(id=id_, modo="do_zero", enunciado=f"item {id_}",
                            alternativas={"c": "Certo", "e": "Errado"}, resposta="c",
                            impressao=f"g{id_}", rejeitada=False, conteudo="Direito Penal > Crimes",
                            criada_em=datetime(2026, 11, 1, tzinfo=timezone.utc)))
    return id_


def test_rejeitar_com_motivo_e_desfazer(banco_temporario):
    um, dois = _gerada(10), _gerada(11)
    cliente = TestClient(app)

    cliente.post(f"/geradas/{um}/errada", data={"voltar": "/geradas", "motivo": "gabarito"})
    geradas.rejeitar(dois, motivo="inventado")

    contagem, ultimas = qualidade.rejeitadas()
    assert contagem == {"gabarito": 1, "sem_motivo": 1}
    assert {r.id: r.motivo for r in ultimas} == {um: "gabarito", dois: None}

    cliente.post(f"/geradas/{um}/desfazer")
    with sessao() as s:
        volta = s.get(QuestaoGerada, um)
        assert (volta.rejeitada, volta.motivo_da_rejeicao) == (False, None)
