"""O Simulado do que ja estudei (PRF-123).

O que estes testes seguram:

  * o tema entra com um circulo marcado (teoria, Fixacao ou Aprendizagem); a
    revisao e o Portugues de todo dia nao acrescentam tema; o de dia passado
    sem circulo e pendente, o de hoje ainda nao;
  * a divisao segue o peso da prova, com o minimo por materia, e recusa
    quando o minimo nao cabe;
  * a ordem: novas, as que errei, as que acertei (a de mais tempo primeiro)
    e so entao a IA;
  * a rodada so tem questao dos temas feitos, corrige no fim, fica fora da
    prontidao, e o resultado separa a 1a vez das ja feitas, com o historico.
"""
import random
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from radar.db import sessao
from radar.models import QuestaoDeProva, RespostaDeSimulado, Simulado
from radar.questoes_certo_errado import ALTERNATIVAS
from radar.servico import classificacoes, composicao
from radar.servico import simulado as servico_simulado
from radar.servico import simulado_avulso as sa
from radar.servico import simulado_do_estudado as se
from radar.servico.composicao import Candidata
from radar.servico.simulado_da_semana import ARever
from tests.test_composicao import (CRASE, INTERPRETACAO, PORTUGUES, RACIOCINIO, CONJUNTOS,
                                   acervo)  # noqa: F401

HOJE = date(2026, 12, 22)


# --- os temas -----------------------------------------------------------------------

def _faixa(tipo, materia="Direito Penal", **mais):
    return SimpleNamespace(tipo=tipo, materia=materia, desligada=False,
                           materia_inteira=mais.pop("materia_inteira", False), **mais)


def _tema(nome, materia, *faixas):
    """faixas: (data, bloco, indice, tipo)."""
    lista = [SimpleNamespace(data=d, bloco=b, indice=i, faixa=_faixa(t, materia))
             for d, b, i, t in faixas]
    estudo = next((f for f in lista if f.faixa.tipo == "teoria"), None)
    return SimpleNamespace(tema=nome, materia=materia, faixas=lista, estudo=lambda: estudo)


def test_um_circulo_do_tema_basta_e_a_revisao_nao_conta():
    d1, d2, d3 = date(2026, 12, 1), date(2026, 12, 8), date(2026, 12, 15)
    temas = [
        _tema("Teoria marcada", "Direito Penal", (d1, "manha", 0, "teoria"), (d1, "manha", 1, "questoes")),
        _tema("Só a Fixação", "Direito Penal", (d1, "manha", 3, "teoria"), (d1, "manha", 4, "questoes")),
        # Fez so o R+7: a revisao nao acrescenta tema.
        _tema("Só a revisão", "Direito Penal", (d2, "manha", 0, "teoria"), (d3, "noite", 0, "revisao")),
        _tema("Nada marcado", "Direito Penal", (d2, "manha", 3, "teoria")),
        _tema("É de hoje", "Direito Penal", (HOJE, "manha", 0, "teoria")),
        _tema("Redação não cai na objetiva", "Redação", (d1, "manha", 5, "portugues")),
    ]
    feitas = {d1: {("manha", 0), ("manha", 4), ("manha", 5)}, d3: {("noite", 0)}}
    feitos, pendentes = se.separar_temas(temas, feitas, HOJE, {"Direito Penal"},
                                         lambda tema: [f"Direito Penal > {tema.tema}"])
    assert [t.tema for t in feitos] == ["Só a Fixação", "Teoria marcada"]
    assert all(t.feito_em == d1 for t in feitos)
    assert [(t.tema, t.data) for t in pendentes] == [("Nada marcado", d2), ("Só a revisão", d2)]


def test_o_portugues_de_todo_dia_nao_e_tema():
    assert not se.marca_o_tema(_faixa("questoes", materia_inteira=True))
    assert not se.marca_o_tema(_faixa("revisao"))
    assert not se.marca_o_tema(_faixa("correcao"))
    assert se.marca_o_tema(_faixa("questoes")) and se.marca_o_tema(_faixa("teoria"))


# --- a divisao ----------------------------------------------------------------------

def test_a_divisao_segue_o_peso_com_o_minimo_por_materia():
    pesos = {"Trânsito": 30, "Português": 18, "Penal": 5, "Humanos": 5}
    cotas = se.cotas(pesos, 30, 5)
    assert sum(cotas.values()) == 30
    assert min(cotas.values()) == 5
    assert cotas["Trânsito"] > cotas["Português"] > cotas["Penal"]


def test_a_divisao_recusa_quando_o_minimo_nao_cabe():
    assert se.cotas({m: 1 for m in "ABCDEFG"}, 30, 5) is None   # 7 x 5 = 35


def test_o_tamanho_fica_entre_30_e_120():
    assert se.quantidade_valida(10) == 30
    assert se.quantidade_valida(500) == 120
    assert se.quantidade_valida("x") == se.QUANTIDADE_PADRAO


# --- a ordem ------------------------------------------------------------------------

def _candidata(i, no=INTERPRETACAO):
    return Candidata(id=i, chave=f"c{i}", impressao=f"imp{i}", assunto=no, conteudo=no,
                     evidencia="alvo")


def test_novas_depois_os_erros_depois_as_acertadas_e_a_ia_no_fim():
    estoque = {INTERPRETACAO: [_candidata(i) for i in range(1, 7)],
               CRASE: [_candidata(50, CRASE)]}                     # fora do tema
    rever = ARever(impressoes={"imp3"}, mesmas=set())
    rever.geradas = set()
    fila = se.fila_da_materia(
        PORTUGUES, [INTERPRETACAO], estoque=estoque, reserva=composicao.Reserva(chaves={"c6"}),
        geradas=[(900, INTERPRETACAO), (901, CRASE)],
        feitas_reais={"imp3", "imp4", "imp5"}, feitas_geradas=set(), rever=rever,
        # A 5 foi acertada ha mais tempo que a 4: volta primeiro.
        quando={"imp4": datetime(2026, 12, 10, tzinfo=timezone.utc),
                "imp5": datetime(2026, 12, 2, tzinfo=timezone.utc)},
        sorteio=random.Random(1))
    assert [e.questao_id for e in fila][:2] in ([1, 2], [2, 1])        # as novas
    assert [e.questao_id for e in fila][2:] == [3, 5, 4, 900]           # erro, acertadas, IA
    assert fila[2].a_rever and fila[3].repetida and fila[-1].origem == se.GERADA
    # A guardada (6) e a de fora do tema (50, 901) nao entram.


def test_acabando_o_cebraspe_entram_as_outras_bancas_antes_das_repetidas():
    """Pedido de 23/12: sem Cebraspe novo, a de outra banca do tema vem antes
    de repetir a que eu acertei e antes da IA."""
    from radar.servico.outras_bancas import Candidata as DeOutra

    estoque = {INTERPRETACAO: [_candidata(1), _candidata(2)]}
    outras = [DeOutra(id=70, chave="o70", conteudo=INTERPRETACAO, banca="FGV", mesma="m70"),
              DeOutra(id=71, chave="o71", conteudo=INTERPRETACAO, banca="FGV", mesma="m71"),
              DeOutra(id=72, chave="o72", conteudo=CRASE, banca="FGV", mesma="m72")]  # fora
    rever = ARever(impressoes=set(), mesmas={"m71"})
    rever.geradas = set()
    fila = se.fila_da_materia(
        PORTUGUES, [INTERPRETACAO], estoque=estoque, reserva=composicao.Reserva(),
        geradas=[(900, INTERPRETACAO)], feitas_reais={"imp1"}, feitas_geradas=set(),
        rever=rever, quando={}, sorteio=random.Random(1),
        outras=outras, feitas_outras={"m71"})
    assert [e.questao_id for e in fila] == [2, 70, 71, 1, 900]
    assert [e.origem for e in fila[1:3]] == [se.OUTRA_BANCA, se.OUTRA_BANCA]
    assert fila[2].a_rever and fila[3].repetida


# --- o historico ----------------------------------------------------------------------

def _passou(*resultados):
    return tuple(se.Passagem(date(2026, 12, i + 1), r) for i, r in enumerate(resultados))


@pytest.mark.parametrize("antes, agora, frase", [
    (("errado",), "errado", "errou de novo"),
    (("certo",), "errado", "acertou antes e errou agora"),
    (("errado", "certo"), "certo", "acertou de novo"),
    (("certo", "errado"), "certo", "errou antes, acertou agora"),
])
def test_a_frase_do_historico(antes, agora, frase):
    assert se.Historico(1, 1, "X", _passou(*antes), agora).frase == frase


# --- a rodada de ponta a ponta -----------------------------------------------------------

def _item(numero, caminho, resposta="c"):
    """Um item de Certo/Errado do alvo, classificado em `caminho`."""
    with sessao() as s:
        q = QuestaoDeProva(prova_url="https://cebraspe.test/prf.pdf", banca="CEBRASPE", ano=2021,
                           numero=numero, materia=caminho.split(" > ")[0],
                           enunciado=f"Item {numero} de {caminho}.",
                           alternativas=dict(ALTERNATIVAS), resposta=resposta,
                           impressao=f"ce-{numero}", evidencia="alvo")
        s.add(q)
        s.flush()
        chave = classificacoes.chave_de(q)
        ident = q.id
    classificacoes.classificar(chave, caminho, "manual")
    return ident


@pytest.fixture
def estudado(acervo, monkeypatch):  # noqa: F811
    """Interpretacao (Portugues) e Conjuntos (Raciocinio) feitos; o resto nao."""
    itens = [_item(100 + n, INTERPRETACAO) for n in range(8)] + [
        _item(200 + n, CONJUNTOS) for n in range(6)] + [_item(300 + n, CRASE) for n in range(5)]
    monkeypatch.setattr(composicao, "reserva_das_que_medem",
                        lambda data, plano=None: composicao.Reserva())
    monkeypatch.setattr(sa, "pesos_do_edital", lambda: {PORTUGUES: 18, RACIOCINIO: 5,
                                                         "Direito Penal": 5})
    monkeypatch.setattr(se, "temas", lambda hoje=None, plano=None: (
        [se.TemaEstudado("Interpretação", PORTUGUES, (INTERPRETACAO,), date(2026, 12, 1)),
         se.TemaEstudado("Conjuntos", RACIOCINIO, (CONJUNTOS,), date(2026, 12, 2))],
        [se.TemaPendente("Crase", PORTUGUES, date(2026, 12, 3))]))
    return itens


def _rodada_antiga(questao_id, letra):
    with sessao() as s:
        antes = Simulado(filtros={"quantidade": 1})
        s.add(antes)
        s.flush()
        ident = antes.id
        s.add(RespostaDeSimulado(simulado_id=ident, questao_id=questao_id, ordem=1))
    servico_simulado.responder(ident, questao_id, letra)


def test_a_rodada_so_tem_os_temas_feitos_e_corrige_no_fim(estudado):
    previa = se.montar(30, hoje=HOJE, sorteio=random.Random(2))
    assert previa.recusa is None
    assert {l.materia for l in previa.linhas} == {PORTUGUES, RACIOCINIO}   # Penal nao foi estudado
    rodada, _ = se.criar(30, hoje=HOJE, sorteio=random.Random(2))
    with sessao() as s:
        caminhos = {classificacoes.chave_de(q) for q in s.scalars(
            select(QuestaoDeProva).join(RespostaDeSimulado,
                                         RespostaDeSimulado.questao_id == QuestaoDeProva.id)
            .where(RespostaDeSimulado.simulado_id == rodada.id))}
        enunciados = [q.enunciado for q in s.scalars(
            select(QuestaoDeProva).join(RespostaDeSimulado,
                                         RespostaDeSimulado.questao_id == QuestaoDeProva.id)
            .where(RespostaDeSimulado.simulado_id == rodada.id))]
    assert caminhos and not any("Emprego da crase" in e for e in enunciados)   # a pendente nao entra
    assert rodada.filtros["rodada"] == se.RODADA and rodada.filtros["temas_pendentes"] == 1
    assert not servico_simulado.corrige_na_hora(rodada)


def test_o_resultado_separa_a_primeira_vez_e_mostra_o_historico(estudado):
    ja_feita = estudado[0]
    _rodada_antiga(ja_feita, "c")                       # acertei antes
    rodada, previa = se.criar(30, hoje=HOJE, sorteio=random.Random(4))
    assert ja_feita in rodada.filtros["ja_feitas"] and previa.repetidas == 1
    with sessao() as s:
        ids = [r.questao_id for r in s.scalars(select(RespostaDeSimulado)
                                               .where(RespostaDeSimulado.simulado_id == rodada.id))]
    for qid in ids:
        servico_simulado.responder(rodada.id, qid, "e" if qid == ja_feita else "c")
    resultado = se.resultado(rodada)
    assert resultado.ja_feitas.itens == 1 and resultado.ja_feitas.errados == 1
    # A nota e so do Certo/Errado: os itens de multipla escolha do acervo de
    # teste (a/b) ficam fora dela.
    de_ce = [i for i in ids if i in estudado]
    assert resultado.primeira_vez.errados == 0 and resultado.primeira_vez.certos == len(de_ce) - 1
    [h] = resultado.historico
    assert h.questao_id == ja_feita and [p.resultado for p in h.antes] == ["certo"]
    assert h.frase == "acertou antes e errou agora"


def test_a_rodada_fica_fora_da_prontidao(estudado):
    rodada, _ = se.criar(30, hoje=HOJE, sorteio=random.Random(5))
    with sessao() as s:
        assert se.rodadas_do_estudado(s) == {rodada.id}


# --- as telas -------------------------------------------------------------------------

def test_a_previa_a_rodada_e_o_relatorio_pela_tela(estudado):
    from fastapi.testclient import TestClient

    from radar.web.app import app

    cliente = TestClient(app)
    previa = cliente.get("/simulado/estudado?quantidade=30")
    assert previa.status_code == 200
    assert "Treina, não mede a prova inteira" in previa.text
    assert "Crase" in previa.text                         # o pendente aparece
    criada = cliente.post("/simulado/estudado", data={"quantidade": "30"},
                          follow_redirects=False)
    assert criada.status_code == 303
    rodada_id = int(criada.headers["location"].rsplit("/", 1)[1])
    with sessao() as s:
        ids = [r.questao_id for r in s.scalars(select(RespostaDeSimulado)
                                               .where(RespostaDeSimulado.simulado_id == rodada_id))]
    for qid in ids:
        # O item de C/E pelo "c"; o de multipla escolha do acervo de teste, pelo "a".
        servico_simulado.responder(rodada_id, qid, "c" if qid in estudado else "a")
    relatorio = cliente.get(f"/simulado/{rodada_id}")
    assert relatorio.status_code == 200
    assert "1ª vez x já feitas" in relatorio.text and "Chutes" in relatorio.text
    assert "amostra insuficiente" in relatorio.text            # menos de 20 itens na materia
