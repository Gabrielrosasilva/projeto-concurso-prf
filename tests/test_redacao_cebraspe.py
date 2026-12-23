"""A aba Redacao no criterio do Cebraspe (PRF-37).

O que estes testes seguram:
  - a conta e NPD = NC - 4 x NE / TL (edital 2021, 10.6.4), sem minimo de linhas;
  - a NC sai dos conceitos (0 a 3) dos quesitos, e conceito fora da escala e recusado;
  - o pedido de correcao leva os quesitos do tema e o formato por conceitos;
  - a tela da aba e a da correcao mostram a regra do Cebraspe;
  - os textos motivadores do PRF/config/redacao.yml sao literais da lei (so onde
    as copias locais da lei existem: elas ficam fora do git).

Le o PRF/config/redacao.yml versionado; os dados vao para o tmp_path. Nada de
internet nem do dia de hoje.
"""
import json
import re
import shutil
from datetime import date

import pytest
import yaml
from fastapi.testclient import TestClient

from radar import config
from radar import redacao as regras
from radar.servico import manual
from radar.servico import redacao as servico_redacao
from radar.web.app import app

CONFIG_PRF = config.RAIZ / "PRF" / "config"
CEBRASPE = {"linhas_minimo": 0, "linhas_maximo": 30, "nota_maxima": 20, "nota_minima": 10,
            "fator_dos_erros": 4, "conceito_maximo": 3}
SABADO = date(2027, 1, 9)
TEMA = "O combate às infrações de trânsito nas rodovias federais brasileiras"


def _correcao(*conceitos, **extra) -> dict:
    return {"criterios": [{"criterio": f"2.{i} Aspecto {i}", "nota": c, "comentario": "porque sim"}
                          for i, c in enumerate(conceitos, start=1)],
            "erros": [{"trecho": "haviam", "correcao": "havia", "regra": "haver impessoal",
                       "tipo": "concordância"}],
            "apresentacao": {"comentario": "Cinco parágrafos.", "problemas": ["Conclusão curta."]},
            **extra}


@pytest.fixture
def prf(banco_temporario, tmp_path, monkeypatch):
    """O redacao.yml e o cronograma da PRF, com os dados numa copia no tmp_path
    (o cronograma aponta para a arvore da PRF)."""
    for arquivo in (config.RAIZ / "data").glob("*.json"):
        shutil.copy2(arquivo, tmp_path / arquivo.name)
    (tmp_path / "redacoes.json").unlink(missing_ok=True)
    # O caderno oficial so existe nesta maquina (fora do git): o teste nao depende dele.
    (tmp_path / "propostas_da_prf.json").unlink(missing_ok=True)
    monkeypatch.setenv("RADAR_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RADAR_CONFIG_DIR", str(CONFIG_PRF))
    monkeypatch.delenv("RADAR_ANTHROPIC_KEY", raising=False)
    return tmp_path


# --- a conta -----------------------------------------------------------------

def test_cada_erro_vale_4_sobre_as_linhas():
    n = regras.nota(15, 6, 30, CEBRASPE)
    assert (n.fator, n.bruta, n.final) == (4.0, 14.2, 14.2)    # 15 - 4 x 6 / 30


def test_sem_minimo_de_linhas_nao_ha_desconto():
    n = regras.nota(15, 3, 12, CEBRASPE)
    assert (n.linhas_faltando, n.desconto, n.final) == (0, 0.0, 14.0)


def test_abaixo_de_10_elimina_e_negativa_vira_zero():
    assert not regras.nota(11, 9, 20, CEBRASPE).aprovada          # 11 - 1,8 = 9,2
    assert regras.nota(2, 30, 20, CEBRASPE).final == 0.0


# --- os conceitos --------------------------------------------------------------

def test_a_nc_sai_dos_conceitos_e_a_da_ia_nao_vale():
    c = regras.conferir_correcao(_correcao(3, 2, 1, nota_conteudo=19), CEBRASPE)
    assert c.por_conceitos and c.nota_conteudo == 13.33           # 20 x 6 / 9
    assert c.apresentacao == {"comentario": "Cinco parágrafos.", "problemas": ["Conclusão curta."]}


@pytest.mark.parametrize("conceito", [4, 2.5, -1])
def test_conceito_fora_da_escala_e_recusado(conceito):
    with pytest.raises(regras.RespostaInvalida, match="inteiro de 0 a 3"):
        regras.conferir_correcao(_correcao(3, conceito, 1), CEBRASPE)


# --- os pesos do caderno (PRF-70) ----------------------------------------------

COM_APRESENTACAO = {**CEBRASPE, "apresentacao_maxima": 1}


def _com_apresentacao(nota, *conceitos):
    return _correcao(*conceitos, apresentacao={"nota": nota, "comentario": "Ok.", "problemas": []})


def test_cada_aspecto_vale_o_que_o_caderno_diz():
    # 2019: 7, 6 e 6. Conceitos 3, 2 e 2 = 7 + 4 + 4; mais 0,5 da apresentacao.
    c = regras.conferir_correcao(_com_apresentacao(0.5, 3, 2, 2), COM_APRESENTACAO, [7, 6, 6])
    assert c.nota_conteudo == 15.5
    assert [(x["valor"], x["pontos"]) for x in c.criterios] == [(7, 7.0), (6, 4.0), (6, 4.0)]
    assert c.apresentacao["nota"] == 0.5 and c.apresentacao["maxima"] == 1
    # 2021: 5, 5 e 9. O aspecto das acoes pesa quase o dobro.
    c = regras.conferir_correcao(_com_apresentacao(1, 1, 1, 3), COM_APRESENTACAO, [5, 5, 9])
    assert c.nota_conteudo == 13.33                                  # 1 + 5/3 + 5/3 + 9


def test_tema_sem_valor_divide_os_19_pontos_igual():
    c = regras.conferir_correcao(_com_apresentacao(1, 3, 3, 3), COM_APRESENTACAO)
    assert c.nota_conteudo == 20.0 and c.criterios[0]["valor"] == 6.33


@pytest.mark.parametrize("apresentacao, erro", [({"comentario": "Ok."}, "falta a nota da apresentação"),
                                                 ({"nota": 1.5}, "de 0 a 1")])
def test_a_nota_da_apresentacao_e_obrigatoria_e_vai_ate_1(apresentacao, erro):
    with pytest.raises(regras.RespostaInvalida, match=erro):
        regras.conferir_correcao(_correcao(3, 2, 2, apresentacao=apresentacao), COM_APRESENTACAO, [7, 6, 6])


def test_na_aocp_continua_valendo_a_nota_de_conteudo():
    aocp = {k: v for k, v in CEBRASPE.items() if k not in ("fator_dos_erros", "conceito_maximo")}
    c = regras.conferir_correcao(_correcao(3, 2, nota_conteudo=14.5), aocp)
    assert not c.por_conceitos and c.nota_conteudo == 14.5


# --- o pedido e as telas -------------------------------------------------------

def test_o_pedido_leva_os_quesitos_e_o_formato_por_conceitos(prf):
    lote = servico_redacao.montar_lote(servico_redacao.TIPO_CORRECAO, TEMA, SABADO,
                                       "Meu texto.", 28)
    pedido = lote["pedidos"][0]
    assert len(pedido["quesitos"]) == 3 and pedido["quesitos"][0].startswith("2.1")
    assert len(pedido["textos_motivadores"]) == 2
    assert pedido["valores"] == [7, 6, 6]                     # o caderno de 2019 (PRF-70)
    formato = lote["formato_da_resposta"]["respostas"][0]["correcao"]
    assert "nota_conteudo" not in formato and "apresentacao" in formato
    assert "examinador do Cebraspe" in lote["como_responder"]


def test_a_aba_mostra_a_regra_do_cebraspe(prf):
    texto = TestClient(app).get("/redacao?data=2026-12-05").text
    assert "NC − 4 × NE ÷ TL" in texto and "até 30 linhas" in texto
    assert "medidas que a Polícia Rodoviária Federal adota" in texto      # o comando do tema
    assert "O esqueleto de 5 parágrafos" in texto
    assert "AOCP" not in texto and "PMSC" not in texto


def test_a_correcao_importada_mostra_os_conceitos_e_o_fator(prf):
    servico_redacao.escrever_pedido(servico_redacao.TIPO_CORRECAO, TEMA, SABADO,
                                    "Haviam muitas infrações.", 28)
    lote = json.loads(manual.caminho_do_pedido().read_text(encoding="utf-8"))
    resposta = manual.caminho_do_pedido().with_name("resposta_ia.json")
    resposta.write_text(json.dumps({"lote": lote["lote"], "modelo": "claude-opus-5-5",
                                    "respostas": [{"id": "r1", "correcao": _com_apresentacao(1, 3, 2, 2)}]},
                                   ensure_ascii=False), encoding="utf-8")
    manual.importar(resposta)

    salvo = servico_redacao.historico()[0]
    assert salvo["nota"]["fator"] == 4.0 and salvo["nota_conteudo"] == 16.0    # 1 + 7 + 4 + 4
    assert salvo["nota"]["final"] == 15.86                                       # 16 - 4 x 1 / 28
    pagina = TestClient(app).get(f"/redacao/{salvo['id']}").text
    assert "4 × NE 1 ÷ TL 28" in pagina and "Por quesito" in pagina and "de 3" in pagina
    assert "7,00 de 7" in pagina and "4,00 de 6" in pagina and "1 de 1" in pagina
    assert "Apresentação e estrutura textual" in pagina and "AOCP" not in pagina



# --- a auditoria de 23/12/2026 (PRF-125, Etapa 3 do plano de 22/12) ------------

def _importar_uma(prf, conceitos=(1, 1, 1, 1), erros=None):
    servico_redacao.escrever_pedido(servico_redacao.TIPO_CORRECAO, TEMA, SABADO,
                                    "Haviam muitas infrações.", 27)
    lote = json.loads(manual.caminho_do_pedido().read_text(encoding="utf-8"))
    correcao = _com_apresentacao(*conceitos)
    correcao["paragrafo_reescrito"] = "O paragrafo do corretor."
    if erros is not None:
        correcao["erros"] = erros
    resposta = manual.caminho_do_pedido().with_name("resposta_ia.json")
    resposta.write_text(json.dumps({"lote": lote["lote"], "modelo": "claude-opus-5-5",
                                    "respostas": [{"id": "r1", "correcao": correcao}]},
                                   ensure_ascii=False), encoding="utf-8")
    manual.importar(resposta)
    return servico_redacao.historico()[0]


def test_a_conta_de_12_12_pela_formula_do_edital():
    """A redacao de 12/12: conceitos 1, 1 e 1 nos valores 5, 5 e 9, apresentacao
    0,5, 18 erros em 27 linhas. NC 6,83; NPD = 6,83 - 4 x 18 / 27 = 4,16."""
    nc = regras.nc_pelos_conceitos([1, 1, 1], CEBRASPE, [5, 5, 9], apresentacao=0.5)
    assert nc == 6.83
    assert regras.nota(nc, 18, 27, CEBRASPE).final == 4.16
    # Mesmo sem nenhum erro, a NC de 6,83 fica abaixo dos 10: o que derruba e o conteudo.
    assert not regras.nota(nc, 0, 27, CEBRASPE).aprovada


def test_a_propriedade_vocabular_e_tipo_de_erro_do_edital():
    item = _com_apresentacao(1, 1, 1)
    item["erros"] = [{"trecho": "infligir a lei", "correcao": "infringir a lei", "regra": "infligir é aplicar pena",
                      "tipo": "Propriedade vocabular"}]
    assert regras.conferir_correcao(item, {**CEBRASPE, "apresentacao_maxima": 1},
                                    [5, 5, 9]).erros[0]["tipo"] == "propriedade vocabular"


def test_o_historico_mostra_nc_ne_tl_e_os_quesitos(prf):
    _importar_uma(prf)
    pagina = TestClient(app).get("/redacao?data=2027-01-13").text            # quarta
    historico = pagina[pagina.index('id="historico"'):]
    assert "<th class=\"ds-n\">NC</th>" in historico and "<th class=\"ds-n\">TL</th>" in historico
    assert "2.1: 1/3" in historico and "apres.: 1/1" in historico
    assert "Terça: reescreva" not in pagina                                   # so na terca
    assert "O que é quesito" in pagina and "Reescrita: o passo a passo" in pagina


def test_na_terca_o_guia_de_reescrita_abre_no_topo(prf):
    salva = _importar_uma(prf)
    pagina = TestClient(app).get("/redacao?data=2027-01-12").text            # terca
    assert pagina.index("Terça: reescreva") < pagina.index('id="tema"')
    assert '<details class="guia-de-reescrita" open' in pagina and f"/redacao/{salva['id']}" in pagina
    assert "Nunca copie o texto que a IA escreveu" in pagina


def test_o_paragrafo_do_corretor_fica_fechado_ate_reescrever(prf):
    salva = _importar_uma(prf)
    pagina = TestClient(app).get(f"/redacao/{salva['id']}").text
    trecho = pagina[pagina.index('id="reescrita"'):]
    assert (trecho.index("<details>") < trecho.index("Como o corretor o escreveria")
            < trecho.index("O paragrafo do corretor.") < trecho.index("</details>", trecho.index("Como o corretor")))
    assert "O que é quesito" in pagina


# --- as discursivas da PRF como cairam (PRF-69) --------------------------------

#: A discursiva de 2021, na semana 2.
TEMA_2021 = "A inovação legislativa como instrumento para a redução dos acidentes de transporte terrestre (ATT)"


def _propostas_de_teste() -> dict:
    return {"procedencia": "Fixture.", "propostas": [
        {"tema": TEMA, "comando": "Fixture: o comando da prova de 2019.",
         "textos": [{"tipo": "prova", "url": "https://exemplo.invalid/caderno.pdf",
                     "fonte": "Fixture: a fonte da banca", "texto": "Fixture: o fragmento 1."},
                    {"tipo": "prova", "url": "https://exemplo.invalid/caderno.pdf",
                     "fonte": "Fixture: a fonte da banca", "texto": "Fixture: o fragmento 2."}]}]}


def test_as_duas_primeiras_semanas_sao_as_discursivas_da_prf(prf):
    cliente = TestClient(app)
    assert TEMA in cliente.get("/redacao?data=2026-12-05").text
    assert TEMA_2021 in cliente.get("/redacao?data=2026-12-12").text


def test_com_o_caderno_local_a_proposta_e_a_da_prova(prf):
    (prf / "propostas_da_prf.json").write_text(
        json.dumps(_propostas_de_teste(), ensure_ascii=False), encoding="utf-8")
    pagina = TestClient(app).get("/redacao?data=2026-12-05").text
    assert "Fixture: o fragmento 1." in pagina and "Fixture: o comando da prova de 2019." in pagina
    assert "Texto da prova oficial da PRF" in pagina and "o caderno oficial da prova" in pagina
    pedido = servico_redacao.montar_lote(servico_redacao.TIPO_CORRECAO, TEMA, SABADO,
                                         "Meu texto.", 28)["pedidos"][0]
    assert [x["texto"] for x in pedido["textos_motivadores"]] == ["Fixture: o fragmento 1.",
                                                                   "Fixture: o fragmento 2."]
    # Os outros temas nao mudam: continuam com os textos de lei do redacao.yml.
    assert "Fixture" not in TestClient(app).get("/redacao?data=2026-12-19").text


def test_o_caderno_local_fica_fora_do_git():
    assert "data/propostas_da_prf.json" in (config.RAIZ / ".gitignore").read_text(encoding="utf-8")


# --- os textos motivadores sao literais ----------------------------------------

def _texto_da_lei(arquivo):
    corpo = arquivo.read_bytes()
    html = corpo.decode("latin-1") if corpo.count(b"\xc3") < 50 else corpo.decode("utf-8", "replace")
    texto = re.sub(r"<[^>]+>", " ", html).replace("\xa0", " ")
    # As notas da compilacao ("(Redação dada pela Lei...)") saem: nao sao da lei.
    texto = re.sub(r"\([^()]*(redação|Redação|acrescid|Acrescid|Vide|Inciso|Parágrafo|Caput|“Caput”|"
                   r"Pena|Infração|Penalidade|Medida)[^()]*\)", " ", texto)
    return re.sub(r"\s+", " ", texto)


#: O comeco do campo `lei` de cada texto motivador -> a copia local da compilacao da
#: Camara (fontes/leis/ veio da PMSC; leis/ foi baixada para a PRF, PRF-71).
LEIS_LOCAIS = {
    "CF": config.RAIZ / "fontes" / "leis" / "cf-1988-camara.html",
    "Código de Trânsito": config.RAIZ / "fontes" / "leis" / "ctb-lei-9503-1997-camara.html",
    "Código Penal": config.RAIZ / "leis" / "cp-dl-2848-1940-camara.html",
    "Lei nº 11.343": config.RAIZ / "leis" / "lei-11343-2006-camara.html",
    "Estatuto da Criança": config.RAIZ / "leis" / "lei-8069-1990-camara.html",
    "Lei nº 13.675": config.RAIZ / "leis" / "lei-13675-2018-camara.html",
    "Lei nº 9.605": config.RAIZ / "leis" / "lei-9605-1998-camara.html",
}


def test_os_textos_motivadores_sao_literais_da_lei():
    if not all(arquivo.exists() for arquivo in LEIS_LOCAIS.values()):
        pytest.skip("as cópias locais da lei (fontes/leis/ e leis/) ficam fora do git")
    textos = {}
    dados = yaml.safe_load((CONFIG_PRF / "redacao.yml").read_text(encoding="utf-8"))
    for tema in dados["temas"]:
        for x in tema.get("textos") or []:    # o tema de treino nao tem texto (PRF-117)
            if x.get("tipo") == "ia":       # o texto curto da IA: test_os_textos_da_ia_...
                continue
            prefixo = next((p for p in LEIS_LOCAIS if x["lei"].startswith(p)), None)
            assert prefixo, ("lei sem cópia local conhecida", x["lei"])
            if prefixo not in textos:
                textos[prefixo] = _texto_da_lei(LEIS_LOCAIS[prefixo])
            for pedaco in (p.strip(" ;") for p in x["texto"].split("[...]")):
                if pedaco:
                    assert " ".join(pedaco.split()) in textos[prefixo], (x["lei"], pedaco[:80])


# --- o texto curto da IA (PRF-70) ----------------------------------------------

def test_os_textos_da_ia_sao_curtos_sem_numero_e_com_procedencia():
    """No estilo dos fragmentos da prova: um paragrafo curto sobre o assunto, sem
    dica e sem numero (dado inventado nao entra), com o modelo e a data."""
    dados = yaml.safe_load((CONFIG_PRF / "redacao.yml").read_text(encoding="utf-8"))
    da_ia = [(tema, x) for tema in dados["temas"] for x in tema["textos"] if x.get("tipo") == "ia"]
    propostos = [tema for tema in dados["temas"] if "proposto pelo Claude" in tema["origem"]]
    assert len(da_ia) == len(propostos) == 28          # um em cada tema que nao e prova real
    aberturas = set()
    for tema, x in da_ia:
        assert "claude-opus-5-5" in x["fonte"] and "2026" in x["fonte"], tema["tema"]
        assert not re.search(r"\d", x["texto"]), tema["tema"]
        assert len(x["texto"].split()) <= 90, tema["tema"]
        assert not re.match(r"(A|O)\s+(Lei|Código|Constituição|CTB)\b", x["texto"]), tema["tema"]
        aberturas.add(" ".join(x["texto"].split()[:4]))
    assert len(aberturas) == len(da_ia)                 # nenhuma abertura repetida


def test_o_texto_da_ia_aparece_com_o_selo_e_vai_no_pedido(prf):
    pagina = TestClient(app).get("/redacao?data=2027-01-09").text      # o celular
    assert "TEXTO 3" in pagina and "Texto escrito pela IA, no estilo dos fragmentos da prova" in pagina
    pedido = servico_redacao.montar_lote(
        servico_redacao.TIPO_CORRECAO, "O uso do celular ao volante e a segurança nas rodovias federais",
        SABADO, "Meu texto.", 28)["pedidos"][0]
    assert len(pedido["textos_motivadores"]) == 3 and pedido["textos_motivadores"][2]["tipo"] == "ia"


# --- os 20 temas novos (PRF-71) ------------------------------------------------

def _temas_de_sabado(dados):
    return [t for t in dados["temas"] if not regras.sim(t.get("treino"))]


def test_os_temas_novos_vao_nos_sabados_7_a_12_e_de_marco_a_junho(prf):
    """PRF-117: 6 dos 20 temas da PRF-71 foram para as semanas 7 a 12 (no lugar da 2a
    versao), e os 14 outros vao de 27/3 a 26/6/2027. Depois do Ciclo 2 o cronograma
    acaba (semana 16); a aba acha o tema pela data."""
    dados = yaml.safe_load((CONFIG_PRF / "redacao.yml").read_text(encoding="utf-8"))
    sabados = _temas_de_sabado(dados)
    no_ciclo = [t for t in sabados if "2027-01-16" <= t["data"] <= "2027-02-20"]
    depois = [t for t in sabados if t["data"] >= "2027-03-27"]
    assert len(no_ciclo) == 6 and len(depois) == 14 and max(t["data"] for t in depois) == "2027-06-26"
    novos = no_ciclo + depois
    datas = [date.fromisoformat(t["data"]) for t in sabados]
    assert all(d.weekday() == 5 for d in datas) and len(set(datas)) == len(datas) == 30
    assert len({t["tema"] for t in dados["temas"]}) == len(dados["temas"])
    assert all(len(t["quesitos"]) == 3 and len(t["textos"]) == 3 for t in novos)
    pagina = TestClient(app).get("/redacao?data=2027-01-30").text
    assert "O tráfico de drogas e de armas pelas rodovias federais" in pagina
    assert "Lei nº 11.343/2006" in pagina and "TEXTO 3" in pagina


# --- o treino de terca e o sabado para valer (PRF-117) ----------------------------

CINTO = "O uso do cinto de segurança por todos os ocupantes dos veículos"


def test_os_temas_de_treino_sao_15_dias_uteis_e_nenhum_e_tema_de_sabado():
    dados = yaml.safe_load((CONFIG_PRF / "redacao.yml").read_text(encoding="utf-8"))
    treino = [t for t in dados["temas"] if regras.sim(t.get("treino"))]
    assert len(treino) == 15
    datas = [date.fromisoformat(t["data"]) for t in treino]
    # Terca, e a quarta 10/02/2027 (a terca e Carnaval).
    assert all(d.weekday() == 1 or d == date(2027, 2, 10) for d in datas) and len(set(datas)) == 15
    assert not {t["tema"] for t in treino} & {t["tema"] for t in _temas_de_sabado(dados)}
    for t in treino:
        assert "claude-opus-5-5" in t["origem"] and "01/12/2026" in t["origem"], t["tema"]
        assert len(t["quesitos"]) == 3 and t["textos"] == [], t["tema"]
        # So o tema e os 3 aspectos: nenhum artigo de lei, nenhum numero alem dos aspectos.
        assert "art." not in t["comando"], t["tema"]
        assert re.findall(r"\d+", t["comando"]) == ["1", "2", "3"], t["tema"]
    assert dados["treino"]["regras"] and dados["treino"]["minutos"] == 60


def test_de_segunda_a_sexta_a_aba_mostra_o_treino_e_nao_o_tema_de_sabado(prf):
    cliente = TestClient(app)
    for dia in ("2026-12-07", "2026-12-08", "2026-12-10"):       # segunda, terca e quinta
        proposta = _proposta(cliente.get(f"/redacao?data={dia}").text)
        assert "cinto de segurança" in proposta and "inovação legislativa" not in proposta, dia
        assert COMANDO_2021 not in proposta and "fora da nota" in proposta, dia
    proposta = _proposta(cliente.get("/redacao?data=2026-12-12").text)     # o sabado
    assert COMANDO_2021 in proposta and "cinto de segurança" not in proposta


#: Um pedaco do comando de 2021 (o repertorio, que toda pagina mostra, cita a Lei Seca).
COMANDO_2021 = "efeitos da previsão de crimes de trânsito e da Lei Seca"


def _proposta(pagina: str) -> str:
    """O cartao do tema da vez (a lista dos temas do plano vem depois)."""
    return pagina[:pagina.index("Os temas do plano")]


def test_o_me_da_ideias_do_tema_de_sabado_so_abre_depois_da_correcao(prf):
    cliente = TestClient(app)
    pagina = cliente.get("/redacao?data=2026-12-12").text
    assert 'action="/redacao/ideias"' not in pagina and "abre depois da correção" in pagina
    resposta = cliente.post("/redacao/ideias", data={"tema": TEMA_2021, "data": "2026-12-12"},
                            follow_redirects=False)
    assert resposta.status_code == 400 and "abrem depois da correção" in resposta.text
    # O comando `radar redacao --ideias` passa pelo mesmo pedido.
    with pytest.raises(ValueError, match="depois da correção"):
        servico_redacao.escrever_pedido(servico_redacao.TIPO_IDEIAS, TEMA_2021, date(2026, 12, 12))
    # Com a redacao corrigida, abre.
    (prf / "redacoes.json").write_text(json.dumps(
        {"redacoes": [{"id": "r1", "tema": TEMA_2021, "data": "2026-12-12"}], "ideias": []}),
        encoding="utf-8")
    assert servico_redacao.ideias_liberadas(TEMA_2021)


def test_o_me_da_ideias_do_treino_abre_sempre(prf):
    cliente = TestClient(app)
    assert 'action="/redacao/ideias"' in cliente.get("/redacao?data=2026-12-08").text
    resposta = cliente.post("/redacao/ideias", data={"tema": CINTO, "data": "2026-12-08"},
                            follow_redirects=False)
    assert resposta.status_code == 303


def test_a_lista_dos_temas_do_plano_esconde_os_sabados_que_nao_chegaram(prf):
    pagina = TestClient(app).get("/redacao?data=2026-12-07").text
    lista = pagina[pagina.index("Os temas do plano"):]
    assert "2026-12-05 — O combate às infrações" in lista              # o sabado que passou
    assert "treino: " + CINTO in lista                                  # o treino, sempre
    assert "A fiscalização eletrônica de velocidade" not in lista       # o sabado de 19/12
    assert "E mais 29 tema(s) de sábado" in lista


def test_sem_a_chave_no_redacao_yml_tudo_fica_aberto(prf, monkeypatch):
    # A copia PMSC (e o config/ dos testes) nao tem `sabado_para_valer`.
    dados = regras.carregar()
    monkeypatch.setattr(regras, "carregar", lambda: {k: v for k, v in dados.items()
                                                     if k != "sabado_para_valer"})
    assert servico_redacao.ideias_liberadas(TEMA_2021)
    visiveis, escondidos = servico_redacao.temas_do_plano(date(2026, 12, 7))
    assert escondidos == 0 and len(visiveis) == 45
