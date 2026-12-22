"""As mudancas de estrutura do banco, numeradas, com copia antes e desfazer.

Ate a Etapa 2 o banco so ganhava coluna nova (`db._adicionar_colunas_novas`)
e ninguem guardava a versao. Isso bastou enquanto a mudanca era coluna vazia.
A Etapa 2 traz tabela nova E dado novo derivado do antigo (a evidencia de
cada questao, a arvore de conteudos, as ligacoes dos textos antigos), e o
pedido (secao 21) e claro: copia antes, nenhuma linha perdida, conferencia
"antes x depois" e um jeito de desfazer.

O minimo para isso, sem Alembic:

- **a versao** fica na tabela `versao_do_banco` (sem ela, versao 0);
- **cada passo** e uma funcao numerada em `PASSOS`, que leva o dado antigo
  para o formato novo. A estrutura (tabela e coluna) continua vindo do
  modelo, pelo `create_all` e pelo `_adicionar_colunas_novas`;
- **antes de qualquer passo**, o radar.db e copiado para
  `data/copias/migracao-v<de>-para-v<para>-<hora>/`, fora do git;
- **desfazer** e restaurar essa copia (`radar migrar --desfazer`).

Banco novo (sem tabela nenhuma) nao migra: nasce na versao atual. E o caso de
todo teste e do robo do GitHub, que monta o banco do zero a cada execucao.
"""
import logging
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import Engine, func, inspect, select, text

from radar import config
from radar.models import Base, VersaoDoBanco, agora
from radar.util import fuso_local

log = logging.getLogger(__name__)

PREFIXO_DA_COPIA = "migracao"
#: A hora que o `copiar_banco` poe no fim do nome da pasta.
HORA_DA_COPIA = re.compile(r"\d{4}-\d{2}-\d{2}-\d{6}$")


def _exportar_sem_perder(qual: str) -> None:
    """Leva uma tabela do banco para o JSON versionado - menos quando o banco
    tem MENOS linhas que o arquivo.

    O arquivo e o registro de onde o banco se refaz. Migrar um banco ANTIGO
    (depois de um `radar migrar --desfazer`, ou de uma copia velha) e
    exportar em seguida trocava o arquivo novo pelo velho: na auditoria de
    04/10, as 779 geradas do `questoes_geradas.json` viraram 50 (BUG-5).
    Com menos linhas no banco, o arquivo fica como esta e o log diz por que;
    o `radar importar` traz o arquivo para o banco, e o `radar exportar` faz
    o contrario de proposito (decisao 102).
    """
    import json

    from radar import acervo
    from radar.db import criar_tabelas, sessao
    from radar.models import ErroAnotado, EstudoExtra, QuestaoGerada

    tabela, caminho, exportar = {
        "geradas": (QuestaoGerada, acervo.caminho_das_geradas, acervo.exportar_geradas),
        "erros": (ErroAnotado, acervo.caminho_dos_erros, acervo.exportar_erros),
        "extras": (EstudoExtra, acervo.caminho_dos_extras, acervo.exportar_extras),
    }[qual]
    arquivo = caminho()
    no_arquivo = 0
    if arquivo.exists():
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
            no_arquivo = len(dados) if isinstance(dados, list) else 0
        except ValueError:
            no_arquivo = 0
    criar_tabelas()
    with sessao() as s:
        no_banco = s.scalar(select(func.count()).select_from(tabela))
    if no_banco < no_arquivo:
        log.warning(
            "migração: %s não exportado - o banco tem %d e %s tem %d. O arquivo "
            "ficou como estava; `radar importar` traz ele para o banco.",
            qual, no_banco, arquivo.name, no_arquivo)
        return
    exportar()


def _passo_1() -> None:
    """Etapa 2: a evidencia de cada questao, a arvore e as ligacoes antigas.

    Importado aqui dentro de proposito: o `servico` usa o `db`, e o `db` chama
    esta migracao - importar no topo faria um ciclo.
    """
    from radar.servico import conteudos, evidencia

    conteudos.semear()
    evidencia.atualizar()
    conteudos.ligar_textos_antigos()
    # A ligacao nova vai para os arquivos versionados ja: o `sincronizar` nao
    # exporta as geradas, e o banco e reconstruivel.
    _exportar_sem_perder("geradas")
    _exportar_sem_perder("erros")
    _exportar_sem_perder("extras")


def _passo_2() -> None:
    """Etapa 3A: o tipo de questao e a pegadinha na classificacao.

    So coluna nova, e a coluna vem do modelo: nao ha dado antigo a levar. O
    passo existe para a mudanca ter versao e copia antes, como toda outra.
    """


def _passo_3() -> None:
    """Etapa 3A: a classificacao passa a ser pela CHAVE da questao inteira.

    A tabela e refeita: a coluna da questao muda de nome e de sentido, e o
    SQLite nao troca coluna de lugar. Cada linha antiga volta pela mesma regra
    do importar do JSON antigo: com a chave da unica questao daquele
    enunciado, ou pendente em cada uma quando o enunciado se repete.
    """
    from radar.db import get_engine
    from radar.models import Classificacao
    from radar.servico import classificacoes

    engine = get_engine()
    colunas = {c["name"] for c in inspect(engine).get_columns("classificacoes")}
    if "impressao" not in colunas:
        return          # a tabela ja nasceu com a chave
    with engine.begin() as conexao:
        antigas = [dict(linha._mapping) for linha in
                   conexao.execute(text("SELECT * FROM classificacoes"))]
        conexao.execute(text("DROP TABLE classificacoes"))
    Classificacao.__table__.create(engine)
    for antiga in antigas:
        antiga.pop("chave", None)        # a coluna vazia que o modelo novo pos
        for campo in ("classificada_em", "conferida_em"):
            if antiga.get(campo) is not None:
                antiga[campo] = str(antiga[campo])
        for linha in classificacoes._das_linhas_antigas(antiga):
            classificacoes._classificar_da_linha(linha)


def _passo_4() -> None:
    """Etapa 5: o escopo e a base de cada questao gerada.

    Quatro colunas novas em `questoes_geradas` (modo_do_pedido, escopo, base e
    evidencia_da_base), e o dado antigo fica NULO de proposito: as 50 geradas
    nasceram de um pedido que nao tinha escopo nenhum, e preencher agora diria
    que elas foram pedidas de um jeito que nao foram. O que o passo faz e
    levar as colunas novas para o arquivo versionado - o banco e reconstruivel
    a partir dele, e sem isto a reconstrucao perderia os campos.
    """
    _exportar_sem_perder("geradas")


def _passo_5() -> None:
    """Secao F (F3): a chave da questao real de base de cada gerada.

    Uma coluna nova em `questoes_geradas` (origem_chave), que vem do modelo. O
    passo preenche as variacoes antigas so quando a impressao delas aponta
    para uma questao so do acervo; quando aponta para questoes diferentes, a
    chave fica nula - chutar uma seria o erro que o passo corrige. Depois leva
    a coluna para o arquivo versionado, de onde o banco e reconstruido.
    """
    from radar.servico import geradas

    geradas.preencher_origem_chave()
    _exportar_sem_perder("geradas")


def _passo_6() -> None:
    """Item 4 de 06/10/2026: o texto-base das questoes de interpretacao.

    Uma coluna nova em `questoes_de_prova` (texto_base), que vem do modelo. O
    passo le de novo os cadernos do alvo por colunas e preenche so ela; sem o
    PDF na maquina (o robo do GitHub, um banco novo) nao ha o que ler, e a
    coluna fica nula. Nao ha arquivo versionado a levar: o texto e de
    terceiros e mora so no banco.
    """
    from radar.servico import provas

    provas.guardar_textos_base()


def _passo_7() -> None:
    """Decisao 142 (07/10/2026): o "vou no chute" e a nota de cada faixa.

    Duas colunas novas, que vem do modelo e o `_criar_estrutura` ja criou
    antes dos passos: `respostas_de_simulado.chutou` e
    `estados_do_dia.notas_das_faixas`. As linhas antigas ficam nulas: ninguem
    marcou nada nelas, e preencher com "nao" seria inventar.
    """


def _passo_8() -> None:
    """Decisao 151 (09/10/2026): o nivel de cada questao gerada.

    Quatro colunas novas em `questoes_geradas` (nivel, por_que_o_nivel,
    nivel_procedencia e suspeita), que vem do modelo. As linhas antigas ficam
    nulas - "sem nivel" - ate a classificacao pelo Claude Code: preencher
    agora diria que a IA declarou um nivel que ninguem declarou. O passo leva
    as colunas para o arquivo versionado, de onde o banco e reconstruido.
    """
    _exportar_sem_perder("geradas")


def _passo_9() -> None:
    """Decisao 174 (18/10/2026): o motivo de cada resposta errada.

    Uma coluna nova, `respostas_de_simulado.motivo`, que vem do modelo. As
    linhas antigas ficam nulas - "nao disse" -, e o passado nao e preenchido:
    dos 4 erros do caderno que vieram do radar, so 1 casava com uma unica
    resposta errada, e escolher entre as outras seria chutar. O "vou no
    chute" das respostas antigas ja conta como "chutei" pela regra do
    `erros.motivo_do_erro`, sem gravar nada.
    """


def _passo_10() -> None:
    """Decisao 178 (19/10/2026): o sublinhado e o negrito do caderno.

    Uma coluna nova, `questoes.destaques`, que vem do modelo. Ela fica nula
    aqui: preencher e ler de novo cada caderno com a posicao das letras (uns
    2 s por PDF, centenas de PDFs), e isso nao cabe num passo que roda dentro
    de qualquer comando. Quem preenche e o `radar questoes --destaques`, e a
    leitura de cada caderno novo dali em diante.
    """


def _passo_11() -> None:
    """Decisao PMSC-27 (03/11/2026): o gabarito buscado pelo Claude Code.

    Duas colunas novas, `questoes.gabarito_a_conferir` e
    `questoes.gabarito_link`, que vem do modelo. As linhas antigas ficam
    nulas: o gabarito delas veio do caderno ou do site. Quem preenche e o
    `radar questoes-do-qconcursos --aplicar`, pelo
    `data/gabaritos_buscados.json`.
    """


def _passo_12() -> None:
    """PRF-40 (26/11/2026): a explicacao da questao gerada de Certo/Errado.

    Uma coluna nova, `questoes_geradas.explicacao`, que vem do modelo. As
    1.404 geradas de antes (todas de multipla escolha) ficam nulas: ninguem
    escreveu explicacao para elas. O passo leva a coluna para o arquivo
    versionado, de onde o banco e reconstruido.
    """
    _exportar_sem_perder("geradas")


def _passo_13() -> None:
    """PRF-51 (27/11/2026): a pegadinha e o "como ficaria certo" da gerada.

    Duas colunas novas em `questoes_geradas` (pegadinha e como_ficaria_certo),
    que vem do modelo: o painel da gerada fica com as partes do da questao
    real. As geradas de antes ficam nulas - ninguem escreveu essas partes
    para elas. O passo leva as colunas para o arquivo versionado.
    """
    _exportar_sem_perder("geradas")


def _passo_14() -> None:
    """PRF-54 (27/11/2026): a procedencia das partes escritas depois.

    Uma coluna nova, `questoes_geradas.partes_procedencia`, que vem do modelo:
    a pegadinha e o "como ficaria certo" das geradas de antes da PRF-51 sao
    escritos depois do item, por outro pedido, e a procedencia deles nao e a
    do item (regra 2 do CLAUDE.md). Nula nas demais. O passo leva a coluna
    para o arquivo versionado.
    """
    _exportar_sem_perder("geradas")


def _passo_15() -> None:
    """PRF-93 (29/11/2026): a confianca de cada resposta (sei, acho, chute).

    Uma coluna nova, `respostas_de_simulado.confianca`, que vem do modelo e o
    `_criar_estrutura` ja criou antes dos passos. As respostas de antes ficam
    nulas: ninguem marcou nada nelas, e preencher seria inventar. O "chute"
    de antes continua no `chutou`.
    """


def _passo_16() -> None:
    """PRF-94 (29/11/2026): o motivo de rejeitar uma questao gerada.

    Uma coluna nova, `questoes_geradas.motivo_da_rejeicao`, que vem do modelo:
    qual dos 8 defeitos da auditoria fez rejeitar. As rejeitadas de antes
    ficam nulas - ninguem disse o motivo. O passo leva a coluna para o arquivo
    versionado.
    """
    _exportar_sem_perder("geradas")


def _passo_17() -> None:
    """PRF-95 (29/11/2026): a conferencia pelo uso da gerada (O-16).

    Uma coluna nova, `questoes_geradas.conferida_na_lei_em`, que vem do
    modelo: quando eu li o artigo e o gabarito bateu. As de antes ficam nulas -
    ninguem conferiu. O passo leva a coluna para o arquivo versionado.
    """
    _exportar_sem_perder("geradas")


def _passo_18() -> None:
    """PRF-122 (22/12/2026): a anotacao do dia que grava sozinha.

    Uma coluna nova, `estados_do_dia.anotacao_do_dia`, que vem do modelo. A
    anotacao do "Como foi o dia" so gravava junto com a meta (o registro do
    dia nao existe sem ela), e o que eu escrevia antes de escolher a meta se
    perdia. Agora ela mora no estado do dia, que nasce sem meta.

    O dado antigo: cada `registros_de_estudo.anotacao` com texto e COPIADA
    para o estado do mesmo dia (criado, se o dia nao tinha estado). A copia so
    entra onde a coluna nova esta vazia, e o original fica onde estava: nada
    e apagado nem trocado.
    """
    from radar.db import sessao
    from radar.models import EstadoDoDia, RegistroDoDia

    with sessao() as s:
        for registro in s.scalars(select(RegistroDoDia)):
            texto = (registro.anotacao or "").strip()
            if not texto:
                continue
            estado = s.scalar(select(EstadoDoDia).where(EstadoDoDia.data == registro.data))
            if estado is None:
                estado = EstadoDoDia(data=registro.data, faixas_feitas=[])
                s.add(estado)
            if not (estado.anotacao_do_dia or "").strip():
                estado.anotacao_do_dia = registro.anotacao
                estado.atualizado_em = agora()


#: versao -> (o que muda, a funcao). A ordem e a dos numeros; passo aplicado
#: nao se edita nunca mais: mudanca nova e passo novo.
PASSOS = {
    1: ("A árvore de conteúdos, as classificações e a evidência de cada questão",
        _passo_1),
    2: ("O tipo de questão e a pegadinha na classificação", _passo_2),
    3: ("A classificação pela chave da questão inteira (enunciado e alternativas)",
        _passo_3),
    4: ("O escopo e a base de cada questão gerada (modo do pedido, base, evidência)",
        _passo_4),
    5: ("A chave da questão real de base de cada questão gerada", _passo_5),
    6: ("O texto-base das questões de interpretação das provas do alvo", _passo_6),
    7: ("O \"vou no chute\" de cada resposta e a nota de cada faixa", _passo_7),
    8: ("O nível de cada questão gerada (fácil, média ou difícil)", _passo_8),
    9: ("O motivo de cada resposta errada (num clique, depois do erro)", _passo_9),
    10: ("O sublinhado e o negrito do caderno em cada questão", _passo_10),
    11: ("O gabarito buscado pelo Claude Code, a conferir (\"verificar a questão\")",
         _passo_11),
    12: ("A explicação de cada questão gerada de Certo/Errado", _passo_12),
    13: ("A pegadinha e o \"como ficaria certo\" de cada questão gerada", _passo_13),
    14: ("Quem escreveu a pegadinha das questões geradas antigas, e quando", _passo_14),
    15: ("A confiança de cada resposta (sei, acho, chute)", _passo_15),
    16: ("O motivo de rejeitar uma questão gerada", _passo_16),
    17: ("A gerada conferida na lei por mim", _passo_17),
    18: ("A anotação do dia que grava sozinha, sem a meta", _passo_18),
}
VERSAO_ATUAL = max(PASSOS)


@dataclass
class Relatorio:
    de: int
    para: int
    #: {tabela: linhas}. Tabela que nao existia antes nao aparece em `antes`.
    antes: dict[str, int] = field(default_factory=dict)
    depois: dict[str, int] = field(default_factory=dict)
    copia: Path | None = None

    @property
    def mudou(self) -> bool:
        return self.para != self.de

    @property
    def perdidas(self) -> dict[str, int]:
        """{tabela: quantas linhas sumiram}. Tem que ser vazio, sempre."""
        return {tabela: n - self.depois.get(tabela, 0)
                for tabela, n in self.antes.items()
                if self.depois.get(tabela, 0) < n}


class MigracaoFalhou(RuntimeError):
    """Um passo terminou com menos linhas do que comecou. O banco e
    devolvido a copia antes de esta excecao subir."""


def _tabelas(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def versao(engine: Engine) -> int:
    if VersaoDoBanco.__tablename__ not in _tabelas(engine):
        return 0
    with engine.connect() as conexao:
        lida = conexao.execute(select(func.max(VersaoDoBanco.versao))).scalar()
    return lida or 0


def _gravar_versao(engine: Engine, numero: int) -> None:
    VersaoDoBanco.__table__.create(engine, checkfirst=True)
    with engine.begin() as conexao:
        conexao.execute(VersaoDoBanco.__table__.delete())
        conexao.execute(VersaoDoBanco.__table__.insert().values(
            id=1, versao=numero, migrado_em=agora()))


def contar_linhas(engine: Engine) -> dict[str, int]:
    """{tabela: linhas}, de toda tabela que existe no banco agora."""
    contagem = {}
    with engine.connect() as conexao:
        for tabela in sorted(_tabelas(engine)):
            contagem[tabela] = conexao.execute(
                text(f'SELECT COUNT(*) FROM "{tabela}"')).scalar()
    return contagem


# --- a copia ---------------------------------------------------------------------

def caminho_das_copias() -> Path:
    return config.diretorio_dados() / "copias"


def _arquivo_do_banco() -> Path | None:
    url = config.url_do_banco()
    if not url.startswith("sqlite:///"):
        return None
    return Path(url.removeprefix("sqlite:///"))


def copiar_banco(nome: str) -> Path:
    """Copia o radar.db para `data/copias/<nome>-<hora>/` e devolve a pasta.

    Pela API de backup do SQLite, e nao por copia de arquivo: com o `radar
    web` aberto, copiar o arquivo no meio de uma gravacao daria uma copia
    quebrada.
    """
    banco = _arquivo_do_banco()
    if banco is None:
        raise RuntimeError("A cópia de segurança só sabe copiar banco SQLite.")
    pasta = caminho_das_copias() / f"{nome}-{datetime.now(fuso_local()):%Y-%m-%d-%H%M%S}"
    pasta.mkdir(parents=True, exist_ok=False)
    with closing(sqlite3.connect(banco)) as origem, \
         closing(sqlite3.connect(pasta / banco.name)) as destino:
        origem.backup(destino)
    return pasta


def _restaurar(pasta: Path) -> None:
    from radar import db

    banco = _arquivo_do_banco()
    copia = pasta / banco.name
    if not copia.exists():
        raise FileNotFoundError(f"A cópia {copia} não existe.")
    # Solta a conexao antes: o SQLite nao deixa sobrescrever um banco que o
    # proprio processo esta segurando.
    db.resetar_engine()
    with closing(sqlite3.connect(copia)) as origem, \
         closing(sqlite3.connect(banco)) as destino:
        origem.backup(destino)


# --- migrar e desfazer -------------------------------------------------------------

def _criar_estrutura(engine: Engine) -> None:
    from radar.db import _adicionar_colunas_novas

    Base.metadata.create_all(engine)
    _adicionar_colunas_novas(engine)


def preparar(engine: Engine) -> Relatorio | None:
    """O que o `db.criar_tabelas` chama: banco novo nasce na versao atual, e
    banco velho e migrado. Devolve o relatorio quando migrou."""
    if not _tabelas(engine):
        _criar_estrutura(engine)
        _gravar_versao(engine, VERSAO_ATUAL)
        return None
    if versao(engine) >= VERSAO_ATUAL:
        return None
    relatorio = migrar(engine)
    log.warning("Banco migrado da versão %d para a %d. Cópia de antes em %s",
                relatorio.de, relatorio.para, relatorio.copia)
    return relatorio


def migrar(engine: Engine | None = None) -> Relatorio:
    """Leva o banco a `VERSAO_ATUAL`, passo a passo, com copia antes.

    Rodar de novo num banco ja migrado nao faz nada: a versao gravada diz que
    os passos ja foram aplicados, e nenhum deles roda duas vezes.
    """
    from radar import db

    engine = engine or db.get_engine()
    # Os passos chamam `criar_tabelas`, que migraria de novo se nao soubesse
    # que a versao ja esta sendo cuidada aqui.
    db._versao_conferida = True
    if not _tabelas(engine):
        # Banco vazio nao tem o que copiar nem o que levar: nasce na atual.
        preparar(engine)
        return Relatorio(de=VERSAO_ATUAL, para=VERSAO_ATUAL)
    de = versao(engine)
    relatorio = Relatorio(de=de, para=de)
    if de >= VERSAO_ATUAL:
        relatorio.antes = relatorio.depois = contar_linhas(engine)
        return relatorio

    relatorio.antes = contar_linhas(engine)
    if _arquivo_do_banco() is not None:
        relatorio.copia = copiar_banco(f"{PREFIXO_DA_COPIA}-v{de}-para-v{VERSAO_ATUAL}")

    _criar_estrutura(engine)
    for numero in range(de + 1, VERSAO_ATUAL + 1):
        _, passo = PASSOS[numero]
        log.info("migração %d: %s", numero, PASSOS[numero][0])
        passo()
    relatorio.depois = contar_linhas(engine)

    if relatorio.perdidas:
        # Nenhum passo apaga linha. Se sumiu, e defeito: o banco volta a copia
        # e a migracao para, em vez de seguir com o dado a menos.
        if relatorio.copia is not None:
            _restaurar(relatorio.copia)
        raise MigracaoFalhou(f"Linhas perdidas: {relatorio.perdidas}. O banco "
                             f"voltou à cópia de {relatorio.copia}.")
    _gravar_versao(engine, VERSAO_ATUAL)
    relatorio.para = VERSAO_ATUAL
    # De novo, agora com a versao gravada: e o banco como ele ficou.
    relatorio.depois = contar_linhas(engine)
    return relatorio


def ultima_copia() -> Path | None:
    """A copia da migracao mais recente, pela HORA do fim do nome.

    O nome comeca pela versao ("migracao-v4-para-v5-2026-10-03-205958"), e
    a ordem alfabetica dele nao e a do tempo: uma "v0-para-v4" de ontem
    vinha antes de uma "v4-para-v5" de hoje so por sorte. E so vale a pasta
    que tem o banco - sem ele nao ha o que restaurar.
    """
    pasta = caminho_das_copias()
    if not pasta.exists():
        return None
    banco = _arquivo_do_banco()
    nome_do_banco = banco.name if banco else "radar.db"
    copias = [p for p in pasta.iterdir()
              if p.is_dir() and p.name.startswith(PREFIXO_DA_COPIA + "-")
              and HORA_DA_COPIA.search(p.name) and (p / nome_do_banco).exists()]
    return max(copias, key=lambda p: HORA_DA_COPIA.search(p.name).group(0), default=None)


def desfazer() -> Path:
    """Devolve o banco a copia da ultima migracao. Devolve a pasta usada.

    Antes de sobrescrever, o banco de agora tambem e copiado: desfazer por
    engano tem que ter volta. Para ficar na versao antiga, o codigo tambem
    tem que voltar (git): o proximo comando do radar novo migraria de novo.
    """
    copia = ultima_copia()
    if copia is None:
        raise FileNotFoundError("Não há cópia de migração em data/copias/.")
    copiar_banco("antes-de-desfazer")
    _restaurar(copia)
    return copia

