"""Os erros que eram silenciosos e a nota da lei que aparecia em tudo
(PRF-96, auditoria P-59 e P-60).
"""
from fastapi.testclient import TestClient

from radar import config, leis
from radar.web.app import app


def test_o_endereco_com_parametro_errado_e_a_pagina_do_404(banco_temporario):
    cliente = TestClient(app)
    resposta = cliente.get("/simulado/abc")
    assert resposta.status_code == 404
    assert "text/html" in resposta.headers["content-type"]

    gravar = cliente.post("/taf/apagar", data={"qual": "testes", "ident": "abc"})
    assert gravar.status_code == 400 and "Não gravei" in gravar.text and "ident" in gravar.text


def test_apagar_ou_rejeitar_o_que_nao_existe_diz_isso(banco_temporario, tmp_path, monkeypatch):
    monkeypatch.setenv("RADAR_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RADAR_CONFIG_DIR", str(config.RAIZ / "PRF" / "config"))   # o taf.yml
    cliente = TestClient(app)

    taf = cliente.post("/taf/apagar", data={"qual": "testes", "ident": "999"}, follow_redirects=False)
    assert taf.headers["location"] == "/taf?recado=nada_apagado"
    assert "nada foi apagado" in cliente.get("/taf?recado=nada_apagado").text

    gerada = cliente.post("/geradas/99999/errada", data={"voltar": "/geradas"}, follow_redirects=False)
    assert gerada.headers["location"] == "/geradas?recado=nao_achei"


def test_a_nota_da_lei_so_vale_para_o_item_que_fala_do_assunto():
    ctb = leis.Lei("CTB", "https://camara.test/ctb", nota="o art. 256, IV foi revogado",
                   nota_quando=("apreens",))
    assert ctb.nota_do_item("A APREENSÃO do veículo é penalidade.") == "o art. 256, IV foi revogado"
    assert ctb.nota_do_item("O ciclista deve usar a ciclovia.") is None
    assert leis.Lei("CP", "https://x.test", nota="sempre").nota_do_item("qualquer") == "sempre"
