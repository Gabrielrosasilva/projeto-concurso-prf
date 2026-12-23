"""O ciclo continuo: o dia depois do fim do plano (PRF-95, auditoria de
29/11/2026, O-04, P-11).

O plano de 16 semanas acaba em 20/03/2027, e o edital nao tem data: sem isto,
a tela Hoje ficava vazia ("Ciclo 3 entra quando o cronograma for atualizado")
justo no pre-edital longo. Aqui o dia se monta sozinho, so a partir do plano -
sem banco, para o mesmo dia sair igual na tela e nos botoes:

  * os TEMAS sao os da teoria dos ciclos 1 e 2 (o conteudo da arvore e o
    titulo, que acha a ficha), em rodizio PONDERADO pelo peso da materia na
    prova (Transito 30 itens volta mais que Fisica 5) - e intercalado: cada
    materia aparece espalhada, e nao em blocos (Rohrer & Taylor; docs/metodo.md);
  * segunda a sexta: tres temas em questoes (20, 15 e 15), o Portugues de todo
    dia e a revisao por item (o cartao "Revisar hoje", que faz
    o espacamento de verdade: PRF-93);
  * sabado: o Simulado de 60 (aba Simulado) e a redacao da semana (aba
    Redacao, que ja tem os temas datados);
  * RETA FINAL: com `data_da_prova` no cronograma.yml, as duas ultimas semanas
    nao trazem tema novo - so revisao, simulado e Portugues -, e a vespera e
    descanso. Isto e escolha de planejamento (hipotese), nao resultado de
    estudo; a direcao e a do espacamento: nao ha tempo para o novo virar
    longo prazo, e o que ja foi visto precisa voltar.

O dia continuo usa a ultima semana do plano (a carga dela) e vem marcado
`continuo`, para a tela dizer de onde ele veio.
"""
from __future__ import annotations

from datetime import date, timedelta

#: As semanas da reta final, antes da data da prova.
DIAS_DA_RETA_FINAL = 14

#: Quantas questoes cada tema do dia traz, na ordem.
QUESTOES_DOS_TEMAS = (20, 15, 15)

DETALHE_DO_TEMA = (
    "Ciclo contínuo: o tema volta em rodízio, pelo peso da matéria na prova. Sem consulta; "
    "o que não souber, deixe em branco. Se travar, abra a ficha (1 clique) e volte às questões.")


def temas_do_plano(plano) -> list[dict]:
    """Os temas da teoria dos ciclos, na ordem do plano, um por conteudo:
    [{"materia", "conteudo", "titulo"}]."""
    vistos, temas = set(), []
    for dia in sorted(plano.dias, key=lambda d: d.data):
        for faixa in dia.faixas():
            if (faixa.tipo == "teoria" and faixa.materia and faixa.conteudo
                    and faixa.conteudo not in vistos):
                vistos.add(faixa.conteudo)
                temas.append({"materia": faixa.materia, "conteudo": faixa.conteudo,
                              "titulo": faixa.titulo})
    return temas


def sequencia(plano, quantos: int) -> list[dict]:
    """Os `quantos` primeiros temas do rodizio ponderado. E o "round-robin
    ponderado suave": a cada passo cada materia ganha o seu peso, sai a de
    maior saldo, e ela perde a soma dos pesos - a materia pesada volta mais,
    e nenhuma vem em bloco. Deterministico: o mesmo plano da a mesma ordem."""
    temas = temas_do_plano(plano)
    por_materia: dict[str, list[dict]] = {}
    for tema in temas:
        por_materia.setdefault(tema["materia"], []).append(tema)
    pesos = {m.nome: m.questoes for m in plano.materias
             if m.questoes and m.nome in por_materia}
    for materia in por_materia:
        pesos.setdefault(materia, 1)
    if not pesos:
        return []
    soma = sum(pesos.values())
    saldo = {m: 0 for m in pesos}
    proximo = {m: 0 for m in pesos}
    saida = []
    for _ in range(quantos):
        for materia, peso in pesos.items():
            saldo[materia] += peso
        materia = max(saldo, key=lambda m: (saldo[m], m))
        saldo[materia] -= soma
        lista = por_materia[materia]
        saida.append(lista[proximo[materia] % len(lista)])
        proximo[materia] += 1
    return saida


def _dias_de_tema_antes(plano, data: date) -> int:
    """Quantos dias de tema (segunda a sexta) o ciclo continuo ja teve antes
    de `data`: e o ponto do rodizio onde o dia comeca."""
    contados, d = 0, plano.fim + timedelta(days=1)
    while d < data:
        if d.weekday() < 5:
            contados += 1
        d += timedelta(days=1)
    return contados


def _faixas_do_dia(plano, data: date) -> dict[str, list[dict]]:
    """As faixas do dia continuo, no formato do cronograma.yml."""
    portugues = {"tipo": "questoes", "questoes": 10, "materia": "Língua Portuguesa",
                 "materia_inteira": True, "titulo": "Português Cebraspe: interpretação e gramática",
                 "detalhe": "10 itens de Português de toda a matéria, sem consulta.", "onde": "radar",
                 "rotulo": "Ciclo contínuo"}
    # A revisao por item, sem a "correcao" (PRF-124, 23/12/2026: o radar ja corrige questao
    # por questao, e a faixa so com a correcao saiu na PRF-123).
    correcao = {"tipo": "revisao_por_item", "duracao": 25, "titulo": "Revisão por item",
                "detalhe": ("O cartão 🔁 Revisar hoje, no topo da tela: uma rodada de 20 i"
                            "tens que você errou, deixou em branco ou chutou e que chegaram ao dia de voltar (1, 3, 7, 21, 60 e 120 dias). Sem consulta; diga por que a certa é certa antes de ler a explicação."),
                "rotulo": "Ciclo contínuo"}
    simulado = {"tipo": "bonus", "duracao": 105, "cronometrado": True,
                "titulo": "Simulado de 60 (aba Simulado)",
                "detalhe": ("O Simulado de treino, 60 itens na proporção da prova, cronometrado: "
                            "1,75 min por item. Os erros entram na revisão por item."),
                "rotulo": "Ciclo contínuo"}
    redacao = {"tipo": "portugues", "duracao": 60, "cronometrado": True, "materia": "Redação",
               "titulo": "Redação da semana",
               "detalhe": ("O tema desta data está na aba Redação: 10 min de roteiro, 40 de escrita "
                           "à mão até 30 linhas, 10 de revisão; depois, compare com o padrão."),
               "rotulo": "Ciclo contínuo"}

    reta_final = (plano.data_da_prova is not None
                  and data >= plano.data_da_prova - timedelta(days=DIAS_DA_RETA_FINAL))
    if plano.data_da_prova is not None and data == plano.data_da_prova - timedelta(days=1):
        return {"manha": [{"tipo": "pausa", "duracao": 30, "titulo": "Véspera da prova: descanso",
                           "detalhe": ("Nada novo e nenhuma rodada: releia só as regras do seu "
                                       "caderno de erros, separe documento e caneta, durma cedo."),
                           "rotulo": "Reta final"}],
                "noite": []}
    if data.weekday() == 5:                       # sabado
        return {"manha": [simulado], "noite": [redacao]}
    if reta_final:
        revisao = dict(correcao, duracao=60, titulo="Revisão: os itens vencidos e o caderno de erros",
                       detalhe=("Reta final: nada de tema novo. O cartão Revisar hoje (revisão por "
                                "item) e o caderno de erros, sem consulta."), rotulo="Reta final")
        curto = dict(simulado, duracao=55, titulo="Simulado curto: 30 itens (aba Simulado)",
                     rotulo="Reta final")
        return {"manha": [revisao, dict(portugues, rotulo="Reta final")], "noite": [curto]}

    inicio = _dias_de_tema_antes(plano, data) * len(QUESTOES_DOS_TEMAS)
    temas = sequencia(plano, inicio + len(QUESTOES_DOS_TEMAS))[inicio:]
    if not temas:
        return {"manha": [portugues], "noite": [correcao]}
    faixas = [{"tipo": "questoes", "questoes": n, "materia": t["materia"],
               "conteudo": t["conteudo"], "titulo": t["titulo"], "detalhe": DETALHE_DO_TEMA,
               "onde": "radar", "consulta": False, "rotulo": "Ciclo contínuo"}
              for t, n in zip(temas, QUESTOES_DOS_TEMAS)]
    return {"manha": faixas[:2] + [portugues], "noite": faixas[2:] + [correcao]}


def dia(plano, data: date):
    """O dia continuo de `data`, ou None (domingo, antes do fim do plano,
    depois da prova, ou com o ciclo continuo desligado)."""
    from radar import cronograma as plano_de_estudo

    if (not plano.continuo or data <= plano.fim or data.weekday() == plano_de_estudo.DOMINGO
            or (plano.data_da_prova is not None and data >= plano.data_da_prova)):
        return None
    semana = max((d.semana for d in plano.dias), default=1)
    novo = plano_de_estudo.Dia(data=data, semana=semana, continuo=True)
    for chave, brutas in _faixas_do_dia(plano, data).items():
        setattr(novo, chave, [plano_de_estudo._faixa(f, chave, data, set()) for f in brutas])
    return novo
