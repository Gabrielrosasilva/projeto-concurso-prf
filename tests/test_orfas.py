"""As classificacoes orfas (PRF-96, auditoria P-40): a que aponta para um
texto de questao que nao existe mais aparece na Conferencia, sem a pista.
"""
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from radar import edital_programa
from radar.db import sessao
from radar.models import QuestaoDeProva
from radar.servico import classificacoes, conferencia_do_lote, conteudos

FIXTURES = Path(__file__).parent / "fixtures"
PROGRAMA = edital_programa.ler_programa(
    (FIXTURES / "provas" / "edital_sap_2019_programa.txt").read_text(encoding="utf-8"))
NO = "Direito Penal > Imputabilidade penal"


def test_a_classificacao_do_texto_que_mudou_vira_orfa(banco_temporario, monkeypatch):
    monkeypatch.setattr(conferencia_do_lote, "reservadas", lambda hoje=None: set())
    conteudos.semear(programa=PROGRAMA)
    with sessao() as s:
        s.add(QuestaoDeProva(prova_url="https://fepese.test/2019.pdf", banca="FEPESE", ano=2019,
                             numero=51, materia="Direito Penal", cargo="Agente Penitenciário",
                             enunciado="Sobre a menoridade penal, é correto:",
                             alternativas={l: l for l in "abcde"}, resposta="a",
                             impressao="2019-51", evidencia="alvo"))
    with sessao() as s:
        questao = s.scalar(select(QuestaoDeProva))
        classificacoes.classificar(classificacoes.chave_de(questao), NO, "Claude Code",
                                   trecho="menores de 18 anos", dispositivo="CP, art. 27")
    assert classificacoes.orfas() == []

    # A releitura do caderno muda o texto (sem o `rechavear`).
    with sessao() as s:
        s.scalar(select(QuestaoDeProva)).enunciado = "Sobre a menoridade penal, é correto afirmar:"

    (orfa,) = classificacoes.orfas()
    assert (orfa.conteudo, orfa.principal, orfa.conferida) == (NO, True, False)

    from radar.web.app import app
    pagina = TestClient(app).get("/analises/conferencia").text
    assert "1 classificação órfã" in pagina
    assert "menores de 18 anos" not in pagina          # o trecho seria a pista (decisao 148)
