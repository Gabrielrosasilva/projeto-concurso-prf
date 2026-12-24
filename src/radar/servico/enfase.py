"""Onde por enfase (PRF-131, Etapa 5 do plano de 22/12).

O JSON de leitura (PRF-130) ja da os numeros de cada materia e tema. Este
arquivo DECIDE em cima deles: a distancia de cada materia e de cada bloco para
a meta, a amostra insuficiente separada, a materia esquecida e a recomendacao de
enfase para o Ciclo 2 e para depois dele. So propoe: nada aqui grava, e o
cronograma nunca e tocado.

Por que nenhuma conta de acerto mora aqui: a decisao recebe as MESMAS linhas
que o `servico.leitura` monta (que vem do `rendimento`, da `prontidao` e do
`metricas`). Se a tela muda a conta, a decisao muda junto. Aqui so se
subtrai a meta, se multiplica pelo peso e se ordena.

As regras (aprovadas pelo Gabriel em 23/12/2026), e onde cada uma esta:
  1. a nota que ordena e a "resposta que vale hoje" (a das telas); a primeira
     vez vem ao lado (`_linha_da_materia`);
  2. a meta e a nota liquida dos aprovados de 2021 no bloco da materia (a do
     Meu rendimento); os pontos que faltam = (meta - hoje) x itens na prova;
  3. bloco completo abaixo do minimo do edital (ou incerto) vem primeiro,
     porque elimina; bloco incompleto pede "medir", nao "reforcar";
  4. amostra abaixo do `config/amostra.yml` nao ordena nada: vai para
     "medir primeiro", pela ordem do peso na prova;
  5. esquecida = ja comecou no cronograma e esta ha mais de
     `DIAS_PARA_ESQUECER` dias sem pratica (questao real no radar ou anotada;
     a IA treina e nao conta). A que ainda nao comecou nao e esquecida;
  6. as acoes sao fixas: reforcar, retomar, medir primeiro, manter - cada uma
     com o motivo em numeros; a tendencia de 14 dias e informacao, nao ordem;
  7. junto de cada "reforcar", os assuntos mais fracos dela com amostra;
  8. o Ciclo 3 nao existe: "depois do Ciclo 2" e o mesmo ranking com os
     temas de mais erros reais (gerar o Ciclo 3 e outra etapa).
"""
from __future__ import annotations

from datetime import date

from radar.servico.materias import _achar

#: Dias sem pratica para a materia virar "esquecida". Por que 14: e a janela
#: da tendencia do Meu rendimento e o intervalo entre o R+7 e o R+21 da
#: revisao; mais que isso, a materia ja passou de uma revisao sem pratica.
DIAS_PARA_ESQUECER = 14

#: Quantas materias levam "reforcar" (as de maior distancia).
QUANTAS_REFORCAR = 3

#: Quantos assuntos (os mais fracos ou os de mais erros) junto de cada materia.
QUANTOS_TEMAS = 3

#: Os tipos de faixa que NAO dizem que a materia comecou: o diagnostico e o
#: simulado passam por tudo, e a materia nao foi estudada ainda.
FAIXAS_QUE_NAO_COMECAM = {"diagnostico", "simulado"}

AVISO_DEPOIS = ("O Ciclo 3 ainda não existe: o cronograma acaba em {fim} e depois vem o "
                "ciclo contínuo. Esta lista é o que um Ciclo 3 deveria atacar pelos números "
                "de hoje; gerar o Ciclo 3 é outra etapa, com o aval do Gabriel.")


# --- pecas pequenas ------------------------------------------------------------

def _num(valor: float) -> str:
    """1 casa, com virgula: 7.5 -> "7,5" (o texto vai para a tela)."""
    return f"{valor:.1f}".replace(".", ",")


def _data(valor: str | None) -> date | None:
    return date.fromisoformat(valor) if valor else None


def _br(d: date) -> str:
    return d.strftime("%d/%m")


# --- as materias ------------------------------------------------------------------

def _linha_da_materia(m: dict, hoje: date, comeca_em: dict, aulas_no_ciclo_2: dict) -> dict:
    """Uma materia com tudo que a decisao usa, tirado da linha da leitura."""
    vale = m["resposta_que_vale_hoje"]
    ce = vale["certo_errado"]
    meta = (m.get("meta") or {}).get("nota_liquida_pct")
    hoje_pct = ce["nota_liquida_pct"] if ce else None
    faltam = (round((meta - hoje_pct) * m["itens_na_prova"] / 100, 1)
              if meta is not None and hoje_pct is not None else None)
    primeira = m.get("primeira_vez")
    ciclo = m.get("no_ciclo") or {}
    ultima = _data(m.get("ultima_pratica"))
    comeca = comeca_em.get(m["materia"])
    if comeca is not None and comeca > hoje:
        contato = "ainda_nao_comecou"
    elif ultima is None and comeca is not None:
        contato = "sem_pratica"
    elif ultima is None:
        # Sem dia no cronograma e sem pratica: nao da para dizer que esqueci.
        contato = "sem_dado"
    elif (hoje - ultima).days > DIAS_PARA_ESQUECER:
        contato = "esquecida"
    else:
        contato = "em_dia"
    return {
        "materia": m["materia"],
        "bloco": m.get("bloco"),
        "itens_na_prova": m["itens_na_prova"],
        "nota_liquida_pct_hoje": hoje_pct,
        "nota_liquida_pct_primeira_vez": primeira["nota_liquida_pct"] if primeira else None,
        "meta_nota_liquida_pct": meta,
        "pontos_que_faltam": faltam,
        "itens_certo_errado": ce["itens"] if ce else 0,
        "amostra": vale["amostra"],
        "minimo": vale["minimo"],
        "amostra_pequena": vale["amostra_pequena"],
        "so_multipla_escolha": ce is None and bool(vale.get("multipla_escolha")),
        "tendencia_14_dias": vale.get("tendencia_14_dias"),
        # Fora da medida, so para ver: o anotado (Qconcursos) e a IA.
        "anotado_fora_do_radar": ciclo.get("anotado"),
        "treino_ia": ciclo.get("treino_ia"),
        "ultima_pratica": m.get("ultima_pratica"),
        "dias_sem_pratica": (hoje - ultima).days if ultima else None,
        "comeca_em": comeca.isoformat() if comeca else None,
        "contato": contato,
        "teorias_no_ciclo_2": aulas_no_ciclo_2.get(m["materia"], 0),
    }


def _mede(linha: dict) -> bool:
    """Entra no ranking: Certo/Errado com amostra e meta para comparar."""
    return (not linha["amostra_pequena"] and linha["nota_liquida_pct_hoje"] is not None
            and linha["pontos_que_faltam"] is not None)


def _assuntos_fracos(temas: list[dict], nomes: list[str]) -> dict[str, list[dict]]:
    """Os assuntos de pior acerto de cada materia, so os com amostra (como o
    "Estude primeiro" do Meu rendimento, aplicado por materia)."""
    por_materia: dict[str, list[dict]] = {}
    for t in temas:
        radar = t.get("radar")
        if t.get("nivel") != "assunto" or not radar or radar["amostra_pequena"]:
            continue
        if radar.get("porcentagem") is None:
            continue
        materia = _achar(t["materia"], nomes)
        if materia:
            por_materia.setdefault(materia, []).append(
                {"tema": t["tema"], "acerto_pct": radar["porcentagem"],
                 "certos": radar["certos"], "errados": radar["errados"],
                 "amostra": radar["amostra"]})
    for lista in por_materia.values():
        lista.sort(key=lambda a: (a["acerto_pct"], -a["amostra"], a["tema"]))
        del lista[QUANTOS_TEMAS:]
    return por_materia


def _temas_com_mais_erros(erros: list[dict], nomes: list[str]) -> dict[str, list[dict]]:
    """Os assuntos com mais erros REAIS de cada materia (os motivos somados;
    o chute errado ja fica fora no `metricas`). IA e anotado nao entram."""
    somas: dict[tuple, dict] = {}
    for e in erros:
        if e.get("origem") != "radar":
            continue
        materia = _achar(e.get("materia") or "", nomes)
        if not materia:
            continue
        linha = somas.setdefault((materia, e["tema"]), {"tema": e["tema"], "erros": 0,
                                                       "ultimo": None})
        linha["erros"] += e["vezes"]
        if e.get("ultima") and (linha["ultimo"] is None or e["ultima"] > linha["ultimo"]):
            linha["ultimo"] = e["ultima"]
    por_materia: dict[str, list[dict]] = {}
    for (materia, _), linha in somas.items():
        por_materia.setdefault(materia, []).append(linha)
    for lista in por_materia.values():
        lista.sort(key=lambda t: (-t["erros"], t["tema"]))
        del lista[QUANTOS_TEMAS:]
    return por_materia


# --- os blocos --------------------------------------------------------------------

def _linha_do_bloco(b: dict, materias: list[dict]) -> dict:
    hoje = b.get("hoje")
    pontos = hoje["pontos"] if hoje else None
    minimo, meta = b.get("minimo_do_edital_2021"), b.get("meta")
    return {
        "bloco": b["bloco"],
        "itens_na_prova": b["itens_na_prova"],
        "itens_com_amostra": b["itens_com_amostra"],
        "completo": b["completo"],
        "pontos_hoje": pontos,
        "margem_95": hoje["margem_95"] if hoje else None,
        "pontos_primeira_vez": (b.get("primeira_vez") or {}).get("pontos"),
        "margem_95_primeira_vez": (b.get("primeira_vez") or {}).get("margem_95"),
        "minimo_do_edital_2021": minimo,
        "meta": meta,
        "falta_para_o_minimo": (round(max(0.0, minimo - pontos), 1)
                                if minimo is not None and pontos is not None else None),
        "falta_para_a_meta": (round(meta - pontos, 1)
                              if meta is not None and pontos is not None else None),
        "situacao": b["situacao"],
        "materias_sem_amostra": [m["materia"] for m in materias
                                 if (b["bloco"] == "total" or m["bloco"] == b["bloco"])
                                 and not _mede(m) and m["itens_na_prova"]],
    }


#: A ordem dos blocos no ranking: o que elimina primeiro.
ORDEM_DA_SITUACAO = {"abaixo": 0, "incerto": 1, "incompleto": 2, "acima": 3}


# --- as recomendacoes -----------------------------------------------------------

def _motivo_da_materia(m: dict) -> str:
    texto = (f"{m['materia']}: faltam {_num(m['pontos_que_faltam'])} pontos na prova "
             f"(nota líquida de {m['nota_liquida_pct_hoje']}% hoje contra a meta de "
             f"{m['meta_nota_liquida_pct']}%, {m['itens_na_prova']} itens na prova, "
             f"amostra de {m['amostra']} itens")
    if m["nota_liquida_pct_primeira_vez"] is not None:
        texto += f"; {m['nota_liquida_pct_primeira_vez']}% na primeira vez"
    if m["tendencia_14_dias"]:
        texto += f"; tendência de 14 dias: {m['tendencia_14_dias']}"
    return texto + ")."


def _numeros(m: dict) -> dict:
    """Os numeros que sustentam a recomendacao de uma materia."""
    return {k: m[k] for k in ("nota_liquida_pct_hoje", "nota_liquida_pct_primeira_vez",
                              "meta_nota_liquida_pct", "pontos_que_faltam", "itens_na_prova",
                              "amostra", "minimo", "tendencia_14_dias", "dias_sem_pratica")}


def _recomendacoes_do_ciclo_2(blocos: list[dict], ranking: list[dict],
                              pequenas: list[dict], linhas: list[dict],
                              fracos: dict) -> list[dict]:
    saida: list[dict] = []

    # 1. O bloco que elimina (so com o bloco inteiro medido).
    for b in blocos:
        if b["bloco"] == "total" or b["situacao"] not in ("abaixo", "incerto"):
            continue
        porque = ("a projeção fica abaixo do mínimo, que elimina" if b["situacao"] == "abaixo"
                  else "o intervalo cruza o mínimo, que elimina")
        saida.append({
            "acao": "reforcar_bloco", "bloco": b["bloco"],
            "motivo": (f"Bloco {b['bloco']}: projeta {_num(b['pontos_hoje'])} ± "
                       f"{_num(b['margem_95'])} hoje e {_num(b['pontos_primeira_vez'])} ± "
                       f"{_num(b['margem_95_primeira_vez'])} na primeira vez, contra o mínimo de "
                       f"{b['minimo_do_edital_2021']} do edital 2021; {porque}."),
            "numeros": {k: b[k] for k in ("pontos_hoje", "margem_95", "pontos_primeira_vez",
                                          "margem_95_primeira_vez", "minimo_do_edital_2021",
                                          "falta_para_o_minimo", "meta", "itens_com_amostra",
                                          "itens_na_prova")}})

    # 2. Reforcar: as de maior distancia, com amostra.
    for m in [m for m in ranking if m["pontos_que_faltam"] > 0][:QUANTAS_REFORCAR]:
        motivo = _motivo_da_materia(m)
        if not m["teorias_no_ciclo_2"]:
            motivo += (" Não tem teoria nova no Ciclo 2: a ênfase vai na manutenção "
                       "da manhã e nas revisões.")
        saida.append({"acao": "reforcar", "materia": m["materia"], "motivo": motivo,
                      "numeros": _numeros(m), "assuntos_mais_fracos": fracos.get(m["materia"], [])})

    # 3. Retomar: a esquecida (ja comecou, sem pratica ha mais de 14 dias).
    for m in linhas:
        if m["contato"] not in ("esquecida", "sem_pratica"):
            continue
        if m["contato"] == "esquecida":
            motivo = (f"{m['materia']}: {m['dias_sem_pratica']} dias sem prática "
                      f"(a última foi em {_br(_data(m['ultima_pratica']))}; o limite é "
                      f"{DIAS_PARA_ESQUECER}).")
        else:
            motivo = (f"{m['materia']}: começou no cronograma em "
                      f"{_br(_data(m['comeca_em']))} e ainda não tem prática.")
        saida.append({"acao": "retomar", "materia": m["materia"], "motivo": motivo,
                      "numeros": _numeros(m)})

    # 4. Medir o bloco incompleto e as materias sem amostra.
    for b in blocos:
        if b["bloco"] == "total" or b["situacao"] != "incompleto":
            continue
        texto = (f"Bloco {b['bloco']}: só {b['itens_com_amostra']} dos {b['itens_na_prova']} "
                 f"itens têm amostra")
        if b["pontos_hoje"] is not None:
            texto += (f"; esses projetam {_num(b['pontos_hoje'])} ± {_num(b['margem_95'])} "
                      f"contra o mínimo de {b['minimo_do_edital_2021']}")
        texto += ". Não há evidência suficiente para dizer se ele passa do mínimo."
        saida.append({"acao": "medir_bloco", "bloco": b["bloco"], "motivo": texto,
                      "numeros": {k: b[k] for k in ("pontos_hoje", "margem_95",
                                                    "minimo_do_edital_2021", "itens_com_amostra",
                                                    "itens_na_prova", "materias_sem_amostra")}})
    for m in pequenas:
        if m["so_multipla_escolha"]:
            sobre = "só tem múltipla escolha de outra banca, que não mede o Cebraspe"
        else:
            sobre = f"{m['amostra']} itens de Certo/Errado, o mínimo é {m['minimo']}"
        motivo = (f"{m['materia']} ({m['itens_na_prova']} itens na prova): {sobre}. "
                  f"Não há evidência suficiente para ordenar.")
        if m["contato"] == "ainda_nao_comecou":
            motivo += f" Começa em {_br(_data(m['comeca_em']))}."
        saida.append({"acao": "medir_primeiro", "materia": m["materia"], "motivo": motivo,
                      "numeros": _numeros(m)})

    # 5. Manter: ja na meta, com amostra.
    for m in ranking:
        if m["pontos_que_faltam"] <= 0:
            saida.append({"acao": "manter", "materia": m["materia"],
                          "motivo": (f"{m['materia']}: {m['nota_liquida_pct_hoje']}% hoje, "
                                     f"na meta de {m['meta_nota_liquida_pct']}% "
                                     f"(amostra de {m['amostra']} itens)."),
                          "numeros": _numeros(m)})
    return saida


def _recomendacoes_depois(ranking: list[dict], pequenas: list[dict],
                          mais_erros: dict) -> list[dict]:
    saida = [{"acao": "reforcar", "materia": m["materia"], "motivo": _motivo_da_materia(m),
              "numeros": _numeros(m), "temas_com_mais_erros": mais_erros.get(m["materia"], [])}
             for m in ranking if m["pontos_que_faltam"] > 0]
    saida += [{"acao": "medir_primeiro", "materia": m["materia"],
               "motivo": (f"{m['materia']} ({m['itens_na_prova']} itens na prova): amostra "
                          f"de {m['amostra']}, o mínimo é {m['minimo']}."),
               "numeros": _numeros(m), "temas_com_mais_erros": mais_erros.get(m["materia"], [])}
              for m in pequenas]
    return saida


# --- a decisao inteira ------------------------------------------------------------

def decidir(materias: list[dict], blocos: list[dict], temas: list[dict], erros: list[dict],
            hoje: date, comeca_em: dict | None = None, aulas_no_ciclo_2: dict | None = None,
            fim_do_plano: date | None = None) -> dict:
    """A decisao, das linhas que o `servico.leitura` ja montou.

    `comeca_em`: o primeiro dia de cada materia no cronograma.
    `aulas_no_ciclo_2`: quantas faixas de teoria ela tem no Ciclo 2.
    Funcao pura (sem banco nem arquivo): o teste passa tudo fixo."""
    comeca_em = comeca_em or {}
    aulas_no_ciclo_2 = aulas_no_ciclo_2 or {}
    linhas = [_linha_da_materia(m, hoje, comeca_em, aulas_no_ciclo_2) for m in materias
              if m["itens_na_prova"]]
    nomes = [m["materia"] for m in linhas]

    ranking = sorted([m for m in linhas if _mede(m)],
                     key=lambda m: (-m["pontos_que_faltam"], -m["itens_na_prova"], m["materia"]))
    pequenas = sorted([m for m in linhas if not _mede(m)],
                      key=lambda m: (-m["itens_na_prova"], m["materia"]))
    dos_blocos = sorted([_linha_do_bloco(b, linhas) for b in blocos],
                        key=lambda b: (b["bloco"] == "total",
                                       ORDEM_DA_SITUACAO.get(b["situacao"], 9),
                                       -(b["falta_para_a_meta"] or 0), b["bloco"]))
    fracos = _assuntos_fracos(temas, nomes)
    mais_erros = _temas_com_mais_erros(erros, nomes)

    return {
        "so_propoe": True,
        "regras": {"ordena_por": "nota líquida da resposta que vale hoje",
                   "pontos_que_faltam": "(meta líquida do bloco − nota líquida de hoje) × itens na prova",
                   "dias_para_esquecer": DIAS_PARA_ESQUECER,
                   "contato_que_conta": "questão real no radar ou anotada; a IA não conta",
                   "quantas_reforcar": QUANTAS_REFORCAR},
        "blocos": dos_blocos,
        "ranking_das_materias": ranking,
        "amostra_pequena": pequenas,
        "esquecidas": [m["materia"] for m in linhas if m["contato"] in ("esquecida", "sem_pratica")],
        "ainda_nao_comecaram": [{"materia": m["materia"], "comeca_em": m["comeca_em"]}
                                for m in linhas if m["contato"] == "ainda_nao_comecou"],
        "recomendacoes": {
            "ciclo_2": _recomendacoes_do_ciclo_2(dos_blocos, ranking, pequenas, linhas, fracos),
            "depois_do_ciclo_2": {
                "aviso": AVISO_DEPOIS.format(fim=fim_do_plano.strftime("%d/%m/%Y")
                                             if fim_do_plano else "o fim do plano"),
                "lista": _recomendacoes_depois(ranking, pequenas, mais_erros),
            },
        },
    }


# --- do plano: quando cada materia comeca ---------------------------------------------

def datas_do_plano(plano) -> tuple[dict, dict]:
    """O primeiro dia de cada materia no cronograma e quantas faixas de teoria
    ela tem no Ciclo 2 (a etapa "Ciclo 2" do mapa; sem ela, nenhuma)."""
    comeca_em: dict = {}
    for dia in plano.dias:
        for f in dia.faixas():
            if f.materia and f.tipo not in FAIXAS_QUE_NAO_COMECAM:
                if f.materia not in comeca_em or dia.data < comeca_em[f.materia]:
                    comeca_em[f.materia] = dia.data
    ciclo_2 = next((e for e in plano.mapa if e.nome == "Ciclo 2"), None)
    aulas: dict = {}
    if ciclo_2 is not None:
        for dia in plano.dias:
            if ciclo_2.contem(dia.data):
                for f in dia.faixas():
                    if f.materia and f.tipo == "teoria":
                        aulas[f.materia] = aulas.get(f.materia, 0) + 1
    return comeca_em, aulas


def montar(plano=None, hoje: date | None = None) -> dict:
    """A decisao de hoje, para a tela (o JSON a monta das linhas que ja tem)."""
    from radar import cronograma as plano_de_estudo
    from radar.servico import cronograma as diario
    from radar.servico import leitura

    plano = plano or plano_de_estudo.carregar()
    hoje = hoje or diario.hoje_local()
    comeca_em, aulas = datas_do_plano(plano)
    return decidir(leitura.materias_(plano, hoje), leitura.blocos(plano),
                   leitura.temas(plano, hoje), leitura.erros(), hoje,
                   comeca_em, aulas, plano.fim)
