"""A revisao por item (PRF-93, O-02): erro, branco e chute voltam em 1, 3, 7,
21, 60 e 120 dias; acertar na data sobe a etapa; falhar de novo recomeca.

As datas sao fixas: nada aqui depende do dia em que o teste roda.
"""
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from radar.db import sessao
from radar.models import QuestaoDeProva, QuestaoGerada, RespostaDeSimulado, Simulado
from radar.questoes_certo_errado import EM_BRANCO
from radar.servico import metricas, revisao_por_item as revisao

DIA = date(2026, 12, 1)


def _r(dia: date, acertou=True, escolhida="c", chutou=False, hora=15):
    return SimpleNamespace(respondida_em=datetime(dia.year, dia.month, dia.day, hora,
                                                  tzinfo=timezone.utc),
                           acertou=acertou, escolhida=escolhida, chutou=chutou)


def _dias(n: int) -> date:
    return DIA + timedelta(days=n)


# --- a regra -------------------------------------------------------------------

def test_quem_nunca_falhou_nao_esta_na_fila():
    assert revisao.situacao([_r(DIA), _r(_dias(5))]) is None


def test_o_erro_entra_e_volta_no_dia_seguinte():
    assert revisao.situacao([_r(DIA, acertou=False)]) == (0, _dias(1), revisao.ERREI, DIA)


def test_branco_e_chute_tambem_entram():
    assert revisao.situacao([_r(DIA, acertou=None, escolhida=EM_BRANCO)])[2] == revisao.BRANCO
    assert revisao.situacao([_r(DIA, chutou=True)])[2] == revisao.CHUTEI


def test_acertar_na_data_sobe_a_etapa_e_os_intervalos_crescem():
    respostas = [_r(DIA, acertou=False), _r(_dias(1)), _r(_dias(4)), _r(_dias(11))]
    etapa, vence, _porque, _falhou = revisao.situacao(respostas)
    # 1 dia, depois 3, depois 7: a proxima e a de 21 dias.
    assert (etapa, vence) == (3, _dias(11 + 21))


def test_acertar_antes_da_data_e_treino_e_nao_muda():
    respostas = [_r(DIA, acertou=False), _r(_dias(1)), _r(_dias(2))]
    assert revisao.situacao(respostas)[:2] == (1, _dias(1 + 3))


def test_falhar_de_novo_volta_ao_comeco():
    respostas = [_r(DIA, acertou=False), _r(_dias(1)), _r(_dias(4), acertou=False)]
    assert revisao.situacao(respostas)[:2] == (0, _dias(5))


def test_no_mesmo_dia_so_a_primeira_resposta_conta():
    """Acertar logo depois de ver o gabarito nao sobe nada (PRF-92)."""
    respostas = [_r(DIA, acertou=False, hora=10), _r(DIA, hora=11)]
    assert revisao.situacao(respostas)[:2] == (0, _dias(1))


def test_a_ultima_etapa_se_repete_sem_fim():
    respostas = [_r(DIA, acertou=False)]
    dia = DIA
    for intervalo in revisao.INTERVALOS + (120, 120):
        dia = dia + timedelta(days=intervalo)
        respostas.append(_r(dia))
    etapa, vence, _porque, _falhou = revisao.situacao(respostas)
    assert etapa == len(revisao.INTERVALOS) - 1
    assert vence == dia + timedelta(days=120)


# --- a fila e a rodada ---------------------------------------------------------

def _real(numero: int, enunciado: str) -> int:
    with sessao() as s:
        q = QuestaoDeProva(prova_url="https://cebraspe.test/p.pdf", banca="CEBRASPE",
                           numero=numero, materia="Direito Penal", enunciado=enunciado,
                           alternativas={"c": "Certo", "e": "Errado"}, resposta="c",
                           impressao=f"i{numero}")
        s.add(q)
        s.flush()
        return q.id


def _respondi(questao_id: int, dia: date, acertou: bool, gerada=False, escolhida=None):
    with sessao() as s:
        sim = Simulado(filtros={})
        s.add(sim)
        s.flush()
        s.add(RespostaDeSimulado(
            simulado_id=sim.id, questao_id=questao_id, ordem=1, gerada=gerada,
            escolhida=escolhida or ("c" if acertou else "e"), acertou=acertou,
            respondida_em=datetime(dia.year, dia.month, dia.day, 15, tzinfo=timezone.utc)))


def test_a_rodada_traz_os_vencidos_reais_e_da_ia_e_conta_como_revisao(banco_temporario):
    errada = _real(1, "item errado")
    certa = _real(2, "item certo")
    with sessao() as s:
        gerada = QuestaoGerada(id=500, modo="do_zero", enunciado="item da IA",
                               alternativas={"c": "Certo", "e": "Errado"}, resposta="e",
                               impressao="g500", rejeitada=False,
                               criada_em=datetime(2026, 11, 1, tzinfo=timezone.utc))
        s.add(gerada)
    _respondi(errada, DIA, acertou=False)
    _respondi(certa, DIA, acertou=True)
    _respondi(500, DIA, acertou=False, gerada=True)

    assert revisao.vencidos(DIA) == []          # vence amanha
    resumo = revisao.resumo(_dias(1))
    assert (resumo.vencidos, resumo.por_porque) == (2, {revisao.ERREI: 2})

    rodada = revisao.criar_rodada(_dias(1))

    with sessao() as s:
        linhas = {(r.questao_id, r.gerada) for r in s.query(RespostaDeSimulado)
                  .filter_by(simulado_id=rodada.id)}
    assert linhas == {(errada, False), (500, True)}
    assert metricas.rodada_que_revisa(rodada.filtros)


def test_a_real_guardada_para_a_rodada_que_mede_nao_entra(banco_temporario):
    from radar.servico.classificacoes import chave_de

    errada = _real(1, "item guardado")
    _respondi(errada, DIA, acertou=False)
    with sessao() as s:
        chave = chave_de(s.get(QuestaoDeProva, errada))

    assert revisao.vencidos(_dias(1), reserva_chaves={chave}) == []
    assert revisao.criar_rodada(_dias(1), reserva_chaves={chave}) is None
