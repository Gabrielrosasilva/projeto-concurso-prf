"""A redistribuicao do Ciclo 1 pela classe de cada tema (R4, 05/10/2026).

O que estes testes seguram: a chave `teto` e a faixa com `sobra_da_rampa`
dividem a rampa sem mudar o total do dia em nivel nenhum; e, no
config/cronograma.yml real, contra a fotografia de antes da R4
(tests/fixtures/cronograma_antes_da_r4.json): os dias ate 05/10 identicos,
nenhum titulo nem data de tema mudou, o total de minutos de cada dia nao
aumentou, o R+7 e o R+30 apontam o tema certo, e a faixa nova tem o botao
do resumo.
"""
import hashlib
import json
import re
from dataclasses import asdict
from datetime import date
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from radar import cronograma as pl
from radar import fichas

RAIZ = Path(__file__).resolve().parents[1]
ANTES = json.loads((Path(__file__).parent / "fixtures" / "cronograma_antes_da_r4.json")
                   .read_text(encoding="utf-8"))


def _plano_mini(tmp_path, teto=10, sobra=True):
    """Um dia com a aprendizagem de rampa com teto e a Extra com a sobra."""
    noite = [{"tipo": "questoes", "rampa": "direito", "questoes": 20, "teto": teto,
              "materia": "Direito Penal", "titulo": "Aprendizagem: Tema que não caiu"}]
    if sobra:
        noite.append({"tipo": "revisao", "rotulo": "Extra", "sobra_da_rampa": "direito",
                      "materia": "Direito Penal", "titulo": "Extra: Tema que caiu"})
    dados = {
        "inicio": "2026-10-05", "fim": "2026-10-05", "minutos_por_questao": 2.5,
        "blocos": {"manha": {"nome": "Manhã", "inicio": "10:15"},
                   "noite": {"nome": "Noite", "inicio": "18:00"},
                   "pos22": {"nome": "Depois", "inicio": "22:00"}},
        "rampa": {n: {"direito": d} for n, d in ((1, 15), (2, 20), (3, 20), (4, 25),
                                                (5, 25), (6, 25))},
        "gatilho": {"sobe_com_dias_na_ideal": 5, "semana_ruim_com_dias_abaixo": 3,
                    "desce_apos_semanas_ruins": 2},
        "dias": [{"data": "2026-10-05", "semana": 1, "noite": noite}],
    }
    arquivo = tmp_path / "cronograma.yml"
    arquivo.write_text(yaml.safe_dump(dados, allow_unicode=True), encoding="utf-8")
    return pl.carregar(arquivo)


@pytest.mark.parametrize("teto", [10, 14])
def test_o_teto_e_a_sobra_dividem_a_rampa_sem_mudar_o_total(tmp_path, teto):
    plano = _plano_mini(tmp_path, teto)
    for nivel, direito in ((None, 20), (1, 15), (2, 20), (4, 25)):
        dia = pl.montar_dia(plano, date(2026, 10, 5), nivel)
        aprendizagem, extra = dia.noite
        assert aprendizagem.questoes == min(direito, teto)
        assert extra.questoes == max(direito - teto, 0)
        total = aprendizagem.duracao + extra.duracao
        assert total == pl.duracao_de_questoes(direito, 2.5), (nivel, teto)


def test_a_sobra_sem_a_faixa_com_teto_e_recusada(tmp_path):
    plano_ok = _plano_mini(tmp_path, sobra=True)
    assert plano_ok.dia(date(2026, 10, 5)).noite[0].teto == 10
    dados = yaml.safe_load((tmp_path / "cronograma.yml").read_text(encoding="utf-8"))
    del dados["dias"][0]["noite"][0]["teto"]
    (tmp_path / "cronograma.yml").write_text(yaml.safe_dump(dados, allow_unicode=True),
                                             encoding="utf-8")
    with pytest.raises(pl.ErroNoCronograma, match="sobra da rampa"):
        pl.carregar(tmp_path / "cronograma.yml")


def test_o_prefixo_extra_diz_o_tema():
    assert fichas.tema_da_faixa("Extra: Vozes do verbo") == "Vozes do verbo"


# --- o cronograma real, contra a fotografia de antes da R4 -----------------------

@pytest.fixture(scope="module")
def plano_real():
    return pl.carregar(RAIZ / "config" / "cronograma.yml")


#: Campos que a `Faixa` ganhou depois da fotografia (decisao 170; o
#: `proporcao_do_edital`, decisao PMSC-9; o `materia_inteira`, PMSC-44). Nos
#: dias passados eles ficam vazios, e a impressao e tirada sem eles.
CAMPOS_NOVOS = {"treino": False, "anteriores": None, "proporcao_do_edital": False,
                "materia_inteira": False}


def test_os_dias_ate_05_10_estao_identicos(plano_real):
    for dia in plano_real.dias:
        if dia.data > date(2026, 10, 5):
            continue
        faixas = [asdict(f) for b in pl.BLOCOS for f in getattr(dia, b)]
        for f in faixas:
            for campo, vazio in CAMPOS_NOVOS.items():
                assert f.pop(campo) == vazio, (dia.data, f["titulo"], campo)
        bruto = json.dumps(faixas, ensure_ascii=False, sort_keys=True, default=str)
        assert hashlib.sha256(bruto.encode("utf-8")).hexdigest() == \
            ANTES["dias"][dia.data.isoformat()]["impressao"], dia.data


def _portugues_do_p04(dia, faixa) -> bool:
    """As 3 de Portugues que sairam do R+7/R+30 de Direito para uma linha
    propria (P04), de 08/10 em diante: vieram depois da R4."""
    return (dia.data >= date(2026, 10, 8) and faixa.tipo == "revisao"
            and faixa.rotulo in ("R+7", "R+30") and faixa.materia == "Língua Portuguesa")


#: Os sabados leves e o Raciocinio na sexta (decisao 170): estes dias mudaram
#: de proposito, e o desenho novo esta preso no test_composicao (os titulos dos
#: sabados) e no test_simulado_da_semana.
DIAS_DA_170 = {date(2026, 10, 23), date(2026, 10, 24), date(2026, 10, 26), date(2026, 10, 30),
               date(2026, 10, 31), date(2026, 11, 2), date(2026, 11, 6), date(2026, 11, 7)}

#: Os temas que a decisao 170 mudou de dia; os tres ultimos foram para o Ciclo 2.
ESTUDO_DA_170 = {
    "Raciocínio Lógico | Conjuntos e diagramas lógicos": "2026-10-23",
    "Raciocínio Lógico | Argumentação e quantificadores": "2026-10-30",
    "Raciocínio Lógico | Problemas aritméticos e geométricos": "2026-11-06",
    "Língua Portuguesa | Termos integrantes 1: objeto direto e indireto": "2026-10-26",
    "Língua Portuguesa | Redação oficial 1: atributos e tratamento": "2026-11-02",
    "Língua Portuguesa | Termos integrantes 2: complemento nominal e agente da passiva": None,
    "Língua Portuguesa | Redação oficial 2: o padrão ofício": None,
    "Língua Portuguesa | Revisão ativa 3: ortografia, acentuação e redação oficial": None,
}


#: De 19/10 em diante a lei seca saiu da manha, com a pausa logo depois dela
#: (decisao 175). Nesses dias a comparacao deixa de fora o titulo da lei seca
#: e as pausas; os minutos estao presos no test_rotina_sem_anki.
SEM_LEI_SECA = date(2026, 10, 19)


def _sem_lei_seca_nem_pausa(titulos: list[str]) -> list[str]:
    return [t for t in titulos if not t.startswith("Lei seca dirigida") and t != "Pausa"]


def test_nenhum_titulo_nem_data_de_tema_mudou(plano_real):
    for dia in plano_real.dias:
        if dia.data in DIAS_DA_170:
            continue
        titulos = [f.titulo for b in pl.BLOCOS for f in getattr(dia, b)
                   if f.rotulo != "Extra" and not _portugues_do_p04(dia, f)]
        antes = ANTES["dias"][dia.data.isoformat()]["titulos"]
        if dia.data >= SEM_LEI_SECA:
            assert not any(t.startswith("Lei seca dirigida") for t in titulos), dia.data
            titulos, antes = _sem_lei_seca_nem_pausa(titulos), _sem_lei_seca_nem_pausa(antes)
        if dia.data == date(2026, 10, 10):
            # Decisao 134: os diagnosticos passaram a abrir a manha e a noite.
            # Os titulos sao os mesmos; so a ordem mudou.
            assert sorted(titulos) == sorted(antes), dia.data
            continue
        assert titulos == antes, dia.data
    estudo = {f"{t.materia} | {t.tema}": t.estudo().data.isoformat()
              for t in fichas.temas_do_plano(plano_real) if t.estudo()}
    esperado = dict(ANTES["estudo_dos_temas"])
    for tema, dia in ESTUDO_DA_170.items():
        if dia is None:
            esperado.pop(tema)
        else:
            esperado[tema] = dia
    assert estudo == esperado


def test_o_total_de_minutos_de_cada_dia_nao_aumentou(plano_real):
    for dia in plano_real.dias:
        for nivel, antes in ANTES["dias"][dia.data.isoformat()]["minutos"].items():
            montado = pl.montar_dia(plano_real, dia.data,
                                    None if nivel == "None" else int(nivel))
            depois = sum(f.duracao or 0 for f in montado.faixas() if not f.opcional)
            # A divisao do P04 (aprovada em 09/10) arredonda 7 + 3 questoes
            # para 20 + 10 min, onde 10 eram 25: +5 min por linha dividida.
            divididas = sum(1 for f in montado.faixas() if _portugues_do_p04(dia, f))
            assert depois <= antes + 5 * divididas, (dia.data, nivel, antes, depois)


def test_r7_e_r30_apontam_o_tema_estudado_na_origem(plano_real):
    for dia in plano_real.dias:
        for f in dia.faixas():
            if f.tipo != "revisao" or f.rotulo not in ("R+7", "R+30") or not f.origem:
                continue
            if f.materia and plano_real.e_mista(f.materia):
                continue          # o R+7 dos diagnosticos refaz erros, nao um tema
            origem = plano_real.dia(date.fromisoformat(str(f.origem)))
            tema = fichas.chave_do_tema(fichas.tema_da_faixa(f.titulo, f.materia))
            assert any(fichas.chave_do_tema(fichas.tema_da_faixa(g.titulo, g.materia)) == tema
                       for g in origem.faixas()), (dia.data, f.titulo)


def test_a_extra_e_de_tema_da_mesma_materia_estudado_antes(plano_real):
    estudo = {(t.materia, fichas.chave_do_tema(t.tema)): t.estudo().data
              for t in fichas.temas_do_plano(plano_real) if t.estudo()}
    extras = [(dia.data, f) for dia in plano_real.dias for f in dia.faixas()
              if f.rotulo == "Extra"]
    assert extras, "a R4 nao gravou nenhuma faixa Extra"
    for data, f in extras:
        tema = fichas.chave_do_tema(fichas.tema_da_faixa(f.titulo, f.materia))
        assert estudo[(f.materia, tema)] < data, (data, f.titulo)
        assert f.tipo == "revisao" and not pl.consulta_por_padrao(f)


def test_a_faixa_redistribuida_tem_o_botao_do_resumo(banco_temporario, monkeypatch):
    """20/10: a Extra de manha (Art. 5º, I a XVI) abre o resumo do tema dela."""
    from radar.servico import cronograma as diario
    from radar.servico import fichas as servico_fichas
    from radar.web.app import app

    monkeypatch.setattr(diario, "hoje_local", lambda: date(2026, 10, 20))
    servico_fichas.gravar([fichas.FichaEscrita(
        tema="Art. 5º, caput e incisos I a XVI", materia="Direito Constitucional",
        modelo="m", criado_em="x")])
    # Desde a PRF-98 (O-12) o botao abre a pagina do resumo da faixa.
    from tests.test_resumo import paginas_do_resumo

    html, resumo = paginas_do_resumo(TestClient(app), "2026-10-20")
    assert "Extra: Art. 5º, caput e incisos I a XVI" in html
    assert re.search(r'href="/hoje/resumo\?[^"]*#resumo-art-5o-caput-e-incisos-i-a-xvi"', html)
    assert 'id="resumo-art-5o-caput-e-incisos-i-a-xvi"' in resumo
