"""Revisao espacada 1-7-30: os intervalos e a rodada das revisoes de hoje.

A fila do que revisar e uma so, a do `servico/estudo.py` (decisao 128): o no
da arvore volta por erro recente, por acerto abaixo do corte ou pelo prazo do
1-7-30 vencido. Este arquivo guarda os intervalos da regra e monta a rodada
do botao "Fazer as revisoes de hoje" com os nos dessa fila.

A regra do prazo, para um no:

  * conta do ultimo estudo dele ou, sem estudo, do primeiro contato pratico;
  * acertar questao dele (ou marcar revisao fora do radar) NA DATA do
    vencimento ou depois passa para a proxima etapa: 7 dias depois daquilo, e
    entao 30. Feita a de 30, o prazo acaba;
  * acertar ANTES do vencimento nao conta como revisao: e treino, e o
    espacamento existe justamente para testar o que ficou depois de um tempo.

**Nada disso mora numa tabela: sai do historico.** Nao ha estado para
dessincronizar, e descartar um simulado de teste apaga sozinho o que ele
tinha agendado.

So questao real. A gerada nao mede o que a banca cobra, e o no dela e o que
a IA disse que era.

A revisao nunca traz (PRF-91, auditoria de 29/11/2026, P-02):

  * a questao guardada para uma rodada que mede - o diagnostico de 05/12 e o
    fechamento de 20/03 (`composicao.reserva_das_que_medem`). Vista antes, ela
    mede a lembranca, e nao o que ficou: a comparacao antes/depois do plano,
    a unica que ele tem, se perde e nao volta. O treino do dia ja pulava a
    reserva (`fepese_no_radar`); a revisao era o unico caminho que nao pulava;
  * como questao NOVA, a de classificacao pendente - a que saiu do treino
    (decisao 171: lei mudada, gabarito suspeito, texto com a resposta a
    vista) e a que so tem a materia. E a regra dos outros treinos (o botao
    CEBRASPE, o Certo ou Errado, Outras bancas). O erro que ja fiz continua
    voltando mesmo pendente, como antes: ele e o que mais precisa da revisao.
"""
import random
from datetime import date

from sqlalchemy import select

from radar.db import criar_tabelas, sessao
from radar.models import QuestaoDeProva, RespostaDeSimulado, Simulado

#: Os intervalos da especificacao, em dias, um por etapa.
INTERVALOS = (1, 7, 30)

# Quantas questoes de cada no a rodada de revisao traz. Tres testam o
# conteudo sem transformar a revisao num simulado inteiro.
POR_ASSUNTO = 3

# A rodada do cartao "Revisar hoje" da tela Hoje (decisao 187): uma questao
# por tema, os mais atrasados primeiro. Cabe numa pausa, e a fila anda um
# pouco a cada dia em vez de virar um simulado de 54 questoes.
TEMAS_DO_CARTAO = 10
POR_TEMA_DO_CARTAO = 1


def criar_simulado_de_revisao(hoje: date | None = None, plano=None,
                              limite: int | None = None,
                              por_tema: int = POR_ASSUNTO,
                              reserva=None) -> Simulado | None:
    """A rodada das revisoes de hoje. None quando a fila esta vazia.

    `limite` para nos primeiros N temas da fila que tem questao para trazer
    (o tema sem questao nova e pulado, e o seguinte entra no lugar); sem ele,
    vem a fila inteira, como no botao da home.

    Por ponta da fila (o no mais fundo; a materia e o assunto acima dele
    seriam a mesma revisao), primeiro as questoes que eu errei nele; se
    faltar, outras questoes reais do mesmo no, ou de um no abaixo dele, que eu
    ainda nao respondi - a mesma pergunta de novo nao testa se o conteudo
    ficou, testa se a letra ficou.

    Nunca a reservada nem a que saiu do treino (o docstring do modulo).
    `reserva` e a `composicao.Reserva` ja calculada; sem ela, a de `hoje`.
    """
    from radar import conteudos as arvore
    from radar.models import Classificacao
    from radar.servico import composicao
    from radar.servico import desempenho_por_conteudo as por_conteudo
    from radar.servico import estudo
    from radar.servico.classificacoes import PENDENTE, chave_de

    hoje = hoje or date.today()
    vencidos = estudo.pontas(estudo.para_revisar(plano=plano, hoje=hoje))
    if not vencidos:
        return None

    if reserva is None:
        reserva = composicao.reserva_das_que_medem(hoje, plano)
    no_da_questao = por_conteudo.nos_das_questoes()
    criar_tabelas()
    with sessao() as s:
        pendentes = set(s.scalars(
            select(Classificacao.chave)
            .where(Classificacao.principal.is_(True))
            .where(Classificacao.status == PENDENTE)))

        def pode_vir(questao: QuestaoDeProva | None, nova: bool) -> bool:
            # A reserva e a classificacao guardam a CHAVE da questao, nao o id.
            if questao is None:
                return False
            chave = chave_de(questao)
            if chave in reserva.chaves:
                return False
            return not (nova and chave in pendentes)

        respondidas = set(s.scalars(
            select(RespostaDeSimulado.questao_id)
            .where(RespostaDeSimulado.escolhida.is_not(None))
            .where(RespostaDeSimulado.gerada.is_(False))
        ))
        ids: list[int] = []
        entraram = []
        for r in vencidos:
            if limite is not None and len(entraram) >= limite:
                break
            do_no = [i for i in r.erradas
                     if pode_vir(s.get(QuestaoDeProva, i), nova=False)][-por_tema:]
            if len(do_no) < por_tema:
                materia = arvore.partes(r.caminho)[0]
                candidatas = list(s.scalars(
                    select(QuestaoDeProva)
                    .where(QuestaoDeProva.materia.in_(arvore.grafias_da_materia(materia)))
                    .where(QuestaoDeProva.resposta.is_not(None))
                    .where(QuestaoDeProva.anulada.is_not(True))
                ))
                random.shuffle(candidatas)
                for q in candidatas:
                    if len(do_no) >= por_tema:
                        break
                    if (q.id in respondidas or q.id in do_no or q.id in ids
                            or not pode_vir(q, nova=True)):
                        continue
                    caminho = no_da_questao.get(chave_de(q)) or ""
                    if caminho != r.caminho and not caminho.startswith(
                            r.caminho + arvore.SEPARADOR):
                        continue
                    do_no.append(q.id)
            novas = [i for i in do_no if i not in ids]
            if novas:
                entraram.append(r)
            ids.extend(novas)
        if not ids:
            # O no venceu so pelo prazo e o acervo nao tem questao nova dele:
            # uma rodada vazia nao revisa nada.
            return None

        simulado = Simulado(filtros={
            "quantidade": len(ids),
            "revisao": [
                {"no": r.caminho, "etapa": r.etapa, "motivos": list(r.motivos)}
                for r in (vencidos if limite is None else entraram)
            ],
        })
        s.add(simulado)
        s.flush()
        for ordem, questao_id in enumerate(ids, start=1):
            s.add(RespostaDeSimulado(
                simulado_id=simulado.id, questao_id=questao_id, ordem=ordem
            ))
        return simulado
