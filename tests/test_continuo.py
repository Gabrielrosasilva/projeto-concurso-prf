"""O ciclo continuo depois do fim do plano (PRF-95, O-04).

As regras (o rodizio ponderado, o dia, a reta final) usam um plano de
mentira; a ligacao com o `Plano.dia` usa o cronograma mini dos testes. Datas
fixas: nada aqui depende do dia de hoje.
"""
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from radar import continuo
from radar import cronograma as plano_de_estudo

MINI = Path(__file__).parent / "fixtures" / "cronograma_mini.yml"
FIM = date(2027, 3, 20)          # um sabado, como o fim do plano da PRF


def _faixa(materia, conteudo, titulo):
    return SimpleNamespace(tipo="teoria", materia=materia, conteudo=conteudo, titulo=titulo)


def _plano(data_da_prova=None, ligado=True):
    temas = [_faixa("Trânsito", "T > CTB 1", "CTB 1"), _faixa("Trânsito", "T > CTB 2", "CTB 2"),
             _faixa("Física", "F > Cinemática", "Cinemática")]
    dias = [SimpleNamespace(data=FIM - timedelta(days=5), semana=16, faixas=lambda: temas)]
    return SimpleNamespace(dias=dias, fim=FIM, continuo=ligado, data_da_prova=data_da_prova,
                           materias=[SimpleNamespace(nome="Trânsito", questoes=30),
                                     SimpleNamespace(nome="Física", questoes=5)])


def test_o_rodizio_segue_o_peso_da_materia_e_intercala():
    seq = continuo.sequencia(_plano(), 35)

    materias = [t["materia"] for t in seq]
    assert (materias.count("Trânsito"), materias.count("Física")) == (30, 5)
    # Os temas da materia se alternam, e a Fisica vem espalhada, nao em bloco.
    assert [t["titulo"] for t in seq if t["materia"] == "Trânsito"][:3] == ["CTB 1", "CTB 2", "CTB 1"]
    posicoes = [i for i, m in enumerate(materias) if m == "Física"]
    assert min(b - a for a, b in zip(posicoes, posicoes[1:])) > 1


def test_o_dia_continuo_tem_tres_temas_portugues_e_revisao_por_item():
    segunda = FIM + timedelta(days=2)

    dia = continuo.dia(_plano(), segunda)

    assert dia.continuo and dia.semana == 16
    titulos = [f.titulo for f in dia.manha + dia.noite]
    assert titulos[0] == "CTB 1" and "Português Cebraspe: interpretação e gramática" in titulos
    assert titulos[-1] == "Revisão por item"   # PRF-124: sem a "correcao"
    assert [f.questoes for f in dia.manha + dia.noite if f.conteudo] == [20, 15, 15]
    # O dia seguinte continua o rodizio de onde este parou.
    terca = continuo.dia(_plano(), segunda + timedelta(days=1))
    assert [f.conteudo for f in terca.faixas() if f.conteudo] != [f.conteudo for f in dia.faixas() if f.conteudo]


def test_sabado_e_simulado_e_redacao_e_domingo_nao_tem_dia():
    sabado, domingo = FIM + timedelta(days=7), FIM + timedelta(days=8)

    dia = continuo.dia(_plano(), sabado)

    assert [f.titulo for f in dia.faixas()] == ["Simulado de 60 (aba Simulado)", "Redação da semana"]
    assert continuo.dia(_plano(), domingo) is None


def test_a_reta_final_a_vespera_e_a_prova():
    prova = FIM + timedelta(days=60)                    # uma quarta-feira
    plano = _plano(data_da_prova=prova)

    reta = continuo.dia(plano, prova - timedelta(days=9))      # a segunda de antes
    vespera = continuo.dia(plano, prova - timedelta(days=1))

    assert reta is not None and not any(f.conteudo for f in reta.faixas())
    assert any(f.rotulo == "Reta final" for f in reta.faixas())
    assert [f.tipo for f in vespera.faixas()] == ["pausa"]
    assert continuo.dia(plano, prova) is None
    assert continuo.dia(_plano(ligado=False), FIM + timedelta(days=2)) is None


def test_o_plano_de_verdade_devolve_o_dia_continuo_depois_do_fim():
    plano = plano_de_estudo.carregar(MINI)
    depois = plano.fim + timedelta(days=2)              # segunda depois do sabado

    dia = plano.dia(depois)

    assert dia is not None and dia.continuo
    assert plano.dia(plano.fim - timedelta(days=5)).continuo is False
    # O dia continuo passa pelo mesmo `montar_dia` dos outros: tem horario.
    montado = plano_de_estudo.montar_dia(plano, depois)
    assert all(f.inicio is not None for f in montado.faixas())
