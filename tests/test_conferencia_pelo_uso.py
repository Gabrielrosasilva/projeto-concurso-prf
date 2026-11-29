"""A conferencia pelo uso (PRF-95, O-16): o "assunto certo?" da real e o
"conferi na lei" da gerada, na hora de corrigir. Dado fixo, sem internet.
"""
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from radar import edital_programa
from radar.db import sessao
from radar.models import Classificacao, QuestaoDeProva, QuestaoGerada
from radar.servico import classificacoes, conferencia_pelo_uso, conteudos

FIXTURES = Path(__file__).parent / "fixtures"
PROGRAMA = edital_programa.ler_programa(
    (FIXTURES / "provas" / "edital_sap_2019_programa.txt").read_text(encoding="utf-8"))
NO = "Direito Penal > Imputabilidade penal"
QUANDO = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def _questao(numero):
    return QuestaoDeProva(
        prova_url="https://cebraspe.test/2021.pdf", banca="Cebraspe", ano=2021,
        numero=numero, materia="Direito Penal", cargo="Policial Rodoviário Federal",
        enunciado=f"Item {numero} sobre a menoridade penal.",
        alternativas={"c": "Certo", "e": "Errado"}, resposta="c",
        impressao=f"2021-{numero}", evidencia="alvo")


def _gerada(impressao, rejeitada=False):
    return QuestaoGerada(modo="do_zero", enunciado=f"Gerada {impressao}.", artigo="CP, art. 27",
                         alternativas={"c": "Certo", "e": "Errado"}, resposta="c",
                         impressao=impressao, rejeitada=rejeitada, modelo="teste",
                         criada_em=QUANDO)


@pytest.fixture
def base(banco_temporario):
    conteudos.semear(programa=PROGRAMA)
    with sessao() as s:
        s.add_all([_questao(51), _questao(52), _questao(53)])
        s.add_all([_gerada("g1"), _gerada("g2", rejeitada=True)])
    with sessao() as s:
        reais = {q.numero: q for q in s.scalars(select(QuestaoDeProva))}
        ids = {g.impressao: g.id for g in s.scalars(select(QuestaoGerada))}
    for numero in (51, 52):
        classificacoes.classificar(classificacoes.chave_de(reais[numero]), NO, "Claude Code")
    return reais, ids


def test_o_sim_confirma_e_o_nao_deixa_pendente(base):
    reais, _ = base
    assunto = conferencia_pelo_uso.assunto_da_real(reais[51])
    assert (assunto.conteudo, assunto.conferida_por_mim, assunto.pendente) == (NO, False, False)
    assert conferencia_pelo_uso.assunto_da_real(reais[53]) is None    # sem classificacao

    conferencia_pelo_uso.responder_assunto(assunto.chave, confere=True)
    assert conferencia_pelo_uso.assunto_da_real(reais[51]).conferida_por_mim

    outra = conferencia_pelo_uso.assunto_da_real(reais[52])
    conferencia_pelo_uso.responder_assunto(outra.chave, confere=False)
    depois = conferencia_pelo_uso.assunto_da_real(reais[52])
    assert depois.pendente and depois.conteudo == "Direito Penal"
    with sessao() as s:
        trecho = s.scalar(select(Classificacao.trecho).where(Classificacao.chave == outra.chave)
                          .where(Classificacao.principal.is_(True)))
    assert conferencia_pelo_uso.MOTIVO_DO_NAO in trecho

    # So a minha conferencia conta; a pendente tambem foi conferida por mim.
    assert conferencia_pelo_uso.contagem().classificacoes_conferidas == 2


def test_conferi_na_lei_marca_a_gerada_e_recusa_a_rejeitada(base):
    _, ids = base
    assert conferencia_pelo_uso.conferir_gerada(ids["g1"], quando=QUANDO)
    assert not conferencia_pelo_uso.conferir_gerada(ids["g2"], quando=QUANDO)
    assert not conferencia_pelo_uso.conferir_gerada(99999, quando=QUANDO)
    with sessao() as s:
        assert s.get(QuestaoGerada, ids["g1"]).conferida_na_lei_em == QUANDO
    assert conferencia_pelo_uso.contagem().geradas_conferidas == 1


def test_as_rotas_gravam_e_so_voltam_para_este_site(base):
    from radar.web.app import app

    reais, ids = base
    cliente = TestClient(app)
    chave = classificacoes.chave_de(reais[51])

    r = cliente.post("/conferencia-pelo-uso/assunto", follow_redirects=False,
                     data={"chave": chave, "confere": "sim", "voltar": "/simulado/1?ver=51"})
    assert (r.status_code, r.headers["location"]) == (303, "/simulado/1?ver=51")
    assert conferencia_pelo_uso.assunto_da_real(reais[51]).conferida_por_mim

    r = cliente.post(f"/geradas/{ids['g1']}/conferi-na-lei", follow_redirects=False,
                     data={"voltar": "//outro.site"})
    assert (r.status_code, r.headers["location"]) == (303, "/")
    with sessao() as s:
        assert s.get(QuestaoGerada, ids["g1"]).conferida_na_lei_em is not None

    r = cliente.post("/conferencia-pelo-uso/assunto", data={"chave": "nao-existe", "confere": "sim"})
    assert r.status_code == 400
