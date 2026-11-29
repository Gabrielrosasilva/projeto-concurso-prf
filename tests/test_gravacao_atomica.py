"""A gravacao atomica dos JSON de data/ e a leitura do arquivo estragado
(PRF-96, auditoria P-36). Tudo em tmp_path.
"""
import os

import pytest

from radar import util
from radar.servico import preparacao_fisica


def test_grava_inteiro_e_nao_deixa_o_temporario(tmp_path):
    arquivo = tmp_path / "sub" / "dados.json"
    util.gravar_texto(arquivo, '{"a": 1}')
    util.gravar_texto(arquivo, '{"a": 2}')

    assert arquivo.read_text(encoding="utf-8") == '{"a": 2}'
    assert [p.name for p in arquivo.parent.iterdir()] == ["dados.json"]


def test_a_troca_que_falha_deixa_o_arquivo_velho_inteiro(tmp_path, monkeypatch):
    arquivo = tmp_path / "dados.json"
    util.gravar_texto(arquivo, '{"velho": true}')

    def quebra(origem, destino):
        raise OSError("a luz caiu")

    monkeypatch.setattr(os, "replace", quebra)
    with pytest.raises(OSError):
        util.gravar_texto(arquivo, '{"novo": true}')

    assert arquivo.read_text(encoding="utf-8") == '{"velho": true}'


def test_o_windows_segurando_o_arquivo_tenta_de_novo(tmp_path, monkeypatch):
    arquivo = tmp_path / "dados.json"
    original, falhas = os.replace, []

    def segura_uma_vez(origem, destino):
        if not falhas:
            falhas.append(1)
            raise PermissionError("o antivirus esta lendo")
        original(origem, destino)

    monkeypatch.setattr(os, "replace", segura_uma_vez)
    monkeypatch.setattr(util.time, "sleep", lambda s: None)
    util.gravar_texto(arquivo, "ok")
    assert arquivo.read_text(encoding="utf-8") == "ok" and falhas == [1]


def test_o_json_estragado_e_guardado_ao_lado_e_a_leitura_segue(tmp_path):
    arquivo = tmp_path / "simulados.json"
    arquivo.write_text('[{"criado_em": "2026-12-01T10:', encoding="utf-8")     # cortado no meio

    assert util.ler_json(arquivo, []) == []
    assert not arquivo.exists()
    (guardado,) = tmp_path.glob("simulados.json.estragado-*")
    assert guardado.read_text(encoding="utf-8").startswith('[{"criado_em"')
    assert util.ler_json(tmp_path / "nao_existe.json", {}) == {}


def test_o_taf_abre_com_o_arquivo_estragado(tmp_path, monkeypatch):
    monkeypatch.setenv("RADAR_DATA_DIR", str(tmp_path))
    (tmp_path / "preparacao_fisica.json").write_text('{"testes": [', encoding="utf-8")

    dados = preparacao_fisica.ler()

    assert dados["testes"] == [] and dados["treinos"] == []
    assert list(tmp_path.glob("preparacao_fisica.json.estragado-*"))
