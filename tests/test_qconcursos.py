"""O link do Qconcursos de cada tema (decisao 140).

O radar nao consulta o site: os numeros dos assuntos moram no
config/qconcursos.yml, tirados das listas que o usuario copiou, e aqui so se
monta o endereco. Os testes seguram o formato do link (o mesmo que o site
gera), a leitura do arquivo e a cobertura do cronograma real.

Nada aqui depende do dia em que o teste roda.
"""
from datetime import datetime
from types import SimpleNamespace

from fastapi.testclient import TestClient

from radar import cronograma, fichas, qconcursos
from radar.servico import cronograma as diario
from radar.util import fuso_local
from radar.web.app import app

#: O link que o usuario copiou do site em 06/10/2026: Direito Constitucional,
#: FEPESE, sem anuladas nem desatualizadas, "5 Direitos Individuais".
DO_SITE = ("https://www.qconcursos.com/questoes-de-concursos/questoes?"
           "discipline_ids%5B%5D=3&examining_board_ids%5B%5D=61&exclude_nullified=true"
           "&exclude_outdated=true&per_page=20&subject_ids%5B%5D=16321")

#: Os temas sem assunto no site: falta a lista da disciplina Redacao Oficial.
# A Redacao oficial 2 foi para o Ciclo 2 (decisao 170): so a 1 fica no plano.
SEM_ASSUNTO = {"Redação oficial 1: atributos e tratamento"}


def test_o_link_e_o_mesmo_que_o_site_gera():
    link = qconcursos.LinkDoTema(tema="x", banca=61, disciplina=3,
                                 assuntos=((16321, "5 Direitos Individuais"),))
    assert link.url == DO_SITE


#: O link que o Gabriel copiou do site em 01/12/2026 com duas disciplinas
#: (Matematica e Estatistica) e o Cebraspe (PRF-116).
DO_SITE_COM_DUAS = ("https://www.qconcursos.com/questoes-de-concursos/questoes?"
                    "discipline_ids%5B%5D=13&discipline_ids%5B%5D=40&examining_board_ids%5B%5D=2"
                    "&exclude_nullified=true&exclude_outdated=true&per_page=20")


def test_duas_disciplinas_vao_como_o_site_gera():
    link = qconcursos.LinkDoTema(tema="x", banca=2, disciplina=13, mais_disciplinas=(40,))
    assert link.url == DO_SITE_COM_DUAS


def test_o_arquivo_aceita_a_lista_de_disciplinas(tmp_path):
    caminho = tmp_path / "qconcursos.yml"
    caminho.write_text(
        "banca: 2\n"
        "temas:\n"
        '  - tema: "Contagem"\n'
        "    disciplina: [4, 40]\n"
        "    assuntos:\n"
        '      15455: "13 Análise Combinatória em Raciocínio Lógico"\n'
        '      18270: "1.6 Medidas de Posição"\n',
        encoding="utf-8")

    link = qconcursos.do_tema("Contagem", qconcursos.carregar(caminho))

    assert (link.disciplina, link.mais_disciplinas) == (4, (40,))
    assert "discipline_ids%5B%5D=4&discipline_ids%5B%5D=40&examining_board_ids" in link.url
    assert link.url.endswith("&subject_ids%5B%5D=15455&subject_ids%5B%5D=18270")


def test_varios_assuntos_vao_repetidos_no_link():
    link = qconcursos.LinkDoTema(tema="x", banca=61, disciplina=3,
                                 assuntos=((16323, "a"), (16327, "b")))
    assert link.url.endswith("&subject_ids%5B%5D=16323&subject_ids%5B%5D=16327")
    assert link.nomes == ["a", "b"]


def _arquivo(tmp_path):
    caminho = tmp_path / "qconcursos.yml"
    caminho.write_text(
        "banca: 61\n"
        "temas:\n"
        '  - tema: "Vozes do verbo"\n'
        "    disciplina: 1\n"
        "    assuntos:\n"
        '      16180: "3.6 Flexão de voz (ativa, passiva, reflexiva)"\n'
        '  - tema: "Trabalho do preso (arts. 28 a 37)"\n'
        "    disciplina: 9\n"
        "    assuntos:\n"
        '      17467: "40.3 Lei de Execução Penal"\n'
        '    aviso: "O Qconcursos não divide a LEP."\n',
        encoding="utf-8")
    return caminho


def test_le_o_arquivo_e_acha_o_tema_sem_acento_nem_caixa(tmp_path):
    links = qconcursos.carregar(_arquivo(tmp_path))

    vozes = qconcursos.do_tema("VOZES do verbo", links)
    assert vozes.disciplina == 1 and vozes.banca == 61
    assert vozes.assuntos == ((16180, "3.6 Flexão de voz (ativa, passiva, reflexiva)"),)
    assert vozes.aviso is None
    assert qconcursos.do_tema("Trabalho do preso (arts. 28 a 37)", links).aviso == \
        "O Qconcursos não divide a LEP."
    assert qconcursos.do_tema("Tema que não está", links) is None


def test_sem_o_arquivo_nenhum_tema_tem_link(tmp_path):
    assert qconcursos.carregar(tmp_path / "nao_existe.yml") == {}


def _faixa(titulo, tipo="questoes", onde="qconcursos"):
    return SimpleNamespace(titulo=titulo, tipo=tipo, onde=onde, materia="Língua Portuguesa")


def test_a_faixa_pelo_titulo_e_so_a_de_questoes(tmp_path):
    links = qconcursos.carregar(_arquivo(tmp_path))

    # O prefixo sai, como na ficha: a revisao do tema ganha o mesmo link.
    assert qconcursos.da_faixa(_faixa("R+7: Vozes do verbo", tipo="revisao"), links).disciplina == 1
    # A teoria do mesmo tema nao tem questao: sem link.
    assert qconcursos.da_faixa(_faixa("Vozes do verbo", tipo="teoria", onde="lei"), links) is None
    assert qconcursos.da_faixa(None, links) is None


def test_a_faixa_de_questoes_no_radar_tambem_ganha_o_link(tmp_path):
    # PRF-115: na PRF as questoes sao no radar (onde: radar), e o botao do
    # Qconcursos fica ao lado do "Treinar no radar" para fazer mais no site.
    links = qconcursos.carregar(_arquivo(tmp_path))

    link = qconcursos.da_faixa(_faixa("Fixação: Vozes do verbo", onde="radar"), links)

    assert link.assuntos == ((16180, "3.6 Flexão de voz (ativa, passiva, reflexiva)"),)


def test_o_tema_da_disciplina_inteira_vai_sem_assunto_no_link(tmp_path):
    caminho = tmp_path / "qconcursos.yml"
    caminho.write_text('banca: 2\ntemas:\n  - tema: "ECA"\n    disciplina: 233\n',
                       encoding="utf-8")

    link = qconcursos.do_tema("ECA", qconcursos.carregar(caminho))

    assert link.assuntos == () and link.nomes == []
    assert link.url.endswith("discipline_ids%5B%5D=233&examining_board_ids%5B%5D=2"
                             "&exclude_nullified=true&exclude_outdated=true&per_page=20")


def test_o_arquivo_real_cobre_todo_tema_do_cronograma_que_vai_ao_qconcursos():
    links = qconcursos.carregar()
    plano = cronograma.carregar()
    faltam = set()
    for dia in plano.dias:
        for faixa in dia.faixas():
            if faixa.onde == "qconcursos" and faixa.tipo in ("questoes", "revisao"):
                tema = fichas.tema_da_faixa(faixa.titulo, faixa.materia)
                if qconcursos.do_tema(tema, links) is None:
                    faltam.add(tema)
    assert faltam == SEM_ASSUNTO


def test_o_arquivo_real_tem_numero_e_nome_em_todo_assunto():
    links = qconcursos.carregar()
    # 62 de 06/10 + "Interpretação 1" (P04) + "Problemas aritméticos e
    # geométricos", que passou a ter questões na sexta (decisão 170).
    assert len(links) == 64
    for link in links.values():
        assert link.banca == 61
        assert link.assuntos, link.tema
        for numero, nome in link.assuntos:
            assert isinstance(numero, int) and nome.strip(), link.tema


def test_a_faixa_do_art_5_abre_o_filtro_pronto(banco_temporario, monkeypatch):
    monkeypatch.setattr(diario, "agora_local",
                        lambda: datetime(2026, 10, 6, 12, 0, tzinfo=fuso_local()))

    pagina = TestClient(app).get("/hoje?data=2026-10-06").text

    assert "Abrir no Qconcursos" in pagina
    assert ("subject_ids%5B%5D=16323&amp;subject_ids%5B%5D=16327"
            "&amp;subject_ids%5B%5D=16265") in pagina
    assert "5.6 Direito de Propriedade e Função Social da Propriedade" in pagina
    assert "traz também as liberdades dos incisos I a XVI" in pagina
    assert "pelo botão “Abrir no Qconcursos” acima" in pagina
