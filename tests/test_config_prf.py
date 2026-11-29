"""O PRF/config/, que e o que o radar da PRF le (o .env aponta para ele).

Os outros testes leem o config/ da raiz - a copia, parada desde a etapa 0 -
sobre o espelho do data/ (tests/conftest.py). Por isso um no da arvore da
PMSC no PRF/config/leis.yml passava calado: 8 dos 9 avisos de fronteira nao
chegavam a ficha nenhuma (PRF-85). Aqui o conteudo do PRF/config/ e conferido
contra a arvore da PRF de verdade, o data/conteudos.json do git: arquivo fixo,
sem internet e sem a data de hoje.
"""

import json
from urllib.parse import urlparse

import pytest

from radar import alvo, config, leis

PRF_CONFIG = config.RAIZ / "PRF" / "config"

#: Onde um aviso de lei mudada e conferido: as compilacoes oficiais (Camara,
#: Planalto, Senado), o STF e o gov.br das resolucoes do CONTRAN. O mesmo
#: criterio do tests/test_leis.py, mais o Planalto, que a PRF tambem cita.
FONTES = ("www2.camara.leg.br", "www.planalto.gov.br", "legis.senado.leg.br",
          "portal.stf.jus.br", "www.stf.jus.br", "noticias.stf.jus.br", "www.gov.br")


@pytest.fixture(autouse=True)
def config_da_prf(monkeypatch):
    monkeypatch.setenv("RADAR_CONFIG_DIR", str(PRF_CONFIG))
    leis.recarregar()
    alvo.recarregar()
    yield
    # So esvazia o cache: o proximo teste le a config dele de novo.
    leis.recarregar()
    alvo.recarregar()


@pytest.fixture(scope="module")
def arvore() -> set[str]:
    nos = json.loads((config.RAIZ / "data" / "conteudos.json").read_text(encoding="utf-8"))
    return {no["caminho"] for no in nos}


def _lista(chave: str) -> list[dict]:
    return leis._arquivo().get(chave) or []


def test_todo_no_da_fronteira_existe_na_arvore_da_prf(arvore):
    """No que a arvore nao tem nunca liga a ficha nenhuma, e fica calado."""
    assert _lista("fronteira")
    for item in _lista("fronteira"):
        for no in item.get("nos") or []:
            assert no in arvore, f"{item['tema']}: {no}"


def test_a_materia_da_fronteira_e_uma_materia_da_arvore(arvore):
    """A marca so vale na materia do item: materia que a arvore nao tem (a
    "Lei de Execucao Penal" da PMSC) deixaria o item morto."""
    materias = {caminho for caminho in arvore if " > " not in caminho}
    for item in _lista("fronteira"):
        for materia in item.get("materias") or []:
            assert materia in materias, f"{item['tema']}: {materia}"


def test_os_avisos_tem_o_que_a_tela_le_e_a_procedencia():
    """Regra do projeto: dado de IA so entra com procedencia (modelo e data) e
    com onde conferir; o conferido so pela noticia diz isso."""
    for item in _lista("mudancas") + _lista("fronteira"):
        assert item.get("tema") and item.get("lei") and item.get("o_que_mudou"), item
        assert item.get("marcas") and all(isinstance(m, str) and m.strip()
                                          for m in item["marcas"]), item["tema"]
        if item.get("conferida"):
            continue
        procedencia = str(item.get("procedencia"))
        assert "Claude Code" in procedencia and "2026" in procedencia, item["tema"]
        assert (urlparse(str(item.get("fonte"))).netloc in FONTES
                or "notícia" in procedencia), item["tema"]


def test_o_aviso_de_mudanca_diz_de_quando_e_a_prova():
    """O aviso casa pelo ano ou pelo caderno: sem nenhum dos dois, nunca avisa.
    A questao sem ano gravado vale pelo caderno citado em `provas` (PRF-57)."""
    for item in _lista("mudancas"):
        assert item.get("anos") or item.get("provas"), item["tema"]
        assert all(2010 <= ano <= 2026 for ano in item.get("anos") or []), item["tema"]
        assert all(urlparse(str(p)).scheme in ("http", "https")
                   for p in item.get("provas") or []), item["tema"]


def test_a_banca_da_prf_sai_com_o_artigo_certo():
    assert alvo.banca_com_artigo() == "o Cebraspe"
    assert alvo.banca_com_artigo("de") == "do Cebraspe"
    assert alvo.nome_na_tela() == "PRF"
