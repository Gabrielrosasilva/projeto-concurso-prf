"""A anotacao que grava sozinha e volta com o tema (PRF-122).

O que estes testes seguram: a anotacao do dia grava sem a meta, e escolher a
meta depois nao a apaga; o texto do "como foi" da faixa grava sozinho sem
mexer nos chutes, no "entendi" e nos motivos; nota nenhuma se apaga quando o
cronograma troca a faixa de lugar; o que eu escrevi de um tema volta quando o
tema volta (a nota da faixa na frente, a anotacao do dia nas anteriores); as
rotas respondem o "salvo" e a recusa; a anotacao do dia vai e volta no
backup; e o passo 18 copia a anotacao antiga do registro sem apagar nada.
Datas fixas e o cronograma de teste, como os vizinhos.
"""
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from radar import acervo, cronograma, db, fichas, migracoes
from radar.db import sessao
from radar.models import EstadoDoDia, RegistroDoDia
from radar.servico import cronograma as diario
from radar.servico import notas_da_faixa
from tests.test_fiz_no_radar import DEPOIS, SEG, _primeira_faixa_de_questoes
from tests.test_notas_da_faixa import em_30_09, plano  # noqa: F401 - fixtures


def _anotar(plano, bloco, indice, titulo, **campos):
    return notas_da_faixa.anotar(SEG, bloco, indice, titulo, plano=plano, hoje=DEPOIS,
                                 **campos)


def _texto(plano, bloco, indice, titulo, texto, quando=SEG):
    return notas_da_faixa.gravar_texto(quando, bloco, indice, titulo, texto,
                                       plano=plano, hoje=DEPOIS)


def _chave(faixa) -> str:
    return fichas.chave_do_tema(fichas.tema_da_faixa(faixa.titulo, faixa.materia))


def _tema_que_volta(plano):
    """Uma faixa de 28/09 cujo tema volta em outro dia do plano, e onde volta:
    (bloco, indice, faixa) de 28/09 e (data, bloco, indice, faixa) da volta."""
    dia = plano.dia(SEG)
    de_28 = [(b, i, f) for b in cronograma.TODOS_OS_BLOCOS
             for i, f in enumerate(getattr(dia, b))
             if f.tipo != "pausa" and f.materia and not f.desligada]
    quando = plano.inicio
    while quando <= plano.fim:
        outro = plano.dia(quando) if quando != SEG else None
        for b2 in cronograma.TODOS_OS_BLOCOS if outro else []:
            for i2, f2 in enumerate(getattr(outro, b2)):
                if f2.tipo == "pausa" or not f2.materia:
                    continue
                for b, i, f in de_28:
                    if _chave(f) == _chave(f2):
                        return (b, i, f), (quando, b2, i2, f2)
        quando += timedelta(days=1)
    raise AssertionError("nenhum tema de 28/09 volta em outro dia do plano de teste")


# --- a anotacao do dia ----------------------------------------------------------

def test_a_anotacao_do_dia_grava_sem_a_meta(banco_temporario, plano):
    diario.anotar_o_dia(SEG, "  dormi mal, rendeu pouco  ", plano=plano, hoje=DEPOIS)

    assert diario.estado_do_dia(SEG).anotacao_do_dia == "dormi mal, rendeu pouco"
    # Nenhum registro do dia nasceu: a meta continua sem escolha.
    assert diario.registros(SEG, SEG) == {}


def test_escolher_a_meta_depois_nao_apaga_a_anotacao(banco_temporario, plano):
    diario.anotar_o_dia(SEG, "escrito antes da meta", plano=plano, hoje=DEPOIS)
    diario.registrar(SEG, "ideal", plano=plano, hoje=DEPOIS)
    diario.registrar(SEG, "reduzida", plano=plano, hoje=DEPOIS)

    assert diario.estado_do_dia(SEG).anotacao_do_dia == "escrito antes da meta"


def test_a_meta_sem_anotacao_nao_apaga_a_anotacao_antiga_do_registro(banco_temporario, plano):
    """A anotacao de antes da PRF-122 mora no registro; trocar a meta pela
    tela (que nao manda mais a anotacao) nao pode apaga-la."""
    diario.registrar(SEG, "ideal", "a de antes", plano=plano, hoje=DEPOIS)
    diario.registrar(SEG, "minima", plano=plano, hoje=DEPOIS)

    assert diario.registros(SEG, SEG)[SEG].anotacao == "a de antes"


def test_a_anotacao_do_dia_vazia_sai_e_o_futuro_e_recusado(banco_temporario, plano):
    diario.anotar_o_dia(SEG, "algo", plano=plano, hoje=DEPOIS)
    assert diario.anotar_o_dia(SEG, "   ", plano=plano, hoje=DEPOIS) is None
    assert diario.estado_do_dia(SEG).anotacao_do_dia is None

    with pytest.raises(diario.RegistroInvalido, match="ainda não chegou"):
        diario.anotar_o_dia(SEG, "x", plano=plano, hoje=date(2026, 9, 27))
    with pytest.raises(diario.RegistroInvalido, match="2000"):
        diario.anotar_o_dia(SEG, "a" * 2001, plano=plano, hoje=DEPOIS)


def test_a_anotacao_do_dia_vai_e_volta_no_backup(banco_temporario, plano, tmp_path):
    diario.anotar_o_dia(SEG, "vai e volta", plano=plano, hoje=DEPOIS)
    arquivo = tmp_path / "estado_do_dia.json"
    acervo.exportar_estados(arquivo)
    with sessao() as s:
        s.query(EstadoDoDia).delete()

    acervo.importar_estados(arquivo)

    assert diario.estado_do_dia(SEG).anotacao_do_dia == "vai e volta"


# --- o texto da faixa que grava sozinho ----------------------------------------------

def test_o_texto_grava_sozinho_sem_mexer_no_resto(banco_temporario, plano):
    bloco, indice, faixa = _primeira_faixa_de_questoes(plano)
    _anotar(plano, bloco, indice, faixa.titulo, chutes="3", entendi="nao", nota="v1",
            motivos={"confundi": "1"})

    nota = _texto(plano, bloco, indice, faixa.titulo, "v2, escrito durante o estudo")

    assert (nota.chutes, nota.entendi, nota.motivos, nota.nota) == (
        3, "nao", {"confundi": 1}, "v2, escrito durante o estudo")
    (relida,) = notas_da_faixa.do_dia(diario.estado_do_dia(SEG)).values()
    assert relida.nota == "v2, escrito durante o estudo"


def test_o_texto_sozinho_cria_a_nota_e_o_vazio_a_tira(banco_temporario, plano):
    bloco, indice, faixa = _primeira_faixa_de_questoes(plano)

    nota = _texto(plano, bloco, indice, faixa.titulo, "só o texto")
    assert nota is not None and nota.chutes is None and nota.entendi is None

    assert _texto(plano, bloco, indice, faixa.titulo, "  ") is None
    assert notas_da_faixa.do_dia(diario.estado_do_dia(SEG)) == {}


def test_esvaziar_o_texto_nao_tira_a_nota_que_tem_numero(banco_temporario, plano):
    bloco, indice, faixa = _primeira_faixa_de_questoes(plano)
    _anotar(plano, bloco, indice, faixa.titulo, chutes="0", nota="texto")

    nota = _texto(plano, bloco, indice, faixa.titulo, "")

    assert nota is not None and (nota.chutes, nota.nota) == (0, "")


def test_o_texto_sozinho_tem_a_mesma_recusa_do_check(banco_temporario, plano):
    bloco, indice, faixa = _primeira_faixa_de_questoes(plano)
    with pytest.raises(diario.RegistroInvalido, match="mudou"):
        _texto(plano, bloco, indice, "outro titulo", "x")
    with pytest.raises(diario.RegistroInvalido, match="ainda não chegou"):
        notas_da_faixa.gravar_texto(SEG, bloco, indice, faixa.titulo, "x",
                                    plano=plano, hoje=date(2026, 9, 27))


def test_a_nota_de_outro_titulo_na_mesma_posicao_nao_se_apaga(banco_temporario, plano):
    """O cronograma.yml trocou a faixa daquela posicao: a nota antiga fica,
    com o titulo dela, e a nova grava ao lado."""
    bloco, indice, faixa = _primeira_faixa_de_questoes(plano)
    with sessao() as s:
        s.add(EstadoDoDia(data=SEG, faixas_feitas=[], notas_das_faixas=[{
            "bloco": bloco, "indice": indice, "titulo": "Fixação: tema que saiu",
            "materia": faixa.materia, "chutes": None, "entendi": None,
            "nota": "anotação antiga"}]))

    _anotar(plano, bloco, indice, faixa.titulo, nota="a nova")
    _texto(plano, bloco, indice, faixa.titulo, "a nova, editada")

    textos = sorted(n.nota for n in notas_da_faixa.do_dia(diario.estado_do_dia(SEG)).values())
    assert textos == ["a nova, editada", "anotação antiga"]


# --- o que volta com o tema ---------------------------------------------------------

def test_a_nota_volta_quando_o_tema_volta(banco_temporario, plano):
    (b, i, f), (quando, b2, i2, f2) = _tema_que_volta(plano)
    _anotar(plano, b, i, f.titulo, entendi="mais_ou_menos", nota="acertei por sorte")

    dia = cronograma.montar_dia(plano, quando)
    tela_blocos = [type("B", (), {"chave": c, "faixas": getattr(dia, c)})
                   for c in cronograma.TODOS_OS_BLOCOS]
    achados = notas_da_faixa.historico_das_faixas(
        tela_blocos, quando, notas_da_faixa.historicos(plano))

    ultima = achados[(b2, i2)].ultima
    assert (ultima.data, ultima.texto, ultima.entendi_texto) == (
        SEG, "acertei por sorte", "Mais ou menos")
    # Na propria faixa de 28/09, a nota dela nao aparece como "ultima vez".
    assert notas_da_faixa.do_tema_com_o_dia(
        f.titulo, notas_da_faixa.historicos(plano), sem=(SEG, b, i)) is None


def test_a_nota_da_faixa_vem_na_frente_da_anotacao_do_dia(banco_temporario, plano):
    (b, i, f), _volta = _tema_que_volta(plano)
    tema = fichas.tema_da_faixa(f.titulo, f.materia)
    _anotar(plano, b, i, f.titulo, nota="da faixa")
    do_dia = f"{tema.upper()}: rendeu pouco"
    diario.anotar_o_dia(SEG, do_dia, plano=plano, hoje=DEPOIS)

    historico = notas_da_faixa.do_tema_com_o_dia(f.titulo, notas_da_faixa.historicos(plano))

    assert historico.ultima.texto == "da faixa" and not historico.ultima.do_dia
    assert [(a.texto, a.do_dia) for a in historico.anteriores] == [(do_dia, True)]


def test_a_anotacao_do_dia_volta_so_com_o_tema_que_ela_cita(banco_temporario, plano):
    """Citando o tema (sem caixa nem acento), ela volta com ele; sem citar
    tema nenhum, fica no dia - e nao aparece em todo tema daquele dia."""
    (b, i, f), _volta = _tema_que_volta(plano)
    tema = fichas.tema_da_faixa(f.titulo, f.materia)
    diario.anotar_o_dia(SEG, f"Não tem questão de {fichas.chave_do_tema(tema)}",
                        plano=plano, hoje=DEPOIS)
    todos = notas_da_faixa.historicos(plano)

    historico = notas_da_faixa.do_tema_com_o_dia(f.titulo, todos)
    assert historico.ultima.do_dia and historico.ultima.titulo == notas_da_faixa.ROTULO_DO_DIA
    assert list(todos) == [_chave(f)]

    diario.anotar_o_dia(SEG, "dormi mal, rendeu pouco", plano=plano, hoje=DEPOIS)
    assert notas_da_faixa.historicos(plano) == {}


def test_o_nome_curto_do_tema_tambem_cita():
    chave = fichas.chave_do_tema("CTB, Capítulo III-A - Da condução de veículos (arts. 67-A a 67-E)")
    assert notas_da_faixa._cita(fichas.chave_do_tema("No CTB, Capítulo III-A acertei por sorte"),
                                chave)
    # Curto demais para valer sozinho: "CTB" nao cita o capitulo.
    assert not notas_da_faixa._cita("o ctb foi bem", fichas.chave_do_tema("CTB - parte geral"))


def test_a_mais_recente_primeiro_e_as_anteriores_todas(banco_temporario, plano):
    (b, i, f), (quando, b2, i2, f2) = _tema_que_volta(plano)
    if quando < SEG:
        pytest.skip("o tema volta antes de 28/09 no plano de teste")
    _anotar(plano, b, i, f.titulo, nota="primeira vez")
    notas_da_faixa.anotar(quando, b2, i2, f2.titulo, nota="segunda vez", plano=plano,
                          hoje=quando)

    historico = notas_da_faixa.do_tema_com_o_dia(f.titulo, notas_da_faixa.historicos(plano))

    assert [a.texto for a in historico.anotacoes] == ["segunda vez", "primeira vez"]
    assert historico.ultima.texto == "segunda vez"
    assert [a.texto for a in historico.anteriores] == ["primeira vez"]


# --- as telas -----------------------------------------------------------------------

def test_as_rotas_que_gravam_sozinhas_respondem_o_salvo(em_30_09, plano):
    cliente = em_30_09
    bloco, indice, faixa = _primeira_faixa_de_questoes(plano)

    r1 = cliente.post("/hoje/faixa/nota/texto", data={
        "data": SEG.isoformat(), "bloco": bloco, "indice": str(indice),
        "titulo": faixa.titulo, "nota": "escrevendo"})
    # Em multipart, como o FormData do grava_sozinho.js manda (o `files`
    # vazio forca o formato).
    r2 = cliente.post("/hoje/anotacao-do-dia", data={
        "data": SEG.isoformat(), "anotacao": "o dia"}, files={"vazio": ("v.txt", b"")})

    assert r1.status_code == 200 and r1.json()["ok"] and r1.json()["salvo_as"] == "12:00"
    assert r2.status_code == 200 and r2.json()["ok"]
    texto = cliente.get("/hoje?data=2026-09-28").text
    assert "escrevendo" in texto and "o dia" in texto
    assert 'data-grava-em="/hoje/faixa/nota/texto"' in texto
    assert 'data-grava-em="/hoje/anotacao-do-dia"' in texto


def test_a_recusa_volta_em_json_com_o_motivo(em_30_09, plano):
    bloco, indice, faixa = _primeira_faixa_de_questoes(plano)
    r1 = em_30_09.post("/hoje/faixa/nota/texto", data={
        "data": SEG.isoformat(), "bloco": bloco, "indice": str(indice),
        "titulo": "outro titulo", "nota": "x"})
    r2 = em_30_09.post("/hoje/anotacao-do-dia", data={"data": "2026-10-01", "anotacao": "x"})
    r3 = em_30_09.post("/hoje/anotacao-do-dia", data={"data": "ontem", "anotacao": "x"})

    assert r1.status_code == 400 and "mudou" in r1.json()["erro"]
    assert r2.status_code == 400 and "ainda não chegou" in r2.json()["erro"]
    assert r3.status_code == 400 and "Data inválida" in r3.json()["erro"]


def test_a_hoje_mostra_a_ultima_vez_na_faixa_do_tema_que_volta(em_30_09, plano):
    (b, i, f), (quando, b2, i2, f2) = _tema_que_volta(plano)
    _anotar(plano, b, i, f.titulo, nota="ação penal: acertei por sorte")

    texto = em_30_09.get(f"/hoje?data={quando.isoformat()}").text

    assert "📝 Última vez (28/09):" in texto
    assert "ação penal: acertei por sorte" in texto


# --- o passo 18 -----------------------------------------------------------------------

def test_o_passo_18_copia_a_anotacao_do_registro_sem_apagar(banco_temporario):
    ter, qua = date(2026, 9, 29), date(2026, 9, 30)
    with sessao() as s:
        s.add(RegistroDoDia(data=SEG, meta="ideal", anotacao="sem estado ainda"))
        s.add(RegistroDoDia(data=ter, meta="reduzida", anotacao="já tinha estado"))
        s.add(RegistroDoDia(data=qua, meta="minima", anotacao="não sobrescreve"))
        s.add(EstadoDoDia(data=ter, faixas_feitas=[{"bloco": "manha", "indice": 0}]))
        s.add(EstadoDoDia(data=qua, faixas_feitas=[], anotacao_do_dia="a nova fica"))
    with db.get_engine().begin() as conexao:
        conexao.execute(text("UPDATE versao_do_banco SET versao = 17"))

    relatorio = migracoes.migrar()

    assert (relatorio.de, relatorio.para) == (17, migracoes.VERSAO_ATUAL)
    assert not relatorio.perdidas
    assert diario.estado_do_dia(SEG).anotacao_do_dia == "sem estado ainda"
    assert diario.estado_do_dia(ter).anotacao_do_dia == "já tinha estado"
    assert diario.estado_do_dia(ter).faixas_feitas == [{"bloco": "manha", "indice": 0}]
    assert diario.estado_do_dia(qua).anotacao_do_dia == "a nova fica"
    # O original fica onde estava.
    registros = diario.registros(SEG, qua)
    assert [registros[d].anotacao for d in (SEG, ter, qua)] == [
        "sem estado ainda", "já tinha estado", "não sobrescreve"]
