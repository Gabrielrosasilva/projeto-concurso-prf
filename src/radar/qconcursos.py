"""O link do Qconcursos de cada tema (decisao 140).

A faixa dizia "No Qconcursos: Direito Constitucional > direitos e deveres
individuais e coletivos" - um caminho escrito de cabeca no plano, que nao
existe no site, e o que existe trazia o art. 5º inteiro. Agora o tema aponta os
assuntos do proprio site, e a faixa abre o filtro pronto: a banca do arquivo
(na PRF, o Cebraspe), sem anulada nem desatualizada, so os assuntos do tema.

O radar nao consulta o Qconcursos (os termos proibem raspagem): os numeros
moram no config/qconcursos.yml, tirados das listas que eu copiei do site, e
aqui so se monta o endereco. Puro: le o arquivo e devolve o link.
"""
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

import yaml

from radar import cache, config
from radar import cronograma as plano_de_estudo
from radar.fichas import chave_do_tema, tema_da_faixa

ENDERECO = "https://www.qconcursos.com/questoes-de-concursos/questoes"


@dataclass(frozen=True)
class LinkDoTema:
    """Um tema do arquivo: a disciplina e os assuntos do site, e o aviso
    quando o assunto do site e mais largo que o tema."""

    tema: str
    banca: int
    disciplina: int
    assuntos: tuple = ()          # ((numero, nome no site), ...)
    aviso: str | None = None
    # O tema que o site divide entre disciplinas (PRF-116: a contagem no
    # Raciocinio Logico e a estatistica na Estatistica). O site junta as
    # disciplinas no mesmo filtro, uma depois da outra no endereco - o
    # formato do link que o Gabriel copiou com Matematica e Estatistica.
    mais_disciplinas: tuple = ()

    @property
    def url(self) -> str:
        """O endereco do filtro, no formato que o proprio site gera."""
        parametros = [
            ("discipline_ids[]", numero) for numero in (self.disciplina, *self.mais_disciplinas)
        ] + [
            ("examining_board_ids[]", self.banca),
            ("exclude_nullified", "true"),
            ("exclude_outdated", "true"),
            ("per_page", 20),
        ] + [("subject_ids[]", numero) for numero, _ in self.assuntos]
        return f"{ENDERECO}?{urlencode(parametros)}"

    @property
    def nomes(self) -> list[str]:
        return [nome for _, nome in self.assuntos]


def carregar(caminho: Path | None = None) -> dict[str, LinkDoTema]:
    """{chave do tema: LinkDoTema}. Sem o arquivo, nenhum tema tem link e a
    faixa continua com o filtro escrito do plano."""
    arquivo = Path(caminho or (config.diretorio_config() / "qconcursos.yml"))
    if not arquivo.exists():
        return {}
    # Lido de novo so quando o arquivo muda: a tela Hoje o lia uma vez por
    # faixa. A copia do dicionario protege o guardado de quem o alterar.
    return dict(cache.do_arquivo(arquivo, lambda: _ler(arquivo), nome="qconcursos"))


def _ler(arquivo: Path) -> dict[str, LinkDoTema]:
    dados = yaml.safe_load(arquivo.read_text(encoding="utf-8")) or {}
    banca = int(dados["banca"])
    links = {}
    for item in dados.get("temas") or []:
        # `disciplina: 4` ou, quando o tema passa por mais de uma, `[4, 13]`.
        disciplinas = item["disciplina"]
        if not isinstance(disciplinas, list):
            disciplinas = [disciplinas]
        link = LinkDoTema(
            tema=item["tema"], banca=banca, disciplina=int(disciplinas[0]),
            mais_disciplinas=tuple(int(numero) for numero in disciplinas[1:]),
            assuntos=tuple((int(numero), str(nome))
                           for numero, nome in (item.get("assuntos") or {}).items()),
            aviso=item.get("aviso"))
        links[chave_do_tema(link.tema)] = link
    return links


def do_tema(tema: str | None, links: dict[str, LinkDoTema] | None = None) -> LinkDoTema | None:
    """O link do tema, reconhecido como a ficha: sem acento, sem caixa."""
    links = carregar() if links is None else links
    return links.get(chave_do_tema(tema))


def da_faixa(faixa, links: dict[str, LinkDoTema] | None = None) -> LinkDoTema | None:
    """O link da faixa de questoes, pelo tema do titulo (sem o prefixo, como a
    ficha: "R+7: Vozes do verbo" e o tema "Vozes do verbo").

    Toda faixa que guarda acerto ganha o link, e nao so a marcada
    `onde: qconcursos` (PRF-115): na PRF as questoes sao no radar, e o botao
    fica ao lado do "Treinar no radar" para fazer mais no site. A faixa de
    teoria do mesmo tema nao ganha link: nela nao se faz questao."""
    if faixa is None or not plano_de_estudo.tem_acerto(faixa):
        return None
    return do_tema(tema_da_faixa(faixa.titulo, getattr(faixa, "materia", None)), links)
