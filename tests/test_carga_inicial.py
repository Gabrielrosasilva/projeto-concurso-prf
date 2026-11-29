"""Carga inicial: o que a fonte ja tem entra como historico, sem aviso.

Na PRF so a AOCP coleta (os coletores de SC sairam na PRF-97, auditoria
P-38): a carga grava a lista dela de uma vez, e isso nao pode virar uma
enxurrada de mensagens. Nenhum teste vai a internet: a AOCP e falsa.
"""
from datetime import datetime, timezone

from radar.collectors.aocp import InstitutoAocp
from radar.collectors.base import ItemColetado


def _feed_de_uma_pagina(monkeypatch, quantos=3):
    """A AOCP falsa: tres concursos antigos de prefeituras de SC."""
    itens = [ItemColetado(titulo=f"Concurso Prefeitura de Tijucas (SC) edital {n}",
                          url=f"https://aocp.test/concurso/{n}", uf="SC",
                          publicado_em=datetime(2026, 7, n + 1, tzinfo=timezone.utc))
             for n in range(quantos)]
    monkeypatch.setattr(InstitutoAocp, "coletar", lambda self: list(itens))


def test_historico_nao_entra_na_fila_de_avisos(banco_temporario, monkeypatch):
    """Trazer 90 dias nao pode render 10 mensagens sobre editais de junho."""
    from sqlalchemy import select

    from radar import servico
    from radar.db import sessao
    from radar.models import Concurso

    _feed_de_uma_pagina(monkeypatch)
    servico.carga_inicial()

    with sessao() as s:
        pendentes = list(s.scalars(
            select(Concurso).where(Concurso.avisado_em.is_(None))
        ))
    assert pendentes == []


def test_depois_da_carga_a_coleta_diaria_volta_a_avisar(banco_temporario, monkeypatch):
    """Encerrar a fila e so para o historico: o que chegar depois avisa."""
    from radar import avisos, servico
    from radar.collectors.base import ItemColetado
    from radar.db import sessao

    _feed_de_uma_pagina(monkeypatch)
    servico.carga_inicial()

    monkeypatch.setenv("RADAR_TELEGRAM_TOKEN", "token-de-teste")
    monkeypatch.setenv("RADAR_TELEGRAM_CHAT_ID", "123")
    enviadas = []
    monkeypatch.setattr(avisos, "enviar", lambda t: enviadas.append(t) or True)
    monkeypatch.setattr(avisos, "PAUSA_ENTRE_MENSAGENS", 0)

    assert servico.avisar().enviados == 0       # o historico ficou quieto

    # agora chega um concurso novo, como chegaria na coleta de amanha
    with sessao() as s:
        servico._gravar(s, ItemColetado(
            titulo="Concurso Prefeitura de Palhoca (SC) abre 50 vagas",
            url="https://concursosnobrasil.com/concursos/sc/2026/09/18/palhoca/",
            uf="SC",
        ), fonte="teste")

    assert servico.avisar().enviados == 1
    assert "Palhoça" in enviadas[0]
