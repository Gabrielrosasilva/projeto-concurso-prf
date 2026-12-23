"""Quem entra pela rede (decisao 185; PRF-126).

O que estes testes seguram:

  * neste PC (localhost) o radar abre direto, sem senha;
  * PRF-126: pelo Tailscale (100.64.0.0/10) abre direto, sem senha; qualquer
    outro endereco (o Wi-Fi) leva 403, mesmo com a senha certa;
  * a conferencia da senha (desligada, comentada no `Protegido`) segue certa:
    so o usuario e a senha certos passam, e trocar vale na hora;
  * a senha nunca e guardada: o .env tem o resumo.

Nada aqui depende do dia nem da internet.
"""
import base64

from fastapi import FastAPI
from fastapi.testclient import TestClient

from radar.web import acesso


def _app():
    app = FastAPI()

    @app.get("/hoje")
    def hoje():
        return {"ok": True}

    return app


def _de(ip, app):
    """O TestClient chega como "testclient"; aqui ele chega deste `ip`."""
    async def embrulho(scope, receive, send):
        scope = dict(scope, client=(ip, 50000))
        await app(scope, receive, send)
    return embrulho


def _deste_pc(app):
    return _de("127.0.0.1", app)


def _basic(usuario, senha):
    return {"Authorization": "Basic " + base64.b64encode(f"{usuario}:{senha}".encode()).decode()}


def _env(tmp_path, usuario="gabriel", senha="minha-senha"):
    arquivo = tmp_path / ".env"
    arquivo.write_text(f'OUTRA="fica"\n{acesso.USUARIO}="{usuario}"\n'
                       f'{acesso.RESUMO}="{acesso.resumir(senha, iteracoes=1000)}"\n',
                       encoding="utf-8")
    return arquivo


def test_o_resumo_confere_a_senha_certa_e_so_ela():
    resumo = acesso.resumir("segredo123", iteracoes=1000)

    assert "segredo123" not in resumo
    assert acesso.confere("segredo123", resumo)
    assert not acesso.confere("segredo124", resumo)
    assert not acesso.confere("segredo123", "lixo")


def test_neste_pc_abre_direto_mesmo_sem_senha(tmp_path):
    protegido = acesso.Protegido(_app(), caminho_do_env=tmp_path / ".env")

    resposta = TestClient(_deste_pc(protegido)).get("/hoje")

    assert resposta.status_code == 200


def test_pelo_tailscale_abre_direto_sem_senha(tmp_path):
    protegido = acesso.Protegido(_app(), caminho_do_env=tmp_path / ".env")

    for ip in ("100.115.242.9", "100.64.0.1", "100.127.255.254"):
        resposta = TestClient(_de(ip, protegido)).get("/hoje")
        assert resposta.status_code == 200, ip


def test_fora_do_tailscale_e_recusado_mesmo_com_a_senha_certa(tmp_path):
    protegido = acesso.Protegido(_app(), caminho_do_env=_env(tmp_path))

    # O Wi-Fi de casa, a beirada de fora da faixa e o nome que nao e IP.
    for ip in ("192.168.15.50", "10.0.0.7", "100.63.255.255", "100.128.0.1", "testclient"):
        resposta = TestClient(_de(ip, protegido)).get(
            "/hoje", headers=_basic("gabriel", "minha-senha"))
        assert resposta.status_code == 403, ip
        assert "Tailscale" in resposta.text


def test_a_conferencia_da_senha_so_aceita_a_certa(tmp_path):
    """Desligada na PRF-126, mas pronta para religar: a regra continua certa."""
    arquivo = _env(tmp_path)
    protegido = acesso.Protegido(_app(), caminho_do_env=arquivo)
    guardado = acesso.credenciais(arquivo)
    basic = lambda u, s: _basic(u, s)["Authorization"]  # noqa: E731

    assert not protegido._vale(None, guardado)
    assert not protegido._vale(basic("gabriel", "outra"), guardado)
    assert not protegido._vale(basic("joao", "minha-senha"), guardado)
    assert protegido._vale(basic("gabriel", "minha-senha"), guardado)


def test_trocar_a_senha_vale_na_hora(tmp_path):
    arquivo = _env(tmp_path, senha="primeira1")
    protegido = acesso.Protegido(_app(), caminho_do_env=arquivo)
    basic = lambda s: _basic("gabriel", s)["Authorization"]  # noqa: E731
    assert protegido._vale(basic("primeira1"), acesso.credenciais(arquivo))

    _env(tmp_path, senha="segunda2")

    novo = acesso.credenciais(arquivo)
    assert not protegido._vale(basic("primeira1"), novo)
    assert protegido._vale(basic("segunda2"), novo)


def test_o_cabecalho_torto_nao_derruba_nada():
    assert acesso.do_cabecalho(None) is None
    assert acesso.do_cabecalho("Bearer xyz") is None
    assert acesso.do_cabecalho("Basic !!!nao-e-base64") is None
    assert acesso.do_cabecalho("Basic " + base64.b64encode(b"sem-dois-pontos").decode()) is None


def test_o_voltar_nunca_leva_para_outro_site(banco_temporario):
    """PRF-92 (P-55): "//outro.site" comeca com barra, e o navegador o le como
    outro endereco. As rotas que voltam usam a `_volta_interna`."""
    from fastapi.testclient import TestClient

    from radar.web.app import _volta_interna, app

    assert _volta_interna("//exemplo.invalido/x") == "/"
    assert _volta_interna("/\exemplo.invalido") == "/"
    assert _volta_interna("/hoje") == "/hoje"
    resposta = TestClient(app).post("/geradas/999999/errada",
                                    data={"voltar": "//exemplo.invalido/x"},
                                    follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"].startswith("/geradas")
