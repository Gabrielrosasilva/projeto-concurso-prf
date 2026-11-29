"""A aba Acompanhando, e o aviso de mudanca no que eu sigo.

O pedido da etapa 8: "um bloco por favorito, com a linha do tempo dos eventos
(data e link), a proxima acao e a contagem de dias. O Telegram avisa so as
mudancas importantes de favorito: edital, retificacao, inscricao abre ou
fecha, prova marcada. Nenhum filtro esconde favorito."

Nada aqui vai a internet: o envio do Telegram e substituido por uma funcao
falsa que so guarda o que teria sido mandado.
"""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from radar import acompanhando, servico
from radar import eventos as linha_do_tempo
from radar.db import sessao
from radar.models import Concurso, Evento, agora
from radar.util import formatar_data
from radar.web.app import app


def dias(n: int):
    return agora() + timedelta(days=n)


def _concurso(url: str, **mudancas) -> Concurso:
    base = dict(
        url=url,
        fonte="teste",
        titulo="Concurso Prefeitura de Palhoca (SC) para Guarda Municipal",
        uf="SC",
        municipio="Palhoca",
        tipo="concurso",
        relevancia="nucleo",
        situacao="edital_publicado",
    )
    base.update(mudancas)
    return Concurso(**base)


def _semear(*concursos) -> list[int]:
    with sessao() as s:
        for c in concursos:
            s.add(c)
    with sessao() as s:
        return [c.id for c in s.scalars(select(Concurso).order_by(Concurso.id))]


def _evento(url: str, tipo: str, descricao: str, link=None, data=None):
    with sessao() as s:
        linha_do_tempo.registrar(s, url, tipo, descricao, link, data)


@pytest.fixture
def cliente(banco_temporario):
    return TestClient(app)


def test_prazo_correndo_manda_inscrever():
    acao = acompanhando.proxima_acao(
        _concurso("https://a.test/1", situacao="inscricoes_abertas"), dias=5
    )
    assert "Inscrever-se" in acao.texto
    assert "5 dia" in acao.texto
    assert acao.urgente


def test_prazo_folgado_nao_e_urgente():
    acao = acompanhando.proxima_acao(
        _concurso("https://a.test/1", situacao="inscricoes_abertas"), dias=40
    )
    assert not acao.urgente


def test_ultimo_dia_grita():
    acao = acompanhando.proxima_acao(
        _concurso("https://a.test/1", situacao="inscricoes_abertas"), dias=0
    )
    assert "HOJE" in acao.texto
    assert acao.urgente


def test_aberta_sem_data_limite_manda_conferir_na_fonte():
    """Situacao diz aberta, mas eu nao sei ate quando: isso e urgente, e a
    tela nao pode inventar uma data para preencher o espaco."""
    acao = acompanhando.proxima_acao(
        _concurso("https://a.test/1", situacao="inscricoes_abertas"), dias=None
    )
    assert acao.urgente
    assert "não sei" in acao.texto


def test_registro_que_se_contradiz_manda_conferir():
    """Diz aberta e a data ja venceu: quem manda e a data, e eu quero saber
    que o registro esta velho em vez de ver "faltam -3 dias"."""
    acao = acompanhando.proxima_acao(
        _concurso("https://a.test/1", situacao="inscricoes_abertas"), dias=-3
    )
    assert "Conferir na fonte" in acao.texto


def test_banca_definida_manda_estudar_o_padrao():
    acao = acompanhando.proxima_acao(
        _concurso("https://a.test/1", situacao="banca_definida"), dias=None
    )
    assert "padrão da banca" in acao.texto


@pytest.mark.parametrize("situacao,pedaco", [
    ("edital_publicado", "Ler o edital"),
    ("prevista", "Só acompanhar"),
    ("autorizado", "Só acompanhar"),
    ("encerrado", "encerrada"),
])
def test_cada_situacao_tem_a_sua_acao(situacao, pedaco):
    acao = acompanhando.proxima_acao(
        _concurso("https://a.test/1", situacao=situacao), dias=None
    )
    assert pedaco in acao.texto
    assert acao.sei


def test_situacao_desconhecida_diz_que_nao_sabe():
    """Nunca chutar: a tela prefere admitir que nao sabe."""
    acao = acompanhando.proxima_acao(
        _concurso("https://a.test/1", situacao=None), dias=None
    )
    assert not acao.sei


# --- os blocos --------------------------------------------------------------

def test_so_entra_quem_eu_marquei(banco_temporario):
    ids = _semear(
        _concurso("https://a.test/1", titulo="O que eu sigo"),
        _concurso("https://a.test/2", titulo="O que eu nao sigo"),
    )
    servico.favoritar(ids[0])

    titulos = [b.concurso.titulo for b in acompanhando.blocos()]
    assert titulos == ["O que eu sigo"]


def test_o_que_fecha_antes_vem_antes(banco_temporario):
    """E quem nao tem prazo conhecido vai para o fim, nao some: e justamente
    o que falta descobrir."""
    ids = _semear(
        _concurso("https://a.test/1", titulo="Fecha depois", inscricoes_ate=dias(30)),
        _concurso("https://a.test/2", titulo="Sem prazo", inscricoes_ate=None),
        _concurso("https://a.test/3", titulo="Fecha logo", inscricoes_ate=dias(3)),
    )
    for id_ in ids:
        servico.favoritar(id_)

    assert [b.concurso.titulo for b in acompanhando.blocos()] == [
        "Fecha logo", "Fecha depois", "Sem prazo"
    ]


def test_a_linha_do_tempo_vem_do_mais_novo_para_o_mais_velho(banco_temporario):
    """Ao contrario de `radar eventos`, que conta a historia desde o comeco:
    aqui eu quero saber o que mudou por ultimo."""
    (id_,) = _semear(_concurso("https://a.test/1"))
    servico.favoritar(id_)
    _evento("https://a.test/1", "apareceu", "Entrou no radar", data=dias(-20))
    _evento("https://a.test/1", "edital_publicado",
            "Situacao: prevista -> edital_publicado", data=dias(-2))

    (bloco,) = acompanhando.blocos()
    assert [e.tipo for e in bloco.eventos] == ["edital_publicado", "apareceu"]


def test_a_contagem_de_dias_sai_do_prazo(banco_temporario):
    """4 e nao 5: `dias(5)` cai daqui a cinco dias menos as horas de hoje, e
    a conta e em dias inteiros."""
    (id_,) = _semear(_concurso("https://a.test/1", inscricoes_ate=dias(5)))
    servico.favoritar(id_)

    (bloco,) = acompanhando.blocos()
    assert bloco.dias_ate_fechar == 4
    assert not bloco.fechou


def test_prazo_vencido_e_marcado_como_fechado(banco_temporario):
    (id_,) = _semear(_concurso("https://a.test/1", inscricoes_ate=dias(-2)))
    servico.favoritar(id_)

    (bloco,) = acompanhando.blocos()
    assert bloco.fechou


def test_sem_prazo_a_contagem_e_nula(banco_temporario):
    (id_,) = _semear(_concurso("https://a.test/1", inscricoes_ate=None))
    servico.favoritar(id_)

    (bloco,) = acompanhando.blocos()
    assert bloco.dias_ate_fechar is None
    assert not bloco.fechou


# --- a tela -----------------------------------------------------------------

def test_a_aba_mostra_o_bloco_inteiro(cliente):
    (id_,) = _semear(_concurso(
        "https://a.test/1",
        titulo="Guarda Municipal de Palhoca",
        situacao="inscricoes_abertas",
        inscricoes_ate=dias(6),
    ))
    servico.favoritar(id_)
    _evento("https://a.test/1", "edital_retificado",
            "Edital retificado: edital.pdf", link="https://a.test/edital.pdf")

    texto = cliente.get("/acompanhando").text

    assert "Guarda Municipal de Palhoca" in texto      # o concurso
    assert "inscrição fecha em" in texto               # a contagem de dias
    assert "Próxima ação" in texto                     # o que fazer
    assert "Inscrever-se" in texto
    assert "edital retificado" in texto                # a linha do tempo
    assert "https://a.test/edital.pdf" in texto        # com o link do evento


def test_a_data_do_evento_aparece_na_tela(cliente):
    (id_,) = _semear(_concurso("https://a.test/1"))
    servico.favoritar(id_)
    _evento("https://a.test/1", "apareceu", "Entrou no radar", data=dias(-3))

    # Pela MESMA funcao que a tela usa. Comparar com um strftime aqui passava
    # o dia inteiro e falhava entre 21h e meia-noite: o teste monta a data em
    # UTC e a tela mostra em horario local, que nessa faixa ja e outro dia.
    esperada = formatar_data(dias(-3))
    assert esperada in cliente.get("/acompanhando").text


def test_favorito_sem_evento_explica_o_vazio(cliente):
    """Concurso que ja estava no banco antes da tabela `eventos` existir
    aparece sem historico - e a tela diz por que, em vez de so calar."""
    (id_,) = _semear(_concurso("https://a.test/1"))
    servico.favoritar(id_)

    assert "Nada registrado ainda" in cliente.get("/acompanhando").text


def test_aba_vazia_explica_como_usar(cliente):
    _semear(_concurso("https://a.test/1"))

    texto = cliente.get("/acompanhando").text
    assert "Clique na estrela" in texto


# --- o que vira mensagem no Telegram ----------------------------------------

def test_a_linha_do_tempo_mostra_frase_e_nao_valor_cru(cliente):
    """Etapa 1B (pendencia A2): a tela dizia "inscricoes_abertas -> encerrado"."""
    (id_,) = _semear(_concurso("https://a.test/1"))
    servico.favoritar(id_)
    _evento("https://a.test/1", "inscricoes_encerradas",
            "Situacao: inscricoes_abertas -> encerrado")

    texto = cliente.get("/acompanhando").text
    assert "As inscrições encerraram" in texto
    assert "inscrições encerradas" in texto
    assert "inscricoes_abertas" not in texto
    assert "-&gt;" not in texto
