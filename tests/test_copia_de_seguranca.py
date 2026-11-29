"""O `radar guardar`: a copia do que o git nao guarda (PRF-91, P-01).

Tudo numa raiz falsa no tmp_path: nada aqui le o projeto de verdade nem
depende do dia (a hora da copia e fixa).
"""
import sqlite3
import zipfile
from datetime import datetime

import pytest

from radar import copia_de_seguranca as copia

AGORA = datetime(2026, 11, 29, 15, 30)


@pytest.fixture
def raiz(tmp_path):
    """Um projeto de mentira com o que importa: o banco, os PDFs, as leis, o
    que fica de fora e o que nem e da copia."""
    raiz = tmp_path / "projeto"
    for nome, texto in {
        "data/provas.json": "{}",
        "data/preparacao_fisica.json": '{"corridas": []}',
        "data/provas/prf2021.pdf": "pdf",
        "data/copias/antes-de-tudo/radar.db": "copia velha",
        "data/logs/web.log": "log",
        "data/radar_web.pid": "123",
        "PRF/config/alvo.yml": "principal: {}",
        "PRF/caderno.pdf": "pdf",
        "fontes/radar_pmsc.db": "pmsc",
        "leis/ctb.html": "<p>Art. 1º</p>",
        "tests/fixtures/cebraspe/caderno.txt": "texto",
        "src/radar/cli.py": "codigo, esta no git",
        "PRF/__pycache__/x.pyc": "lixo",
    }.items():
        arquivo = raiz / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(texto, encoding="utf-8")
    banco = sqlite3.connect(raiz / "data" / "radar.db")
    banco.execute("create table questoes (id integer, enunciado text)")
    banco.execute("insert into questoes values (1, 'Julgue o item.')")
    banco.commit()
    banco.close()
    return raiz


def _nomes(caminho) -> set[str]:
    with zipfile.ZipFile(caminho) as zip_:
        return set(zip_.namelist())


def test_leva_o_que_o_git_nao_guarda_e_deixa_o_resto(raiz, tmp_path):
    destino = tmp_path / "pendrive"
    destino.mkdir()

    feita = copia.guardar(destino, raiz, agora=AGORA)

    assert feita.caminho == destino / "radar-prf-2026-11-29-1530.zip"
    assert _nomes(feita.caminho) == {
        "data/radar.db", "data/provas.json", "data/preparacao_fisica.json",
        "data/provas/prf2021.pdf", "PRF/config/alvo.yml", "PRF/caderno.pdf",
        "fontes/radar_pmsc.db", "leis/ctb.html", "tests/fixtures/cebraspe/caderno.txt",
    }
    assert feita.arquivos == 9


def test_o_banco_sai_inteiro_e_abre(raiz, tmp_path):
    destino = tmp_path / "pendrive"
    destino.mkdir()

    feita = copia.guardar(destino, raiz, agora=AGORA)

    with zipfile.ZipFile(feita.caminho) as zip_:
        zip_.extract("data/radar.db", tmp_path / "volta")
    banco = sqlite3.connect(tmp_path / "volta" / "data" / "radar.db")
    assert banco.execute("select enunciado from questoes").fetchall() == [("Julgue o item.",)]
    banco.close()


def test_recusa_destino_dentro_do_projeto(raiz):
    """Copia no mesmo lugar nao protege de nada - e iria para a proxima copia."""
    dentro = raiz / "data" / "copias"
    with pytest.raises(ValueError, match="dentro do projeto"):
        copia.guardar(dentro, raiz, agora=AGORA)


def test_nunca_escreve_por_cima_de_uma_copia(raiz, tmp_path):
    destino = tmp_path / "pendrive"
    destino.mkdir()
    copia.guardar(destino, raiz, agora=AGORA)

    with pytest.raises(ValueError, match="ja existe"):
        copia.guardar(destino, raiz, agora=AGORA)


def test_listar_nao_copia_nada(raiz):
    previa = copia.listar(raiz)

    assert previa.caminho is None
    assert previa.arquivos == 9 and previa.bytes > 0
