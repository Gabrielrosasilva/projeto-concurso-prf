"""A jurisprudencia citada e a copia oficial (PRF-95, O-07). So le arquivos
fixos e o banco temporario: nada de internet, nenhum endereco montado.
"""
import json
from datetime import datetime, timezone

from radar.db import sessao
from radar.models import QuestaoGerada
from radar.servico import jurisprudencia


def test_cada_forma_de_citar_vira_uma_so():
    texto = ("Súmula Vinculante nº 11 (algemas), a SV 11 de novo, Súmula nº 522 do STJ, "
             "Tema 506, Tema 1.200 do STJ, ADI 5.322 e o RHC 1.234. Tema de casa não conta.")
    assert jurisprudencia.identificar(texto) == [
        "SV 11", "Súmula 522/STJ", "Tema 506", "Tema 1200/STJ", "ADI 5322", "RHC 1234"]


def test_conta_onde_aparece_e_so_a_copia_anotada_e_salva_vale(banco_temporario, tmp_path, monkeypatch):
    dados = tmp_path / "dados"
    dados.mkdir()
    (dados / "fichas.json").write_text(json.dumps([
        {"tema": "Abordagem", "entender": "Uso de algemas: Súmula Vinculante 11.",
         "pegadinhas": ["A SV 11 exige justificativa por escrito.", "Tema 506 é de drogas."]},
        {"tema": "Descanso do motorista", "entender": "ADI 5.322 derrubou o fracionamento."},
    ], ensure_ascii=False), encoding="utf-8")
    (dados / "explicacoes.json").write_text(json.dumps({"x": "Ver a Súmula Vinculante 11."},
                                                       ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(jurisprudencia.config, "diretorio_dados", lambda: dados)
    with sessao() as s:
        s.add(QuestaoGerada(modo="do_zero", enunciado="Segundo a Súmula 611 do STF, ...",
                            alternativas={"c": "Certo", "e": "Errado"}, resposta="c",
                            impressao="g1", rejeitada=False, modelo="teste",
                            criada_em=datetime(2026, 11, 1, tzinfo=timezone.utc)))
        s.add(QuestaoGerada(modo="do_zero", enunciado="A rejeitada cita a ADPF 779.",
                            alternativas={"c": "Certo", "e": "Errado"}, resposta="c",
                            impressao="g2", rejeitada=True, modelo="teste",
                            criada_em=datetime(2026, 11, 1, tzinfo=timezone.utc)))

    raiz = tmp_path / "projeto"
    pasta = raiz / "leis" / "jurisprudencia"
    pasta.mkdir(parents=True)
    (pasta / "sv-11.html").write_text("<p>Súmula Vinculante 11</p>", encoding="utf-8")
    (pasta / "manifesto.json").write_text(json.dumps([
        {"tese": "Súmula Vinculante 11", "arquivo": "leis/jurisprudencia/sv-11.html",
         "url": "https://tribunal.test/sv11", "baixado_em": "2026-12-01"},
        {"tese": "Tema 506", "arquivo": "leis/jurisprudencia/tema-506.html",
         "url": "https://tribunal.test/tema506", "baixado_em": "2026-12-01"},
        {"tese": "ADI 5.322", "arquivo": "leis/jurisprudencia/adi.html"},     # sem url: nao vale
    ], ensure_ascii=False), encoding="utf-8")

    teses = {t.id: t for t in jurisprudencia.levantamento(raiz)}

    assert set(teses) == {"SV 11", "Tema 506", "ADI 5322", "Súmula 611/STF"}     # sem a rejeitada
    sv = teses["SV 11"]
    assert sv.citacoes == 3 and sv.onde == {"ficha: Abordagem": 2, "explicações": 1}
    assert sv.conferivel and sv.copia.url == "https://tribunal.test/sv11"
    assert teses["Tema 506"].copia is not None and not teses["Tema 506"].conferivel   # arquivo nao existe
    assert teses["ADI 5322"].copia is None and teses["Súmula 611/STF"].onde == {"gerada": 1}
    assert next(iter(jurisprudencia.levantamento(raiz))).id == "SV 11"           # a mais citada primeiro
