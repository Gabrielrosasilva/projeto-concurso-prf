"""Carga inicial: o que a AOCP ja tem entra de uma vez (PRF-97, PRF-98).

Na PRF so a AOCP coleta (os coletores de SC sairam na PRF-97) e o Telegram
saiu na PRF-98: a carga so grava. Nenhum teste vai a internet: a AOCP e falsa.
"""
from datetime import datetime, timezone

from radar.collectors.aocp import InstitutoAocp
from radar.collectors.base import ItemColetado


def test_a_carga_grava_a_lista_da_aocp_e_refazer_nao_duplica(banco_temporario, monkeypatch):
    from sqlalchemy import func, select

    from radar import servico
    from radar.db import sessao
    from radar.models import Concurso

    itens = [ItemColetado(titulo=f"Concurso Prefeitura de Tijucas (SC) edital {n}",
                          url=f"https://aocp.test/concurso/{n}", uf="SC",
                          publicado_em=datetime(2026, 7, n + 1, tzinfo=timezone.utc))
             for n in range(3)]
    monkeypatch.setattr(InstitutoAocp, "coletar", lambda self: list(itens))

    primeira = servico.carga_inicial()
    segunda = servico.carga_inicial()

    assert (primeira.erro, primeira.novos) == (None, 3)
    assert segunda.novos == 0
    with sessao() as s:
        assert s.scalar(select(func.count()).select_from(Concurso)) == 3
