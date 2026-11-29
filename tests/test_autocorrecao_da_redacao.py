"""A autocorrecao da discursiva pelo padrao de resposta (PRF-95, O-13).

O que estes testes seguram:
  - a minha nota sai da MESMA conta do edital (NC dos conceitos - 4 x NE / TL);
  - ela fica ao lado da nota da IA, nunca misturada: a faixa vai de uma a outra;
  - a faixa que passa abaixo de 10 avisa; conceito fora da escala e recusado.

Le o PRF/config/redacao.yml versionado; os dados vao para o tmp_path. Nada de
internet nem do dia de hoje.
"""
import json
import shutil
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from radar import config
from radar import redacao as regras
from radar.servico import manual
from radar.servico import redacao as servico_redacao
from radar.web.app import app

CONFIG_PRF = config.RAIZ / "PRF" / "config"
SABADO = date(2027, 1, 9)
TEMA = "O combate às infrações de trânsito nas rodovias federais brasileiras"
QUANDO = datetime(2027, 1, 9, 18, 0, tzinfo=timezone.utc)


@pytest.fixture
def corrigida(banco_temporario, tmp_path, monkeypatch):
    """Uma redacao do tema de 2019 (7, 6 e 6 pontos) corrigida pela IA:
    conceitos 3, 2 e 2, apresentacao 1, um erro em 28 linhas = 15,86."""
    for arquivo in (config.RAIZ / "data").glob("*.json"):
        shutil.copy2(arquivo, tmp_path / arquivo.name)
    (tmp_path / "redacoes.json").unlink(missing_ok=True)
    (tmp_path / "propostas_da_prf.json").unlink(missing_ok=True)
    monkeypatch.setenv("RADAR_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RADAR_CONFIG_DIR", str(CONFIG_PRF))
    monkeypatch.delenv("RADAR_ANTHROPIC_KEY", raising=False)

    servico_redacao.escrever_pedido(servico_redacao.TIPO_CORRECAO, TEMA, SABADO,
                                    "Haviam muitas infrações.", 28)
    lote = json.loads(manual.caminho_do_pedido().read_text(encoding="utf-8"))
    correcao = {"criterios": [{"criterio": f"2.{i} Aspecto {i}", "nota": c, "comentario": "porque sim"}
                              for i, c in enumerate((3, 2, 2), start=1)],
                "erros": [{"trecho": "haviam", "correcao": "havia", "regra": "haver impessoal",
                           "tipo": "concordância"}],
                "apresentacao": {"nota": 1, "comentario": "Cinco parágrafos.", "problemas": []}}
    resposta = manual.caminho_do_pedido().with_name("resposta_ia.json")
    resposta.write_text(json.dumps({"lote": lote["lote"], "modelo": "claude-opus-5-5",
                                    "respostas": [{"id": "r1", "correcao": correcao}]},
                                   ensure_ascii=False), encoding="utf-8")
    manual.importar(resposta)
    registro = servico_redacao.historico()[0]
    assert registro["nota"]["final"] == 15.86
    return registro


def test_a_minha_nota_usa_a_conta_do_edital_e_fica_ao_lado_da_da_ia(corrigida):
    assert [q for q, _ in servico_redacao.quesitos_da_autocorrecao(corrigida)][0].startswith("2.1")
    assert [v for _, v in servico_redacao.quesitos_da_autocorrecao(corrigida)] == [7, 6, 6]

    # 0,5 + 7x2/3 + 6x2/3 + 6x1/3 = 11,17; menos 4 x 3 / 28 = 10,74.
    conta = servico_redacao.autocorrigir(corrigida["id"], [2, 2, 1], 0.5, 3, quando=QUANDO)
    assert (conta["nc"], conta["final"], conta["aprovada"]) == (11.17, 10.74, True)

    registro = servico_redacao.achar(corrigida["id"])
    assert registro["nota"]["final"] == 15.86             # a da IA nao muda
    c = servico_redacao.comparacao(registro)
    assert (c["minha"], c["da_ia"], c["diferenca"], c["faixa"]) == (10.74, 15.86, -5.12, (10.74, 15.86))
    assert not c["abaixo_do_minimo"] and (c["ne_meu"], c["ne_da_ia"]) == (3, 1)


def test_a_faixa_abaixo_de_10_avisa_e_o_conceito_fora_da_escala_nao_entra(corrigida):
    with pytest.raises(regras.RespostaInvalida):
        servico_redacao.autocorrigir(corrigida["id"], [4, 2, 1], 0, 0)
    with pytest.raises(regras.RespostaInvalida):
        servico_redacao.autocorrigir(corrigida["id"], [2, 2], 0, 0)      # falta um quesito
    assert servico_redacao.autocorrigir("nao-existe", [2, 2, 1], 0, 0) is None

    # 7/3 + 6/3 + 6/3 = 6,33; menos 4 x 10 / 28 = 4,90.
    servico_redacao.autocorrigir(corrigida["id"], [1, 1, 1], 0, 10, quando=QUANDO)
    c = servico_redacao.comparacao(servico_redacao.achar(corrigida["id"]))
    assert c["minha"] == 4.9 and c["abaixo_do_minimo"]


def test_a_tela_pede_a_correcao_antes_e_mostra_as_duas_notas_depois(corrigida):
    cliente = TestClient(app)
    endereco = f"/redacao/{corrigida['id']}"
    antes = cliente.get(endereco).text
    assert "A sua correção, pelo padrão de resposta" in antes and "Corrija <b>antes</b>" in antes
    assert "falta a sua correção" in cliente.get("/redacao?data=2027-01-09").text

    r = cliente.post(f"{endereco}/autocorrecao", follow_redirects=False,
                     data={"conceito": ["2", "2", "1"], "apresentacao": "0,5", "ne": "3"})
    assert (r.status_code, r.headers["location"]) == (303, f"{endereco}#autocorrecao")
    depois = cliente.get(endereco).text
    assert "Sua nota: <b>10,74</b>" in depois and "entre 10,74 e 15,86" in depois
    assert "falta a sua correção" not in cliente.get("/redacao?data=2027-01-09").text

    errado = cliente.post(f"{endereco}/autocorrecao", data={"conceito": ["2", "9", "1"], "ne": "0"})
    assert errado.status_code == 400
