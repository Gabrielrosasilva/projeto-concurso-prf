"""O treino do que eu confundi (PRF-93, O-08): os nos dos erros marcados
"Confundi" viram uma rodada intercalada, um item de cada tema por vez.

O estoque e as geradas entram por monkeypatch: o teste olha a regra (os nos
e o rodizio), e nao a montagem do acervo, que tem os testes dela.
"""
import random
from datetime import date, datetime, timezone

from radar.db import sessao
from radar.models import QuestaoDeProva, RespostaDeSimulado, Simulado
from radar.servico import composicao, confundi, metricas
from radar.servico import simulado_avulso

X, Y = "Direito Penal > Crimes contra a administração", "Direito Penal > Crimes contra a pessoa"


def test_os_nos_vem_dos_erros_marcados_confundi(banco_temporario, monkeypatch):
    from radar.servico import desempenho_por_conteudo
    from radar.servico.classificacoes import chave_de

    with sessao() as s:
        questoes = []
        for numero in (1, 2, 3):
            q = QuestaoDeProva(prova_url="https://cebraspe.test/p.pdf", banca="CEBRASPE",
                               numero=numero, materia="Direito Penal", enunciado=f"item {numero}",
                               alternativas={"c": "Certo", "e": "Errado"}, resposta="c",
                               impressao=f"i{numero}")
            s.add(q)
            s.flush()
            questoes.append(q)
        no_de = {chave_de(questoes[0]): X, chave_de(questoes[1]): Y, chave_de(questoes[2]): X}
        sim = Simulado(filtros={})
        s.add(sim)
        s.flush()
        for ordem, (q, motivo) in enumerate(zip(questoes, ["confundi", "nao_sabia", "confundi"]), 1):
            s.add(RespostaDeSimulado(simulado_id=sim.id, questao_id=q.id, ordem=ordem,
                                     gerada=False, escolhida="e", acertou=False, motivo=motivo,
                                     respondida_em=datetime(2026, 12, 1, 15, ordem,
                                                            tzinfo=timezone.utc)))
    monkeypatch.setattr(desempenho_por_conteudo, "nos_das_questoes", lambda: no_de)

    # O "nao_sabia" fica de fora; o X aparece uma vez so.
    assert confundi.nos_confundidos() == [X]


def test_a_rodada_reveza_os_temas(banco_temporario, monkeypatch):
    def candidata(i, no):
        return composicao.Candidata(id=i, chave=f"k{i}", impressao=f"i{i}", assunto=no,
                                    conteudo=no, evidencia="complementar")

    monkeypatch.setattr(confundi, "nos_confundidos", lambda: [X, Y])
    monkeypatch.setattr(composicao, "estoque_real",
                        lambda: {X: [candidata(1, X), candidata(2, X)], Y: [candidata(3, Y)]})
    monkeypatch.setattr(composicao, "ja_respondidas", lambda: set())
    monkeypatch.setattr(metricas, "ultimas_das_geradas", lambda: {})
    monkeypatch.setattr(simulado_avulso, "_geradas_de_certo_errado",
                        lambda: [(500, Y), (3, X)])

    rodada = confundi.criar_rodada(date(2026, 12, 2), reserva_chaves={"k2"},
                                   sorteio=random.Random(1))

    with sessao() as s:
        ordem = [(r.questao_id, r.gerada) for r in s.query(RespostaDeSimulado)
                 .filter_by(simulado_id=rodada.id).order_by(RespostaDeSimulado.ordem)]
    # X e Y se alternam; a reservada (k2) fica de fora; a gerada 3 colide com
    # a real 3 e fica para outra rodada.
    assert ordem == [(1, False), (3, False), (500, True)]
    assert rodada.filtros["geradas_na_rodada"] == 1
