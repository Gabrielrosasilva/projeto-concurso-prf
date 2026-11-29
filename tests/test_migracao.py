"""Banco antigo continua funcionando depois de um `git pull`.

Este teste existe por causa de um erro real: apos a fase 1.5, quem tinha o
banco da fase 1 tomava

    sqlite3.OperationalError: no such column: concursos.tipo

porque a coluna nova so existia no modelo. A correcao foi o programa criar a
coluna sozinho. Lembrar de apagar arquivo na mao nao pode ser requisito.
"""
from sqlalchemy import inspect, text

from radar import servico
from radar.db import criar_tabelas, get_engine, resetar_engine, sessao
from radar.models import Concurso

# A tabela como ela era na fase 1: sem tipo, sem relevancia, sem salario.
SCHEMA_ANTIGO = """
CREATE TABLE concursos (
    id INTEGER NOT NULL PRIMARY KEY,
    url VARCHAR(800) NOT NULL UNIQUE,
    fonte VARCHAR(60),
    titulo VARCHAR(500),
    resumo TEXT,
    situacao VARCHAR(25),
    uf VARCHAR(2)
)
"""


def _criar_banco_antigo():
    engine = get_engine()
    with engine.begin() as conexao:
        conexao.execute(text("DROP TABLE IF EXISTS concursos"))
        conexao.execute(text(SCHEMA_ANTIGO))
        conexao.execute(
            text(
                "INSERT INTO concursos (url, fonte, titulo, uf, situacao) "
                "VALUES ('https://exemplo.test/antigo', 'concursosnobrasil', "
                "'Concurso Prefeitura de Palhoca (SC) abre vagas', 'SC', "
                "'edital_publicado')"
            )
        )
    # O banco antigo chega num processo NOVO (o radar depois do `git pull`),
    # e a conexao nova e que confere as colunas: a mesma conexao ja as deu por
    # conferidas, e nao olha de novo a cada consulta.
    resetar_engine()


def test_colunas_novas_sao_criadas_sozinhas(banco_temporario):
    _criar_banco_antigo()
    criar_tabelas()

    colunas = {c["name"] for c in inspect(get_engine()).get_columns("concursos")}
    for nova in ("tipo", "relevancia", "motivo_relevancia", "salario", "municipio"):
        assert nova in colunas


def test_o_dado_antigo_sobrevive(banco_temporario):
    _criar_banco_antigo()
    criar_tabelas()

    with sessao() as s:
        concurso = s.query(Concurso).one()

    assert concurso.titulo == "Concurso Prefeitura de Palhoca (SC) abre vagas"
    assert concurso.uf == "SC"


def test_valor_padrao_preenche_as_linhas_que_ja_existiam(banco_temporario):
    """Sem isto, a linha antiga ficaria com tipo NULL e sumiria dos filtros."""
    _criar_banco_antigo()
    criar_tabelas()

    with sessao() as s:
        concurso = s.query(Concurso).one()

    assert concurso.tipo == "desconhecido"
    assert concurso.relevancia == "indefinida"


def test_a_consulta_que_quebrava_agora_funciona(banco_temporario):
    """Era exatamente este SELECT que estourava: WHERE tipo != 'noticia'."""
    _criar_banco_antigo()
    assert servico.listar(todas_relevancias=True) is not None


def test_reclassificar_conserta_o_registro_antigo(banco_temporario):
    """Depois de migrar, `radar reclassificar` preenche o que faltava."""
    _criar_banco_antigo()
    servico.reclassificar()

    with sessao() as s:
        concurso = s.query(Concurso).one()

    assert concurso.relevancia == "nucleo"        # Palhoca e Grande Floripa
    assert concurso.municipio == "Palhoça"
    assert "Palhoça" in concurso.motivo_relevancia


def test_a_mesma_conexao_confere_as_colunas_uma_vez_so(banco_temporario, monkeypatch):
    """Uma pagina chama `criar_tabelas` dezenas de vezes: as colunas sao
    conferidas na primeira, e de novo so numa conexao nova (F6)."""
    from radar import db

    vezes = []
    original = db._adicionar_colunas_novas
    monkeypatch.setattr(db, "_adicionar_colunas_novas",
                        lambda engine, **resto: vezes.append(1) or original(engine, **resto))

    criar_tabelas()
    criar_tabelas()
    assert vezes == []                  # o `banco_temporario` ja conferiu

    resetar_engine()
    criar_tabelas()
    criar_tabelas()
    assert vezes == [1]


def test_coluna_nova_sem_passo_de_migracao_copia_o_banco_antes(tmp_path, monkeypatch):
    """P-57 (PRF-96): o ALTER TABLE do `criar_tabelas` roda fora do
    `migracoes.py`; a coluna que entrar no modelo sem passo novo nao pode
    mexer no banco sem copia antes."""
    import sqlite3

    from radar import db, migracoes

    monkeypatch.setenv("RADAR_DATABASE_URL", f"sqlite:///{tmp_path / 'radar.db'}")
    monkeypatch.setenv("RADAR_DATA_DIR", str(tmp_path))
    db.resetar_engine()
    criar_tabelas()
    # Como se o modelo tivesse ganhado a coluna e o banco nao: tira uma.
    with sqlite3.connect(tmp_path / "radar.db") as conexao:
        conexao.execute("ALTER TABLE questoes_geradas DROP COLUMN conferida_na_lei_em")
    db.resetar_engine()

    criar_tabelas()

    copias = list(migracoes.caminho_das_copias().glob("antes-de-coluna-nova-*"))
    assert len(copias) == 1 and (copias[0] / "radar.db").exists()
    with sqlite3.connect(copias[0] / "radar.db") as conexao:
        colunas = {linha[1] for linha in conexao.execute("PRAGMA table_info(questoes_geradas)")}
    assert "conferida_na_lei_em" not in colunas          # a copia e a de ANTES
    db.resetar_engine()
