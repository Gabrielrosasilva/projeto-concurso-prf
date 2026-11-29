"""A jurisprudencia citada e a copia oficial (PRF-95, auditoria de 29/11/2026, O-07).

11% das questoes reais de Direito citam STF, STJ ou sumula, e as fichas, as
explicacoes e as geradas citam dezenas de teses - todas de memoria da IA, sem
copia oficial no projeto (regra 2). Este levantamento diz QUAIS teses sao
citadas, quantas vezes e onde, e se ja ha copia oficial em
`leis/jurisprudencia/`.

O radar NAO baixa a tese nem monta endereco: a pagina oficial (STF, STJ) e
salva por mim, e anotada no `leis/jurisprudencia/manifesto.json`:

    [{"tese": "SV 11", "arquivo": "leis/jurisprudencia/sv-11.html",
      "url": "<o link que eu abri>", "baixado_em": "2026-12-01"}]

Com a copia, a tese pode virar item de treino e selo de conferida na ficha;
sem ela, fica "por conferir". `leis/` fica fora do git, como as leis.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select

from radar import config
from radar.db import criar_tabelas, sessao
from radar.models import QuestaoGerada

#: A pasta das copias oficiais, dentro de `leis/`.
PASTA = Path("leis") / "jurisprudencia"

_NUMERO = r"(?:n[º°o.]?\s*)?(\d[\d.]*\d|\d)"
#: As formas de citar que aparecem no material: sumula vinculante, sumula do
#: STF/STJ, tema (repercussao geral ou repetitivo) e o processo (ADI, ADPF,
#: ADC, RE, REsp, HC, RHC).
PADRAO = re.compile(
    rf"S[úu]mula\s+Vinculante\s+{_NUMERO}"
    rf"|\bSV\s*{_NUMERO}"
    rf"|S[úu]mula\s+{_NUMERO}\s+do\s+(STF|STJ)"
    rf"|\bTema\s+{_NUMERO}(?:\s+d[oa]\s+(STF|STJ))?"
    rf"|\b(ADI|ADPF|ADC|REsp|RE|RHC|HC)\s+{_NUMERO}")


def _sem_ponto(numero: str) -> str:
    return numero.replace(".", "")


def _como_id(m: re.Match) -> str:
    """A forma unica de cada tese: "SV 11", "Súmula 611/STF", "Tema 506",
    "Tema 1.200/STJ" vira "Tema 1200/STJ", "ADI 5322"."""
    g = m.groups()
    if g[0] or g[1]:
        return f"SV {_sem_ponto(g[0] or g[1])}"
    if g[2]:
        return f"Súmula {_sem_ponto(g[2])}/{g[3]}"
    if g[4]:
        return f"Tema {_sem_ponto(g[4])}" + (f"/{g[5]}" if g[5] else "")
    return f"{g[6]} {_sem_ponto(g[7])}"


def identificar(texto: str) -> list[str]:
    """As teses citadas no texto, na forma unica, sem repetir."""
    vistas: dict[str, None] = {}
    for m in PADRAO.finditer(texto or ""):
        vistas.setdefault(_como_id(m), None)
    return list(vistas)


@dataclass(frozen=True)
class Copia:
    tese: str
    arquivo: str
    url: str
    baixado_em: str
    #: O arquivo esta mesmo na pasta (o manifesto pode apontar para um que saiu).
    existe: bool


def copias(raiz: Path | None = None) -> dict[str, Copia]:
    """{tese: copia} do `leis/jurisprudencia/manifesto.json`. Linha sem url
    nao entra: copia sem o link de onde veio nao se confere (regra 4)."""
    raiz = raiz or config.RAIZ
    manifesto = raiz / PASTA / "manifesto.json"
    if not manifesto.exists():
        return {}
    saida = {}
    for linha in json.loads(manifesto.read_text(encoding="utf-8")) or []:
        if not (isinstance(linha, dict) and linha.get("tese") and linha.get("arquivo")
                and linha.get("url")):
            continue
        ids = identificar(str(linha["tese"]))
        if len(ids) != 1:
            continue
        saida[ids[0]] = Copia(ids[0], str(linha["arquivo"]), str(linha["url"]),
                              str(linha.get("baixado_em") or ""),
                              (raiz / str(linha["arquivo"])).exists())
    return saida


@dataclass
class Tese:
    id: str
    citacoes: int = 0
    #: Onde aparece: "ficha: <tema>", "explicações", "macetes", "gerada".
    onde: Counter = field(default_factory=Counter)
    copia: Copia | None = None

    @property
    def conferivel(self) -> bool:
        return self.copia is not None and self.copia.existe


def _textos_dos_dados() -> list[tuple[str, str]]:
    """(onde, texto) do material versionado: cada ficha pelo tema, e as
    explicacoes e os macetes inteiros."""
    pasta = config.diretorio_dados()
    saida = []
    arquivo = pasta / "fichas.json"
    if arquivo.exists():
        for ficha in json.loads(arquivo.read_text(encoding="utf-8")) or []:
            if isinstance(ficha, dict):
                saida.append((f"ficha: {ficha.get('tema') or 'sem tema'}",
                              json.dumps(ficha, ensure_ascii=False)))
    for nome, rotulo in (("explicacoes.json", "explicações"), ("macetes.json", "macetes")):
        arquivo = pasta / nome
        if arquivo.exists():
            saida.append((rotulo, arquivo.read_text(encoding="utf-8")))
    return saida


def _textos_das_geradas() -> list[tuple[str, str]]:
    criar_tabelas()
    with sessao() as s:
        linhas = s.execute(select(QuestaoGerada.enunciado, QuestaoGerada.explicacao,
                                  QuestaoGerada.pegadinha, QuestaoGerada.como_ficaria_certo,
                                  QuestaoGerada.artigo)
                           .where(QuestaoGerada.rejeitada.is_(False))).all()
    return [("gerada", " ".join(p or "" for p in linha)) for linha in linhas]


def levantamento(raiz: Path | None = None) -> list[Tese]:
    """Cada tese citada, quantas vezes e onde, com a copia oficial se houver.
    Da mais citada para a menos; no empate, pelo nome."""
    teses: dict[str, Tese] = defaultdict(lambda: Tese(""))
    for onde, texto in _textos_dos_dados() + _textos_das_geradas():
        for m in PADRAO.finditer(texto):
            tese = teses[_como_id(m)]
            tese.id = _como_id(m)
            tese.citacoes += 1
            tese.onde[onde] += 1
    achadas = copias(raiz)
    for tese in teses.values():
        tese.copia = achadas.get(tese.id)
    return sorted(teses.values(), key=lambda t: (-t.citacoes, t.id))
