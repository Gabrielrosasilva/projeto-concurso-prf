"""Onde por enfase (PRF-131, Etapa 5): a decisao em cima dos numeros.

O que estes testes seguram:

  * o ranking e pelos pontos que faltam NA PROVA (a distancia x o peso), e
    so com amostra: a amostra insuficiente nao ordena, vai para "medir primeiro";
  * o bloco completo que cruza o minimo vem antes de tudo; o incompleto
    pede "medir", nao "reforcar";
  * esquecida = comecou no cronograma e passou de 14 dias sem pratica; a
    materia que ainda nao comecou nao e esquecida;
  * a IA e o anotado aparecem, mas nao mudam a conta; o erro de IA nao entra
    nos temas de mais erros;
  * cada recomendacao traz os numeros que a sustentam.

Tudo com linhas fixas (as mesmas que o servico.leitura monta): sem banco,
sem internet, sem a data de hoje.
"""
from datetime import date
from types import SimpleNamespace

from radar.servico import enfase

HOJE = date(2027, 2, 10)


def _materia(nome, bloco, itens, hoje_pct, meta, amostra, *, primeira=None,
             ultima="2027-02-09", tendencia=None, ia=None, anotado=None):
    ce = ({"itens": amostra, "nota_liquida_pct": hoje_pct} if hoje_pct is not None else None)
    return {
        "materia": nome, "bloco": bloco, "itens_na_prova": itens,
        "meta": {"acertos_do_cronograma": None, "nota_liquida_pct": meta},
        "resposta_que_vale_hoje": {"certo_errado": ce, "multipla_escolha": None,
                                   "tendencia_14_dias": tendencia, "amostra": amostra,
                                   "minimo": 20, "amostra_pequena": amostra < 20},
        "primeira_vez": {"nota_liquida_pct": primeira} if primeira is not None else None,
        "no_ciclo": {"anotado": anotado, "treino_ia": ia},
        "ultima_pratica": ultima,
    }


def _bloco(bloco, situacao, pontos, minimo, meta, itens=30, cobertos=30):
    return {"bloco": bloco, "itens_na_prova": itens, "itens_com_amostra": cobertos,
            "completo": cobertos >= itens,
            "hoje": {"pontos": pontos, "margem_95": 4.0},
            "primeira_vez": {"pontos": pontos - 5, "margem_95": 5.0},
            "minimo_do_edital_2021": minimo, "meta": meta, "situacao": situacao}


MATERIAS = [
    _materia("Legislação de Trânsito", "II", 30, 65, 90, 52, primeira=42, tendencia="subindo"),
    _materia("Legislação Especial", "III", 6, 24, 74, 37),
    _materia("Direito Penal", "III", 5, 81, 74, 25),
    _materia("Física", "I", 5, -50, 56, 2),          # faltariam 5,3, mas com 2 itens
    _materia("Informática", "I", 7, 67, 56, 6),
]


def _decidir(materias=MATERIAS, blocos=(), temas=(), erros=(), comeca_em=None):
    return enfase.decidir(list(materias), list(blocos), list(temas), list(erros), HOJE,
                          comeca_em or {}, {}, date(2027, 3, 20))


def _acoes(d):
    return [(r["acao"], r.get("materia") or r.get("bloco")) for r in d["recomendacoes"]["ciclo_2"]]


def test_o_ranking_e_pelos_pontos_que_faltam_na_prova_e_so_com_amostra():
    d = _decidir()
    ranking = [(m["materia"], m["pontos_que_faltam"]) for m in d["ranking_das_materias"]]
    # Transito: (90-65) x 30 / 100 = 7,5; Especial: (74-24) x 6 / 100 = 3,0.
    assert ranking == [("Legislação de Trânsito", 7.5), ("Legislação Especial", 3.0),
                       ("Direito Penal", -0.3)]
    # A Fisica (faltariam 5,3) fica de fora da ordem: 2 itens nao sustentam.
    assert [m["materia"] for m in d["amostra_pequena"]] == ["Informática", "Física"]


def test_a_amostra_pequena_pede_medir_e_diz_que_nao_ha_evidencia():
    d = _decidir()
    medir = [r for r in d["recomendacoes"]["ciclo_2"] if r["acao"] == "medir_primeiro"]
    assert [r["materia"] for r in medir] == ["Informática", "Física"]     # pelo peso
    assert "Não há evidência suficiente" in medir[1]["motivo"]
    assert "2 itens de Certo/Errado, o mínimo é 20" in medir[1]["motivo"]


def test_reforcar_e_manter_vem_com_os_numeros_que_sustentam():
    d = _decidir()
    assert _acoes(d)[:2] == [("reforcar", "Legislação de Trânsito"),
                             ("reforcar", "Legislação Especial")]
    transito = d["recomendacoes"]["ciclo_2"][0]
    assert "faltam 7,5 pontos" in transito["motivo"]
    assert "65% hoje contra a meta de 90%" in transito["motivo"]
    assert "42% na primeira vez" in transito["motivo"]
    assert transito["numeros"]["amostra"] == 52
    assert ("manter", "Direito Penal") in _acoes(d)


def test_so_as_tres_mais_distantes_levam_reforcar():
    varias = [_materia(f"M{i}", "III", 10, 50, 74, 30) for i in range(5)]
    assert [a for a, _ in _acoes(_decidir(varias))].count("reforcar") == 3


def test_o_bloco_que_cruza_o_minimo_vem_primeiro_e_o_incompleto_pede_medir():
    blocos = [_bloco("I", "incompleto", 9.5, 15, 31, itens=55, cobertos=18),
              _bloco("II", "incerto", 19.6, 10, 27),
              _bloco("total", "incompleto", 40.5, 50, 83, itens=120, cobertos=73)]
    d = _decidir(blocos=blocos)
    acoes = _acoes(d)
    assert acoes[0] == ("reforcar_bloco", "II")
    assert ("medir_bloco", "I") in acoes and ("reforcar_bloco", "I") not in acoes
    assert all(b != "total" for _, b in acoes)               # o total nao vira acao
    medir_i = next(r for r in d["recomendacoes"]["ciclo_2"] if r.get("bloco") == "I")
    assert "só 18 dos 55 itens têm amostra" in medir_i["motivo"]
    assert medir_i["numeros"]["materias_sem_amostra"] == ["Física", "Informática"]
    assert [b["bloco"] for b in d["blocos"]] == ["II", "I", "total"]
    assert d["blocos"][1]["falta_para_o_minimo"] == 5.5


def test_esquecida_e_quem_comecou_e_passou_de_14_dias_sem_pratica():
    materias = [
        _materia("Velha", "III", 7, 50, 74, 30, ultima="2027-01-20"),       # 21 dias
        _materia("No limite", "III", 7, 50, 74, 30, ultima="2027-01-27"),   # 14 dias
        _materia("Nova", "I", 8, 25, 56, 4, ultima="2026-12-12"),           # comeca depois
    ]
    d = _decidir(materias, comeca_em={"Velha": date(2026, 12, 1), "No limite": date(2026, 12, 1),
                                      "Nova": date(2027, 2, 15)})
    assert d["esquecidas"] == ["Velha"]
    assert d["ainda_nao_comecaram"] == [{"materia": "Nova", "comeca_em": "2027-02-15"}]
    retomar = next(r for r in d["recomendacoes"]["ciclo_2"] if r["acao"] == "retomar")
    assert "21 dias sem prática" in retomar["motivo"] and "20/01" in retomar["motivo"]
    medir_nova = next(r for r in d["recomendacoes"]["ciclo_2"] if r.get("materia") == "Nova")
    assert "Começa em 15/02" in medir_nova["motivo"]


def test_a_ia_e_o_anotado_aparecem_mas_nao_mudam_a_conta():
    sem = _decidir([_materia("Legislação Especial", "III", 6, 24, 74, 37)])
    com = _decidir([_materia("Legislação Especial", "III", 6, 24, 74, 37,
                             ia={"respondidas": 50, "acertos": 50, "conta_para_desempenho": False},
                             anotado={"questoes": 40, "acertos": 40})])
    assert sem["ranking_das_materias"][0]["pontos_que_faltam"] == \
        com["ranking_das_materias"][0]["pontos_que_faltam"] == 3.0
    assert com["ranking_das_materias"][0]["treino_ia"]["conta_para_desempenho"] is False
    assert com["ranking_das_materias"][0]["anotado_fora_do_radar"]["questoes"] == 40


def test_depois_do_ciclo_2_usa_os_erros_reais_e_deixa_a_ia_de_fora():
    erros = [
        {"origem": "radar", "materia": "Legislação Especial", "tema": "Lei 13.869", "motivo": "a",
         "vezes": 5, "ultima": "2027-02-01"},
        {"origem": "radar", "materia": "Legislação Especial", "tema": "Lei 13.869", "motivo": "b",
         "vezes": 3, "ultima": "2027-02-05"},
        {"origem": "radar", "materia": "Legislação Especial", "tema": "Lei 11.343", "motivo": "a",
         "vezes": 6, "ultima": "2027-01-10"},
        {"origem": "ia", "materia": "Legislação Especial", "tema": "Da IA", "motivo": "a",
         "vezes": 99, "ultima": "2027-02-09"},
        {"origem": "anotado_nas_faixas", "materia": "Legislação Especial", "tema": "Anotado",
         "motivo": "a", "vezes": 99, "ultima": "2027-02-09"},
    ]
    depois = _decidir(erros=erros)["recomendacoes"]["depois_do_ciclo_2"]
    assert "O Ciclo 3 ainda não existe" in depois["aviso"] and "20/03/2027" in depois["aviso"]
    especial = next(r for r in depois["lista"] if r["materia"] == "Legislação Especial")
    assert especial["temas_com_mais_erros"] == [
        {"tema": "Lei 13.869", "erros": 8, "ultimo": "2027-02-05"},
        {"tema": "Lei 11.343", "erros": 6, "ultimo": "2027-01-10"}]


def test_os_assuntos_mais_fracos_so_com_amostra():
    def tema(nome, pct, amostra, nivel="assunto"):
        return {"materia": "Legislação Especial", "tema": nome, "nivel": nivel,
                "radar": {"porcentagem": pct, "certos": 0, "errados": 0, "amostra": amostra,
                          "amostra_pequena": amostra < 10}}
    temas = [tema("Forte", 90, 20), tema("Fraco", 40, 12), tema("Pouca", 10, 3),
             tema("Sub", 5, 30, nivel="subassunto")]
    reforcar = next(r for r in _decidir(temas=temas)["recomendacoes"]["ciclo_2"]
                    if r.get("materia") == "Legislação Especial")
    assert [a["tema"] for a in reforcar["assuntos_mais_fracos"]] == ["Fraco", "Forte"]


def test_o_comeco_de_cada_materia_e_as_aulas_do_ciclo_2_saem_do_cronograma():
    def faixa(materia, tipo):
        return SimpleNamespace(materia=materia, tipo=tipo)

    def dia(d, *faixas):
        return SimpleNamespace(data=d, faixas=lambda: list(faixas))

    ciclo_2 = SimpleNamespace(nome="Ciclo 2",
                              contem=lambda d: date(2027, 1, 25) <= d <= date(2027, 3, 20))
    plano = SimpleNamespace(mapa=[ciclo_2], dias=[
        dia(date(2026, 12, 12), faixa("Física", "diagnostico")),   # o diagnostico nao comeca
        dia(date(2026, 12, 13), faixa("Trânsito", "teoria")),
        dia(date(2027, 1, 26), faixa("Física", "teoria"), faixa("Trânsito", "questoes")),
        dia(date(2027, 1, 27), faixa("Física", "teoria")),
    ])
    comeca, aulas = enfase.datas_do_plano(plano)
    assert comeca == {"Física": date(2027, 1, 26), "Trânsito": date(2026, 12, 13)}
    assert aulas == {"Física": 2}


def test_sem_dia_no_cronograma_e_sem_pratica_nao_e_esquecida():
    d = _decidir([_materia("Fora do plano", "I", 5, None, 56, 0, ultima=None)])
    assert d["esquecidas"] == []
    assert d["amostra_pequena"][0]["contato"] == "sem_dado"
