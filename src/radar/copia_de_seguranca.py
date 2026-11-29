"""A copia do que o git NAO guarda (PRF-91, auditoria de 29/11/2026, P-01).

O `radar backup` (o das 23h30, herdado da PP) so leva ao GitHub o que esta no
git: o codigo, os docs e os JSON de data/ que o `sincronizar` exporta. O resto
mora so neste disco, e sem ele o radar de outra maquina abre vazio:

- data/radar.db: as questoes reais, as classificacoes e as respostas. O
  historico do data/simulados.json (no git) aponta para elas: sem o banco, ele
  nao serve para nada;
- data/provas/ e PRF/: os PDFs das provas e o script de onde o banco saiu;
- fontes/: o banco intocado da PMSC e o que veio de la;
- leis/: o texto vigente das leis, que as explicacoes e as fichas conferem;
- data/preparacao_fisica.json e data/propostas_da_prf.json: o TAF e as
  discursivas, fora do git de proposito (dado de saude e texto de prova);
- tests/fixtures/: as provas que os testes leem, fora do git pela regra 5.

Fica de fora: data/copias/ (as copias de antes de cada mudanca - mais de 1 GB,
e cada uma ja e um retrato antigo do banco), data/logs/, o .venv/ (refaz-se
com o pip) e o .env (pode ter chave de API; o .env.example diz como refazer).

Uma copia no MESMO disco nao protege de nada: o destino tem de ser outro - um
pen drive, um HD externo, a pasta de uma nuvem privada. O comando recusa
destino dentro do projeto.

O banco nao e copiado como arquivo: com o servidor no ar, o SQLite pode estar
no meio de uma gravacao. A copia sai pela API de backup do proprio SQLite, que
devolve um retrato inteiro e consistente.
"""
from __future__ import annotations

import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

#: O que vai, relativo a raiz do projeto.
O_QUE_GUARDAR = ("data", "PRF", "fontes", "leis", "tests/fixtures")

#: O que fica de fora, mesmo dentro delas (o porque esta no docstring).
FORA = ("data/copias", "data/logs", "data/radar_web.pid")

#: O banco, que vai pela API de backup do SQLite e nao como arquivo.
BANCO = "data/radar.db"


@dataclass
class Copia:
    """O que a copia levou: o arquivo .zip, quantos arquivos e quanto pesam."""

    caminho: Path | None
    arquivos: int
    bytes: int


def _fica_de_fora(relativo: str) -> bool:
    if relativo in (BANCO, BANCO + "-journal"):
        return True                 # o banco vai a parte; o journal e lixo de gravacao
    if "__pycache__" in relativo.split("/"):
        return True
    return any(relativo == f or relativo.startswith(f + "/") for f in FORA)


def arquivos(raiz: Path) -> list[Path]:
    """Os arquivos que vao para a copia, fora o banco, em ordem."""
    saida = []
    for nome in O_QUE_GUARDAR:
        pasta = raiz / nome
        if not pasta.exists():
            continue
        candidatos = sorted(pasta.rglob("*")) if pasta.is_dir() else [pasta]
        for arquivo in candidatos:
            if arquivo.is_file() and not _fica_de_fora(arquivo.relative_to(raiz).as_posix()):
                saida.append(arquivo)
    return saida


def _dentro_de(caminho: Path, pasta: Path) -> bool:
    try:
        caminho.resolve().relative_to(pasta.resolve())
        return True
    except ValueError:
        return False


def listar(raiz: Path) -> Copia:
    """O que a copia levaria, sem copiar nada (o `radar guardar --listar`)."""
    lista = arquivos(raiz)
    banco = raiz / BANCO
    total = sum(a.stat().st_size for a in lista) + (banco.stat().st_size if banco.exists() else 0)
    return Copia(caminho=None, arquivos=len(lista) + (1 if banco.exists() else 0), bytes=total)


def guardar(destino: Path, raiz: Path, agora: datetime | None = None) -> Copia:
    """Grava `destino/radar-prf-AAAA-MM-DD-HHMM.zip` com tudo o que o git nao
    guarda. Recusa (ValueError) destino dentro do projeto e arquivo que ja
    existe - nunca escreve por cima de uma copia anterior."""
    destino = Path(destino)
    if _dentro_de(destino, raiz):
        raise ValueError(
            f"o destino {destino} fica dentro do projeto: a copia tem de ir para "
            "outro disco (pen drive, HD externo, nuvem privada)")
    if not destino.is_dir():
        raise ValueError(f"a pasta {destino} nao existe")
    agora = agora or datetime.now()
    caminho = destino / f"radar-prf-{agora:%Y-%m-%d-%H%M}.zip"
    if caminho.exists():
        raise ValueError(f"{caminho} ja existe: espere um minuto ou apague a copia antiga")

    lista = arquivos(raiz)
    total, quantos = 0, 0
    with zipfile.ZipFile(caminho, "w", compression=zipfile.ZIP_DEFLATED) as zip_:
        banco = raiz / BANCO
        if banco.exists():
            # O retrato consistente do banco, num arquivo temporario.
            with tempfile.TemporaryDirectory() as pasta:
                retrato = Path(pasta) / "radar.db"
                origem = sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)
                copia = sqlite3.connect(retrato)
                try:
                    origem.backup(copia)
                finally:
                    copia.close()
                    origem.close()
                zip_.write(retrato, BANCO)
                total += retrato.stat().st_size
                quantos += 1
        for arquivo in lista:
            zip_.write(arquivo, arquivo.relative_to(raiz).as_posix())
            total += arquivo.stat().st_size
            quantos += 1
    return Copia(caminho=caminho, arquivos=quantos, bytes=total)


# --- a retencao das copias de antes (PRF-96, auditoria P-58) ----------------
#
# Cada mudanca no banco (migracao, importacao, conserto de dado) deixa uma
# copia inteira em data/copias/: eram 31, 2 GB em 5 dias, no MESMO disco do
# banco - nao protegem de disco perdido (isso e o `radar guardar`), so servem
# para desfazer a mudanca recente. Ficam as mais novas e as que marcam um
# momento que nao volta.

#: Quantas copias de antes de mudanca ficam (escolha do Gabriel, 29/11/2026).
COPIAS_QUE_FICAM = 5
#: As que ficam sempre, por um pedaco do nome: o retrato de antes de zerar o
#: historico de treino (PRF-90).
COPIAS_GUARDADAS = ("antes-de-zerar",)


@dataclass(frozen=True)
class Retencao:
    ficam: list[Path]
    saem: list[Path]
    bytes_que_saem: int


def _quando(caminho: Path) -> float:
    """A hora da copia: a do arquivo mais novo dentro dela. A hora da pasta
    muda quando o Windows mexe nela; a do banco copiado, nao."""
    if caminho.is_file():
        return caminho.stat().st_mtime
    horas = [p.stat().st_mtime for p in caminho.rglob("*") if p.is_file()]
    return max(horas, default=caminho.stat().st_mtime)


def _tamanho(caminho: Path) -> int:
    if caminho.is_file():
        return caminho.stat().st_size
    return sum(p.stat().st_size for p in caminho.rglob("*") if p.is_file())


def retencao(pasta: Path, manter: int = COPIAS_QUE_FICAM,
             guardadas: tuple[str, ...] = COPIAS_GUARDADAS) -> Retencao:
    """O que fica e o que sai de `pasta`: as `manter` mais novas ficam, e as
    guardadas (pelo nome) tambem. Nao apaga nada: so diz."""
    itens = sorted(pasta.iterdir(), key=_quando, reverse=True) if pasta.exists() else []
    ficam = [p for i, p in enumerate(itens)
             if i < manter or any(pedaco in p.name for pedaco in guardadas)]
    saem = [p for p in itens if p not in ficam]
    return Retencao(ficam, saem, sum(_tamanho(p) for p in saem))


def apagar_copias(plano: Retencao) -> int:
    """Apaga as copias que saem. Devolve quantas. Sem volta."""
    import shutil

    for caminho in plano.saem:
        if caminho.is_dir():
            shutil.rmtree(caminho)
        else:
            caminho.unlink()
    return len(plano.saem)
