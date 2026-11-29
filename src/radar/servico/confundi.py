"""O treino do que eu confundi (PRF-93, auditoria de 29/11/2026, O-08).

O erro tipico do Certo/Errado do Cebraspe e trocar conceitos vizinhos:
concussao, corrupcao passiva e prevaricacao; suspensao e cassacao;
retencao, remocao e apreensao. Treinar um tema de cada vez nao ensina a
separar os vizinhos - misturar ensina (intercalacao para discriminar
categorias: Rohrer & Taylor 2007; Kornell & Bjork 2008; evidencia moderada).

A materia-prima ja existe: o motivo "Confundi" que eu marco num clique
depois do erro (decisao 174). Os nos dessas questoes viram uma rodada
INTERCALADA: um item de cada tema por vez, em rodizio, com questoes reais
que eu nunca fiz e, onde elas acabam, o C/E da IA nunca feito. Treina, e
nao mede: corrige na hora, e a gerada nunca soma com a real (regra 1). A
real guardada para uma rodada que mede fica de fora.
"""
from __future__ import annotations

import random
from datetime import date

from sqlalchemy import select

from radar import conteudos as arvore
from radar.db import criar_tabelas, sessao
from radar.models import QuestaoDeProva, QuestaoGerada, RespostaDeSimulado, Simulado

#: O motivo do erro que alimenta este treino (servico/erros.py).
MOTIVO = "confundi"

#: O nome da rodada em `Simulado.filtros`.
RODADA = "treino_do_que_confundi"

#: Quantos itens a rodada traz.
POR_RODADA = 20


def _dentro(caminho: str, no: str) -> bool:
    return bool(caminho) and (caminho == no or caminho.startswith(no + arvore.SEPARADOR))


def nos_confundidos() -> list[str]:
    """Os nos das questoes que eu errei com o motivo "Confundi", o mais recente
    primeiro, sem repetir. So no com assunto: a materia sozinha e larga
    demais para ser "o que eu confundi"."""
    from radar.servico.classificacoes import chave_de
    from radar.servico.desempenho_por_conteudo import nos_das_questoes

    criar_tabelas()
    with sessao() as s:
        respostas = list(s.scalars(
            select(RespostaDeSimulado).where(RespostaDeSimulado.motivo == MOTIVO)
            .order_by(RespostaDeSimulado.respondida_em.desc(), RespostaDeSimulado.id.desc())))
        reais = {q.id: q for q in s.scalars(select(QuestaoDeProva).where(
            QuestaoDeProva.id.in_([r.questao_id for r in respostas if not r.gerada])))}
        geradas = {q.id: q for q in s.scalars(select(QuestaoGerada).where(
            QuestaoGerada.id.in_([r.questao_id for r in respostas if r.gerada])))}
    no_da_chave = nos_das_questoes() if reais else {}
    nos: list[str] = []
    for resposta in respostas:
        if resposta.gerada:
            questao = geradas.get(resposta.questao_id)
            no = (questao.conteudo or "") if questao is not None else ""
        else:
            questao = reais.get(resposta.questao_id)
            no = no_da_chave.get(chave_de(questao), "") if questao is not None else ""
        if len(arvore.partes(no)) >= 2 and no not in nos:
            nos.append(no)
    return nos


def criar_rodada(hoje: date, reserva_chaves: set[str] | None = None,
                 sorteio: random.Random | None = None,
                 limite: int = POR_RODADA) -> Simulado | None:
    """A rodada intercalada dos nos confundidos. None sem no ou sem questao."""
    from radar.servico import composicao, metricas
    from radar.servico.simulado_avulso import _geradas_de_certo_errado

    nos = nos_confundidos()
    if not nos:
        return None
    sorteio = sorteio or random.Random()
    reserva_chaves = reserva_chaves or set()
    respondidas = composicao.ja_respondidas()
    feitas_ia = set(metricas.ultimas_das_geradas())
    reais = [c for lista in composicao.estoque_real().values() for c in lista
             if c.impressao not in respondidas and c.chave not in reserva_chaves]
    geradas = [(i, no) for i, no in _geradas_de_certo_errado() if i not in feitas_ia]

    filas: list[list[tuple[int, bool]]] = []
    for no in nos:
        do_no_reais = [(c.id, False) for c in reais if _dentro(c.conteudo, no)]
        do_no_ia = [(i, True) for i, conteudo in geradas if _dentro(conteudo, no)]
        sorteio.shuffle(do_no_reais)
        sorteio.shuffle(do_no_ia)
        if do_no_reais or do_no_ia:
            filas.append(do_no_reais + do_no_ia)

    # Rodizio: um item de cada tema por vez - e a mistura que ensina a separar.
    escolhidas: list[tuple[int, bool]] = []
    ids: set[int] = set()
    while filas and len(escolhidas) < limite:
        for fila in list(filas):
            while fila and fila[0][0] in ids:
                fila.pop(0)          # real e gerada de mesmo id nao cabem juntas
            if not fila:
                filas.remove(fila)
                continue
            questao_id, gerada = fila.pop(0)
            ids.add(questao_id)
            escolhidas.append((questao_id, gerada))
            if len(escolhidas) >= limite:
                break
    if not escolhidas:
        return None

    criar_tabelas()
    with sessao() as s:
        simulado = Simulado(filtros={
            "rodada": RODADA,
            "quantidade": len(escolhidas),
            "nos": nos,
            "reais": sum(1 for _i, g in escolhidas if not g),
            # As geradas lado a lado com as reais no relatorio, nunca somadas.
            "geradas_na_rodada": sum(1 for _i, g in escolhidas if g),
        })
        s.add(simulado)
        s.flush()
        for ordem, (questao_id, gerada) in enumerate(escolhidas, start=1):
            s.add(RespostaDeSimulado(simulado_id=simulado.id, questao_id=questao_id,
                                     ordem=ordem, gerada=gerada))
        return simulado
