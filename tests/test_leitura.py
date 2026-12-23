"""A leitura do radar pelo Jarvis (PRF-130): a rota JSON so de leitura.

O que estes testes seguram:

  * por dia, so a PRIMEIRA resposta de cada questao conta, e a IA, a
    multipla escolha e o Certo/Errado real ficam cada um na sua conta;
  * o erro repetido e o erro em dias diferentes (no mesmo dia e um so);
  * os erros por tema e motivo separam radar e IA, e o chute errado fica fora;
  * as rodadas: a conferencia fica fora, a de IA vem marcada e fora do
    desempenho, o Simulado do que ja estudei fora da projecao;
  * os 60 dias vem todos, com null onde nao ha dado (nunca zero inventado);
  * a rota so aceita GET, e so este PC e a Tailscale entram.

Datas fixas, banco temporario, nada de internet nem do dia de hoje.
"""
from datetime import date, datetime, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient

from radar.db import sessao
from radar.models import (Classificacao, EstadoDoDia, QuestaoDeProva, QuestaoGerada,
                          RespostaDeSimulado, Simulado)
from radar.servico import leitura, metricas
from radar.servico.classificacoes import chave_de

CE = {"c": "Certo", "e": "Errado"}
NO = "Direito Penal > Crimes contra a pessoa > Homicídio"


def _real(numero: int, alternativas=CE, materia="Direito Penal") -> int:
    with sessao() as s:
        q = QuestaoDeProva(prova_url="https://cebraspe.test/p.pdf", banca="CEBRASPE",
                           numero=numero, materia=materia, enunciado=f"item {numero}",
                           alternativas=alternativas, resposta="c", impressao=f"i{numero}")
        s.add(q)
        s.flush()
        s.add(Classificacao(chave=chave_de(q), conteudo=NO, principal=True, status="ok",
                                procedencia="teste"))
        return q.id


def _gerada() -> int:
    with sessao() as s:
        q = QuestaoGerada(modo="do_zero", enunciado="gerada", impressao="g1",
                          alternativas=CE, resposta="c", conteudo=NO, materia="Direito Penal")
        s.add(q)
        s.flush()
        return q.id


def _rodada(respostas, filtros=None) -> int:
    """respostas: [(questao_id, escolhida, acertou, (dia, hora UTC), gerada, chutou)]."""
    with sessao() as s:
        sim = Simulado(filtros=filtros or {})
        s.add(sim)
        s.flush()
        for ordem, (qid, escolhida, acertou, quando, gerada, chutou) in enumerate(respostas, 1):
            dia, hora = quando
            s.add(RespostaDeSimulado(
                simulado_id=sim.id, questao_id=qid, ordem=ordem, gerada=gerada,
                escolhida=escolhida, acertou=acertou, chutou=chutou,
                respondida_em=datetime(2026, 12, dia, hora, ordem, tzinfo=timezone.utc)))
        return sim.id


def test_por_dia_conta_a_primeira_resposta_de_cada_questao_e_separa_as_origens(banco_temporario):
    item = _real(1)
    multipla = _real(2, alternativas={"a": "um", "b": "dois"})
    gerada = _gerada()
    _rodada([(item, "e", False, (10, 15), False, False),
             (multipla, "a", True, (10, 15), False, True)])
    # A mesma questao refeita no mesmo dia, depois do gabarito: nao conta.
    _rodada([(item, "c", True, (10, 16), False, False)])
    _rodada([(gerada, "c", True, (10, 15), True, False)])
    # No dia seguinte a mesma questao conta de novo: e outro dia.
    _rodada([(item, "c", True, (11, 15), False, False)])

    dias = metricas.radar_por_dia(date(2026, 12, 10), date(2026, 12, 11))

    dia10 = dias[date(2026, 12, 10)]
    assert (dia10.reais_certo_errado.certos, dia10.reais_certo_errado.errados) == (0, 1)
    assert dia10.reais_certo_errado.nota == -1
    assert (dia10.reais_multipla_escolha.multipla, dia10.reais_multipla_escolha.chutes) == (1, 1)
    assert dia10.ia_certo_errado.certos == 1
    assert dias[date(2026, 12, 11)].reais_certo_errado.certos == 1


def test_a_resposta_da_noite_cai_no_dia_daqui_e_nao_no_de_utc(banco_temporario):
    item = _real(1)
    # 01h UTC do dia 11 sao 22h do dia 10 aqui (UTC-3).
    _rodada([(item, "c", True, (11, 1), False, False)])

    dias = metricas.radar_por_dia(date(2026, 12, 10), date(2026, 12, 11))

    assert list(dias) == [date(2026, 12, 10)]


def test_o_erro_repetido_e_o_erro_em_dias_diferentes(banco_temporario):
    voltou, uma_vez, no_chute = _real(1), _real(2), _real(3)
    _rodada([(voltou, "e", False, (1, 15), False, False),
             (uma_vez, "e", False, (1, 15), False, False),
             (no_chute, "e", False, (1, 15), False, True)])
    _rodada([(uma_vez, "e", False, (1, 18), False, False)])      # mesmo dia: um erro so
    _rodada([(voltou, "e", False, (5, 15), False, False),
             (no_chute, "e", False, (5, 15), False, True)])       # o chute nao e erro firme
    _rodada([(voltou, "e", False, (9, 15), False, False)])

    repetidos = metricas.erros_repetidos_por_no()

    homicidio = repetidos[NO]
    assert (homicidio.questoes, homicidio.vezes) == (1, 2)
    # O no de cima soma o de baixo, como em Meu desempenho.
    assert repetidos["Direito Penal"].vezes == 2


def test_os_erros_por_tema_e_motivo_separam_radar_e_ia(banco_temporario):
    item, chutada = _real(1), _real(2)
    da_ia = _gerada()
    _rodada([(item, "e", False, (3, 15), False, False),
             (chutada, "e", False, (4, 15), False, True)])     # chute errado: fora
    _rodada([(da_ia, "e", False, (4, 15), True, False)])
    with sessao() as s:
        r = s.query(RespostaDeSimulado).filter_by(questao_id=item, gerada=False).one()
        r.motivo = "confundi"

    linhas = {(e.origem, e.motivo): e for e in metricas.erros_por_tema_e_motivo()}

    radar = linhas[("radar", "confundi")]
    assert (radar.tema, radar.vezes, radar.ultima) == ("Crimes contra a pessoa", 1, date(2026, 12, 3))
    assert linhas[("ia", "sem_motivo")].tema == "Crimes contra a pessoa"
    assert sum(e.vezes for e in linhas.values() if e.origem == "radar") == 1


def test_as_rodadas_marcam_a_ia_e_o_que_conta(banco_temporario):
    item = _real(1)
    gerada = _gerada()
    _rodada([(item, "c", True, (2, 15), False, False)], {"rodada": "conferencia"})
    _rodada([(gerada, "c", True, (3, 15), True, False)], {"geradas": True})
    _rodada([(item, "c", True, (4, 15), False, False)], {"rodada": "simulado_do_estudado"})
    _rodada([(item, None, None, (5, 15), False, False)], {"rodada": "simulado_avulso"})

    rodadas = {r["tipo"]: r for r in leitura.simulados()}

    # A conferencia nao e estudo, e a rodada sem resposta nenhuma nao entra.
    assert set(rodadas) == {"treino_de_ia", "simulado_do_estudado"}
    ia = rodadas["treino_de_ia"]
    assert (ia["ia"], ia["conta_para_desempenho"], ia["placar"]["reais"]) == (True, False, None)
    assert ia["placar"]["ia"]["conta_para_desempenho"] is False
    estudado = rodadas["simulado_do_estudado"]
    assert (estudado["conta_para_desempenho"], estudado["conta_para_projecao"]) == (True, False)
    assert estudado["placar"]["reais"]["certo_errado"]["nota_liquida"] == 1


def test_o_tipo_da_rodada_antiga_sai_da_marca_dos_filtros():
    assert leitura._tipo_da_rodada({"revisao": [{"no": NO}]}) == "revisao_espacada"
    assert leitura._tipo_da_rodada({"erros": True}) == "refazer_erradas"
    assert leitura._tipo_da_rodada({"geradas": True}) == "treino_de_ia"
    assert leitura._tipo_da_rodada({"rodada": "composta", "geradas": True}) == "composta"
    assert leitura._tipo_da_rodada({}) == "rodada_comum"


def test_os_sessenta_dias_vem_todos_e_sem_dado_e_null(banco_temporario):
    item = _real(1)
    _rodada([(item, "c", True, (20, 15), False, False)])
    with sessao() as s:
        s.add(EstadoDoDia(data=date(2026, 12, 21), faixas_feitas=[],
                          anotacao_do_dia="revisar o art. 121"))
    # Um plano sem dia nenhum: so o radar e as anotacoes contam.
    plano = SimpleNamespace(inicio=date(2026, 10, 1), fim=date(2027, 3, 1), dia=lambda d: None)

    dias = leitura.dias(plano, hoje=date(2026, 12, 22))

    assert len(dias) == 61 and dias[0]["data"] == "2026-10-23" and dias[-1]["data"] == "2026-12-22"
    por_data = {d["data"]: d for d in dias}
    vazio = por_data["2026-12-22"]
    assert (vazio["radar"], vazio["anotado"], vazio["meta_do_dia"], vazio["faixas"]) == (None,) * 4
    assert vazio["tempo"] == {"tempo_real": None, "minutos_previstos_das_faixas_marcadas": None,
                              "minutos_do_estudo_extra": None}
    feito = por_data["2026-12-20"]["radar"]["reais"]["certo_errado"]
    assert (feito["itens"], feito["nota_liquida"]) == (1, 1)
    assert por_data["2026-12-21"]["anotacao_do_dia"] == "revisar o art. 121"


def test_a_amostra_vem_com_o_tamanho_e_a_nota_vazia_e_null():
    assert leitura._amostra(4, 20) == {"amostra": 4, "minimo": 20, "amostra_pequena": True}
    assert leitura._nota(metricas.NotaLiquida()) is None
    assert leitura._multipla(metricas.Numeros()) is None


def _cliente(monkeypatch, ip: str):
    from radar.web import acesso
    from radar.web.app import app

    monkeypatch.setattr(leitura, "resumo", lambda: {"versao_schema": leitura.VERSAO_SCHEMA,
                                                    "gerado_em": "2026-12-22T10:00:00-03:00"})

    async def de_ip(scope, receive, send):
        await acesso.Protegido(app)(dict(scope, client=(ip, 50000)), receive, send)
    return TestClient(de_ip)


def test_a_rota_e_so_de_leitura(monkeypatch):
    cliente = _cliente(monkeypatch, "127.0.0.1")

    resposta = cliente.get("/api/leitura/resumo.json")

    assert resposta.status_code == 200
    assert resposta.json()["versao_schema"] == leitura.VERSAO_SCHEMA
    assert resposta.headers["cache-control"] == "no-store"
    for metodo in ("post", "put", "delete", "patch"):
        assert getattr(cliente, metodo)("/api/leitura/resumo.json").status_code == 405


def test_a_rota_abre_pela_tailscale_e_nao_pelo_wifi(monkeypatch):
    assert _cliente(monkeypatch, "100.99.118.44").get("/api/leitura/resumo.json").status_code == 200
    assert _cliente(monkeypatch, "192.168.0.15").get("/api/leitura/resumo.json").status_code == 403
