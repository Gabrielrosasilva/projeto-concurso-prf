"""O vigia do edital (PRF-95, O-10). Sem internet: o coletor e falso, as
paginas sao fixas e a hora tambem.
"""
from datetime import date, datetime
from types import SimpleNamespace

from radar.servico import vigia


def _config(tmp_path, monkeypatch):
    pasta = tmp_path / "config"
    pasta.mkdir()
    (pasta / "vigia.yml").write_text(
        "paginas:\n  - nome: Cebraspe PRF\n    url: https://cebraspe.test/prf\n"
        "  - nome: PRF no gov.br\n    url: https://gov.test/prf\n", encoding="utf-8")
    monkeypatch.setattr(vigia.config, "diretorio_config", lambda: pasta)


def _coletor(paginas: dict):
    def get(url):
        if paginas[url] is None:
            raise ConnectionError("fora do ar")
        return SimpleNamespace(text=paginas[url])
    return SimpleNamespace(get=get)


def test_a_primeira_vez_guarda_e_a_mudanca_de_texto_avisa(banco_temporario, tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch)
    antes = {"https://cebraspe.test/prf": "<p>Concurso em andamento</p>",
             "https://gov.test/prf": "<p>Sem edital previsto</p>"}

    primeira = vigia.verificar(_coletor(antes), agora=datetime(2026, 12, 1, 9, 0))
    assert (primeira.paginas, primeira.mudaram, primeira.falharam) == (2, [], [])

    depois = dict(antes)
    depois["https://gov.test/prf"] = "<p>Edital publicado!</p>"
    # Mudar so o layout (marcacao, script) nao e mudanca.
    depois["https://cebraspe.test/prf"] = "<div><p>Concurso   em andamento</p><script>x=1</script></div>"
    segunda = vigia.verificar(_coletor(depois), agora=datetime(2026, 12, 3, 9, 0))

    assert segunda.mudaram == ["PRF no gov.br"]
    assert segunda.dias_desde(date(2026, 12, 5)) == 2


def test_a_pagina_que_nao_abre_fica_dita(banco_temporario, tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch)
    paginas = {"https://cebraspe.test/prf": None, "https://gov.test/prf": "<p>ok</p>"}

    situacao = vigia.verificar(_coletor(paginas), agora=datetime(2026, 12, 1, 9, 0))

    assert situacao.falharam == ["Cebraspe PRF"]
    assert vigia.situacao().ultima == datetime(2026, 12, 1, 9, 0)


def test_sem_vigia_yml_nao_ha_pagina(tmp_path, monkeypatch):
    monkeypatch.setattr(vigia.config, "diretorio_config", lambda: tmp_path)
    assert vigia.paginas() == []
