"""O monitor de lei alterada (PRF-95, auditoria de 29/11/2026, O-11).

O banco so vale enquanto a lei for a vigente: o CTB e as resolucoes do
CONTRAN mudam todo ano, e uma questao antiga, uma explicacao ou uma ficha
podem passar a ensinar o que deixou de valer (regra 3 do CLAUDE.md). Ate
aqui so se descobria lendo noticia.

`radar leis-conferir` baixa de novo, sob demanda, cada lei de `leis/` da
fonte oficial anotada (os manifestos e o `textos_de_lei.yml`: a Camara, o
LexML) e compara ARTIGO POR ARTIGO com a copia local:

  * diz quais artigos mudaram, entraram ou sairam;
  * e, para cada artigo que mudou, quantas questoes geradas o citam (pelo
    campo `artigo`) - e o que conferir primeiro;
  * nunca troca gabarito sozinho. Com `--atualizar`, guarda a copia antiga em
    `leis/anteriores/` e grava a nova; o resto (aviso no `leis.yml`, rever
    a questao) e decisao de quem estuda.

Boas maneiras: o mesmo `Coletor` dos outros robos - User-Agent proprio,
robots.txt respeitado e espera entre duas requisicoes ao mesmo site (regra 4).
O Planalto bloqueia robo: por isso as fontes sao as da Camara e do LexML.
"""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from radar import config
from radar.util import gravar_texto

#: Onde a copia antiga fica, quando o `--atualizar` troca o arquivo.
ANTERIORES = "anteriores"

#: "Art. 2º", "Art. 2º-A" (o ordinal antes da letra, de 1 a 9) e "Art. 10-A".
INICIO_DO_ARTIGO = re.compile(r"\bArt\.\s*(\d+)\s*[º°o]?(?:\s*-\s*([A-Z])\b)?")


@dataclass(frozen=True)
class Fonte:
    arquivo: str          # "leis/ctb-lei-9503-1997-camara.html"
    url: str


def fontes(raiz: Path | None = None) -> list[Fonte]:
    """As leis de `leis/` com a URL de onde vieram, sem repetir arquivo: os
    manifestos (`leis/manifesto*.json`) e o `textos_de_lei.yml` da config."""
    raiz = raiz or config.RAIZ
    achadas: dict[str, str] = {}
    for manifesto in sorted((raiz / "leis").glob("manifesto*.json")):
        for linha in json.loads(manifesto.read_text(encoding="utf-8")) or []:
            if isinstance(linha, dict) and linha.get("arquivo") and linha.get("url"):
                achadas.setdefault(linha["arquivo"], linha["url"])
    textos = config.diretorio_config() / "textos_de_lei.yml"
    if textos.exists():
        dados = yaml.safe_load(textos.read_text(encoding="utf-8")) or {}
        for linha in dados.get("textos") or dados.get("leis") or []:
            if isinstance(linha, dict) and linha.get("arquivo") and linha.get("url"):
                achadas.setdefault(linha["arquivo"], linha["url"])
    return [Fonte(arquivo, url) for arquivo, url in sorted(achadas.items())]


def texto(pagina: str) -> str:
    """A pagina sem marcacao, com um espaco so."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", pagina))).strip()


def artigos(pagina: str) -> dict[str, str]:
    """{numero do artigo: texto dele} - do "Art. N" ate o proximo. O numero
    que se repete (a lei citada dentro de outra) fica com o primeiro."""
    corrido = texto(pagina)
    marcas = list(INICIO_DO_ARTIGO.finditer(corrido))
    saida: dict[str, str] = {}
    for atual, seguinte in zip(marcas, marcas[1:] + [None]):
        fim = seguinte.start() if seguinte else len(corrido)
        numero = atual.group(1) + (f"-{atual.group(2)}" if atual.group(2) else "")
        saida.setdefault(numero, corrido[atual.start():fim].strip())
    return saida


@dataclass
class Diferenca:
    mudados: list[str] = field(default_factory=list)
    novos: list[str] = field(default_factory=list)
    sumidos: list[str] = field(default_factory=list)

    @property
    def vazia(self) -> bool:
        return not (self.mudados or self.novos or self.sumidos)


def _ordem(numero: str):
    base, _, letra = numero.partition("-")
    return (int(base), letra)


def comparar(antiga: str, nova: str) -> Diferenca:
    """O que mudou de uma pagina para a outra, artigo por artigo."""
    de, para = artigos(antiga), artigos(nova)
    return Diferenca(
        mudados=sorted((n for n in de.keys() & para.keys() if de[n] != para[n]), key=_ordem),
        novos=sorted(para.keys() - de.keys(), key=_ordem),
        sumidos=sorted(de.keys() - para.keys(), key=_ordem))


def citacoes(artigos_mudados: list[str], nomes_da_lei: list[str], dispositivos: list[str]) -> dict[str, int]:
    """{artigo: quantas questoes o citam}, pelo texto do `artigo` de cada
    questao gerada ("CTB, art. 165", "Lei 11.343/2006, art. 28"). Conta so
    quem cita a lei pelo nome e o artigo pelo numero inteiro."""
    contagem = {}
    normalizados = [d or "" for d in dispositivos]
    for numero in artigos_mudados:
        padrao = re.compile(rf"\bart\.\s*{re.escape(numero)}(?![\d-])", re.IGNORECASE)
        contagem[numero] = sum(1 for d in normalizados
                               if any(nome in d for nome in nomes_da_lei) and padrao.search(d))
    return contagem


def nomes_da_lei(arquivo: str) -> list[str]:
    """Como as questoes citam a lei do arquivo: "CTB" e "Lei 9.503" para o
    ctb-lei-9503-1997; "CF" para a Constituicao; "Lei 11.343" para a lei."""
    nome = Path(arquivo).name
    if nome.startswith("ctb-"):
        return ["CTB", "9.503"]
    if nome.startswith("cf-"):
        return ["CF", "Constituição"]
    if nome.startswith(("cp-", "cpp-")):
        return ["CPP"] if nome.startswith("cpp-") else ["CP,", "CP ", "Código Penal"]
    achado = re.search(r"(?:lei|decreto|dl)-(\d+)", nome)
    if not achado:
        return []
    numero = achado.group(1)
    com_ponto = f"{int(numero):,}".replace(",", ".")
    return [com_ponto, numero]


@dataclass
class Conferencia:
    fonte: Fonte
    diferenca: Diferenca | None = None
    erro: str | None = None
    citacoes: dict[str, int] = field(default_factory=dict)


def conferir(atualizar: bool = False, raiz: Path | None = None, coletor=None,
             quando: date | None = None) -> list[Conferencia]:
    """Baixa cada lei de novo e compara com a copia local. `coletor` e quem
    busca (o `Coletor` do radar; o teste passa um falso). Com `atualizar`, a
    lei que mudou e trocada, e a antiga vai para `leis/anteriores/`."""
    from radar.collectors.base import Coletor
    from radar.db import criar_tabelas, sessao
    from radar.models import QuestaoGerada
    from sqlalchemy import select

    class _Leitor(Coletor):
        nome = "leis"

        def coletar(self):
            return []

    raiz = raiz or config.RAIZ
    coletor = coletor or _Leitor()
    quando = quando or date.today()
    criar_tabelas()
    with sessao() as s:
        dispositivos = list(s.scalars(select(QuestaoGerada.artigo)
                                      .where(QuestaoGerada.rejeitada.is_(False))))
    saida = []
    for fonte in fontes(raiz):
        local = raiz / fonte.arquivo
        conferencia = Conferencia(fonte)
        if not local.exists():
            conferencia.erro = "não há cópia local"
            saida.append(conferencia)
            continue
        try:
            nova = coletor.get(fonte.url).text
        except Exception as erro:  # noqa: BLE001 - a lei que falhou e anotada, e a proxima segue
            conferencia.erro = f"{type(erro).__name__}: {erro}"
            saida.append(conferencia)
            continue
        antiga = local.read_text(encoding="utf-8", errors="replace")
        conferencia.diferenca = comparar(antiga, nova)
        if not conferencia.diferenca.vazia:
            conferencia.citacoes = citacoes(conferencia.diferenca.mudados,
                                            nomes_da_lei(fonte.arquivo), dispositivos)
            if atualizar:
                pasta = raiz / "leis" / ANTERIORES
                pasta.mkdir(parents=True, exist_ok=True)
                (pasta / f"{local.stem}-ate-{quando.isoformat()}{local.suffix}").write_text(
                    antiga, encoding="utf-8")
                gravar_texto(local, nova, encoding="utf-8")
        saida.append(conferencia)
    return saida
