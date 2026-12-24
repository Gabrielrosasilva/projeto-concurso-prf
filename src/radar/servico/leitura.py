"""A leitura do radar pelo Jarvis (PRF-130, Etapa 6 do plano de 22/12).

Um JSON so de leitura com o meu estudo e o meu desempenho, para o Jarvis ler
pela Tailscale sem raspar o HTML das telas e sem acesso ao banco. A rota e
`GET /api/leitura/resumo.json` (web/app.py); o formato, campo a campo, esta em
`docs/api_leitura.md`.

Por que um arquivo so de "juntar": cada numero aqui sai da MESMA funcao que a
tela dele usa (Meu rendimento, Minhas materias, Meu desempenho, Certo/Errado,
Hoje, Redacao). Se a tela muda a conta, o JSON muda junto - e os dois nunca
divergem. As quatro contas que nenhuma tela tinha (o radar por dia, o erro
repetido, os erros por tema e motivo, o placar de cada rodada) moram no
`servico.metricas`, como toda contagem.

As regras do pedido, e onde cada uma e cumprida:
  * a IA treina e nunca mede: todo numero de IA vem num campo `ia...` proprio,
    e fora de nota, projecao e calibracao das reais;
  * a primeira resposta e a que vale hoje sao campos separados
    (`primeira_vez` x `resposta_que_vale_hoje`);
  * o medido no radar e o anotado (Qconcursos) nunca se somam;
  * sem dado e `null`, nunca zero inventado; amostra vem com o tamanho, o
    minimo do config/amostra.yml e `amostra_pequena`;
  * nada de caminho de arquivo, configuracao, senha ou documento: so numeros,
    datas, nomes de materia/tema e o texto que EU escrevi (anotacoes).

Nada aqui grava: so funcoes que leem.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import select

from radar import amostra as regua
from radar import cronograma as plano_de_estudo
from radar.db import criar_tabelas, sessao
from radar.models import EstadoDoDia, Simulado, RespostaDeSimulado
from radar.servico import aprovados, calibracao, metricas, notas_da_faixa
from radar.servico import cronograma as diario
from radar.servico import desempenho_por_conteudo as por_conteudo
from radar.servico import enfase, estudo, materias, prontidao, redacao, rendimento
from radar.servico.materias import _achar
from radar.util import para_local

#: Muda quando um campo muda de nome ou de sentido (o Jarvis confere).
VERSAO_SCHEMA = "1.1"   # 1.1: a `decisao` (PRF-131), so acrescenta

#: Os dias de antes de hoje que a leitura traz (mais o de hoje).
DIAS_PARA_TRAS = 60

#: As rodadas que nao sao estudo: a conferencia de uma questao do lote.
RODADAS_FORA = {"conferencia"}

#: O nome legivel de cada tipo de rodada (o nome tecnico e o de `filtros`).
NOME_DA_RODADA = {
    "composta": "Rodada que mede (composta)",
    "erros_das_rodadas": "Erros das rodadas (sábado)",
    "simulado_avulso": "Simulado avulso",
    "simulado_real": "Simulado real (só questões reais)",
    "simulado_da_semana": "Simulado da semana",
    "simulado_da_semana_ia": "Simulado da semana (IA)",
    "simulado_do_estudado": "Simulado do que já estudei",
    "revisao_por_item": "Revisão por item",
    "faixa_no_radar": "Faixa no radar",
    "fepese_no_radar": "Questões reais do tema (botão CEBRASPE)",
    "outras_bancas": "Outras bancas",
    "treino_do_que_confundi": "Treino do que confundi",
    "treino_de_ia": "Treino de IA (questões geradas)",
    "revisao_espacada": "Revisão espaçada",
    "refazer_erradas": "Refazer as erradas",
    "compilado": "Simulado compilado",
    "simulado_do_alvo": "Simulado do alvo",
    "rodada_comum": "Rodada comum",
}

#: O que o radar nao guarda hoje: vai no JSON (`faltando`) e no doc.
FALTANDO = [
    {"campo": "dias[].tempo.tempo_real",
     "motivo": "o radar guarda as faixas marcadas, não o relógio",
     "onde_guardar": "um campo novo no estado do dia (EstadoDoDia), digitado por mim, "
                     "com um passo em migracoes.py"},
    {"campo": "redacoes[] com tipo 'treino'",
     "motivo": "o treino de terça é feito no Claude Code e não é gravado (PRF-117)",
     "onde_guardar": "data/redacoes.json com tipo 'treino', fora da evolução da nota"},
    {"campo": "temas[].em_branco",
     "motivo": "Meu desempenho não conta o item em branco por tema",
     "onde_guardar": "um campo em desempenho_por_conteudo.Metade (conta nova)"},
]


# --- pecas pequenas -----------------------------------------------------------

def _iso(valor) -> str | None:
    return valor.isoformat() if valor is not None else None


def _amostra(n: int, minimo: int) -> dict:
    """O tamanho da amostra ao lado do numero, sempre (pedido da etapa)."""
    return {"amostra": n, "minimo": minimo, "amostra_pequena": n < minimo}


def _nota(nota: metricas.NotaLiquida) -> dict | None:
    """A nota liquida do Cebraspe e o bruto ao lado. None sem item."""
    if not nota.itens:
        return None
    return {"itens": nota.itens, "certos": nota.certos, "errados": nota.errados,
            "em_branco": nota.em_branco, "chutes": nota.chutes,
            "chutes_certos": nota.chutes_certos, "chutes_errados": nota.chutes_errados,
            "nota_liquida": nota.nota, "nota_liquida_pct": nota.porcentagem,
            "acerto_bruto_pct": nota.bruto}


def _multipla(numeros: metricas.Numeros, com_chutes: bool = True) -> dict | None:
    """A multipla escolha a parte (treina, nao mede o Cebraspe). None sem ela.

    `com_chutes=False` quando os `chutes` do Numeros sao os do Certo/Errado
    (o bruto do Meu rendimento): ali o chute da multipla nao e contado, e o
    campo sai null em vez de um numero de outra conta."""
    if not numeros.multipla:
        return None
    return {"respondidas": numeros.multipla, "acertos": numeros.multipla_acertos,
            "erros": numeros.multipla - numeros.multipla_acertos,
            "chutes": numeros.chutes if com_chutes else None}


def _placar(p: metricas.PlacarPorOrigem) -> dict:
    return {
        "reais": {"certo_errado": _nota(p.reais_certo_errado),
                  "multipla_escolha": _multipla(p.reais_multipla_escolha),
                  "que_nao_medem": p.reais_que_nao_medem or None} if p.tem_reais else None,
        "ia": {"certo_errado": _nota(p.ia_certo_errado),
               "multipla_escolha": _multipla(p.ia_multipla_escolha),
               "conta_para_desempenho": False} if p.tem_ia else None,
    }


def _anotado(n: metricas.Numeros) -> dict | None:
    """O "fiz X, acertei Y" das faixas e do extra (Qconcursos). None vazio."""
    feitas = n.acertos + n.erros + n.sem_resultado
    if not feitas:
        return None
    return {"questoes": feitas, "acertos": n.acertos, "erros": n.erros,
            "sem_acerto_anotado": n.sem_resultado}


# --- os dias ------------------------------------------------------------------

def _como_foi(estado: EstadoDoDia | None) -> list[dict]:
    """O "como foi" de cada faixa do dia (nota, chutes, entendi, motivos)."""
    return [{"bloco": n.bloco, "faixa": n.titulo, "materia": n.materia,
             "nota": n.nota or None, "chutes": n.chutes, "entendi": n.entendi,
             "motivos_dos_erros": dict(n.motivos) or None,
             "motivos_passam_do_fiz": n.motivos_passam}
            for n in notas_da_faixa.do_dia(estado).values()]


def dias(plano, hoje: date) -> list[dict]:
    """Os ultimos 60 dias e hoje, todos, do mais velho ao mais novo."""
    inicio = hoje - timedelta(days=DIAS_PARA_TRAS)
    criar_tabelas()
    with sessao() as s:
        estados = {e.data: e for e in s.scalars(select(EstadoDoDia).where(
            EstadoDoDia.data >= inicio, EstadoDoDia.data <= hoje))}
    registros = diario.registros(inicio, hoje)
    metas = diario.metas_do_plano(plano)
    no_radar = metricas.radar_por_dia(inicio, hoje)
    anotados: dict[date, list] = {}
    for linha in metricas.lancamentos(inicio, hoje, plano):
        if linha.origem != metricas.RADAR:
            anotados.setdefault(linha.data, []).append(linha)

    saida = []
    for n in range(DIAS_PARA_TRAS + 1):
        data = inicio + timedelta(days=n)
        estado = estados.get(data)
        montado = (metricas.dia_para_contar(plano, data, estado, metas)
                   if plano.dia(data) is not None else None)
        conta = metricas.contar(anotados.get(data, []))
        progresso = (diario.progresso_do_dia(montado, diario.faixas_feitas(montado, estado), conta)
                     if montado is not None else None)
        registro = registros.get(data)
        placar = no_radar.get(data)
        saida.append({
            "data": data.isoformat(),
            "no_plano": montado is not None,
            "meta_do_dia": registro.meta if registro else None,
            "materias_do_plano": (sorted({f.materia for f in montado.faixas() if f.materia})
                                  if montado is not None else None),
            "faixas": ({"marcadas": progresso.feitas, "do_plano": progresso.total}
                       if progresso else None),
            "radar": _placar(placar) if placar else None,
            "anotado": _anotado(conta.anotado),
            "tempo": {
                "tempo_real": None,
                "minutos_previstos_das_faixas_marcadas": (conta.faixas.minutos
                                                          if progresso and progresso.feitas
                                                          else None),
                "minutos_do_estudo_extra": conta.extra.minutos or None,
            },
            "anotacao_do_dia": (estado.anotacao_do_dia or None) if estado else None,
            "como_foi_as_faixas": _como_foi(estado) or None,
        })
    return saida


# --- as materias e os blocos ----------------------------------------------------

def _projecao(p: prontidao.Projecao) -> dict | None:
    if not p.respostas:
        return None
    return {"itens_respondidos": p.respostas,
            "nota_liquida_pct": round(100 * p.media),
            "pontos_projetados": round(p.pontos, 1), "margem_95": round(p.margem, 1)}


def materias_(plano, hoje: date) -> list[dict]:
    """Uma linha por materia do edital, na ordem do peso na prova."""
    minimo = regua.carregar().do_nivel("materia")
    do_rendimento = {l.materia: l for l in rendimento.montar(plano).linhas}
    da_prontidao = {l.materia: l for l in prontidao.montar(plano).materias}
    cartoes, _projecao_da_tela = materias.montar(plano, hoje)
    do_ciclo = {c.nome: c for c in cartoes}
    nomes = [m.nome for m in plano.materias]
    situacao = {}
    for caminho, sit in estudo.situacoes(recorte=por_conteudo.SEMPRE, plano=plano,
                                         hoje=hoje).items():
        if sit.nivel == "materia":
            achada = _achar(sit.nome, nomes)
            if achada:
                situacao[achada] = sit

    saida = []
    for m in sorted(plano.materias, key=lambda m: (-m.questoes, m.nome)):
        r = do_rendimento.get(m.nome)
        p = da_prontidao.get(m.nome)
        c = do_ciclo.get(m.nome)
        sit = situacao.get(m.nome)
        numeros = r.numeros if r else metricas.RendimentoDaMateria(m.nome)
        # O `sem_consulta` de Minhas materias e o radar (sempre sem consulta)
        # MAIS o anotado sem consulta; aqui as duas origens vao separadas.
        anotado_sem_consulta = ((c.sem_consulta.medidas - c.radar.medidas) if c else 0)
        saida.append({
            "materia": m.nome,
            "bloco": p.bloco if p else None,
            "itens_na_prova": m.questoes,
            "meta": {"acertos_do_cronograma": m.meta,
                     "nota_liquida_pct": r.meta_liquida if r else None},
            # Meu rendimento: so o radar, a resposta que vale hoje de cada item.
            "resposta_que_vale_hoje": {
                "certo_errado": _nota(numeros.nota),
                "acerto_sem_chute": ({"acertos": numeros.bruto.acertos,
                                      "erros": numeros.bruto.erros,
                                      "porcentagem": numeros.bruto.porcentagem,
                                      "de_outras_bancas": numeros.bruto.de_outras_bancas}
                                     if numeros.bruto.medidas else None),
                "chutes": numeros.bruto.chutes, "em_branco": numeros.bruto.em_branco,
                "multipla_escolha": _multipla(numeros.bruto, com_chutes=False),
                "tendencia_14_dias": numeros.tendencia,
                **_amostra(r.amostra if r else 0, minimo),
            },
            # A prontidao: a primeira resposta de cada item x a que vale hoje.
            "primeira_vez": _projecao(p.primeira) if p else None,
            "projecao_de_hoje": _projecao(p.hoje) if p else None,
            "entra_na_projecao": bool(p and p.entra),
            # Minhas materias (o ciclo do cronograma), as duas origens separadas.
            "no_ciclo": {
                "amostra_sem_consulta": {"radar": c.radar.medidas if c else 0,
                                         "anotado": anotado_sem_consulta},
                "radar": ({"acertos": c.radar.acertos, "erros": c.radar.erros,
                           "porcentagem": c.radar.porcentagem,
                           "em_branco": c.radar.em_branco}
                          if c and (c.radar.medidas or c.radar.em_branco) else None),
                "anotado": _anotado(c.anotado) if c else None,
                "treino_ia": ({"respondidas": c.treino_ia.respondidas,
                               "acertos": c.treino_ia.acertos,
                               "conta_para_desempenho": False}
                              if c and c.treino_ia.respondidas else None),
                "ultima_vez": _iso(c.ultima_vez) if c else None,
            },
            "ultimo_estudo": _iso(sit.ultimo_estudo) if sit else None,
            "ultima_pratica": _iso(sit.ultima_pratica) if sit else None,
            "ultima_revisao": _iso(sit.ultima_revisao) if sit else None,
        })
    return saida


def blocos(plano) -> list[dict]:
    """Os blocos da objetiva: a projecao (1a vez e hoje, com a margem de 95%),
    o minimo do edital 2021 (9.12.4) e a meta (a mediana das 1.500 maiores
    notas de 2021: 31, 27 e 26; 83 no total)."""
    dados = aprovados.carregar() or {}
    das_1500 = (dados.get("2021") or {}).get("as_1500") or {}

    def meta(bloco: str):
        if bloco == "total":
            return (das_1500.get("objetiva") or {}).get("mediana")
        return (das_1500.get(f"bloco_{bloco}") or {}).get("mediana")

    def faixa(f: prontidao.Faixa) -> dict | None:
        if not f.itens_cobertos:
            return None
        return {"pontos": round(f.pontos, 1), "margem_95": round(f.margem, 1)}

    return [{"bloco": b.bloco, "itens_na_prova": b.itens_na_prova,
             "itens_com_amostra": b.hoje.itens_cobertos,
             "completo": b.completo,
             "primeira_vez": faixa(b.primeira), "hoje": faixa(b.hoje),
             "minimo_do_edital_2021": b.minimo, "meta": meta(b.bloco),
             "situacao": b.situacao}
            for b in prontidao.montar(plano).blocos]


# --- os temas -----------------------------------------------------------------

def _metade(metade: por_conteudo.Metade, minimo: int, radar: bool) -> dict | None:
    if metade.vazio:
        return None
    linha = {"certos": metade.acertos, "errados": metade.respostas - metade.acertos,
             "porcentagem": metade.porcentagem, **_amostra(metade.respostas, minimo)}
    if radar:
        linha.update({"chutes": metade.chutes,
                      "de_outras_bancas": metade.de_outras_bancas,
                      "multipla_escolha": ({"respondidas": metade.multipla,
                                            "acertos": metade.multipla_acertos}
                                           if metade.multipla else None)})
    else:
        linha.update({"com_consulta": metade.com_consulta,
                      "sem_acerto_anotado": metade.sem_resultado})
    return linha


def temas(plano, hoje: date) -> list[dict]:
    """Cada assunto e subassunto com resposta (Meu desempenho, recorte
    "sempre"), o radar e o anotado separados, e as datas do no."""
    minimos = regua.carregar()
    situacoes = estudo.situacoes(recorte=por_conteudo.SEMPRE, plano=plano, hoje=hoje)
    repetidos = metricas.erros_repetidos_por_no()
    saida = []
    for caminho, no in sorted(por_conteudo.por_no(por_conteudo.SEMPRE, plano, hoje).items()):
        if no.nivel == "materia":
            continue
        minimo = minimos.do_nivel(no.nivel)
        sit = situacoes.get(caminho)
        repetido = repetidos.get(caminho)
        saida.append({
            "caminho": caminho, "materia": no.materia, "tema": no.nome, "nivel": no.nivel,
            "radar": _metade(no.radar, minimo, radar=True),
            "anotado": _metade(no.anotado, minimo, radar=False),
            "em_branco": None,
            "ultima_vez_respondido": _iso(sit.ultima_pratica) if sit else None,
            "ultimo_estudo": _iso(sit.ultimo_estudo) if sit else None,
            "ultima_revisao": _iso(sit.ultima_revisao) if sit else None,
            "dias_sem_revisao": ((hoje - sit.ultima_revisao).days
                                 if sit and sit.ultima_revisao else None),
            "erro_repetido": ({"questoes": repetido.questoes, "vezes": repetido.vezes}
                              if repetido else {"questoes": 0, "vezes": 0}),
        })
    return saida


def fila_de_revisao(plano, hoje: date) -> list[dict]:
    """Os temas que voltaram para revisao hoje, o mais atrasado primeiro, e
    por que (a fila unica do `servico.estudo`)."""
    todas = estudo.situacoes(recorte=por_conteudo.SEMPRE, plano=plano, hoje=hoje)
    return [{"caminho": f.caminho, "tema": f.nome, "nivel": f.nivel,
             "porque": f.motivos, "vence_em": _iso(f.vence_em), "etapa": f.etapa,
             "dias_de_atraso": ((hoje - f.vence_em).days if f.vence_em and f.vence_em < hoje
                                else 0 if f.vence_em else None)}
            for f in estudo.para_revisar(plano, hoje, recorte=por_conteudo.SEMPRE, todas=todas)]


def anotacoes_por_tema(plano) -> list[dict]:
    """As minhas anotacoes de cada tema (a nota da faixa e a anotacao do dia
    que cita o tema), a mais nova primeiro - o "Ultima vez" da Hoje."""
    return [{"tema": h.tema,
             "anotacoes": [{"data": _iso(a.data), "faixa": a.titulo, "texto": a.texto or None,
                            "da_anotacao_do_dia": a.do_dia, "entendi": a.entendi_texto,
                            "chutes": a.chutes} for a in h.anotacoes]}
            for h in sorted(notas_da_faixa.historicos(plano).values(),
                            key=lambda h: h.anotacoes[0].data, reverse=True)]


# --- calibracao, redacoes, erros e simulados --------------------------------------

def _nivel(n: calibracao.Nivel) -> dict:
    return {"confianca": n.confianca, "respostas": n.respostas, "certos": n.certos,
            "porcentagem": n.porcentagem, "veredito": n.veredito,
            **_amostra(n.respostas, n.minimo)}


def calibracao_() -> dict:
    c = calibracao.montar()
    return {"reais": [_nivel(n) for n in c.niveis],
            "acho_por_materia": [{"materia": m, **_nivel(n)} for m, n in c.acho_por_materia],
            "ia": [{**_nivel(n), "conta_para_desempenho": False} for n in c.da_ia]}


def redacoes() -> list[dict]:
    """As redacoes corrigidas, da mais nova para a mais velha. Toda redacao
    guardada e a do sabado para valer: o treino de terca nao e gravado."""
    saida = []
    for r in redacao.historico():
        nota = r.get("nota") or {}
        saida.append({"data": r.get("data"), "tema": r.get("tema"),
                      "tipo": "sabado_para_valer",
                      "nc": nota.get("nc"), "ne": nota.get("ne"), "tl": nota.get("tl"),
                      "nota_final": nota.get("final"),
                      "corrigida_por": r.get("procedencia")})
    return saida


def erros() -> list[dict]:
    return [{"origem": e.origem, "materia": e.materia, "tema": e.tema, "motivo": e.motivo,
             "vezes": e.vezes, "ultima": _iso(e.ultima)}
            for e in metricas.erros_por_tema_e_motivo()]


def _tipo_da_rodada(filtros: dict) -> str:
    """O tipo da rodada pelo que ela gravou. As antigas nao gravam `rodada`:
    o tipo sai da marca que cada uma deixa nos filtros."""
    if filtros.get("rodada"):
        return filtros["rodada"]
    if filtros.get("revisao"):
        return "revisao_espacada"
    if filtros.get("erros"):
        return "refazer_erradas"
    if filtros.get("compilado"):
        return "compilado"
    if filtros.get("alvo"):
        return "simulado_do_alvo"
    if filtros.get("geradas"):
        return "treino_de_ia"
    return "rodada_comum"


def simulados() -> list[dict]:
    """Todas as rodadas com resposta, da mais nova para a mais velha, menos a
    conferencia de questao (que nao e estudo)."""
    criar_tabelas()
    saida = []
    with sessao() as s:
        rodadas = list(s.scalars(select(Simulado).order_by(Simulado.criado_em.desc(),
                                                             Simulado.id.desc())))
        respostas: dict[int, list] = {}
        for r in s.scalars(select(RespostaDeSimulado)):
            respostas.setdefault(r.simulado_id, []).append(r)
        for sim in rodadas:
            filtros = sim.filtros or {}
            tipo = _tipo_da_rodada(filtros)
            dela = respostas.get(sim.id, [])
            dadas = [r for r in dela if r.escolhida is not None]
            if tipo in RODADAS_FORA or not dadas:
                continue
            placar = metricas.placar_por_origem(s, dela)
            saida.append({
                "id": sim.id,
                "data": _iso(para_local(sim.criado_em).date()) if sim.criado_em else None,
                "terminada_em": _iso(para_local(sim.finalizado_em).date()) if sim.finalizado_em else None,
                "tipo": tipo, "nome": NOME_DA_RODADA.get(tipo, tipo),
                "questoes": len(dela), "respondidas": len(dadas),
                "placar": _placar(placar),
                "ia": placar.tem_ia,
                "conta_para_desempenho": placar.tem_reais,
                # O Simulado do que ja estudei fica fora da prontidao (PRF-123).
                "conta_para_projecao": placar.tem_reais and tipo != "simulado_do_estudado",
            })
    return saida


# --- o resumo inteiro -----------------------------------------------------------

def resumo(plano=None, hoje: date | None = None, gerado_em: datetime | None = None) -> dict:
    """O JSON inteiro da rota. `hoje` e `gerado_em` entram fixos no teste."""
    plano = plano or plano_de_estudo.carregar()
    hoje = hoje or diario.hoje_local()
    gerado_em = gerado_em or diario.agora_local()
    das_materias, dos_blocos = materias_(plano, hoje), blocos(plano)
    dos_temas, dos_erros = temas(plano, hoje), erros()
    comeca_em, aulas_no_ciclo_2 = enfase.datas_do_plano(plano)
    return {
        "versao_schema": VERSAO_SCHEMA,
        "gerado_em": gerado_em.isoformat(timespec="seconds"),
        "hoje": hoje.isoformat(),
        "dias": dias(plano, hoje),
        "materias": das_materias,
        "blocos": dos_blocos,
        "temas": dos_temas,
        "fila_de_revisao": fila_de_revisao(plano, hoje),
        "anotacoes_por_tema": anotacoes_por_tema(plano),
        "calibracao": calibracao_(),
        "redacoes": redacoes(),
        "erros": dos_erros,
        "simulados": simulados(),
        # A decisao (PRF-131): das MESMAS linhas de cima, sem conta nova.
        "decisao": enfase.decidir(das_materias, dos_blocos, dos_temas, dos_erros, hoje,
                                  comeca_em, aulas_no_ciclo_2, plano.fim),
        "faltando": FALTANDO,
    }
