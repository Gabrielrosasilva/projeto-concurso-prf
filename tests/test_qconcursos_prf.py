"""O link do Qconcursos da PRF (PRF-115): o PRF/config/qconcursos.yml contra o
PRF/config/cronograma.yml.

Toda faixa de questoes ganha o botao "Abrir no Qconcursos" quando o tema dela
esta no arquivo. Este teste diz se uma edicao do cronograma (um tema novo, um
titulo trocado) deixou uma faixa sem o botao, ou se o arquivo perdeu o numero
de um assunto. Le so os arquivos versionados: nada de internet nem do dia.
"""
import yaml

from radar import config, fichas, qconcursos
from radar import cronograma as plano_de_estudo

ARQUIVO = config.RAIZ / "PRF" / "config" / "qconcursos.yml"
CRONOGRAMA = config.RAIZ / "PRF" / "config" / "cronograma.yml"

#: O Cebraspe no filtro Banca do site (o numero de todos os links copiados).
CEBRASPE = 2

#: Os temas sem assunto nas listas copiadas do site: a faixa fica so com o
#: "Treinar no radar" (o motivo de cada um esta no topo do arquivo).
SEM_LINK = {
    # Leis sem assunto nas listas copiadas (Direito Ambiental e a da
    # identificacao criminal nao foram copiadas).
    "Lei nº 5.553/1968 e Lei nº 12.037/2009",
    "Lei nº 9.605/1998 e suas alterações: Capítulos III e V",
    # Etica: a LAI, o conflito de interesses e o nepotismo.
    "Ética e democracia: exercício da cidadania",
    "Promoção da transparência ativa e do acesso à informação (Lei nº 12.527/2011 e Decreto nº 7.724/2012)",
    "Tratamento de conflitos de interesses e nepotismo (Lei nº 12.813/2013 e Decreto nº 7.203/2010)",
    # Matematica e Estatistica: o Raciocinio Logico do site nao tem.
    "Porcentagem",
    "Taxas de variação de grandezas",
    "Modelagem de situações-problema por meio de equações do 1º e 2º graus e sistemas lineares",
    "Noção de função",
    "Funções afim, quadrática, exponencial e logarítmica",
    "Progressão aritmética e progressão geométrica",
    "Leitura e interpretação de tabelas e gráficos apresentados em diferentes linguagens e representações",
    "Cálculo de médias e análise de desvios de conjuntos de dados",
    # Geopolitica: a Geografia do site nao tem.
    "Organização do Estado Brasileiro",
    "Rede de transporte no Brasil: modais e principais infraestruturas",
}


def _temas_das_faixas_de_questoes():
    """Os temas das faixas que guardam acerto e tem materia (o simulado e o
    diagnostico misturam tudo e sao no radar)."""
    dados = yaml.safe_load(CRONOGRAMA.read_text(encoding="utf-8"))
    temas = set()
    for dia in dados["dias"]:
        for faixas in dia.values():
            if not isinstance(faixas, list):
                continue
            for faixa in faixas:
                if faixa.get("tipo") in plano_de_estudo.TIPOS_COM_ACERTO and faixa.get("materia"):
                    temas.add(fichas.tema_da_faixa(faixa["titulo"], faixa["materia"]))
    return temas


def test_a_banca_e_o_cebraspe_e_todo_assunto_tem_numero_e_nome():
    dados = yaml.safe_load(ARQUIVO.read_text(encoding="utf-8"))
    disciplinas = set(dados["disciplinas"].values())
    links = qconcursos.carregar(ARQUIVO)

    assert dados["banca"] == CEBRASPE
    for link in links.values():
        assert link.banca == CEBRASPE
        assert link.disciplina in disciplinas, link.tema
        for numero, nome in link.assuntos:
            assert isinstance(numero, int) and nome.strip(), link.tema


def test_todo_tema_de_questoes_do_cronograma_tem_link_menos_os_sem_assunto_no_site():
    links = qconcursos.carregar(ARQUIVO)
    temas = _temas_das_faixas_de_questoes()

    sem_link = {tema for tema in temas if qconcursos.do_tema(tema, links) is None}

    assert sem_link == SEM_LINK
    # E o arquivo nao guarda tema que o cronograma nao tem mais.
    chaves = {fichas.chave_do_tema(tema) for tema in temas}
    assert set(links) <= chaves
