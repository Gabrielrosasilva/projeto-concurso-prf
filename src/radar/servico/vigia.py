"""O vigia do edital (PRF-95, auditoria de 29/11/2026, O-10, P-23).

O edital da PRF nao tem data, e ninguem olhava: a aba Acompanhando dizia que
"o robo coleta todo dia as 06:00", e na PRF nao ha robo (o `radar agendar` e
da PP). O plano so vale enquanto o edital nao sai - e o edital e o evento que
mais muda a preparacao.

O vigia e simples de proposito: uma lista de paginas OFICIAIS (o
`vigia.yml` da config, que eu mesmo preencho - o radar nao inventa endereco
nem seletor, regra 2), e para cada uma um resumo do TEXTO da pagina (sem
script nem estilo). Mudou o texto, a tela avisa "mudou desde a ultima vez", e
eu abro a pagina para ver o que foi. A Hoje diz ha quantos dias foi a ultima
verificacao, e o botao verifica na hora.

Boas maneiras: o mesmo `Coletor` dos outros robos (User-Agent, robots.txt,
espera). O estado fica em `data/vigia.json`, fora do git.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import yaml

from radar import config


@dataclass(frozen=True)
class Pagina:
    nome: str
    url: str


def paginas() -> list[Pagina]:
    """As paginas do `vigia.yml` da config; nenhuma sem o arquivo."""
    arquivo = config.diretorio_config() / "vigia.yml"
    if not arquivo.exists():
        return []
    dados = yaml.safe_load(arquivo.read_text(encoding="utf-8")) or {}
    return [Pagina(str(p.get("nome") or p["url"]), str(p["url"]))
            for p in dados.get("paginas") or [] if isinstance(p, dict) and p.get("url")]


def _caminho() -> Path:
    return config.diretorio_dados() / "vigia.json"


def _estado() -> dict:
    try:
        return json.loads(_caminho().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def resumo_do_texto(pagina_html: str) -> str:
    """O sha256 do texto da pagina: sem script, estilo, marcacao e espacos a
    mais - mudar so o layout nao conta, mudar o que esta escrito conta."""
    sem_codigo = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", pagina_html)
    texto = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", sem_codigo))).strip()
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


@dataclass
class Situacao:
    """O que a tela Hoje mostra do vigia."""

    paginas: int = 0
    ultima: datetime | None = None
    #: Os nomes das paginas cujo texto mudou na ultima verificacao.
    mudaram: list[str] = field(default_factory=list)
    falharam: list[str] = field(default_factory=list)

    def dias_desde(self, hoje: date) -> int | None:
        return (hoje - self.ultima.date()).days if self.ultima else None


def situacao() -> Situacao:
    estado = _estado()
    ultima = estado.get("ultima_verificacao")
    return Situacao(paginas=len(paginas()),
                    ultima=datetime.fromisoformat(ultima) if ultima else None,
                    mudaram=list(estado.get("mudaram") or []),
                    falharam=list(estado.get("falharam") or []))


def verificar(coletor=None, agora: datetime | None = None) -> Situacao:
    """Busca cada pagina, compara o resumo do texto com o da ultima vez e
    grava. A primeira vez de uma pagina so guarda: nao ha com o que comparar."""
    from radar.collectors.base import Coletor

    class _Vigia(Coletor):
        nome = "vigia"

        def coletar(self):
            return []

    coletor = coletor or _Vigia()
    agora = agora or datetime.now()
    estado = _estado()
    resumos = dict(estado.get("resumos") or {})
    mudaram, falharam = [], []
    for pagina in paginas():
        try:
            resumo = resumo_do_texto(coletor.get(pagina.url).text)
        except Exception:  # noqa: BLE001 - a pagina que falhou e dita, e a proxima segue
            falharam.append(pagina.nome)
            continue
        anterior = resumos.get(pagina.url)
        if anterior is not None and anterior != resumo:
            mudaram.append(pagina.nome)
        resumos[pagina.url] = resumo
    novo = {"ultima_verificacao": agora.isoformat(timespec="minutes"), "resumos": resumos,
            "mudaram": mudaram, "falharam": falharam}
    destino = _caminho()
    temporario = destino.with_suffix(".tmp")
    temporario.write_text(json.dumps(novo, ensure_ascii=False, indent=2), encoding="utf-8")
    temporario.replace(destino)     # escrita atomica: cair no meio nao corrompe
    return situacao()
