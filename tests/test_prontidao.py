"""A prontidao para a prova (PRF-94, O-01): a nota liquida projetada pelo
peso de cada materia, nas duas leituras (primeira vez e hoje), com a margem
de 95% e os minimos do edital.

Plano, aprovados e minimos entram por monkeypatch; as datas sao fixas.
"""
import math
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from radar import alvo
from radar.db import sessao
from radar.models import QuestaoDeProva, RespostaDeSimulado, Simulado
from radar.servico import aprovados, prontidao

DADOS = {"blocos": {"III": ["Direito Penal"]},
         "2021": {"corte_da_ampla": 73.0,
                  "as_1500": {"objetiva": {"mediana": 83.0},
                              "bloco_III": {"itens": 35, "mediana": 26.0}}}}


def test_a_projecao_e_a_media_por_item_vezes_os_itens_da_prova():
    p = prontidao._projecao([1, 1, -1, 0], 30)

    assert p.media == pytest.approx(0.25)
    assert p.pontos == pytest.approx(7.5)
    variancia = 3 / 4 - 0.25 ** 2
    assert p.margem == pytest.approx(1.96 * 30 * math.sqrt(variancia / 4))


def _itens(n: int) -> list[int]:
    with sessao() as s:
        ids = []
        for numero in range(1, n + 1):
            q = QuestaoDeProva(prova_url="https://cebraspe.test/p.pdf", banca="CEBRASPE",
                               numero=numero, materia="Direito Penal", enunciado=f"item {numero}",
                               alternativas={"c": "Certo", "e": "Errado"}, resposta="c",
                               impressao=f"i{numero}")
            s.add(q)
            s.flush()
            ids.append(q.id)
        return ids


def _respondi(ids: list[int], acertou: bool, dia: int):
    with sessao() as s:
        sim = Simulado(filtros={})
        s.add(sim)
        s.flush()
        for ordem, qid in enumerate(ids, 1):
            s.add(RespostaDeSimulado(simulado_id=sim.id, questao_id=qid, ordem=ordem,
                                     gerada=False, escolhida="c" if acertou else "e",
                                     acertou=acertou,
                                     respondida_em=datetime(2026, 12, dia, 15, ordem,
                                                            tzinfo=timezone.utc)))


def test_as_duas_leituras_e_o_minimo(banco_temporario, monkeypatch):
    monkeypatch.setattr(aprovados, "carregar", lambda caminho=None: DADOS)
    monkeypatch.setattr(alvo, "minimos_da_objetiva", lambda: {"III": 10, "total": 50})
    monkeypatch.setattr(prontidao.regua, "carregar",
                        lambda: SimpleNamespace(do_nivel=lambda nivel: 4))
    plano = SimpleNamespace(materias=[SimpleNamespace(nome="Direito Penal", questoes=35)])
    ids = _itens(4)
    _respondi(ids, acertou=False, dia=1)       # a primeira vez: tudo errado
    _respondi(ids, acertou=True, dia=3)        # dois dias depois: tudo certo

    p = prontidao.montar(plano)

    (penal,) = p.materias
    assert penal.entra and penal.bloco == "III"
    assert penal.primeira.pontos == pytest.approx(-35) and penal.hoje.pontos == pytest.approx(35)
    bloco, total = p.blocos
    assert (bloco.bloco, bloco.completo) == ("III", True)
    # Na 1a vez -35, hoje +35: o intervalo das duas leituras cruza o minimo.
    assert bloco.situacao == "incerto"
    assert (total.bloco, total.minimo) == ("total", 50)
    assert (p.corte_2021, p.mediana_2021) == (73.0, 83.0)


def test_materia_com_pouca_amostra_fica_de_fora(banco_temporario, monkeypatch):
    monkeypatch.setattr(aprovados, "carregar", lambda caminho=None: DADOS)
    monkeypatch.setattr(alvo, "minimos_da_objetiva", lambda: {"III": 10, "total": 50})
    monkeypatch.setattr(prontidao.regua, "carregar",
                        lambda: SimpleNamespace(do_nivel=lambda nivel: 20))
    plano = SimpleNamespace(materias=[SimpleNamespace(nome="Direito Penal", questoes=35)])
    _respondi(_itens(3), acertou=True, dia=1)

    p = prontidao.montar(plano)

    assert not p.materias[0].entra
    assert p.total.hoje.itens_cobertos == 0 and p.blocos[0].situacao == "incompleto"
