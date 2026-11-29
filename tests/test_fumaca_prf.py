"""O teste de fumaca da PRF (PRF-96, auditoria P-37).

Os outros testes leem o config/ da raiz (a copia da Policia Penal): 3.800
testes verdes nao diziam se a tela da PRF abre. Aqui toda tela GET sem
parametro abre com o PRF/config/ e uma copia do data/ de verdade (a arvore
da PRF), num banco novo com a arvore dentro. Nao confere o conteudo: confere
que nada da erro 500. O relogio fica parado; nada vai a internet.
"""
import shutil
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from radar import config, db, servico
from radar.util import fuso_local

PRF_CONFIG = config.RAIZ / "PRF" / "config"

#: Fora da fumaca: a documentacao automatica do FastAPI (nao e tela do radar).
FORA = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}

#: Os dias que mudam a cara da Hoje: o primeiro, o sabado do diagnostico, um
#: domingo, o Ciclo 2, o ciclo continuo depois do fim e antes do comeco.
DIAS = ("2026-11-30", "2026-12-05", "2026-12-06", "2027-01-25", "2027-03-22", "2026-11-20")


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    dados = tmp_path / "data"
    dados.mkdir()
    for arquivo in (config.RAIZ / "data").glob("*.json"):
        shutil.copy2(arquivo, dados / arquivo.name)
    monkeypatch.setenv("RADAR_CONFIG_DIR", str(PRF_CONFIG))
    monkeypatch.setenv("RADAR_DATA_DIR", str(dados))
    monkeypatch.setenv("RADAR_DATABASE_URL", f"sqlite:///{tmp_path / 'radar.db'}")
    db.resetar_engine()
    db.criar_tabelas()
    servico.conteudos.importar()            # a arvore da PRF, do data/conteudos.json
    momento = datetime(2026, 12, 1, 10, 0, tzinfo=fuso_local())
    monkeypatch.setattr(servico.cronograma, "agora_local", lambda: momento)
    yield TestClient(app_da_web())
    db.resetar_engine()


def app_da_web():
    from radar.web.app import app
    return app


def _rotas_sem_parametro():
    return sorted(r.path for r in app_da_web().routes
                  if "GET" in getattr(r, "methods", set()) and "{" not in r.path
                  and r.path not in FORA)


def test_toda_tela_abre_com_a_config_da_prf(cliente):
    quebradas = {}
    for rota in _rotas_sem_parametro():
        resposta = cliente.get(rota, follow_redirects=False)
        if resposta.status_code >= 500:
            quebradas[rota] = resposta.status_code
    assert quebradas == {}


@pytest.mark.parametrize("dia", DIAS)
def test_a_hoje_abre_em_cada_tipo_de_dia(cliente, dia):
    resposta = cliente.get(f"/hoje?data={dia}")
    assert resposta.status_code == 200
    assert "PRF" in resposta.text
