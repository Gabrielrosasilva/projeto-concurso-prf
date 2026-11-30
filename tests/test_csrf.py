"""O formulario que vem de pagina de outro site e recusado (PRF-101,
auditoria P-55: CSRF).
"""
from fastapi.testclient import TestClient

from radar.web.app import app, de_outro_site


def test_a_origem_que_nao_e_o_proprio_radar_e_de_outro_site():
    assert not de_outro_site(None, "127.0.0.1:8002")              # curl, testes
    assert not de_outro_site("http://127.0.0.1:8002", "127.0.0.1:8002")
    assert not de_outro_site("http://LOCALHOST:8002/hoje", "localhost:8002")   # o Referer
    assert de_outro_site("https://site-qualquer.test", "127.0.0.1:8002")
    assert de_outro_site("http://127.0.0.1:9999", "127.0.0.1:8002")           # outra porta
    assert de_outro_site("null", "127.0.0.1:8002")


def test_o_post_de_outro_site_nao_grava_e_o_do_radar_grava(banco_temporario):
    cliente = TestClient(app)
    de_fora = cliente.post("/geradas/99999/errada", data={"voltar": "/geradas"},
                           headers={"Origin": "https://site-qualquer.test"},
                           follow_redirects=False)
    assert de_fora.status_code == 403 and "outro site" in de_fora.text

    do_radar = cliente.post("/geradas/99999/errada", data={"voltar": "/geradas"},
                            headers={"Origin": "http://testserver"}, follow_redirects=False)
    assert do_radar.status_code == 303 or do_radar.status_code == 302
    # A tela GET nao muda: o link de outro site continua abrindo a pagina.
    assert cliente.get("/geradas", headers={"Origin": "https://site-qualquer.test"}).status_code == 200
