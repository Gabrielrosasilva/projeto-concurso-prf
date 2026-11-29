"""As infracoes do CTB lidas da propria lei (PRF-94, auditoria de 29/11/2026, O-05).

Transito e 1/4 da objetiva e o primeiro desempate, e o Cebraspe cobra muito a
NATUREZA de cada infracao (leve, media, grave, gravissima). Ate aqui esse
"decoreba estruturado" dependia de itens escritos pela IA, com risco de erro.
Aqui o gabarito sai do TEXTO da lei, sem IA nenhuma:

  * o Capitulo XV do CTB (arts. 161 a 255) e lido do texto vigente local
    (`leis/ctb-lei-9503-1997-camara.html`, regra 3 do CLAUDE.md);
  * cada conduta - o caput, ou o caput mais o inciso - fica com a natureza
    do bloco "Infracao - ..." que vem depois dela;
  * de cada conduta saem dois itens de Certo/Errado: a natureza certa (C) e
    uma natureza trocada (E), com a explicacao copiada da lei: a infracao, a
    penalidade e a medida administrativa do bloco.

So a NATUREZA vira item, de proposito: e o dado mais estavel do texto. A
penalidade e a medida tem armadilhas que a leitura automatica nao separa (a
"apreensao do veiculo" que ainda aparece em artigos, embora a penalidade
tenha saido do art. 256) - elas vao na explicacao, como a lei escreve. O
bloco que a leitura nao entende (alinea, paragrafo com infracao propria,
conduta vazia) fica de fora, e o relatorio conta quantos.

Os itens moram em `questoes_geradas` (modo "da_lei"): treinam e nao medem,
como toda questao que nao e de prova (regra 1). A procedencia diz que sairam
do texto da lei, pelo radar, e em que data.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from pathlib import Path

from radar import config

#: O arquivo do texto vigente (leis/, regra 3).
ARQUIVO = "ctb-lei-9503-1997-camara.html"

NATUREZAS = ("leve", "média", "grave", "gravíssima")

#: A troca do item Errado: sempre a natureza vizinha, para o item nao ser
#: obvio (leve <-> media, grave <-> gravissima).
TROCA = {"leve": "média", "média": "leve", "grave": "gravíssima", "gravíssima": "grave"}

#: As notas da Camara no meio do texto: "(Redacao dada pela Lei nº ...)".
NOTA = re.compile(r"\((?:[^()]|\([^()]*\))*?(?:Lei nº|VETADO|[Rr]evogad|[Vv]ide |Medida Provisória|Expressão)"
                  r"(?:[^()]|\([^()]*\))*?\)")

MARCA = re.compile(
    r"(Art\.\s*\d+(?:-[A-Z])?\.|(?<=\s)[IVXL]+\s+-\s|(?<=\s)[a-z]\)\s|Infração\s*-\s*"
    r"|Penalidade\s*-\s*|Medida administrativa\s*-\s*|Parágrafo único\.|§\s*\d+º)")


@dataclass
class Infracao:
    """Uma conduta do Capitulo XV e o bloco da lei que diz o que ela e."""

    artigo: str                 # "165", "162", "165-A"
    inciso: str | None          # "I", "II"... ou None no caput
    conduta: str                # "Dirigir veículo sem possuir ..."
    natureza: str               # leve | média | grave | gravíssima
    penalidade: str = ""
    medida: str = ""

    @property
    def dispositivo(self) -> str:
        return f"CTB, art. {self.artigo}" + (f", {self.inciso}" if self.inciso else "")


@dataclass
class Leitura:
    infracoes: list[Infracao] = field(default_factory=list)
    #: Os blocos que a leitura nao entendeu e deixou de fora: (artigo, motivo).
    de_fora: list[tuple[str, str]] = field(default_factory=list)


def _texto_do_capitulo(caminho: Path) -> str:
    bruto = caminho.read_text(encoding="utf-8", errors="replace")
    texto = html.unescape(re.sub(r"<[^>]+>", " ", bruto))
    texto = re.sub(r"\s+", " ", texto)
    inicio = texto.find("Art. 161.")
    fim = texto.find("Art. 256.")
    if inicio < 0 or fim < 0:
        raise ValueError(f"{caminho.name}: não achei os arts. 161 a 256")
    capitulo = texto[inicio:fim]
    anterior = None
    while anterior != capitulo:          # nota dentro de nota
        anterior, capitulo = capitulo, NOTA.sub(" ", capitulo)
    return re.sub(r"\s+", " ", capitulo)


def _limpo(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip(" ;:.,")


def ler(caminho: Path | None = None) -> Leitura:
    """As condutas do Capitulo XV, cada uma com a natureza do seu bloco."""
    caminho = caminho or (config.RAIZ / "leis" / ARQUIVO)
    pedacos = MARCA.split(_texto_do_capitulo(caminho))
    leitura = Leitura()
    artigo = caput = None
    pendentes: list[tuple[str | None, str]] = []    # (inciso, texto)
    em_paragrafo = tem_alinea = False
    bloco: dict | None = None

    def fechar_bloco() -> None:
        nonlocal bloco, pendentes, tem_alinea
        if bloco is None:
            return
        natureza = bloco["natureza"]
        if tem_alinea:
            leitura.de_fora.append((artigo, "tem alínea"))
        elif natureza not in NATUREZAS:
            leitura.de_fora.append((artigo, f"natureza ilegível: {natureza!r}"))
        else:
            for inciso, texto in pendentes:
                conduta = _limpo(f"{caput} {texto}" if inciso else caput or "")
                if not conduta or (inciso and not _limpo(texto)):
                    continue
                leitura.infracoes.append(Infracao(artigo, inciso, conduta[0].upper() + conduta[1:],
                                                  natureza, _limpo(bloco.get("penalidade", "")),
                                                  _limpo(bloco.get("medida", ""))))
        bloco, pendentes, tem_alinea = None, [], False

    # Os incisos cuja natureza um paragrafo muda ("a hipotese do inciso V
    # caracterizar-se-a como infracao gravissima no caso de..."): o item "e
    # media" seria enganoso, e fica de fora.
    mudados_por_paragrafo: set[tuple[str, str]] = set()

    # O `split` com grupo alterna: texto, marca, texto, marca... As marcas
    # sao as posicoes impares, e o texto dela e o que vem logo depois.
    for k in range(1, len(pedacos), 2):
        marca = pedacos[k].strip()
        seguinte = pedacos[k + 1] if k + 1 < len(pedacos) else ""
        if marca.startswith("Art."):
            fechar_bloco()
            artigo = re.search(r"\d+(?:-[A-Z])?", marca).group(0)
            caput = _limpo(seguinte)
            pendentes, em_paragrafo = [], False
            # O caput que termina em ":" abre incisos ou o bloco "Infracao -":
            # sozinho, ele nao e conduta ("Dirigir veiculo:").
            if caput and not seguinte.strip().endswith(":"):
                pendentes = [(None, "")]
        elif marca.startswith(("Parágrafo", "§")):
            fechar_bloco()
            em_paragrafo = True
            if any(n in seguinte.lower() for n in NATUREZAS):
                for inciso in re.findall(r"incisos?\s+([IVXL]+)", seguinte):
                    mudados_por_paragrafo.add((artigo, inciso))
        elif re.fullmatch(r"[IVXL]+\s*-", marca) and not em_paragrafo:
            if bloco is not None:
                fechar_bloco()
            pendentes.append((marca.split()[0], seguinte))
        elif re.fullmatch(r"[a-z]\)", marca) and not em_paragrafo:
            tem_alinea = True
        elif marca.startswith("Infração"):
            if em_paragrafo:
                leitura.de_fora.append((artigo, "infração em parágrafo"))
                bloco = None
            elif pendentes or caput:
                if not pendentes:
                    pendentes = [(None, "")]
                bloco = {"natureza": _limpo(seguinte).split(";")[0].strip().lower()}
        elif marca.startswith("Penalidade") and bloco is not None:
            bloco["penalidade"] = seguinte
        elif marca.startswith("Medida") and bloco is not None:
            bloco["medida"] = seguinte
    fechar_bloco()

    if mudados_por_paragrafo:
        ficam = []
        for infracao in leitura.infracoes:
            if (infracao.artigo, infracao.inciso) in mudados_por_paragrafo:
                leitura.de_fora.append((infracao.artigo,
                                        f"um parágrafo muda a natureza do inciso {infracao.inciso}"))
            else:
                ficam.append(infracao)
        leitura.infracoes = ficam
    return leitura


# --- os itens -----------------------------------------------------------------------

@dataclass(frozen=True)
class Item:
    enunciado: str
    resposta: str          # "c" ou "e"
    infracao: Infracao
    explicacao: str
    pegadinha: str
    como_ficaria_certo: str | None


def _o_bloco(infracao: Infracao) -> str:
    partes = [f"Infração - {infracao.natureza}"]
    if infracao.penalidade:
        partes.append(f"Penalidade - {infracao.penalidade}")
    if infracao.medida:
        partes.append(f"Medida administrativa - {infracao.medida}")
    return "; ".join(partes) + "."


def itens(infracoes: list[Infracao]) -> list[Item]:
    """Dois itens por conduta: a natureza certa (C) e a vizinha (E)."""
    saida = []
    for inf in infracoes:
        certo = f"{inf.conduta} constitui infração de natureza {inf.natureza}."
        trocada = TROCA[inf.natureza]
        errado = f"{inf.conduta} constitui infração de natureza {trocada}."
        lei = f"O texto da lei ({inf.dispositivo}): {_o_bloco(inf)}"
        saida.append(Item(certo, "c", inf, f"Certo: a infração é {inf.natureza}. {lei}",
                          f"Trocar a natureza pela vizinha: a banca troca {inf.natureza} por "
                          f"{trocada} e espera que a letra da lei esteja firme.", None))
        saida.append(Item(errado, "e", inf, f"Errado: a infração é {inf.natureza}, e não {trocada}. {lei}",
                          f"A natureza vizinha: {trocada} no lugar de {inf.natureza}.", certo))
    return saida


# --- a gravacao ---------------------------------------------------------------------

#: O fim do caminho do no do Capitulo XV na arvore do edital.
FIM_DO_CAPITULO = "Capítulo XV - Das infrações (arts. 161 a 255)"


def procedencia(quando) -> str:
    """Quem escreveu o item: o radar, lendo a lei - e nao a IA (regra 2)."""
    return (f"radar: lido do texto vigente do CTB (leis/{ARQUIVO}), sem IA, "
            f"em {quando:%d/%m/%Y}")


def questoes_novas(itens_: list[Item], quando, caminhos: set[str]) -> list:
    """Os itens como `gerador.QuestaoNova`, cada um no no do seu artigo
    ("... > CTB, art. 165"), ou no do Capitulo XV quando o artigo nao tem no."""
    from radar import conteudos as arvore
    from radar.gerador import QuestaoNova

    capitulo = next((c for c in caminhos if c.endswith(FIM_DO_CAPITULO)), None)
    if capitulo is None:
        raise ValueError(f"a árvore não tem o nó {FIM_DO_CAPITULO!r}")
    partes = arvore.partes(capitulo)
    modelo = procedencia(quando)
    saida = []
    for item in itens_:
        do_artigo = f"{capitulo}{arvore.SEPARADOR}CTB, art. {item.infracao.artigo}"
        saida.append(QuestaoNova(
            enunciado=item.enunciado, alternativas={"c": "Certo", "e": "Errado"},
            resposta=item.resposta, artigo=item.infracao.dispositivo, modo="da_lei",
            materia=partes[0], assunto=partes[1],
            conteudo=do_artigo if do_artigo in caminhos else capitulo,
            modelo=modelo, modo_do_pedido="treino", base="fonte_oficial",
            explicacao=item.explicacao, pegadinha=item.pegadinha,
            como_ficaria_certo=item.como_ficaria_certo))
    return saida


def gravar(quando) -> tuple[int, Leitura]:
    """Le o CTB, grava os itens novos (o enunciado repetido nao entra de novo)
    e exporta o JSON das geradas. Devolve (gravados, a leitura)."""
    from radar import acervo
    from radar.servico import conteudos as servico_conteudos
    from radar.servico import geradas

    leitura = ler()
    caminhos = {no.caminho for no in servico_conteudos.nos()}
    gravados = geradas.gravar(questoes_novas(itens(leitura.infracoes), quando, caminhos))
    if gravados:
        acervo.exportar_geradas()
    return gravados, leitura
