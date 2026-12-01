"""A aba Redacao: o historico, os pedidos a IA e a correcao (Etapa 2 do
PEDIDO_PMSC.md, decisao PMSC-5).

O historico mora em `data/redacoes.json`, versionado, e nunca no banco: o
arquivo E a fonte, como o `data/acompanhamentos.json` (decisao 141). Por isso o
`exportar` e o `importar` nao tem o que copiar, e o `sincronizar` o leva ao git
junto com os outros (`cli.ARQUIVOS_DO_RADAR`).

Dois caminhos para a IA, como o resto do radar:

  * **sem API** (o padrao: a chave fica desligada na copia PMSC): o pedido vai
    para `data/pedido_ia.json`, eu respondo pelo Claude Code e o
    `radar redacao --importar` le de volta, pelo mesmo `manual.importar` das
    questoes geradas - com a procedencia "Claude Code, importado manualmente";
  * **com API**, quando ha `RADAR_ANTHROPIC_KEY`: uma chamada, com o custo
    estimado mostrado antes do botao.

Nos dois, a NOTA e do radar (`radar.redacao.nota`), e a conta da IA so aparece
ao lado, se ela mandou. Texto de IA sem procedencia nao entra.
"""
import json
import uuid
from datetime import date, datetime
from pathlib import Path

import requests

from radar import config, cronograma, gerador
from radar import redacao as regras_da_redacao
from radar.models import agora
from radar.servico import manual
from radar.util import fuso_local, gravar_texto

TIPO_CORRECAO = "redacao_correcao"
TIPO_IDEIAS = "redacao_ideias"
#: A segunda correcao, so do paragrafo mais fraco reescrito (decisao PMSC-22).
TIPO_REESCRITA = "redacao_reescrita"

#: De onde veio o texto: a foto da folha (eu transcrevo, conto as linhas e
#: avalio a letra) ou o que foi digitado na aba.
ORIGENS = ("foto", "digitado")

#: O teto de tokens de saida da correcao: o modelo pensa antes de responder,
#: e o raciocinio conta como saida. Apertar corta a resposta no meio.
MAX_TOKENS = 8000

#: A media de saida que entra na estimativa de custo: a correcao inteira,
#: com o paragrafo reescrito e o raciocinio, fica nisso com folga.
SAIDA_ESTIMADA = {TIPO_CORRECAO: 5000, TIPO_IDEIAS: 2500, TIPO_REESCRITA: 1500}


def caminho() -> Path:
    return config.diretorio_dados() / "redacoes.json"


def ler() -> dict:
    """{"redacoes": [...], "ideias": [...]}. Arquivo ausente e vazio."""
    arquivo = caminho()
    if not arquivo.exists():
        return {"redacoes": [], "ideias": []}
    dados = json.loads(arquivo.read_text(encoding="utf-8")) or {}
    return {"redacoes": list(dados.get("redacoes") or []),
            "ideias": list(dados.get("ideias") or [])}


def gravar(dados: dict) -> None:
    arquivo = caminho()
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    ordenado = {
        "redacoes": sorted(dados.get("redacoes") or [],
                           key=lambda r: (r.get("data") or "", r.get("criado_em") or "")),
        "ideias": sorted(dados.get("ideias") or [],
                         key=lambda r: (r.get("data") or "", r.get("criado_em") or "")),
    }
    gravar_texto(arquivo, json.dumps(ordenado, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")


# --- o que a tela mostra ----------------------------------------------------

def tema_da_vez(dia: date) -> regras_da_redacao.TemaDaVez | None:
    """O tema de hoje: a faixa de Redacao do dia, ou a lista do redacao.yml."""
    titulos = []
    try:
        plano = cronograma.carregar()
        dia_do_plano = cronograma.montar_dia(plano, dia)
        titulos = [f.titulo for f in (dia_do_plano.faixas() if dia_do_plano else [])
                   if f.materia == regras_da_redacao.MATERIA and f.titulo]
    except (cronograma.ErroNoCronograma, OSError):
        # Sem cronograma (ou com um quebrado), o tema sai so da lista.
        titulos = []
    temas = regras_da_redacao.carregar().get("temas") or []
    feitos = {str(r.get("tema") or "") for r in ler()["redacoes"]}
    return regras_da_redacao.tema_da_vez(dia, titulos, temas, feitos)


def historico() -> list[dict]:
    """As redacoes corrigidas, da mais nova para a mais antiga."""
    return list(reversed(ler()["redacoes"]))


def evolucao() -> list[tuple[str, float]]:
    """(data, nota final) de cada redacao, em ordem de data: a curva da nota."""
    return [(r.get("data") or "", float((r.get("nota") or {}).get("final") or 0))
            for r in ler()["redacoes"]]


def achar(redacao_id: str) -> dict | None:
    return next((r for r in ler()["redacoes"] if r.get("id") == redacao_id), None)


# --- a redacao-modelo (decisao PMSC-24) -------------------------------------

def caminho_dos_modelos() -> Path:
    return config.diretorio_dados() / "redacoes_modelo.json"


def modelo_do_tema(tema: str | None) -> dict | None:
    """A redacao-modelo do tema, escrita pela IA, com a procedencia do arquivo.

    So a pagina da correcao a mostra: ver o modelo antes de escrever ensina a
    copiar, e nao a pensar. Arquivo ausente ou tema sem modelo: None.
    """
    arquivo = caminho_dos_modelos()
    if not tema or not arquivo.exists():
        return None
    dados = json.loads(arquivo.read_text(encoding="utf-8")) or {}
    procurado = " ".join(tema.split()).casefold()
    for modelo in dados.get("modelos") or []:
        if " ".join(str(modelo.get("tema") or "").split()).casefold() == procurado:
            return {"tema": modelo.get("tema"),
                    "paragrafos": [p.strip() for p in str(modelo.get("texto") or "").split("\n\n")
                                   if p.strip()],
                    "pontos": [str(p) for p in modelo.get("pontos") or []],
                    "procedencia": str(dados.get("procedencia") or "")}
    return None


def sabado_para_valer() -> bool:
    """PRF-117 (pedido do Gabriel em 01/12/2026): a redacao de sabado mede o que ele
    faz sozinho, num tema que nunca viu (`sabado_para_valer: sim` no redacao.yml)."""
    return regras_da_redacao.sim(regras_da_redacao.carregar().get("sabado_para_valer"))


def ideias_liberadas(tema: str) -> bool:
    """O "Me dá ideias" pode ser pedido para este tema?

    Com o sabado para valer, ideia antes da redacao mascara a nota: o tema de
    sabado so libera depois que tem redacao corrigida, e o de treino
    (`treino: sim`) libera sempre. Sem a chave (a copia PMSC), sempre.
    """
    if not sabado_para_valer():
        return True
    dados = regras_da_redacao.carregar()
    if regras_da_redacao.e_de_treino(tema, dados.get("temas") or []):
        return True
    procurado = " ".join((tema or "").split())
    return any(" ".join(str(r.get("tema") or "").split()) == procurado for r in ler()["redacoes"])


#: O que a tela e o comando dizem quando o "Me dá ideias" ainda nao abre.
IDEIAS_SO_DEPOIS = ("as ideias deste tema abrem depois da correção: a redação de sábado é para "
                    "valer, e ideia antes dela mascararia a nota (PRF-117)")


def _conferir_ideias_liberadas(tema: str) -> None:
    if not ideias_liberadas(tema):
        raise ValueError(IDEIAS_SO_DEPOIS)


def temas_do_plano(dia: date) -> tuple[list[dict], int]:
    """Os temas do redacao.yml, por data, para a lista da aba, e quantos ficaram
    escondidos: com o sabado para valer, o tema de sabado que ainda nao chegou
    nao aparece (so o treino aparece antes do dia)."""
    temas = sorted(regras_da_redacao.carregar().get("temas") or [],
                   key=lambda t: str(t.get("data") or ""))
    if not sabado_para_valer():
        return temas, 0
    visiveis = [t for t in temas if regras_da_redacao.sim(t.get("treino"))
                or str(t.get("data") or "") <= dia.isoformat()]
    return visiveis, len(temas) - len(visiveis)


def ultimas_ideias(tema: str | None = None) -> dict | None:
    """As ideias mais novas (do tema, quando ele vem)."""
    ideias = ler()["ideias"]
    if tema:
        ideias = [i for i in ideias if i.get("tema") == tema] or ideias
    return ideias[-1] if ideias else None


# --- o pedido ---------------------------------------------------------------

def _instrucao(tipo: str) -> str:
    """O pedido do redacao.yml mais o repertorio e o formato, igual nos dois
    caminhos (arquivo e API): e o mesmo texto, para a resposta vir igual."""
    dados = regras_da_redacao.carregar()
    if not dados:
        raise ValueError(f"falta o {regras_da_redacao.caminho()}")
    base = dados.get({TIPO_CORRECAO: "pedido_de_correcao", TIPO_IDEIAS: "pedido_de_ideias",
                      TIPO_REESCRITA: "pedido_de_reescrita"}[tipo]) or ""
    formato = _formato(tipo)
    repertorio = "\n".join(f"- {r}" for r in dados.get("repertorio") or [])
    return (f"{base.strip()}\n\nREPERTÓRIO (o único que você pode citar):\n{repertorio}\n\n"
            "Responda SOMENTE um JSON neste formato (as chaves exatamente assim; "
            "os valores são só exemplo de forma):\n"
            f"{json.dumps(formato, ensure_ascii=False)}")


def _formato(tipo: str) -> dict:
    regras = regras_da_redacao.carregar().get("regras_do_edital") or {}
    return {TIPO_CORRECAO: regras_da_redacao.formato_da_correcao(regras),
            TIPO_IDEIAS: regras_da_redacao.FORMATO_DAS_IDEIAS,
            TIPO_REESCRITA: regras_da_redacao.FORMATO_DA_REESCRITA}[tipo]


#: A chave de cada resposta no lote: {"id": "r1", <chave>: {...}}.
CHAVE_DA_RESPOSTA = {TIPO_CORRECAO: "correcao", TIPO_IDEIAS: "ideias",
                     TIPO_REESCRITA: "avaliacao"}


def textos_do_tema(tema: str) -> list[dict]:
    """Os textos motivadores do tema no redacao.yml (decisao PMSC-22)."""
    return regras_da_redacao.textos_do_tema(tema, regras_da_redacao.carregar().get("temas") or [])


def comando_do_tema(tema: str) -> str:
    """O comando da proposta no redacao.yml (decisao PMSC-23)."""
    return regras_da_redacao.comando_do_tema(tema, regras_da_redacao.carregar().get("temas") or [])


def _pedido(tipo: str, tema: str, data: date, texto: str | None = None,
            linhas: int | None = None, origem: str | None = None) -> dict:
    pedido = {"id": "r1", "tema": tema, "data": data.isoformat()}
    if tipo == TIPO_CORRECAO:
        # O corretor le os textos motivadores da proposta: e por eles que se
        # ve a copia de trecho e a informatividade que vai alem deles. E le o
        # comando: a pergunta "A ou B?" pede posicionamento (decisao PMSC-23).
        pedido.update({"linhas": int(linhas or 0), "texto": texto or "",
                       "origem": origem if origem in ORIGENS else "digitado",
                       "comando": comando_do_tema(tema),
                       "textos_motivadores": textos_do_tema(tema)})
        # No Cebraspe, um conceito por aspecto da proposta (PRF-37).
        quesitos = regras_da_redacao.quesitos_do_tema(
            tema, regras_da_redacao.carregar().get("temas") or [])
        if quesitos:
            pedido["quesitos"] = quesitos
            # O valor de cada aspecto no caderno (PRF-70): o corretor ve o peso.
            regras = regras_da_redacao.carregar().get("regras_do_edital") or {}
            pedido["valores"] = [round(v, 2) for v in regras_da_redacao.valores_dos_quesitos(
                len(quesitos), regras, _valores(tema))]
    return pedido


def _valores(tema: str) -> list[float]:
    return regras_da_redacao.valores_do_tema(tema, regras_da_redacao.carregar().get("temas") or [])


def montar_lote(tipo: str, tema: str, data: date, texto: str | None = None,
                linhas: int | None = None, origem: str | None = None,
                pedido: dict | None = None) -> dict:
    """O lote no formato do `manual` (decisao 116): lote, tipo, instrucao,
    formato da resposta com o `modelo` que escreveu, e o pedido."""
    momento = agora()
    chave = CHAVE_DA_RESPOSTA[tipo]
    formato = _formato(tipo)
    return {
        "lote": f"{tipo}-{momento:%Y%m%d-%H%M%S}",
        "tipo": tipo,
        "criado_em": momento.isoformat(),
        "como_responder": _instrucao(tipo),
        "formato_da_resposta": {"lote": "<o lote deste arquivo>",
                                "modelo": "<o modelo que escreveu>",
                                "respostas": [{"id": "r1", chave: formato}]},
        "pedidos": [pedido or _pedido(tipo, tema, data, texto, linhas, origem)],
    }


def _gravar_lote(lote: dict) -> Path:
    destino = manual.caminho_do_pedido()
    destino.parent.mkdir(parents=True, exist_ok=True)
    gravar_texto(destino, json.dumps(lote, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
    return destino


def escrever_pedido(tipo: str, tema: str, data: date, texto: str | None = None,
                    linhas: int | None = None, origem: str | None = None) -> Path:
    """Grava o pedido em data/pedido_ia.json (o mesmo das geradas: pedido
    novo substitui o anterior) e devolve o caminho."""
    if tipo == TIPO_CORRECAO:
        _conferir_texto(texto, linhas)
    if tipo == TIPO_IDEIAS:
        _conferir_ideias_liberadas(tema)
    return _gravar_lote(montar_lote(tipo, tema, data, texto, linhas, origem))


def escrever_pedido_de_reescrita(redacao_id: str, texto: str) -> Path:
    """O pedido da segunda correcao: o paragrafo mais fraco, reescrito a mao
    depois da correcao (decisao PMSC-22). Leva a redacao inteira, o que a
    correcao disse do paragrafo e o modelo dela, para comparar."""
    registro = achar(redacao_id)
    if registro is None:
        raise ValueError(f"não achei a redação {redacao_id}")
    if not (texto or "").strip():
        raise ValueError("falta o parágrafo reescrito")
    pedido = {"id": "r1", "redacao_id": redacao_id, "tema": registro.get("tema"),
              "data": registro.get("data"),
              "paragrafo_mais_fraco": registro.get("paragrafo_mais_fraco") or "",
              "redacao": registro.get("texto") or "",
              "o_que_a_correcao_disse": registro.get("tres_pontos") or [],
              "paragrafo_reescrito_pelo_corretor": registro.get("paragrafo_reescrito") or "",
              "reescrita": texto.strip()}
    dia = date.fromisoformat(registro.get("data")) if registro.get("data") else agora().date()
    return _gravar_lote(montar_lote(TIPO_REESCRITA, registro.get("tema") or "", dia,
                                    pedido=pedido))


def passos_sem_api() -> list[str]:
    """O que fazer depois que o pedido foi gravado (o passo 1): pedir a
    correcao ao Claude Code, que responde e importa."""
    return [
        'no Claude Code do VS Code: "corrige a redação" (ele lê data/pedido_ia.json, '
        "corrige como a banca e importa)",
        "ou, à mão: .venv\\Scripts\\radar.exe redacao --importar data/resposta_ia.json",
    ]


def _conferir_texto(texto: str | None, linhas: int | None) -> None:
    if not (texto or "").strip():
        raise ValueError("cole o texto da redação")
    if not linhas or not 1 <= int(linhas) <= 40:
        raise ValueError("informe quantas linhas a folha teve (de 1 a 40)")


# --- a importacao (pelo manual.importar) ------------------------------------

def _registro_da_correcao(pedido: dict, correcao: regras_da_redacao.Correcao,
                          procedencia: str, momento: datetime) -> dict:
    regras = regras_da_redacao.carregar().get("regras_do_edital") or {}
    conta = regras_da_redacao.nota(correcao.nota_conteudo, len(correcao.erros),
                                   int(pedido.get("linhas") or 0), regras,
                                   correcao.motivo_zero)
    return {
        "id": uuid.uuid4().hex[:12],
        "data": pedido.get("data"),
        "tema": pedido.get("tema"),
        "linhas": int(pedido.get("linhas") or 0),
        "texto": pedido.get("texto") or "",
        "nota_conteudo": correcao.nota_conteudo,
        "criterios": correcao.criterios,
        "por_conceitos": correcao.por_conceitos,
        "apresentacao": correcao.apresentacao,
        "erros": correcao.erros,
        "tres_pontos": correcao.tres_pontos,
        "paragrafo_mais_fraco": correcao.paragrafo_mais_fraco,
        "paragrafo_reescrito": correcao.paragrafo_reescrito,
        "motivo_zero": correcao.motivo_zero,
        "nota_final_da_ia": correcao.nota_final_da_ia,
        "pontos_positivos": correcao.pontos_positivos,
        "melhorias": correcao.melhorias,
        "focos": correcao.focos,
        "legibilidade": correcao.legibilidade,
        "origem": pedido.get("origem") or "digitado",
        "textos_motivadores": [{"fonte": x.get("fonte") or x.get("lei"), "url": x.get("url")}
                               for x in pedido.get("textos_motivadores") or []],
        "reescritas": [],
        "nota": {"nc": conta.nc, "ne": conta.ne, "tl": conta.tl, "bruta": conta.bruta,
                 "linhas_faltando": conta.linhas_faltando, "desconto": conta.desconto,
                 "final": conta.final, "aprovada": conta.aprovada, "fator": conta.fator,
                 "acima_do_maximo": conta.acima_do_maximo},
        "procedencia": procedencia,
        "criado_em": momento.isoformat(),
    }


def _por_id(respostas: list[dict], chave: str) -> dict:
    return {r.get("id"): r.get(chave) for r in respostas if isinstance(r, dict)}


def importar_correcao(lote: dict, respostas: list[dict], procedencia: str) -> dict:
    """Grava as correcoes do lote. Devolve o resultado no formato do manual."""
    dados = ler()
    gravadas, recusas = 0, []
    respostas_por_id = _por_id(respostas, "correcao")
    regras = regras_da_redacao.carregar().get("regras_do_edital") or {}
    for pedido in lote.get("pedidos") or []:
        bruta = respostas_por_id.get(pedido.get("id"))
        if bruta is None:
            recusas.append(f"{pedido.get('id')}: sem resposta")
            continue
        try:
            correcao = regras_da_redacao.conferir_correcao(bruta, regras,
                                                           _valores(pedido.get("tema") or ""))
        except regras_da_redacao.RespostaInvalida as erro:
            recusas.append(f"{pedido.get('id')}: {erro}")
            continue
        dados["redacoes"].append(_registro_da_correcao(pedido, correcao, procedencia, agora()))
        recusas.extend(correcao.descartados)
        gravadas += 1
    if gravadas:
        gravar(dados)
    return {"gravadas": gravadas, "repetidas": 0, "recusas": recusas}


def importar_reescrita(lote: dict, respostas: list[dict], procedencia: str) -> dict:
    """Grava a avaliacao da reescrita na redacao de origem (`reescritas`)."""
    dados = ler()
    gravadas, recusas = 0, []
    respostas_por_id = _por_id(respostas, "avaliacao")
    for pedido in lote.get("pedidos") or []:
        registro = next((r for r in dados["redacoes"]
                         if r.get("id") == pedido.get("redacao_id")), None)
        if registro is None:
            recusas.append(f"{pedido.get('id')}: a redação {pedido.get('redacao_id')} não existe")
            continue
        try:
            avaliacao = regras_da_redacao.conferir_reescrita(respostas_por_id.get(pedido.get("id")))
        except regras_da_redacao.RespostaInvalida as erro:
            recusas.append(f"{pedido.get('id')}: {erro}")
            continue
        registro.setdefault("reescritas", []).append({
            "texto": pedido.get("reescrita") or "", **avaliacao,
            "procedencia": procedencia, "criado_em": agora().isoformat()})
        gravadas += 1
    if gravadas:
        gravar(dados)
    return {"gravadas": gravadas, "repetidas": 0, "recusas": recusas}


def importar_ideias(lote: dict, respostas: list[dict], procedencia: str) -> dict:
    dados = ler()
    gravadas, recusas = 0, []
    respostas_por_id = _por_id(respostas, "ideias")
    for pedido in lote.get("pedidos") or []:
        bruta = respostas_por_id.get(pedido.get("id"))
        try:
            ideias = regras_da_redacao.conferir_ideias(bruta)
        except regras_da_redacao.RespostaInvalida as erro:
            recusas.append(f"{pedido.get('id')}: {erro}")
            continue
        dados["ideias"].append({"id": uuid.uuid4().hex[:12], "data": pedido.get("data"),
                                "tema": pedido.get("tema"), **ideias,
                                "procedencia": procedencia,
                                "criado_em": agora().isoformat()})
        gravadas += 1
    if gravadas:
        gravar(dados)
    return {"gravadas": gravadas, "repetidas": 0, "recusas": recusas}


# --- com API ----------------------------------------------------------------

def tem_api() -> bool:
    return bool(config.chave_da_anthropic())


def estimar(tipo: str, texto: str = "") -> tuple[int, int, float]:
    """(tokens de entrada, tokens de saida, custo em dolar) antes de gastar.
    A regra pratica de ~3,5 caracteres por token, a mesma do `gerador`."""
    try:
        caracteres = len(_instrucao(tipo)) + len(texto or "")
    except ValueError:
        caracteres = len(texto or "")
    entrada = int(caracteres / 3.5)
    saida = SAIDA_ESTIMADA[tipo]
    custo = entrada / 1e6 * gerador.PRECO_ENTRADA + saida / 1e6 * gerador.PRECO_SAIDA
    return entrada, saida, custo


def procedencia_da_api(quando: datetime | None = None) -> str:
    momento = (quando or agora()).astimezone(fuso_local())
    return f"{gerador.MODELO} pela API, em {momento:%d/%m/%Y}"


def _chamar(tipo: str, conteudo: str, sessao=None) -> dict:
    """Uma chamada a API. Devolve o JSON da resposta (ainda sem conferir)."""
    sessao = sessao or requests.Session()
    resposta = sessao.post(
        gerador.API,
        headers={"x-api-key": config.chave_da_anthropic() or "",
                 "anthropic-version": gerador.VERSAO_DA_API,
                 "content-type": "application/json"},
        json={"model": gerador.MODELO, "max_tokens": MAX_TOKENS,
              "thinking": {"type": "adaptive"},
              "system": _instrucao(tipo),
              "messages": [{"role": "user", "content": conteudo}]},
        timeout=config.TIMEOUT_REQUISICAO * 10,
    )
    resposta.raise_for_status()
    corpo = resposta.json()
    texto = "".join(parte.get("text", "") for parte in corpo.get("content") or [])
    return manual._ler_json(texto)


def corrigir_pela_api(texto: str, linhas: int, tema: str, data: date, sessao=None) -> dict:
    """Corrige pela API e grava. Devolve o registro gravado."""
    if not tem_api():
        raise ValueError("a chave da API está desligada: use o caminho sem API")
    _conferir_texto(texto, linhas)
    textos = "\n\n".join(f"TEXTO {i}: {x['texto']} ({x['fonte']})"
                         for i, x in enumerate(textos_do_tema(tema), start=1))
    comando = comando_do_tema(tema)
    corpo = _chamar(TIPO_CORRECAO,
                    f"TEMA: {tema}\n" + (f"COMANDO DA PROPOSTA: {comando}\n" if comando else "")
                    + f"LINHAS ESCRITAS NA FOLHA: {linhas}\n\n"
                    f"TEXTOS MOTIVADORES:\n{textos or '(sem)'}\n\nREDAÇÃO:\n{texto}",
                    sessao)
    regras = regras_da_redacao.carregar().get("regras_do_edital") or {}
    correcao = regras_da_redacao.conferir_correcao(corpo.get("correcao", corpo), regras,
                                                   _valores(tema))
    pedido = _pedido(TIPO_CORRECAO, tema, data, texto, linhas)
    registro = _registro_da_correcao(pedido, correcao, procedencia_da_api(), agora())
    dados = ler()
    dados["redacoes"].append(registro)
    gravar(dados)
    return registro


def ideias_pela_api(tema: str, data: date, sessao=None) -> dict:
    if not tem_api():
        raise ValueError("a chave da API está desligada: use o caminho sem API")
    _conferir_ideias_liberadas(tema)
    corpo = _chamar(TIPO_IDEIAS, f"TEMA: {tema}", sessao)
    ideias = regras_da_redacao.conferir_ideias(corpo.get("ideias", corpo))
    registro = {"id": uuid.uuid4().hex[:12], "data": data.isoformat(), "tema": tema,
                **ideias, "procedencia": procedencia_da_api(),
                "criado_em": agora().isoformat()}
    dados = ler()
    dados["ideias"].append(registro)
    gravar(dados)
    return registro


# --- a autocorrecao (PRF-95, auditoria de 29/11/2026, O-13) -----------------
#
# A correcao da IA nunca foi validada como corretora do Cebraspe: o numero que
# ela da e uma estimativa. A autocorrecao e eu corrigindo o meu texto pelo
# padrao de resposta (os quesitos do tema), com a MESMA conta do edital. As
# duas notas ficam lado a lado, nunca misturadas: a distancia entre elas e a
# faixa em que a nota provavelmente esta, e o quanto eu ainda nao enxergo no
# meu proprio texto (Graham & Perin 2007: planejar, revisar e editar).


def quesitos_da_autocorrecao(registro: dict) -> list[tuple[str, float]]:
    """(quesito, quanto vale em pontos): os do tema no redacao.yml; sem eles,
    os quesitos que a correcao por conceitos trouxe. [] = sem padrao."""
    dados = regras_da_redacao.carregar()
    regras = dados.get("regras_do_edital") or {}
    tema = str(registro.get("tema") or "")
    quesitos = regras_da_redacao.quesitos_do_tema(tema, dados.get("temas") or [])
    if not quesitos and registro.get("por_conceitos"):
        quesitos = [str(c.get("criterio") or "") for c in registro.get("criterios") or []]
    valores = regras_da_redacao.valores_dos_quesitos(len(quesitos), regras, _valores(tema))
    return list(zip(quesitos, valores))


def autocorrigir(redacao_id: str, conceitos: list[float], apresentacao: float, ne: int,
                 quando: datetime | None = None) -> dict | None:
    """Grava a minha correcao pelo padrao de resposta e devolve a conta. None
    se a redacao nao existe. Conceito fora da escala e recusado: aproximar
    seria corrigir por mim."""
    dados = ler()
    registro = next((r for r in dados["redacoes"] if r.get("id") == redacao_id), None)
    if registro is None:
        return None
    regras = regras_da_redacao.carregar().get("regras_do_edital") or {}
    quesitos = quesitos_da_autocorrecao(registro)
    if not quesitos or len(conceitos) != len(quesitos):
        raise regras_da_redacao.RespostaInvalida("um conceito para cada quesito do tema")
    maximo = float(regras.get("conceito_maximo", 3))
    teto_da_apresentacao = float(regras.get("apresentacao_maxima", 0))
    if any(not 0 <= c <= maximo for c in conceitos):
        raise regras_da_redacao.RespostaInvalida(f"o conceito vai de 0 a {maximo:g}")
    if not 0 <= apresentacao <= teto_da_apresentacao or ne < 0:
        raise regras_da_redacao.RespostaInvalida("apresentação ou número de erros fora da escala")
    nc = regras_da_redacao.nc_pelos_conceitos(
        conceitos, regras, _valores(str(registro.get("tema") or "")), apresentacao)
    conta = regras_da_redacao.nota(nc, ne, int(registro.get("linhas") or 0), regras)
    registro["autocorrecao"] = {
        "conceitos": conceitos, "apresentacao": apresentacao, "ne": conta.ne,
        "nc": conta.nc, "tl": conta.tl, "bruta": conta.bruta, "desconto": conta.desconto,
        "final": conta.final, "aprovada": conta.aprovada,
        "criado_em": (quando or agora()).isoformat()}
    gravar(dados)
    return registro["autocorrecao"]


def comparacao(registro: dict) -> dict | None:
    """A minha nota e a da IA lado a lado (O-13). None sem autocorrecao.

    `faixa` vai da menor a maior das duas; `abaixo_do_minimo` diz se a faixa
    passa abaixo da nota minima (na prova, eliminaria)."""
    minha = registro.get("autocorrecao")
    if not minha:
        return None
    regras = regras_da_redacao.carregar().get("regras_do_edital") or {}
    da_ia = float((registro.get("nota") or {}).get("final") or 0)
    final = float(minha["final"])
    menor, maior = min(final, da_ia), max(final, da_ia)
    return {"minha": final, "da_ia": da_ia, "diferenca": round(final - da_ia, 2),
            "faixa": (menor, maior),
            "abaixo_do_minimo": menor < float(regras.get("nota_minima", 10)),
            "ne_da_ia": int((registro.get("nota") or {}).get("ne") or 0),
            "ne_meu": int(minha["ne"])}
