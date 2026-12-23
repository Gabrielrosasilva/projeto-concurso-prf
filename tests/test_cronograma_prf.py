"""O cronograma da PRF, Ciclos 1 e 2 (PRF-35, dividido em duas metades na PRF-38): as
regras do metodo no arquivo.

O PRF/config/cronograma.yml foi gerado por script e pode ser editado a mao; este
teste diz se uma edicao quebrou o que o docs/metodo.md promete. Le o arquivo
versionado, a arvore versionada (data/conteudos.json, a do edital da PRF) e o
PRF/config/redacao.yml: nada de internet nem do dia de hoje.
"""
import shutil
from collections import Counter
from datetime import timedelta

import pytest
import yaml

from radar import config
from radar import cronograma as plano_de_estudo

ARQUIVO = config.RAIZ / "PRF" / "config" / "cronograma.yml"
REDACAO = config.RAIZ / "PRF" / "config" / "redacao.yml"
SABADO = 5
SEMANAS_DO_CICLO = 8
TRANSITO = "Legislação de Trânsito"
PORTUGUES = "Língua Portuguesa"
DIREITOS = {"Direito Constitucional", "Direito Administrativo", "Direito Penal",
            "Direito Processual Penal", "Legislação Especial", "Direitos Humanos"}
CICLO_1 = {TRANSITO, PORTUGUES} | DIREITOS
CICLO_2 = {"Língua Estrangeira (Inglês ou Espanhol)", "Informática", "Raciocínio Lógico-Matemático",
           "Física", "Ética e Cidadania", "Geopolítica", PORTUGUES}
RESOLUCOES = "Legislação de Trânsito > Resoluções do Conselho Nacional de Trânsito (CONTRAN) e suas alterações"
# O encaixe do antirracismo (PRF-129, aprovado pelo Gabriel em 23/12): a aula da quinta
# fica no lugar das duas Aprendizagens da noite, e o R+7 dela no lugar da 2a Aprendizagem
# do dia do R+7 (o das aulas de 28/01 e 18/02 vai para a sexta: R+8). Dia da aula -> dia do R+7.
ANTIRRACISMO = {"2027-01-28": "2027-02-05", "2027-02-04": "2027-02-11",
                "2027-02-18": "2027-02-26", "2027-02-25": "2027-03-04"}


@pytest.fixture
def plano(tmp_path, monkeypatch):
    # O conftest troca a arvore pela antiga (PRF-9); este plano aponta para a da PRF.
    shutil.copy2(config.RAIZ / "data" / "conteudos.json", tmp_path / "conteudos.json")
    monkeypatch.setenv("RADAR_DATA_DIR", str(tmp_path))
    return plano_de_estudo.carregar(ARQUIVO)


def _uteis(plano, ciclo=None):
    dias = [d for d in plano.dias if d.data.weekday() < SABADO]
    if ciclo == 1:
        return [d for d in dias if d.semana <= SEMANAS_DO_CICLO]
    if ciclo == 2:
        return [d for d in dias if d.semana > SEMANAS_DO_CICLO]
    return dias


def _sabados(plano):
    return [d for d in plano.dias if d.data.weekday() == SABADO]


def _teorias(dias):
    return [f for d in dias for f in d.manha if f.tipo == "teoria"]


def test_dezesseis_semanas_de_segunda_a_sabado_de_30_de_novembro_a_20_de_marco(plano):
    # PRF-88: o comeco veio de 04/01/2027 para 30/11/2026, pedido do Gabriel.
    assert plano.inicio.isoformat() == "2026-11-30" and plano.fim.isoformat() == "2027-03-20"
    assert len(plano.dias) == 96 and len(_uteis(plano)) == 80 and len(_sabados(plano)) == 16
    assert [e.nome for e in plano.mapa[:2]] == ["Ciclo 1", "Ciclo 2"]
    assert plano.mapa[0].fim.isoformat() == "2027-01-23" and plano.mapa[1].inicio.isoformat() == "2027-01-25"


def test_os_feriados_estao_marcados(plano):
    feriados = {d.data.isoformat(): d.feriado for d in plano.dias if d.feriado}
    assert feriados == {"2026-12-25": "Natal", "2027-01-01": "Ano-Novo", "2027-02-08": "Carnaval",
                        "2027-02-09": "Carnaval"}


def test_a_prova_de_2021_e_as_metas(plano):
    # Os 120 itens da prova de 2021, e a meta e a soma das metas das materias.
    assert sum(m.questoes for m in plano.materias) == 120
    assert plano.meta_da_prova["acertos"] == sum(m.meta for m in plano.materias) == 96


def test_toda_manha_util_tem_duas_teorias_de_materias_diferentes_com_fixacao(plano):
    for dia in _uteis(plano):
        teorias = [f for f in dia.manha if f.tipo == "teoria"]
        assert len(teorias) == 2, dia.data
        assert teorias[0].materia != teorias[1].materia, dia.data
        fixacoes = [f for f in dia.manha if f.tipo == "questoes" and f.consulta]
        assert [f.materia for f in fixacoes] == [t.materia for t in teorias], dia.data


def test_cada_ciclo_estuda_a_sua_metade_das_materias(plano):
    # O pedido de 26/11/2026 (PRF-38): metade das materias em cada ciclo de 8 semanas.
    um, dois = _teorias(_uteis(plano, 1)), _teorias(_uteis(plano, 2))
    assert len(um) == len(dois) == 80
    assert {f.materia for f in um} == CICLO_1 and {f.materia for f in dois} == CICLO_2
    contagem = Counter(f.materia for f in um)
    assert max(contagem, key=contagem.get) == TRANSITO
    # Cada aula e um tema so: nenhum titulo de teoria se repete.
    titulos = [f.titulo for f in um + dois]
    assert len(titulos) == len(set(titulos))


def test_nenhuma_aula_junta_mais_de_tres_resolucoes_do_contran(plano):
    resolucoes = [f for f in _teorias(_uteis(plano)) if f.conteudo == RESOLUCOES]
    assert resolucoes and all(1 <= len(f.nos) <= 3 for f in resolucoes)


def test_o_ciclo_2_mantem_o_ciclo_1_toda_manha(plano):
    for dia in _uteis(plano, 2):
        manutencao = [f for f in dia.manha if f.titulo.startswith("Manutenção do Ciclo 1: ")]
        assert len(manutencao) == 1, dia.data
        assert manutencao[0].materia in CICLO_1 - {PORTUGUES} and not manutencao[0].consulta
    transito = [d for d in _uteis(plano, 2)
                if any(f.materia == TRANSITO and f.titulo.startswith("Manutenção") for f in d.manha)]
    assert len(transito) == 3 * SEMANAS_DO_CICLO       # segunda, quarta e sexta
    assert not any(f.titulo.startswith("Manutenção") for d in _uteis(plano, 1) for f in d.manha)


def test_a_aprendizagem_da_noite_e_sem_consulta_e_do_tema_da_manha(plano):
    for dia in _uteis(plano):
        temas = {f.titulo for f in dia.manha if f.tipo == "teoria"}
        aprendizagem = [f for f in dia.noite if f.titulo.startswith("Aprendizagem: ")]
        # O encaixe do antirracismo tira as duas no dia da aula e a 2a no dia do R+7.
        quantas = (0 if dia.data.isoformat() in ANTIRRACISMO
                   else 1 if dia.data.isoformat() in ANTIRRACISMO.values() else 2)
        assert len(aprendizagem) == quantas and not any(f.consulta for f in aprendizagem), dia.data
        assert {f.titulo.removeprefix("Aprendizagem: ") for f in aprendizagem} <= temas
        assert len({f.titulo for f in aprendizagem}) == quantas


def test_as_revisoes_voltam_ao_tema_daquele_dia(plano):
    # A origem e o compara_com sao texto AAAA-MM-DD, como no cronograma da PMSC. As
    # revisoes seguem de um ciclo para o outro: na semana 9 ainda sao do Ciclo 1.
    por_data = {d.data.isoformat(): d for d in plano.dias}
    revisoes = [(dia, f) for dia in _uteis(plano) for f in dia.noite if f.tipo == "revisao"]
    assert revisoes
    for dia, faixa in revisoes:
        semanas = {"R+7": 1, "R+30": 4}[faixa.rotulo]
        origem = por_data[faixa.origem]
        aulas_da_noite = {f.titulo for f in origem.noite if f.tipo == "teoria"}
        if faixa.titulo.removeprefix("R+7: ") in aulas_da_noite:
            # A aula do antirracismo e a noite, e o R+7 dela pode ser R+8 (a sexta).
            assert ANTIRRACISMO[faixa.origem] == dia.data.isoformat()
            assert (dia.data - origem.data).days in (7, 8)
            continue
        assert faixa.origem == (dia.data - timedelta(weeks=semanas)).isoformat()
        temas = {f.titulo for f in origem.manha if f.tipo == "teoria"}
        assert faixa.titulo.removeprefix(f"{faixa.rotulo}: ") in temas
    na_semana_9 = {f.materia for dia, f in revisoes if dia.semana == 9}
    assert na_semana_9 <= CICLO_1


def test_o_antirracismo_entra_no_lugar_da_aprendizagem_sem_aumentar_o_dia(plano):
    # PRF-129: a condicao do Gabriel - nao aumentar a carga do dia nem tirar teoria
    # do Ciclo 2. A manha do dia da aula tem as duas teorias; a noite, a aula de 30
    # min com a fixacao, e nenhuma faixa nova alem das que ficaram no lugar.
    por_data = {d.data.isoformat(): d for d in plano.dias}
    for aula, r7 in ANTIRRACISMO.items():
        dia = por_data[aula]
        assert len([f for f in dia.manha if f.tipo == "teoria"]) == 2, aula
        teoria = [f for f in dia.noite if f.tipo == "teoria"]
        assert len(teoria) == 1 and teoria[0].duracao == 30, aula
        fixacao = [f for f in dia.noite if f.titulo == f"Fixação: {teoria[0].titulo}"]
        assert len(fixacao) == 1 and fixacao[0].questoes == 10 and fixacao[0].consulta, aula
        revisao = [f for f in por_data[r7].noite if f.titulo == f"R+7: {teoria[0].titulo}"]
        assert len(revisao) == 1 and revisao[0].questoes == 10 and revisao[0].origem == aula
    # O dia da aula nao e mais longo que uma quinta igual sem a aula (a de 11/03).
    for nivel in plano.rampa:
        com_aula = plano_de_estudo.montar_dia(plano, por_data["2027-01-28"].data, nivel)
        sem_aula = plano_de_estudo.montar_dia(plano, por_data["2027-03-11"].data, nivel)
        assert (sum(f.duracao or 0 for f in com_aula.faixas())
                <= sum(f.duracao or 0 for f in sem_aula.faixas()))


def test_o_sabado_mede_na_semana_1_e_na_16_e_treina_no_meio(plano):
    sabados = _sabados(plano)
    rodadas = [next(f for f in s.manha if f.questoes) for s in sabados]
    assert rodadas[0].tipo == "diagnostico" and rodadas[0].questoes == 120
    assert rodadas[-1].tipo == "simulado" and not rodadas[-1].treino and rodadas[-1].questoes == 120
    assert rodadas[-1].compara_com == sabados[0].data.isoformat()
    assert all(r.treino for r in rodadas[1:-1])
    # No Ciclo 1 o simulado de treino so cobra as materias do Ciclo 1.
    assert all(set(r.materias_da_rodada) == CICLO_1 for r in rodadas[1:SEMANAS_DO_CICLO])
    assert all(len(r.materias_da_rodada) == 14 for r in rodadas[SEMANAS_DO_CICLO:])


def test_toda_aula_do_ciclo_1_tem_ficha_com_resumo(plano):
    # PRF-39: a ficha e o resumo (o que mais caiu, como o Cebraspe cobra, as
    # pegadinhas) de cada aula do Ciclo 1. Le o data/fichas.json versionado. A Lei
    # 10.826/2003, a ultima que faltava, entrou na PRF-73 (o texto compilado do
    # Planalto, salvo a mao: a Camara nao tem a compilacao).
    import json
    from radar import fichas
    reais = json.loads((config.RAIZ / "data" / "fichas.json").read_text(encoding="utf-8"))
    com_resumo = {(fichas.chave_do_tema(f["tema"]), f["materia"]) for f in reais if f.get("resumo")}
    faltam = [f.titulo for f in _teorias(_uteis(plano, 1))
              if (fichas.chave_do_tema(f.titulo), f.materia) not in com_resumo]
    assert faltam == []


def test_toda_aula_do_ciclo_2_tem_ficha_com_resumo(plano):
    # PRF-42: as 57 fichas novas (56 aulas do Ciclo 2 e a Interpretacao de texto
    # 3, que estava sem ficha) e os resumos delas e das 21 antigas sem resumo.
    import json
    from radar import fichas
    reais = json.loads((config.RAIZ / "data" / "fichas.json").read_text(encoding="utf-8"))
    com_resumo = {(fichas.chave_do_tema(f["tema"]), f["materia"]) for f in reais if f.get("resumo")}
    faltam = [f.titulo for f in _teorias(_uteis(plano, 2))
              if (fichas.chave_do_tema(f.titulo), f.materia) not in com_resumo]
    assert faltam == []


def _temas_do_redacao_yml():
    from radar import redacao as regras_da_redacao
    temas = yaml.safe_load(REDACAO.read_text(encoding="utf-8"))["temas"]
    de_treino = {t["tema"]: t["data"] for t in temas if regras_da_redacao.sim(t.get("treino"))}
    de_sabado = {t["tema"] for t in temas if t["tema"] not in de_treino}
    return de_sabado, de_treino


def test_todo_sabado_tem_redacao_com_um_tema_novo_do_redacao_yml(plano):
    # PRF-117: todo sabado e tema novo (as semanas 7 a 12 eram a 2a versao dos temas 1 a 6).
    de_sabado, _ = _temas_do_redacao_yml()
    vistos = []
    for sabado in _sabados(plano):
        redacao = [f for f in sabado.manha if f.materia == "Redação"]
        assert len(redacao) == 1, sabado.data
        tema = redacao[0].titulo.removeprefix("Redação da semana: ")
        assert tema in de_sabado, sabado.data
        vistos.append(tema)
    assert len(set(vistos)) == 16


def test_o_treino_de_redacao_e_toda_terca_de_manha_das_semanas_2_a_16(plano):
    # PRF-117: um treino por semana, com tema proprio do redacao.yml (pela data), nunca o
    # de sabado; na semana do Carnaval vai para quarta. Relogio da semana 9 em diante.
    _, de_treino = _temas_do_redacao_yml()
    por_semana = {}
    for dia in _uteis(plano):
        assert not any(f.titulo.startswith("Redação de treino") for f in dia.noite), dia.data
        for f in dia.manha:
            if f.titulo.startswith("Redação de treino: "):
                assert dia.semana not in por_semana, dia.data
                por_semana[dia.semana] = (dia, f)
    assert sorted(por_semana) == list(range(2, 17))
    for semana, (dia, f) in por_semana.items():
        quarta_de_carnaval = dia.data.isoformat() == "2027-02-10"
        assert dia.data.weekday() == 1 or quarta_de_carnaval, dia.data
        tema = f.titulo.removeprefix("Redação de treino: ")
        assert de_treino.get(tema) == dia.data.isoformat(), dia.data
        assert f.materia == "Redação" and f.duracao == 60 and f.cronometrado == (semana >= 9)
        assert "fora da nota" in f.detalhe and "treino de redação" in f.detalhe
