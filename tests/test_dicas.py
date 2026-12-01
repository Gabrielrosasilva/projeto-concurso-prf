"""O sorteio guardado das rodadas que medem e a dica da frase escondida (PRF-102).

O que estes testes seguram:
  - a faixa que mede sorteia uma vez e guarda a lista; a reserva usa a lista
    guardada (ela nao muda com o treino), a rodada comeca por ela, e o
    sorteio novo nao pega questao guardada para outra faixa que mede;
  - a dica boa passa; a que conta a questao (codigo, "o item trocou", "a
    questao", "gabarito"), preve a banca, nao tem fonte, e longa demais ou
    cita artigo que a ficha nao cita e recusada; a contagem de itens e o
    "item 7" do MBFT passam;
  - a dica vai para a frase certa (pelo texto), e a tela a mostra no lugar da
    frase so enquanto a questao estiver guardada; sem dica, fica o 🔒;
  - o pedido leva so as frases sem dica que citam questao guardada; a
    importacao grava na ficha e recusa a frase que mudou.

Os dias sao fixos (o plano de teste da raiz e o 05/12 da PRF); nada depende
de hoje.
"""
import copy
import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select

from radar import artigos, fichas
from radar.db import sessao
from radar.models import QuestaoDeProva, RespostaDeSimulado
from radar.servico import composicao
from radar.servico import cronograma as servico_cronograma
from radar.servico import fichas as servico_fichas
from radar.servico import manual
from radar.web.app import templates
from tests.test_composicao import (PORTUGUES, _faixa, acervo)  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures"
RESUMO = json.loads((FIXTURES / "resumo_enxuto.json").read_text(encoding="utf-8"))
TRADUCAO = json.loads((FIXTURES / "traducao_exemplo.json").read_text(encoding="utf-8"))
PENAL, TEMA = RESUMO["materia"], RESUMO["tema"]
ANTES = date(2026, 10, 6)
DIAGNOSTICO = date(2026, 12, 5)
GUARDADA = {"2019-q55": DIAGNOSTICO}


# --- o sorteio guardado -----------------------------------------------------------

def _chaves_de(numeros: list[int]) -> list[str]:
    from radar.servico.classificacoes import chave_de

    with sessao() as s:
        return [chave_de(q) for q in s.scalars(
            select(QuestaoDeProva).where(QuestaoDeProva.numero.in_(numeros))
            .order_by(QuestaoDeProva.numero))]


def _gravar_sorteios(sorteios: list[dict]) -> None:
    composicao.caminho_do_sorteio().write_text(
        json.dumps({"sorteios": sorteios}, ensure_ascii=False), encoding="utf-8")


def _faixa_do_plano(dia: date, tipo: str) -> dict:
    """A identidade da faixa que mede do plano de teste, como a tela a mostra."""
    tela = servico_cronograma.tela_do_dia(dia)
    for bloco in tela.blocos:
        for indice, faixa in enumerate(bloco.faixas):
            if composicao.mede(faixa) and faixa.tipo == tipo:
                return composicao.identidade_da_faixa(dia, bloco.chave, indice, faixa)
    raise AssertionError(f"sem faixa {tipo} em {dia}")


def test_a_faixa_que_mede_sorteia_uma_vez_e_guarda(acervo):
    reserva = composicao.reserva_das_que_medem(ANTES)
    sorteios = composicao.sorteios_guardados()
    assert sorteios and all(s["chaves"] and s["sorteado_em"] for s in sorteios)
    assert {c for s in sorteios for c in s["chaves"]} == reserva.chaves
    # Duas faixas que medem nunca guardam a mesma questao.
    todas = [c for s in sorteios for c in s["chaves"]]
    assert len(todas) == len(set(todas))


def test_a_reserva_usa_o_sorteio_guardado_e_nao_sorteia_de_novo(acervo):
    """A lista guardada manda: sem isto, a reserva mudava a cada treino. As
    que eu tiro do sorteio do diagnostico ficam livres - e o fechamento, que
    nao tinha sorteado nada (Portugues inteiro estava no diagnostico), pode
    pega-las agora."""
    composicao.reserva_das_que_medem(ANTES)
    sorteios = composicao.sorteios_guardados()
    portugues = next(s for s in sorteios if s["faixa"]["titulo"] == "Diagnóstico de Português")
    (uma, *resto) = portugues["chaves"]
    portugues["chaves"] = [uma]
    _gravar_sorteios(sorteios)

    reserva = composicao.reserva_das_que_medem(ANTES)

    assert reserva.dias_das([uma]) == [date(2026, 10, 10)]
    assert date(2026, 10, 10) not in reserva.dias_das(resto)
    guardado = next(s for s in composicao.sorteios_guardados()
                    if s["faixa"]["titulo"] == "Diagnóstico de Português")
    assert guardado["chaves"] == [uma]


def test_o_sorteio_novo_nao_pega_a_guardada_para_outra_faixa_que_mede(acervo):
    """O fechamento guardou a 8: o diagnostico de Portugues, que levaria todas
    (pede 20 e Portugues tem 7), sorteia sem ela."""
    (oito,) = _chaves_de([8])
    _gravar_sorteios([{"faixa": _faixa_do_plano(date(2026, 11, 7), "simulado"),
                       "sorteado_em": "2026-10-01", "chaves": [oito]}])

    composicao.reserva_das_que_medem(ANTES)

    diagnostico = _faixa_do_plano(date(2026, 10, 10), "diagnostico")
    portugues = next(s for s in composicao.sorteios_guardados()
                     if s["faixa"]["titulo"] == "Diagnóstico de Português")
    assert diagnostico["data"] == "2026-10-10"
    assert portugues["chaves"] and oito not in portugues["chaves"]


def test_a_rodada_comeca_pelo_sorteio_guardado(acervo):
    """Uma questao so: sem o sorteio, a do alvo viria antes da 8, que e do
    complementar. Com a 8 guardada, a rodada e a 8."""
    (oito,) = _chaves_de([8])
    faixa = _faixa(questoes=1)
    _gravar_sorteios([{"faixa": composicao.identidade_da_faixa(date(2026, 10, 3), "noite",
                                                              0, faixa),
                       "sorteado_em": "2026-10-01", "chaves": [oito]}])

    rodada = composicao.criar_rodada(date(2026, 10, 3), "noite", 0, faixa)

    with sessao() as s:
        ids = list(s.scalars(select(RespostaDeSimulado.questao_id)
                             .where(RespostaDeSimulado.simulado_id == rodada.id)))
        assert [s.get(QuestaoDeProva, i).numero for i in ids] == [8]


def test_o_sorteio_estragado_vira_lista_vazia(banco_temporario):
    composicao.caminho_do_sorteio().write_text("{cortado", encoding="utf-8")
    assert composicao.sorteios_guardados() == []


def test_a_releitura_leva_a_chave_do_sorteio_guardado(banco_temporario):
    # PRF-111: relida com o leitor consertado, a questao muda de chave; sem
    # isto, ela sumia da lista guardada do fechamento.
    faixa = {"data": "2027-03-20", "bloco": "manha", "indice": 0, "titulo": "Fechamento"}
    composicao.caminho_do_sorteio().write_text(json.dumps({"sorteios": [
        {"faixa": faixa, "sorteado_em": "2026-11-30", "chaves": ["velha", "outra", "dupla"]}]}),
        encoding="utf-8")
    trocadas = composicao.rechavear_sorteios({"velha": {"nova"}, "dupla": {"x", "y"}})
    assert trocadas == 1
    # Com duas chaves novas nao se sabe qual: fica a antiga, como na explicacao.
    assert composicao.sorteios_guardados()[0]["chaves"] == ["nova", "outra", "dupla"]
    assert composicao.sorteios_guardados()[0]["faixa"] == faixa
    assert composicao.rechavear_sorteios({}) == 0


# --- a dica: a conferencia --------------------------------------------------------

DO_RESUMO = [artigos.Faixa("CP", (14, ""), (21, ""))]
BOA = {"texto": "Tentativa: a pena do consumado cai de um a dois terços.",
       "fontes": ["CP, art. 14, parágrafo único"]}


def _conferir(**mudar):
    bruta = {**BOA, **mudar}
    return fichas.conferir_dica(bruta, materia=PENAL, artigos_da_ficha=DO_RESUMO,
                                lista_de_palavroes=("porra",))


def test_a_dica_boa_passa():
    assert _conferir() == BOA


@pytest.mark.parametrize("texto", [
    "Comece pelo art. 14: foram 4 dos 8 itens das provas da PRF.",
    "Comece pelo item 7 da Parte Geral, a autuação.",
])
def test_a_contagem_de_itens_e_o_item_do_mbft_passam(texto):
    assert _conferir(texto=texto)["texto"] == texto


@pytest.mark.parametrize("mudar, motivo", [
    ({"texto": "Na 2019-q55 a pena cai de um a dois terços."}, "código da questão"),
    ({"fontes": ["CP, art. 14", "2019-q55 (gabarito E)"]}, "código da questão"),
    ({"texto": "O item trocou a fração: a pena cai de um a dois terços."}, "conta a questão"),
    ({"texto": "Os itens trocaram a fração da pena da tentativa."}, "conta a questão"),
    ({"texto": "A questão pediu a fração: um a dois terços."}, "conta a questão"),
    ({"texto": "O gabarito era a fração de um a dois terços."}, "conta a questão"),
    ({"texto": "A banca costuma trocar a fração da tentativa."}, "previsão"),
    ({"texto": "Que porra de fração: um a dois terços."}, "palavrão"),
    ({"fontes": []}, "sem fonte"),
    ({"texto": "curto"}, "sem texto"),
    ({"texto": "Tentativa: um a dois terços. " * 20}, "lembrete"),
    ({"fontes": ["CP, art. 33"]}, "artigo que a ficha não cita"),
])
def test_a_dica_que_conta_a_questao_ou_inventa_e_recusada(mudar, motivo):
    with pytest.raises(fichas.FichaRecusada, match=motivo):
        _conferir(**mudar)


def test_fora_da_materia_de_lei_a_fonte_pode_ser_a_regra():
    dica = fichas.conferir_dica({"texto": "Crase: a + a antes de palavra feminina.",
                                 "fontes": ["regra da crase"]},
                                materia="Língua Portuguesa", artigos_da_ficha=[])
    assert dica["fontes"] == ["regra da crase"]


# --- a dica: a tela ---------------------------------------------------------------

PEGADINHA = next(f for f in RESUMO["partes"]["pegadinhas"]
                 if f["texto"].startswith("Tentativa 'diminuída"))
LINHA = {**TRADUCAO["nao_confunda"][0],
         "fontes": TRADUCAO["nao_confunda"][0]["fontes"] + ["2019-q55"]}


def _dicas():
    return [{"original": fichas.texto_de_referencia(PEGADINHA), **BOA,
             "modelo": "m", "criado_em": "x"},
            {"original": fichas.texto_de_referencia(LINHA),
             "texto": "Começou e foi impedido é tentativa: pena menos um a dois terços.",
             "fontes": ["CP, art. 14"], "modelo": "m", "criado_em": "x"}]


def _enxuto():
    traducao = {"itens": TRADUCAO["itens"], "nao_confunda": [LINHA]}
    return fichas.resumo_enxuto(RESUMO["partes"], PENAL, traducao, [], _dicas())


def test_a_dica_vai_para_a_frase_e_a_linha_certas():
    enxuto = _enxuto()
    todas = enxuto.derruba + enxuto.outras_pegadinhas
    com_dica = [f for f in todas if f.dica]
    assert [f.texto for f in com_dica] == [PEGADINHA["texto"]]
    assert com_dica[0].dica.texto == BOA["texto"]
    assert enxuto.nao_confunda[0].dica.fontes == ["CP, art. 14"]


def test_a_tela_mostra_a_dica_so_enquanto_a_questao_esta_guardada():
    macros = templates.env.get_template("_resumo.html").module
    frase = next(f for f in _enxuto().derruba + _enxuto().outras_pegadinhas if f.dica)

    guardada = str(macros.frase(frase, set(), GUARDADA))
    livre = str(macros.frase(frase, set(), {}))

    assert BOA["texto"] in guardada and "dica sem a questão guardada" in guardada
    assert "05/12" in guardada and "2019-q55" not in guardada
    assert "metade" not in guardada              # o que a frase original contava
    assert "metade" in livre and "dica sem a questão" not in livre


def test_sem_dica_a_frase_guardada_continua_escondida():
    macros = templates.env.get_template("_resumo.html").module
    sem = fichas.resumo_enxuto(RESUMO["partes"], PENAL, None, [])
    frase = next(f for f in sem.derruba + sem.outras_pegadinhas
                 if f.texto == PEGADINHA["texto"])
    assert "Frase escondida" in str(macros.frase(frase, set(), GUARDADA))


def test_a_linha_do_nao_confunda_mostra_a_dica_inteira():
    macros = templates.env.get_template("_resumo.html").module
    html = str(macros.corpo(_enxuto(), set(), "r", GUARDADA))
    tabela = html[html.index("ds-resumo__confunda"):html.index("</table>")]
    assert "foi impedido é tentativa" in tabela and "Frase escondida" not in tabela
    # As outras frases da guardada, sem dica, seguem escondidas.
    assert "Frase escondida" in html


# --- o pedido e a importacao ------------------------------------------------------

def _ficha():
    escrita = fichas.FichaEscrita(
        tema=TEMA, materia=PENAL, modelo="Claude Code, de teste",
        ler_exatamente="CP, arts. 14 a 21, no texto oficial.",
        criado_em="2026-10-02T12:00:00+00:00",
        resumo={"partes": copy.deepcopy(RESUMO["partes"]), "modelo": "m",
                "criado_em": "2026-10-05T12:00:00+00:00", "conferido_em": None},
        traducao={"itens": TRADUCAO["itens"], "nao_confunda": [LINHA], "modelo": "m",
                  "criado_em": "x", "conferido_em": None})
    servico_fichas.gravar([escrita])
    return escrita


def test_o_pedido_leva_so_as_frases_que_citam_a_guardada(banco_temporario, monkeypatch):
    monkeypatch.setattr(servico_fichas, "codigos_reservados", lambda data=None: GUARDADA)
    _ficha()

    lote = manual.pedido_de_dicas(DIAGNOSTICO)

    (p,) = lote["pedidos"]
    assert lote["tipo"] == "dicas" and p["ficha"] == fichas.id_do_tema(TEMA)
    # Como a banca cobra (1), pegadinhas (3), o "na prova" do art. 14 e a linha.
    assert len(p["frases"]) == 6
    assert all("2019-q55" in fichas.texto_inteiro({"texto": f["original"],
                                                     "fontes": f["fontes"]})
               for f in p["frases"])
    assert "AS FRASES ESCONDIDAS" in p["pedido"] and "O QUE O RESUMO JA DIZ" in p["pedido"]
    assert "NUNCA conta a questao" in p["instrucao"]


def test_a_importacao_grava_e_o_pedido_seguinte_nao_repete(banco_temporario, monkeypatch):
    monkeypatch.setattr(servico_fichas, "codigos_reservados", lambda data=None: GUARDADA)
    _ficha()
    lote = manual.pedido_de_dicas(DIAGNOSTICO)
    (p,) = lote["pedidos"]
    da_pegadinha = next(f["id"] for f in p["frases"] if f["original"] == PEGADINHA["texto"])
    respostas = [{"id": p["id"], "dicas": [
        {"frase": da_pegadinha, **BOA},
        {"frase": "f99", **BOA},
        {"frase": p["frases"][0]["id"], "texto": "O item trocou a fração da pena.",
         "fontes": ["CP, art. 14"]}]}]

    resultado = servico_fichas.importar_dicas(lote["pedidos"], respostas, "Claude de teste")

    assert resultado["gravadas"] == 1
    assert len(resultado["recusas"]) == 2
    (escrita,) = servico_fichas.carregar()
    assert escrita.dicas[0]["original"] == PEGADINHA["texto"]
    assert escrita.dicas[0]["modelo"] == "Claude de teste"
    # A frase com dica sai do pedido seguinte.
    (de_novo,) = manual.pedido_de_dicas(DIAGNOSTICO)["pedidos"]
    assert len(de_novo["frases"]) == 5


def test_a_frase_que_mudou_desde_o_pedido_e_recusada(banco_temporario, monkeypatch):
    monkeypatch.setattr(servico_fichas, "codigos_reservados", lambda data=None: GUARDADA)
    escrita = _ficha()
    lote = manual.pedido_de_dicas(DIAGNOSTICO)
    (p,) = lote["pedidos"]
    da_pegadinha = next(f["id"] for f in p["frases"] if f["original"] == PEGADINHA["texto"])
    for frase in escrita.resumo["partes"]["pegadinhas"]:
        if frase["texto"] == PEGADINHA["texto"]:
            frase["texto"] = "Tentativa: a pena cai de um a dois terços, nunca pela metade."
    servico_fichas.gravar([escrita])

    resultado = servico_fichas.importar_dicas(
        lote["pedidos"], [{"id": p["id"], "dicas": [{"frase": da_pegadinha, **BOA}]}], "m")

    assert resultado["gravadas"] == 0
    assert "mudou desde o pedido" in resultado["recusas"][0]
