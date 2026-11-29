"""O monitor de lei alterada (PRF-95, O-11): compara artigo por artigo e
lista quem cita. Sem internet: o coletor e falso e as paginas sao fixas.
"""
import json
from datetime import date, datetime, timezone
from types import SimpleNamespace

from radar import monitor_de_leis as monitor
from radar.db import sessao
from radar.models import QuestaoGerada

ANTIGA = """<html><body><p>Art. 1º Esta lei regula o trânsito.</p>
<p>Art. 2º A multa é de cem reais.</p><p>Art. 3º Fica revogado o que dispõe em contrário.</p></body></html>"""
NOVA = """<html><body><p>Art. 1º Esta lei regula o trânsito.</p>
<p>Art. 2º A multa é de duzentos reais. (Redação dada pela Lei nº 99.999, de 2027)</p>
<p>Art. 2º-A O condutor deve portar o documento.</p>
<p>Art. 3º Fica revogado o que dispõe em contrário.</p></body></html>"""


def test_compara_artigo_por_artigo():
    diferenca = monitor.comparar(ANTIGA, NOVA)

    assert diferenca.mudados == ["2"]
    assert diferenca.novos == ["2-A"] and diferenca.sumidos == []
    assert monitor.comparar(ANTIGA, ANTIGA).vazia


def test_conta_quem_cita_o_artigo_pelo_numero_inteiro():
    dispositivos = ["CTB, art. 2", "CTB, art. 20", "Lei 9.503/1997, art. 2º", "CF, art. 2"]

    assert monitor.citacoes(["2"], monitor.nomes_da_lei("leis/ctb-lei-9503-1997-camara.html"),
                            dispositivos) == {"2": 2}
    assert monitor.nomes_da_lei("leis/lei-11343-2006-camara.html") == ["11.343", "11343"]


def test_conferir_baixa_compara_e_so_troca_com_atualizar(banco_temporario, tmp_path, monkeypatch):
    raiz = tmp_path / "projeto"
    (raiz / "leis").mkdir(parents=True)
    (raiz / "leis" / "manifesto_teste.json").write_text(json.dumps(
        [{"url": "https://camara.test/lei.html", "arquivo": "leis/lei-99999-2027-camara.html"}]),
        encoding="utf-8")
    local = raiz / "leis" / "lei-99999-2027-camara.html"
    local.write_text(ANTIGA, encoding="utf-8")
    monkeypatch.setattr(monitor.config, "diretorio_config", lambda: tmp_path / "sem_config")
    with sessao() as s:
        s.add(QuestaoGerada(modo="do_zero", enunciado="A multa é de cem reais.", artigo="Lei 99.999, art. 2",
                            alternativas={"c": "Certo", "e": "Errado"}, resposta="e", impressao="x1",
                            rejeitada=False, criada_em=datetime(2026, 11, 1, tzinfo=timezone.utc)))
    falso = SimpleNamespace(get=lambda url: SimpleNamespace(text=NOVA))

    (so_ver,) = monitor.conferir(raiz=raiz, coletor=falso, quando=date(2027, 1, 5))
    assert so_ver.diferenca.mudados == ["2"] and so_ver.citacoes == {"2": 1}
    assert local.read_text(encoding="utf-8") == ANTIGA

    monitor.conferir(atualizar=True, raiz=raiz, coletor=falso, quando=date(2027, 1, 5))
    assert local.read_text(encoding="utf-8") == NOVA
    antiga = raiz / "leis" / "anteriores" / "lei-99999-2027-camara-ate-2027-01-05.html"
    assert antiga.read_text(encoding="utf-8") == ANTIGA


def test_a_lei_que_falha_ao_baixar_fica_anotada(banco_temporario, tmp_path, monkeypatch):
    raiz = tmp_path / "projeto"
    (raiz / "leis").mkdir(parents=True)
    (raiz / "leis" / "manifesto_teste.json").write_text(json.dumps(
        [{"url": "https://camara.test/lei.html", "arquivo": "leis/lei-1-2000-camara.html"}]),
        encoding="utf-8")
    (raiz / "leis" / "lei-1-2000-camara.html").write_text(ANTIGA, encoding="utf-8")
    monkeypatch.setattr(monitor.config, "diretorio_config", lambda: tmp_path / "sem_config")

    def quebra(url):
        raise ConnectionError("sem rede")

    (conferencia,) = monitor.conferir(raiz=raiz, coletor=SimpleNamespace(get=quebra))
    assert conferencia.erro.startswith("ConnectionError") and conferencia.diferenca is None
