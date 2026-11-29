"""Linha de comando do radar.

    radar coletar
    radar listar --uf SC --termo "guarda municipal"
    radar web
"""
import logging
import subprocess
from datetime import date, datetime
from pathlib import Path

import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from radar import acervo, alvo as alvos, automacao, avisos, config, cronograma, eventos as linha_do_tempo, servico
from radar import fichas as fichas_puras
from radar import provas as _provas
from radar.models import agora
from radar.origem import SELOS
from radar.util import (
    dias_ate,
    formatar_data,
    fuso_local,
    ip_local,
    para_local,
    porta_ocupada,
    primeira_porta_livre,
)


def _prazo(quando) -> str:
    """Data de fechamento com o aviso de urgencia junto."""
    if quando is None:
        return "--"
    faltam = dias_ate(quando)
    texto = formatar_data(quando)
    if faltam < 0:
        return f"[dim]{texto}[/]"
    if faltam <= 7:
        return f"[bold red]{texto} ({faltam}d)[/]"
    return f"{texto} ({faltam}d)"

app = typer.Typer(help="Radar de concursos públicos (uso pessoal)", no_args_is_help=True)
console = Console()
log = logging.getLogger(__name__)

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@app.command()
def coletar() -> None:
    """Busca nas fontes e grava os concursos novos e os que mudaram."""
    with console.status("Coletando..."):
        resultados = servico.coletar_tudo()

    houve_erro = False
    for resultado in resultados:
        if resultado.erro:
            houve_erro = True
            console.print(f"[red]{resultado}[/]")
        else:
            console.print(f"[green]{resultado}[/]")

    if houve_erro:
        console.print(
            "\n[yellow]Uma ou mais fontes falharam.[/] As demais foram gravadas "
            "normalmente."
        )


# O nome do campo e cru de proposito (vai para o banco); na tela vira gente.
SITUACAO_LEGIVEL = {
    "prevista": "previsto",
    "autorizado": "autorizado",
    "banca_definida": "banca contratada",
    "edital_publicado": "edital publicado",
    "inscricoes_abertas": "inscrições abertas",
    "encerrado": "encerrado",
    "desconhecida": "-",
}

ROTULO_DO_ANEL = {
    "nucleo": "Perto",
    "proximo": "Proximo",
    "estadual": "Estadual SC",
    "remoto": "Longe",
    "indefinida": "A confirmar",
}

CORES_DO_ANEL = {
    "nucleo": "bold green",
    "proximo": "yellow",
    "estadual": "bold magenta",
    "remoto": "dim",
    "indefinida": "magenta",
}


@app.command()
def atualizar(
    completo: bool = typer.Option(
        False, "--completo",
        help="Também baixa provas novas e lê as questões delas (demora)",
    ),
    avisar_telegram: bool = typer.Option(
        False,
        "--avisar/--sem-avisar",
        help="Manda no Telegram (por padrão NÃO manda: quem avisa é o robô)",
    ),
) -> None:
    """Roda a rotina inteira, na ordem certa. Sem mandar mensagem.

    Existe porque manter o radar em dia exigia seis comandos numa sequencia que
    so fazia sentido para quem a escreveu: coletar antes de detalhar, detalhar
    antes de baixar edital, edital antes de elegibilidade.

    **Nao avisa no Telegram por padrao.** Quem manda mensagem e o robo do
    GitHub, uma vez por dia, e ele e o unico - com os dois avisando, o mesmo
    concurso chegava duas vezes no celular, porque cada um guardava a sua
    propria lista do que ja tinha avisado. Para mandar daqui assim mesmo, use
    `--avisar`.

    Cada etapa que falha e registrada e a rotina segue - a mesma regra que vale
    para fonte fora do ar desde a primeira fase. O resumo no fim diz o que deu
    certo e o que nao.
    """
    etapas = [
        ("Coletando das fontes", lambda: str(_resumo_da_coleta())),
        ("Lendo a página dos concursos novos",
         lambda: str(servico.detalhar_pendentes(limite=15))),
        ("Baixando edital de concurso aberto",
         lambda: str(servico.montar_acervo(limite=5, abertos=True))),
        ("Lendo o que o edital exige",
         lambda: str(servico.ler_elegibilidade(limite=30))),
        ("Conferindo retificação de edital",
         lambda: str(servico.conferir_retificacoes(limite=10))),
    ]

    if avisar_telegram:
        # Dois avisos, e nesta ordem: primeiro o que mudou no que eu JA sigo,
        # depois o que apareceu de novo. Se o teto do dia cortar alguma coisa,
        # que corte a descoberta, e nao a mudanca no meu favorito.
        etapas.append(
            ("Avisando mudança nos favoritos",
             lambda: str(servico.avisar_favoritos()))
        )
        etapas.append(("Avisando no Telegram", lambda: str(servico.avisar())))

    if completo:
        etapas.append(
            ("Montando o acervo de provas", lambda: str(servico.montar_acervo(limite=10)))
        )
        etapas.append(
            ("Extraindo questões dos cadernos",
             lambda: str(servico.extrair_questoes(limite=20)))
        )

    falhas = 0
    for numero, (titulo, acao) in enumerate(etapas, start=1):
        console.print(f"\n[bold cyan]{numero}/{len(etapas)}[/] {titulo}")
        try:
            with console.status(titulo + "..."):
                resumo = acao()
            console.print(f"   [green]{resumo}[/]")
        except Exception as erro:  # noqa: BLE001 - etapa quebrada nao para a rotina
            falhas += 1
            console.print(f"   [red]falhou: {type(erro).__name__}[/]")
            log.warning("etapa %r falhou", titulo, exc_info=True)

    console.print()
    if falhas:
        console.print(f"[yellow]Terminei com {falhas} etapa(s) com problema.[/]")
    else:
        console.print("[green]Tudo em dia.[/]")

    abertas = len(servico.listar(abertas=True, todas_relevancias=True))
    console.print(f"[bold]{abertas}[/] concurso(s) com inscrição aberta agora.")
    console.print("[dim]Veja na tela: radar web[/]")


def _resumo_da_coleta() -> str:
    """Uma linha com o que cada fonte trouxe."""
    return " | ".join(
        f"{r.fonte}: {r.novos} novo(s)" for r in servico.coletar_tudo()
    )


@app.command()
def listar(
    uf: str = typer.Option(None, help="Sigla do estado, ex: SC"),
    banca: str = typer.Option(None, help="Nome da banca, ex: FEPESE"),
    termo: str = typer.Option(None, help="Palavra no título ou no resumo"),
    situacao: str = typer.Option(None, help="Ex: edital_publicado, autorizado"),
    relevancia: str = typer.Option(
        None, help="nucleo, proximo, estadual, remoto ou indefinida"
    ),
    todos: bool = typer.Option(
        False, "--todos", help="Mostra todos os anéis, não só o que é perto"
    ),
    noticias: bool = typer.Option(
        False, "--noticias", help="Inclui o que o filtro marcou como notícia"
    ),
    abertas: bool = typer.Option(
        False, "--abertas", help="Só o que dá para se inscrever hoje"
    ),
    favoritos: bool = typer.Option(
        False, "--favoritos", help="Só os que eu marquei como favoritos"
    ),
    salario_min: float = typer.Option(
        None, "--salario-min", help="Remuneração mínima, ex: 5000"
    ),
    limite: int = typer.Option(30, help="Quantidade máxima de linhas"),
) -> None:
    """Mostra o que ja esta no banco.

    Por padrao so aparece o que esta perto (nucleo e proximo). Use --todos
    para ver o resto.
    """
    itens = servico.listar(
        uf=uf, banca=banca, termo=termo, situacao=situacao,
        relevancia=relevancia, todas_relevancias=todos,
        incluir_noticias=noticias, abertas=abertas, favoritos=favoritos,
        salario_min=salario_min, limite=limite,
    )

    tabela = Table(title=f"{len(itens)} concurso(s)")
    # O id aparece para dar para favoritar pelo terminal: radar favoritar <id>
    tabela.add_column("id", style="dim", no_wrap=True)
    tabela.add_column("Onde", no_wrap=True)
    tabela.add_column("Salário", justify="right", no_wrap=True)
    tabela.add_column("Inscrição até", no_wrap=True)
    tabela.add_column("Status", no_wrap=True)
    tabela.add_column("Título")

    for c in itens:
        cor = CORES_DO_ANEL.get(c.relevancia, "")
        salario = f"{c.salario:,.0f}".replace(",", ".") if c.salario else "--"
        estrela = "*" if c.interesse == servico.FAVORITO else " "
        tabela.add_row(
            f"{estrela}{c.id}",
            f"[{cor}]{ROTULO_DO_ANEL.get(c.relevancia, c.relevancia)}[/]",
            salario,
            _prazo(c.inscricoes_ate),
            SITUACAO_LEGIVEL.get(c.situacao, c.situacao),
            c.titulo,
        )

    console.print(tabela)

    if not itens and not todos:
        contagem = servico.contar_por_relevancia()
        fora = contagem["remoto"] + contagem["indefinida"]
        if fora:
            console.print(
                f"\n[yellow]Nada perto de você por enquanto.[/] Há {fora} "
                f"concurso(s) em outras regiões: use [bold]radar listar --todos[/]"
            )


@app.command()
def carga_inicial(
    dias: int = typer.Option(90, help="Quantos dias de histórico buscar"),
    fonte: str = typer.Option(
        "concursosnobrasil",
        help="De onde: concursosnobrasil (o feed), doe_sc (o Diario Oficial do "
             "Estado) ou aocp (a lista do Instituto AOCP)",
    ),
    sim: bool = typer.Option(False, "--sim", help="Não perguntar antes de começar"),
) -> None:
    """Traz o historico que a coleta diaria nao pegou.

    O RSS e um fluxo: mostra so o que e recente. Quem liga o radar hoje ve os
    concursos de hoje e nada de antes. Este comando anda para tras no feed,
    pagina por pagina, e preenche esse buraco. Com `--fonte doe_sc`, faz o
    mesmo no Diario Oficial do Estado, que a coleta de todo dia le so nos
    ultimos 10 dias.

    Roda uma vez so, na mao. Demora alguns minutos: ha uma pausa entre as
    requisicoes para nao sobrecarregar o site.
    """
    if fonte not in servico.FONTES_COM_CARGA:
        console.print(f"[red]Fonte sem carga inicial: {escape(fonte)}.[/] "
                      f"As que têm: {', '.join(servico.FONTES_COM_CARGA)}.")
        raise typer.Exit(code=1)

    if fonte == "aocp":
        console.print(
            "Vou ler a lista do Instituto AOCP (inscrições abertas, novos e em "
            "andamento) e o detalhe de cada concurso, com pausa de 1,5s entre os "
            "pedidos, e guardar tudo como histórico, sem aviso.\n"
            "Leva cerca de 1 minuto. Ctrl+C para parar."
        )
    elif fonte == "doe_sc":
        console.print(
            f"Vou buscar [bold]{dias} dias[/] do Diário Oficial do Estado: três "
            f"buscas, de 100 em 100 acertos, e o texto dos poucos atos que "
            f"interessam, com pausa de 1,5s entre os pedidos.\n"
            f"Um ano leva uns 4 minutos. Ctrl+C para parar."
        )
    else:
        paginas = min(dias * servico.PAGINAS_POR_DIA, 400)
        minutos = paginas * 1.5 / 60
        console.print(
            f"Vou buscar [bold]{dias} dias[/] de histórico: até {paginas} páginas "
            f"do feed, com pausa de 1,5s entre elas.\n"
            f"Tempo estimado: [bold]{minutos:.0f} minuto(s)[/]. Ctrl+C para parar."
        )
    if not sim and not typer.confirm("Comecar?", default=True):
        raise typer.Abort()

    with console.status("Lendo a fonte para trás..."):
        resultado = servico.carga_inicial(dias=dias, fonte=fonte)

    console.print(f"[red]{resultado}[/]" if resultado.erro else f"[green]{resultado}[/]")

    contagem = servico.contar_por_relevancia()
    console.print(
        f"\nNo banco agora: [bold green]{contagem['nucleo']}[/] perto, "
        f"[bold yellow]{contagem['proximo']}[/] próximo, "
        f"{contagem['remoto']} longe, {contagem['indefinida']} a confirmar."
    )


@app.command()
def provas(
    limite: int = typer.Option(20, help="Quantos concursos ler nesta rodada"),
    abertos: bool = typer.Option(
        False, "--abertos",
        help="Inclui concurso ainda em andamento, para pegar o edital dele",
    ),
    revisitar: bool = typer.Option(
        False, "--revisitar",
        help="Lê de novo hotsite que já está no acervo, atrás de documento novo",
    ),
    por_conteudo: bool = typer.Option(
        False, "--por-conteudo",
        help="Todo concurso encerrado da FEPESE, perto ou longe, e só o caderno "
             "de cargo com Direito (config/complementar.yml)",
    ),
    outras_bancas: bool = typer.Option(
        False, "--outras-bancas",
        help="Os cadernos de outras bancas da lista config/provas_de_outras_bancas.yml",
    ),
) -> None:
    """Monta o acervo: le os hotsites e baixa edital, prova e gabarito.

    Comeca pelo alvo principal de config/alvo.yml, esteja ele onde estiver.
    Depois vem o concurso ja encerrado perto de casa - os que tem prova
    publicada e mostram o padrao da banca na minha regiao.

    --por-conteudo troca a distancia pelo cargo (decisao 167): le a pagina de
    provas de todo concurso encerrado da FEPESE e baixa so o caderno cujo cargo
    tem Direito (Guarda, Policia, Perito, Procurador...), e o gabarito dele. O
    que ja foi varrido fica em data/acervo_por_conteudo.json.

    Os PDFs ficam em data/provas/ e NAO vao para o git. O que e versionado e o
    manifesto data/provas.json, com o sha256 de cada arquivo.

    --outras-bancas baixa os cadernos da lista config/provas_de_outras_bancas.yml
    (decisao 168), so das bancas que o radar sabe ler. Depois, `radar questoes
    --banca <banca>` le os cadernos.
    """
    if outras_bancas:
        with console.status("Baixando os cadernos das outras bancas..."):
            resultado = servico.montar_acervo_de_outras_bancas()
        console.print(f"[green]{resultado}[/]")
        return
    console.print(
        f"Vou ler até [bold]{limite}[/] concurso(s). Cada um custa 3 páginas "
        f"mais os PDFs, com pausa de 1,5s entre as requisições."
    )
    if revisitar:
        console.print(
            "[dim]Revisitando: hotsite já lido entra de novo. É assim que "
            "gabarito definitivo publicado depois da prova aparece.[/]"
        )

    with console.status("Montando o acervo..."):
        resultado = servico.montar_acervo(
            limite=limite, abertos=abertos, revisitar=revisitar,
            por_conteudo=por_conteudo,
        )

    console.print(f"[green]{resultado}[/]")

    if resultado.documentos:
        total = len(_provas.carregar_manifesto())
        console.print(
            f"\nAcervo agora: [bold]{total}[/] documento(s) em "
            f"[bold]{_provas.diretorio_provas()}[/]"
        )


@app.command()
def baixar_provas(
    forcar: bool = typer.Option(False, "--forcar", help="Rebaixa o que já existe"),
) -> None:
    """Reconstroi o acervo em disco a partir do manifesto.

    E o que torna os PDFs descartaveis: eles nao vao para o git, mas qualquer
    maquina refaz a pasta inteira a partir de data/provas.json.
    """
    contagem = servico.baixar_do_manifesto(forcar=forcar)

    if not contagem["total"]:
        console.print(
            "[yellow]Manifesto vazio.[/] Rode [bold]radar provas[/] primeiro."
        )
        return

    console.print(
        f"[green]{contagem['baixados']}[/] baixado(s), "
        f"{contagem['ja_tinha']} já estava(m) no disco"
        + (f", [red]{contagem['falhas']}[/] falhou/falharam" if contagem["falhas"] else "")
    )
    if contagem.get("a_mao"):
        console.print(
            f"[yellow]{contagem['a_mao']}[/] PDF(s) baixado(s) à mão faltam em "
            "data/provas/manual/: o robô não os busca. Baixe de novo pelo link da "
            "lista (config/provas_de_outras_bancas.yml).")


@app.command()
def questoes(
    limite: int = typer.Option(30, help="Quantas provas ler nesta rodada"),
    refazer: bool = typer.Option(
        False, "--refazer", help="Lê de novo os cadernos que já viraram questão"
    ),
    textos_base: bool = typer.Option(
        False, "--textos-base",
        help="Só guarda o texto de apoio das questões de Português do alvo e do complementar "
             "aceito, e completa o que falta no Certo/Errado do Cebraspe"),
    banca: str = typer.Option(
        None, "--banca", help="Só os cadernos desta banca (ex.: IESES)"),
    caderno: list[str] = typer.Option(
        None, "--caderno",
        help="Só os cadernos com este pedaço no link (ex.: PF_18); pode repetir"),
    destaques: bool = typer.Option(
        False, "--destaques",
        help="Só lê o sublinhado e o negrito de cada questão, em todos os cadernos"),
) -> None:
    """Separa os cadernos do acervo em questoes, com materia e gabarito.

    Nao vai a internet: trabalha nos PDFs que `radar provas` ja baixou.

    Use --refazer depois de melhorar a leitura do caderno: as questoes sao
    atualizadas no lugar, sem perder o id que o simulado guarda.

    --textos-base le de novo, por colunas, so os cadernos do alvo e do
    complementar aceito, e grava o texto que cada questao de Portugues cita
    ("considerando o texto 1"). O resto da questao nao muda.

    --destaques le de novo cada caderno com a posicao das letras e grava o
    trecho sublinhado ou em negrito de cada questao (decisao 178), para a tela
    mostrar o "termo sublinhado" que a questao cita. O texto nao muda.
    """
    if destaques:
        with console.status("Lendo o sublinhado e o negrito dos cadernos (uns 2 s cada)..."):
            feito = servico.guardar_destaques()
        console.print(f"[green]{feito.questoes} questão(ões) com destaque[/], de "
                      f"{feito.provas} caderno(s): {feito.sublinhados} trecho(s) "
                      f"sublinhado(s) e {feito.negritos} em negrito.")
        for nome, faltas in (("sublinhado (ou grifado)", feito.sem_o_sublinhado),
                             ("destacado (ou em negrito)", feito.sem_destaque)):
            if faltas:
                console.print(f"[yellow]{len(faltas)} questão(ões) falam de trecho "
                              f"{nome} e ficaram sem ele[/] (o caderno sem o traço, ou "
                              f"o trecho que não se achou):")
                for banca_, ano, cargo, numero, _url in faltas[:40]:
                    console.print(f"  {escape(str(banca_))} {ano} · "
                                  f"{escape(str(cargo or ''))} · q{numero}")
                if len(faltas) > 40:
                    console.print(f"  [dim]e mais {len(faltas) - 40}[/]")
        return
    if textos_base:
        with console.status("Lendo os textos dos cadernos do alvo e do complementar..."):
            feito = servico.guardar_textos_base()
        console.print(f"[green]{feito.questoes} questão(ões) com texto-base[/], "
                      f"de {feito.provas} prova(s) do alvo e do complementar aceito.")
        # PRF-57: o Certo/Errado do Cebraspe so ganha o texto que faltava.
        with console.status("Completando o texto dos cadernos de Certo/Errado do Cebraspe..."):
            completado = servico.completar_textos_base_do_certo_errado()
        console.print(f"[green]{completado.questoes} item(ns) de Certo/Errado ganharam o "
                      f"texto do grupo[/], de {completado.provas} caderno(s) do Cebraspe.")
        return
    with console.status("Lendo os cadernos..."):
        resultado = servico.extrair_questoes(limite=limite, refazer=refazer, banca=banca,
                                             cadernos=caderno or None)

    console.print(f"[green]{resultado}[/]")
    total = servico.contar_questoes()
    if total:
        console.print(f"\nBanco de questões: [bold]{total}[/] questão(ões)")


@app.command()
def previsao() -> None:
    """Onde vale ficar de olho: municipio parado ha tempo demais.

    A conta usa o ritmo do proprio municipio, limitado pela validade legal do
    concurso: ate 2 anos, prorrogaveis por mais 2.
    """
    previsoes = servico.previsao_de_abertura()
    if not previsoes:
        console.print("[yellow]Nenhum município com histórico ainda.[/]")
        return

    cores = {"atrasado": "red", "esperado": "yellow", "em_dia": "green"}
    rotulos = {"atrasado": "atrasado", "esperado": "na janela", "em_dia": "em dia"}

    for p in previsoes:
        cor = cores[p.situacao]
        # A mesma frase da tela (`p.quando`, Etapa 1B): "Atrasado: era
        # esperado em 2025", e nao o ano solto com uma seta.
        console.print(
            f"[{cor}]{rotulos[p.situacao]:<9}[/] [bold]{p.municipio}[/] "
            f"[dim]· {p.quando}[/]"
        )
        console.print(f"          [dim]{p.motivo}[/]")

    console.print()
    console.print(
        "[dim]O histórico vem da FEPESE (2006-2026) e do feed (só 2026). "
        "Município que usou outra banca entre 2021 e 2025 aparece mais "
        "atrasado do que é.[/]"
    )


@app.command()
def elegibilidade(
    limite: int = typer.Option(50, help="Quantos concursos ler nesta rodada"),
    refazer: bool = typer.Option(
        False, "--refazer", help="Lê de novo os que já têm exigências gravadas"
    ),
) -> None:
    """Le os editais do acervo e grava o que cada concurso exige.

    Escolaridade, idade, CNH e teste fisico. Nao vai a internet: trabalha nos
    PDFs que `radar provas` ja baixou.
    """
    with console.status("Lendo os editais..."):
        resultado = servico.ler_elegibilidade(limite=limite, refazer=refazer)

    console.print(f"[green]{resultado}[/]")


@app.command()
def calendario(
    arquivo: str = typer.Option("radar.ics", help="Onde gravar o arquivo"),
) -> None:
    """Exporta os prazos para o calendario, em .ics.

    Entra o que e favorito e o que esta perto de casa, com prazo conhecido e
    ainda em pe. O arquivo abre no Google Agenda, no calendario do iPhone e no
    Outlook.
    """
    from pathlib import Path as _Caminho

    eventos = servico.eventos_do_calendario()
    if not eventos:
        console.print("[yellow]Nenhum prazo em pe para exportar.[/]")
        return

    destino = _Caminho(arquivo)
    destino.write_text(servico.calendario_ics(), encoding="utf-8", newline="")
    console.print(
        f"[green]{len(eventos)} compromisso(s)[/] em [bold]{destino}[/]"
    )
    console.print("[dim]Abra o arquivo para importar no seu calendário.[/]")


@app.command()
def parecidas(
    cargo: str = typer.Argument(..., help="O cargo que eu quero prestar"),
    banca: str = typer.Option(None, help="Filtra por banca, ex: FEPESE"),
) -> None:
    """Qual prova do acervo mais se parece com o cargo que eu quero.

    Existe porque cargo que eu quero costuma nao ter prova no acervo -
    Guarda Municipal ainda nao tem nenhuma. A Policia Penal saiu dessa lista
    quando o alvo principal passou a entrar no acervo mesmo estando longe. A
    lista mostra o que existe e em cima de que a semelhanca foi medida -
    dividir uma palavra no nome nao faz duas profissoes serem a mesma coisa.
    """
    achadas = servico.provas_parecidas(cargo, banca=banca)

    if not achadas:
        console.print(f"[yellow]{servico.recado_sobre_o_cargo(cargo, achadas)}[/]")
        return

    for parecida in achadas:
        marca = "[green]=[/]" if parecida.exata else "[dim]~[/]"
        console.print(
            f"{marca} [bold]{parecida.cargo}[/] "
            f"[dim]{parecida.banca or '-'} / {parecida.municipio or '-'} / "
            f"{parecida.ano or '-'} / {parecida.questoes} questões[/]"
        )
        console.print(f"    [dim]{parecida.motivo}[/]")


@app.command()
def retificacoes(
    limite: int = typer.Option(20, help="Quantos editais conferir nesta rodada"),
    avisar: bool = typer.Option(
        False, "--avisar", help="Manda o que mudou para o Telegram"
    ),
) -> None:
    """Confere se algum edital em pe mudou desde que eu baixei.

    Retificacao muda prazo, vaga e requisito. O manifesto ja guarda o sha256 de
    cada arquivo: se o mesmo endereco devolve bytes diferentes, o edital foi
    retificado.
    """
    with console.status("Reconferindo os editais..."):
        resultado = servico.conferir_retificacoes(limite=limite)

    console.print(f"[green]{resultado}[/]")
    for mudou in resultado.mudaram:
        console.print()
        console.print(f"[bold red]RETIFICADO[/] {mudou.titulo}")
        console.print(f"  [dim]{mudou.arquivo}[/]")
        console.print(f"  [dim]{mudou.url}[/]")

    if avisar and resultado.mudaram:
        from radar import avisos

        enviadas = sum(avisos.enviar_varios(
            [avisos.formatar_retificacao(m) for m in resultado.mudaram]
        ))
        console.print()
        console.print(f"[green]{enviadas} aviso(s) enviado(s).[/]")


@app.command()
def assuntos(
    limite: int = typer.Option(
        None, help="Quantas questões classificar. Sem isso, todas as pendentes"
    ),
    teto: float = typer.Option(
        0.50, help="Teto de gasto em dólar. O comando para ao chegar nele"
    ),
    simular: bool = typer.Option(
        True, "--simular/--valendo",
        help="Simular NÃO gasta nada: só mostra o custo. Use --valendo para rodar",
    ),
    so_alvo: bool = typer.Option(
        False, "--so-alvo",
        help="Só as questões das provas do meu cargo, no meu estado",
    ),
) -> None:
    """Classifica o assunto fino das questoes de Conhecimentos Especificos.

    Esta e a UNICA parte do radar que custa dinheiro. Por padrao ela so simula:
    para gastar de verdade e preciso passar --valendo.

    Com `--so-alvo` sao duas mudancas, e as duas importam. Entram so as
    questoes das provas do MEU cargo no MEU estado - 99 em vez de 2.802 - e a
    IA passa a ESCOLHER o assunto dentro do conteudo programatico do edital,
    em vez de inventar um nome. Assunto que nao esta na lista e descartado.

    A chave vai em RADAR_ANTHROPIC_KEY, no .env - nunca no codigo.
    """
    from radar import assuntos as classificador, config as configuracao

    pendentes = servico.questoes_sem_assunto(limite, so_alvo=so_alvo)
    permitidos = servico.assuntos_permitidos(so_alvo)

    if so_alvo and not permitidos:
        console.print(
            "[red]Não li o conteúdo programático do edital do alvo.[/] "
            "Sem a lista, a IA voltaria a inventar nome de assunto - então "
            "não gasto."
        )
        raise typer.Exit(code=1)

    if not pendentes:
        console.print("[green]Nenhuma questão pendente de assunto.[/]")
        return

    entrada, saida, custo = classificador.estimar(pendentes, permitidos)
    console.print(f"Questões a classificar: [bold]{len(pendentes)}[/]")
    if permitidos:
        quantos = sum(len(v) for v in permitidos.values())
        console.print(
            f"[dim]Escolhendo dentro de {quantos} assunto(s) do edital, "
            f"em {len(permitidos)} matéria(s)[/]"
        )
    console.print(
        f"[dim]{entrada:,} tokens de entrada, {saida:,} de saída[/]".replace(",", ".")
    )
    console.print(
        f"Custo estimado: [bold]US$ {custo:.2f}[/] "
        f"[dim](~R$ {custo * config.CAMBIO_DE_REFERENCIA:.2f}, câmbio fixo de {config.CAMBIO_DE_REFERENCIA:.2f})[/]"
    )
    console.print(f"[dim]Modelo: {classificador.MODELO}[/]")

    if simular:
        console.print()
        console.print("[yellow]Isto foi só uma simulação: nada foi gasto.[/]")
        comando = "radar assuntos --valendo"
        if so_alvo:
            comando += " --so-alvo"
        console.print(f"Para valer, rode: [bold]{comando}[/]")
        return

    if not configuracao.chave_da_anthropic():
        console.print()
        console.print(
            "[red]Falta a chave.[/] Ponha RADAR_ANTHROPIC_KEY no .env "
            "e rode de novo."
        )
        console.print("[dim]Veja COMO_LIGAR_A_IA.txt para o passo a passo.[/]")
        raise typer.Exit(code=1)

    console.print()
    console.print(f"[dim]Teto de gasto: US$ {teto:.2f}[/]")
    with console.status("Classificando..."):
        resultado = servico.classificar_assuntos(
            limite=limite, teto_em_dolar=teto, so_alvo=so_alvo
        )

    console.print(
        f"[green]{resultado['classificados']} questão(ões) classificada(s)[/], "
        f"{resultado['gravados']} linha(s) do banco atualizada(s)"
    )
    console.print(
        f"Gasto real: [bold]US$ {resultado['custo']:.4f}[/] "
        f"[dim](~R$ {resultado['custo'] * config.CAMBIO_DE_REFERENCIA:.2f}) em "
        f"{resultado['chamadas']} chamada(s)[/]"
    )
    if resultado.get("parou_no_teto"):
        console.print(
            "[yellow]Parei no teto de gasto.[/] Rode de novo para continuar."
        )
    if resultado.get("guardados"):
        console.print(
            f"[dim]{resultado['guardados']} assunto(s) guardados em "
            f"data/assuntos.json - este arquivo é versionado, e é o que "
            f"impede eu pagar de novo pela mesma questão.[/]"
        )
    if resultado.get("falhas"):
        console.print(f"[dim]{resultado['falhas']} lote(s) falharam.[/]")

    _mostrar_cobertura(so_alvo)


# De onde sai o assunto de cada materia, na tela.
ROTULO_DA_ORIGEM = {
    "catalogo": "catálogo (de graça)",
    # "custa", e nao "pago": a coluna diz por qual caminho o assunto sai,
    # e nao que ele ja foi comprado. A diferenca ficou cara em 24/09.
    "edital": "edital (custa)",
    "fora": "fora do programa de hoje",
}


def _mostrar_cobertura(so_alvo: bool = True) -> None:
    """Quanto de cada materia ja tem assunto, da pior para a melhor."""
    cobertura = servico.cobertura_de_assunto(so_alvo=so_alvo)
    if not cobertura:
        return

    tabela = Table(
        title=("Cobertura de assunto nas provas do meu cargo" if so_alvo
               else "Cobertura de assunto no acervo inteiro"),
        box=None,
    )
    tabela.add_column("Matéria")
    tabela.add_column("Com assunto", justify="right")
    tabela.add_column("Questões", justify="right")
    tabela.add_column("%", justify="right")
    tabela.add_column("De onde")

    for linha in cobertura:
        tabela.add_row(
            linha.materia,
            str(linha.com_assunto),
            str(linha.questoes),
            f"{linha.porcentagem:.0f}%",
            ROTULO_DA_ORIGEM.get(linha.origem, linha.origem),
        )

    total = sum(c.questoes for c in cobertura)
    com = sum(c.com_assunto for c in cobertura)
    console.print()
    console.print(tabela)
    console.print(
        f"[bold]{com}[/] de [bold]{total}[/] questão(ões) com assunto "
        f"([bold]{(com / total * 100) if total else 0:.0f}%[/])"
    )


@app.command()
def cobertura(
    so_alvo: bool = typer.Option(
        True, "--so-alvo/--tudo",
        help="Só as provas do meu cargo (padrão), ou o acervo inteiro",
    ),
) -> None:
    """Quantas questoes ja tem assunto, por materia.

    Duas origens na mesma tabela, com a coluna dizendo qual e qual: Portugues
    e Raciocinio Logico saem do catalogo de palavras-chave, de graca; as
    outras saem do conteudo programatico do edital, e foram pagas.
    """
    _mostrar_cobertura(so_alvo)


def _materias_curtas(materias: list[str], quantas: int = 3) -> str:
    """As tres primeiras materias e "+N": a lista inteira nao cabe na linha."""
    if not materias:
        return "-"
    texto = ", ".join(materias[:quantas])
    return texto + (f" +{len(materias) - quantas}" if len(materias) > quantas else "")


@app.command()
def simulados() -> None:
    """Lista as rodadas que existem: id, data, questoes, acerto e materias.

    E o que eu olho antes de `radar descartar`, para saber qual id apagar.
    """
    rodadas = servico.listar_simulados()
    if not rodadas:
        console.print("[yellow]Nenhum simulado.[/]")
        return

    tabela = Table(title=f"{len(rodadas)} simulado(s)")
    tabela.add_column("id", justify="right")
    tabela.add_column("Data")
    tabela.add_column("Questões", justify="right")
    tabela.add_column("Respondidas", justify="right")
    tabela.add_column("Acerto", justify="right")
    tabela.add_column("Matérias")
    for r in rodadas:
        acerto = f"{r.porcentagem:.0f}%" if r.porcentagem is not None else "-"
        materias = _materias_curtas(r.materias)
        if r.gerada:
            materias = "[red]IA[/] " + materias
        tabela.add_row(
            str(r.id), formatar_data(r.criado_em), str(r.questoes),
            str(r.respondidas), acerto, materias,
        )
    console.print(tabela)


@app.command()
def descartar(
    simulado_id: int = typer.Argument(None, help="O id, de `radar simulados`"),
    todos: bool = typer.Option(False, "--todos", help="Apaga TODAS as rodadas"),
    vazios: bool = typer.Option(
        False, "--vazios",
        help="Apaga só as rodadas sem nenhuma resposta, criadas há mais de 1 dia",
    ),
    sim: bool = typer.Option(False, "--sim", help="Não pergunta antes de apagar"),
) -> None:
    """Apaga um simulado e as respostas dele - de verdade, e sem volta.

    Para rodada de teste, chutada so para ver a tela: ela estraga a taxa de
    acerto, a prioridade da home e a revisao. Sai do banco e tambem do
    data/simulados.json, senao o proximo `importar` a traria de volta.
    """
    if sum((todos, vazios, simulado_id is not None)) != 1:
        console.print("[red]Diga um id, ou --todos, ou --vazios.[/] "
                      "Veja os ids em `radar simulados`.")
        raise typer.Exit(code=1)

    if vazios:
        _descartar_vazios(sim)
        return

    if todos:
        rodadas = servico.listar_simulados()
        if not rodadas:
            console.print("[yellow]Nenhum simulado para descartar.[/]")
            return
        respondidas = sum(r.respondidas for r in rodadas)
        # "s" de sim: o typer.confirm so entende "y", e eu respondo em portugues.
        resposta = "s" if sim else typer.prompt(
            f"Apagar {len(rodadas)} simulado(s) e {respondidas} resposta(s)? "
            f"Não tem volta [s/N]", default="n", show_default=False,
        )
        if resposta.strip().lower() not in ("s", "sim", "y", "yes"):
            console.print("Nada apagado.")
            raise typer.Exit(code=1)
        quantos, respostas = servico.descartar_todos()
        console.print(f"[green]{quantos} simulado(s) e {respostas} resposta(s) apagados.[/]")
    else:
        respostas = servico.descartar_simulado(simulado_id)
        if respostas is None:
            console.print(f"[red]Não existe simulado {simulado_id}.[/]")
            raise typer.Exit(code=1)
        console.print(f"[green]Simulado {simulado_id} apagado[/], com {respostas} resposta(s).")

    console.print(
        "[dim]Saiu do banco e do data/simulados.json. Rode `radar sincronizar` "
        "para a cópia do GitHub esquecer também.[/]"
    )


@app.command()
def auditar(
    caminho: str = typer.Option(None, help="Onde gravar (padrão: docs/auditoria.md)"),
) -> None:
    """Confere o banco contra os PDFs: contagem por materia, gabarito, anuladas.

    Le de novo o quadro do edital e o ultimo gabarito definitivo de cada prova
    do alvo (e das de reforco), compara com o banco e escreve o resultado em
    docs/auditoria.md. Nada e conferido a mao nem digitado.
    """
    from radar import auditoria

    destino = Path(caminho) if caminho else auditoria.caminho_padrao()
    provas = auditoria.escrever(destino)
    problemas = sum(len(p.problemas) for p in provas)
    for p in provas:
        papel = "reforco" if p.reforco else "alvo"
        cor = "red" if p.problemas else "green"
        console.print(
            f"[{cor}]{p.ano} {p.cargo}[/] ({papel}): {p.questoes} questões, "
            f"{len(p.anuladas_no_banco)} anuladas, "
            f"{len(p.divergencias)} divergência(s) de gabarito"
        )
    # Materia fora da ordem do edital nao muda numero nenhum, mas e o sinal de
    # que a separacao do caderno pode ter trocado o rotulo de dois blocos.
    fora_de_ordem = sum(len(p.fora_de_ordem) for p in provas)
    if problemas:
        console.print(f"[red]{problemas} número(s) não batem[/] - veja {destino}")
    elif fora_de_ordem:
        console.print(
            f"[yellow]Os números batem, mas {fora_de_ordem} matéria(s) estão "
            f"fora da ordem do edital[/] - veja {destino}"
        )
    else:
        console.print(f"[green]Tudo bate.[/] Relatório em {destino}")


@app.command()
def gerar(
    materia: str = typer.Option(
        None, help="Só desta matéria. Sem isso, de qualquer matéria do cargo"
    ),
    assunto: str = typer.Option(
        None, help="Fecha o escopo no assunto daquela matéria (modo treino)"
    ),
    subassunto: str = typer.Option(
        None, help="Desce mais um nível, dentro do assunto"
    ),
    elemento: list[str] = typer.Option(
        None, "--elemento",
        help="Um dispositivo, regra ou tipo de problema do no. Repetível",
    ),
    modo: str = typer.Option(
        None, "--modo",
        help="treino | revisao | simulado. Sem isso: com assunto é treino, "
             "só com matéria é simulado",
    ),
    quantas: int = typer.Option(5, help="Quantas questões gerar"),
    nivel: str = typer.Option(
        "misturada", "--nivel",
        help="misturada | facil | media | dificil. Misturada são partes iguais, "
             "a sobra na média (10 = 3/4/3)",
    ),
    teto: float = typer.Option(
        None, help="Teto de gasto em dólar. O comando para ao chegar nele"
    ),
    simular: bool = typer.Option(
        True, "--simular/--valendo",
        help="Simular NÃO gasta nada: só mostra o custo. Use --valendo para rodar",
    ),
    ver_pedido: bool = typer.Option(
        True, "--ver-pedido/--sem-pedido",
        help="Na simulação, mostra o texto exato que iria para a IA",
    ),
    pedido: bool = typer.Option(
        False, "--pedido",
        help="Salva TODOS os pedidos em data/pedido_ia.json, para responder "
        "fora da API (no Claude Code). Não gasta nada",
    ),
    macetes: bool = typer.Option(
        False, "--macetes",
        help="Com --pedido: pede macetes por matéria em vez de questões",
    ),
    explicacoes: bool = typer.Option(
        False, "--explicacoes",
        help="Com --pedido: pede a explicação das questões que eu errei",
    ),
    quais: str = typer.Option(
        "erradas", "--quais",
        help="Com --pedido --explicacoes: erradas (as que eu errei), alvo (a prova "
             "da PRF) ou todas (alvo e complementar); --materia restringe",
    ),
    classificar_nivel: bool = typer.Option(
        False, "--classificar-nivel",
        help="Com --pedido e --materia: pede o nível das geradas que ainda não "
             "têm um. Só o nível: o texto não muda",
    ),
    importar: str = typer.Option(
        None, "--importar",
        help="Lê a resposta de um --pedido, confere e grava o que presta",
    ),
    certo_errado: bool = typer.Option(
        False, "--certo-errado",
        help="Com --pedido e --materia: itens de Certo/Errado do Cebraspe, um "
             "pedido por aula do cronograma que tem menos de --ate itens de treino",
    ),
    ate: int = typer.Option(
        35, "--ate",
        help="Com --certo-errado: completa cada aula até este número (reais de "
             "treino + geradas). 35 = os 15 da Fixação e os 20 da Aprendizagem",
    ),
    tema: list[str] = typer.Option(
        None, "--tema",
        help="Com --certo-errado: só a aula deste título. Repetível",
    ),
    partes: bool = typer.Option(
        False, "--partes",
        help="Com --pedido: a pegadinha e o \"como ficaria certo\" das geradas de "
             "Certo/Errado que ainda nao tem (as de antes da PRF-51); --materia restringe",
    ),
    novas: int = typer.Option(
        None, "--novas",
        help="Com --certo-errado, no lugar de --ate: completa cada aula até este "
             "número de itens da IA que eu ainda NÃO fiz (o botão IA da faixa "
             "não repete; 50 é o mínimo). O pedido leva os já escritos, para não repetir",
    ),
) -> None:
    """Escreve questoes novas com a IA, para TREINAR.

    Questao gerada nunca mede o que a banca cobra: ela nao entra na
    incidencia, no peso das materias, na aba Macetes nem nas questoes
    esperadas do "Onde estudar primeiro". Fica em tabela separada, e o acerto
    nelas aparece sempre como um segundo numero, do lado do das reais.

    O padrao e VARIAR uma questao real da FEPESE com gabarito conferido -
    muda o cenario e os numeros, mantem a regra juridica. O modo do zero
    entra quando nao ha questao real no escopo, e tambem completa o pedido
    quando a base nao basta - sempre DENTRO do mesmo no, pela fonte oficial
    ou pelo item do edital, marcado sem questao real de referencia (o radar
    nunca inventa vinculo com questao real).

    Esta e a segunda parte do radar que custa dinheiro, e como a outra ela so
    SIMULA por padrao: para gastar de verdade e preciso passar --valendo.
    A chave vai em RADAR_ANTHROPIC_KEY, no .env - nunca no codigo.
    """
    from radar import config as configuracao, gerador

    if importar:
        _importar_resposta_da_ia(Path(importar))
        return

    from radar import niveis

    nivel = (nivel or niveis.MISTURADA).strip().lower()
    if nivel not in niveis.OPCOES:
        console.print(f"[red]Nível {escape(nivel)!r} não existe.[/] Use "
                      f"{', '.join(niveis.OPCOES)}.")
        raise typer.Exit(code=1)

    if pedido and classificar_nivel:
        _salvar_pedido_de_niveis(materia)
        return

    if pedido and certo_errado:
        _salvar_pedido_de_certo_errado(materia, ate, tema or None, novas)
        return

    if pedido and partes:
        # As partes das geradas antigas (PRF-54): o item nao muda.
        lote = servico.manual.pedido_de_partes(materia)
        if not lote["pedidos"]:
            console.print("[green]Toda gerada de Certo/Errado já tem a pegadinha.[/] "
                          "Nada a pedir.")
            return
        destino = servico.manual.salvar_pedido(lote)
        total = sum(len(p["itens"]) for p in lote["pedidos"])
        console.print(f"[green]{total} item(ns) em {len(lote['pedidos'])} pedido(s)[/] "
                      f"em {destino}. Nada foi gasto.")
        console.print("Responda pelo Claude Code (o campo [bold]como_responder[/]) e "
                      "depois: [bold]radar gerar --importar data/resposta_ia.json[/]")
        return

    escopo = _escopo_do_pedido(materia, assunto, subassunto, elemento)
    if pedido:
        _salvar_pedido_da_ia(materia, quantas, macetes, explicacoes,
                             escopo=escopo, modo=modo, nivel=nivel, quais=quais)
        return

    limite = gerador.TETO_PADRAO if teto is None else teto
    try:
        plano = servico.geradas.preparar(materia, quantas, escopo=escopo, modo=modo,
                                         nivel=nivel)
    except ValueError as erro:
        # O modo revisao sem nada estudado (EscopoInvalido, que e ValueError) e
        # o modo que nao existe: a mesma frase do --pedido, e nao o traceback.
        console.print(f"[red]{escape(str(erro))}[/]")
        raise typer.Exit(code=1) from erro

    if not plano["pedidos"]:
        console.print(
            "[red]Não há questão real do meu cargo para variar.[/] "
            "Rode [bold]radar provas[/] e [bold]radar questoes[/] primeiro."
        )
        raise typer.Exit(code=1)

    console.print(f"Questões a gerar: [bold]{plano['quantas']}[/]")
    if plano.get("distribuicao"):
        # O simulado sem materia segue o peso do edital (§8, decisao 67).
        partes = ", ".join(f"{n} de {m}" for m, n in plano["distribuicao"].items() if n)
        console.print(f"[dim]Divididas pelo peso do edital: {partes}[/]")
    console.print(
        f"[dim]{len(plano['pedidos'])} chamada(s) a API, "
        f"até {gerador.VARIACOES_POR_QUESTAO} questões por chamada[/]"
    )
    if plano["sem_base"]:
        console.print(
            "[yellow]Modo do zero:[/] não há questão real desta matéria no "
            "acervo, então as reais entram só como exemplo de estilo."
        )
    else:
        console.print(
            f"[dim]Modo variação, a partir de {plano['base_disponivel']} "
            f"questão(ões) real(is) do cargo com gabarito conferido[/]"
        )
    # Os numeros sao formatados um a um: trocar a virgula na frase inteira
    # comeria tambem a virgula do portugues.
    entrada = f"{plano['entrada']:,}".replace(",", ".")
    saida = f"{plano['saida']:,}".replace(",", ".")
    console.print(
        f"[dim]{entrada} tokens de entrada, {saida} de saída (estimados)[/]"
    )
    console.print(
        f"Custo estimado: [bold]US$ {plano['custo']:.2f}[/] "
        f"[dim](~R$ {plano['custo'] * config.CAMBIO_DE_REFERENCIA:.2f}, câmbio fixo de {config.CAMBIO_DE_REFERENCIA:.2f})[/]"
    )
    console.print(f"[dim]Modelo: {gerador.MODELO}[/]")
    console.print(f"Nível: [bold]{escape(niveis.rotulo(nivel))}[/] "
                  f"[dim](fácil/média/difícil: {niveis.descrever(plano['niveis'])})[/]")

    if simular:
        if ver_pedido:
            _mostrar_pedido(plano["pedidos"][0])
        console.print()
        console.print("[yellow]Isto foi só uma simulação: nada foi gasto.[/]")
        console.print(
            "[dim]O texto das questões não aparece aqui porque ele ainda não "
            "existe: quem escreve é a API, e sem chamada não há questão. O que "
            "dá para ver antes de pagar é o pedido acima.[/]"
        )
        comando = "radar gerar --valendo"
        if materia:
            comando += f' --materia "{materia}"'
        if quantas != 5:
            comando += f" --quantas {quantas}"
        comando += f" --nivel {nivel}"
        console.print(f"Para valer, rode: [bold]{comando}[/]")
        return

    if not configuracao.chave_da_anthropic():
        console.print()
        console.print(
            "[red]Falta a chave.[/] Ponha RADAR_ANTHROPIC_KEY no .env "
            "e rode de novo."
        )
        console.print("[dim]Veja COMO_LIGAR_A_IA.txt para o passo a passo.[/]")
        raise typer.Exit(code=1)

    console.print()
    console.print(f"[dim]Teto de gasto: US$ {limite:.2f}[/]")
    with console.status("Escrevendo..."):
        resultado = servico.geradas.gerar(
            materia=materia, quantas=quantas, teto_em_dolar=limite, nivel=nivel
        )

    if resultado.get("erro"):
        console.print(f"[red]Não gerei nada:[/] {resultado['erro']}")
        raise typer.Exit(code=1)

    console.print(
        f"[green]{resultado['geradas']} questão(ões) gerada(s)[/] em "
        f"{resultado['chamadas']} chamada(s)"
    )
    console.print(
        f"Gasto real: [bold]US$ {resultado['custo']:.4f}[/] "
        f"[dim](~R$ {resultado['custo'] * config.CAMBIO_DE_REFERENCIA:.2f})[/]"
    )
    if resultado.get("descartadas"):
        console.print(
            f"[dim]{resultado['descartadas']} descartada(s): vieram tortas ou "
            f"repetidas.[/]"
        )
    if resultado.get("parou_no_teto"):
        console.print(
            "[yellow]Parei no teto de gasto.[/] Rode de novo para continuar."
        )
    if resultado.get("guardadas"):
        console.print(
            f"[dim]{resultado['guardadas']} questão(ões) em "
            f"data/questoes_geradas.json - este arquivo é versionado, e é o "
            f"que impede eu pagar de novo pela mesma questão.[/]"
        )
    if resultado.get("falhas"):
        console.print(f"[dim]{resultado['falhas']} chamada(s) falharam.[/]")

    console.print()
    console.print(
        "Responda em [bold]radar web[/], na aba Estudar. O acerto nas geradas "
        "aparece separado do acerto nas reais."
    )


def _mostrar_o_escopo(lote: dict) -> None:
    """O modo e o escopo na saida. A §8 pede que amplo e especifico nao se
    confundam, e e esta linha que impede isso."""
    primeiro = (lote.get("pedidos") or [{}])[0]
    modo = primeiro.get("modo_do_pedido")
    if not modo:
        return
    escopo = primeiro.get("escopo")
    if escopo:
        console.print(f"Modo [bold]{modo}[/], escopo fechado em "
                      f"[bold]{escape(escopo)}[/]")
        restritos = primeiro.get("escopo_dispositivos") or []
        if restritos:
            nomes = [d.split(" > ")[-1] for d in restritos]
            # No modo revisao a lista NAO e de dispositivos: sao os conteudos
            # que eu ja estudei, e chama-los de dispositivo seria mentir sobre
            # o que o escopo tem dentro.
            rotulo = ("Só os conteúdos que eu já estudei ou pratiquei"
                      if modo == "revisao" else "Só estes dispositivos")
            console.print(f"[dim]{rotulo}: {escape('; '.join(nomes))}[/]")
            if modo == "revisao":
                estudados, praticados = servico.geradas.nos_da_revisao(
                    escopo.split(" > ")[0])
                console.print(
                    f"[dim]{len(estudados)} estudado(s) (faixa de estudo ou extra de "
                    f"teoria) · {len(praticados)} só praticado(s) (com resposta, sem "
                    f"estudo registrado) - decisão 101[/]")
    else:
        console.print(f"Modo [bold]{modo}[/]: abrangência ampla, pelo edital e "
                      f"pelo peso das matérias. [dim]Não é treino específico - "
                      f"para isso, passe --assunto.[/]")

    bases = {}
    for p in lote.get("pedidos") or []:
        chave = (p.get("base"), p.get("evidencia_da_base"))
        bases[chave] = bases.get(chave, 0) + p.get("quantas", 0)
    for (base, evidencia), quantas in sorted(bases.items(), key=lambda i: str(i[0])):
        if not base:
            continue
        de_onde = (f"{base} ({evidencia})" if evidencia and evidencia != "nenhuma"
                   else f"{base}, sem questão real de referência")
        console.print(f"[dim]  {quantas} questão(ões) de {de_onde}[/]")


def _escopo_do_pedido(materia, assunto, subassunto, elemento):
    """O escopo, conferido contra a arvore. Nome que nao existe PARA o comando.

    A §7 e explicita: filtro que nao existe no banco tem de me avisar e sugerir
    os nomes existentes, "em vez de gerar questoes de outra coisa". Por isso a
    saida e um erro com as sugestoes, e nunca um escopo mais largo.
    """
    from radar import conteudos as arvore

    try:
        return arvore.resolver_escopo(
            servico.conteudos.caminhos(), materia, assunto, subassunto,
            list(elemento or []),
        )
    except arvore.EscopoInvalido as erro:
        console.print(f"[red]{escape(str(erro))}[/]")
        console.print("[dim]Nada foi gerado: eu não alargo o escopo sozinho. "
                      "Veja a árvore com [bold]radar conteudos[/].[/]")
        raise typer.Exit(code=1) from erro


def _salvar_pedido_da_ia(materia: str | None, quantas: int, macetes: bool,
                         explicacoes: bool = False, escopo=None,
                         modo: str | None = None, nivel: str = "misturada",
                         quais: str = "erradas") -> None:
    """O `--pedido`: todos os pedidos num arquivo, sem chamar a API."""
    if explicacoes:
        try:
            lote = servico.manual.pedido_de_explicacoes(quais, materia)
        except ValueError as erro:
            console.print(f"[red]{escape(str(erro))}[/]")
            raise typer.Exit(code=1) from erro
        if not lote["pedidos"]:
            onde = {"erradas": "das questões reais que eu errei na última vez que respondi",
                    "alvo": "da prova da PRF", "todas": "do alvo e do complementar"}[quais]
            console.print(f"[yellow]Nenhuma questão sem explicação[/] {onde}"
                          f"{' em ' + escape(materia) if materia else ''}.")
            return
    elif macetes:
        lote = servico.manual.pedido_de_macetes(materia)
    else:
        try:
            lote = servico.manual.pedido_de_questoes(
                materia, quantas, escopo=escopo, modo=modo, nivel=nivel)
        except Exception as erro:
            from radar.conteudos import EscopoInvalido

            if not isinstance(erro, (EscopoInvalido, ValueError)):
                raise
            console.print(f"[red]{escape(str(erro))}[/]")
            raise typer.Exit(code=1) from erro

    if not lote["pedidos"]:
        console.print(
            "[red]Não há questão real do meu cargo para montar o pedido.[/] "
            "Rode [bold]radar provas[/] e [bold]radar questoes[/] primeiro."
        )
        raise typer.Exit(code=1)

    destino = servico.manual.salvar_pedido(lote)
    o_que = ((f"explicações, uma por questão ({quais})") if explicacoes
             else "macetes, um por matéria" if macetes else "questões")
    console.print(
        f"[green]{len(lote['pedidos'])} pedido(s) de {o_que}[/] em {destino}"
    )
    _mostrar_o_escopo(lote)
    if lote.get("nivel"):
        from radar import niveis

        total = {chave: sum((p.get("niveis") or {}).get(chave, 0) for p in lote["pedidos"])
                 for chave in niveis.NIVEIS}
        console.print(f"Nível: [bold]{escape(niveis.rotulo(lote['nivel']))}[/] "
                      f"[dim](fácil/média/difícil: {niveis.descrever(total)})[/]")
    # O texto vigente da lei vai no pedido (decisao PMSC-8).
    for texto in (lote.get("textos_da_lei") or {}).values():
        console.print(f"[dim]Com o texto da lei: {escape(texto['fonte'])}, "
                      f"{escape(texto['artigos'])} ({len(texto['texto'])} letras)[/]")
    console.print(f"[dim]Lote {lote['lote']}. Nada foi gasto.[/]")
    # O mesmo texto da faixa, da ficha e da tela de gerar (R6).
    console.print(
        "Responda pelo Claude Code: peça para ele ler o arquivo e seguir o "
        "campo [bold]como_responder[/]. Depois:\n"
        f"  [bold]{escape(fichas_puras.COMANDO_DE_IMPORTAR)}[/]",
        soft_wrap=True,
    )
    console.print(
        "[dim]Um pedido novo substitui o anterior: resposta de lote velho é "
        "recusada no importar.[/]"
    )


def _salvar_pedido_de_certo_errado(materia: str | None, ate: int,
                                   temas: list[str] | None,
                                   novas: int | None = None) -> None:
    """O `--pedido --certo-errado` (PRF-40): um pedido por aula da materia.
    Com `--novas` (PRF-48), a conta e dos itens da IA que eu ainda nao fiz."""
    if not materia:
        console.print("[red]Diga a matéria[/] (--materia): um lote por matéria, "
                      "na ordem das aulas do cronograma.")
        raise typer.Exit(code=1)
    if novas is not None and novas < 1:
        console.print("[red]--novas precisa ser 1 ou mais.[/]")
        raise typer.Exit(code=1)
    lote = servico.manual.pedido_de_certo_errado(materia, ate, temas, novas)
    for titulo in lote["sem_aula"]:
        console.print(f"[red]Não achei a aula[/] {escape(titulo)!r} em {escape(materia)}: "
                      "o --tema é o título da aula de teoria no cronograma.")
    for titulo in lote["sem_ficha"]:
        console.print(f"[yellow]Sem ficha, fica de fora:[/] {escape(titulo)}")
    if not lote["pedidos"]:
        if lote["sem_aula"] and len(lote["sem_aula"]) == len(temas or []):
            raise typer.Exit(code=1)
        if novas is not None:
            console.print(f"[green]Toda aula pedida de {escape(materia)} já tem {novas} "
                          "itens da IA que você ainda não fez.[/] Nada a pedir.")
        else:
            console.print(f"[green]Toda aula de {escape(materia)} já tem {ate} itens "
                          "de treino.[/] Nada a pedir.")
        return
    destino = servico.manual.salvar_pedido(lote)
    total = sum(p["quantas"] for p in lote["pedidos"])
    console.print(f"[green]{len(lote['pedidos'])} aula(s), {total} item(ns) de "
                  f"Certo/Errado a escrever[/] em {destino}")
    for p in lote["pedidos"]:
        nao_fiz = (f", que você não fez {p['geradas_que_nao_fiz']}"
                   if "geradas_que_nao_fiz" in p else "")
        console.print(f"  [dim]{p['data_da_aula']}[/]  {p['quantas']:3d}  "
                      f"[dim](reais {p['reais_de_treino']}, geradas {p['geradas_que_ja_tem']}"
                      f"{nao_fiz})[/]  {escape(p['tema'])}")
    console.print(f"[dim]Lote {lote['lote']}. Nada foi gasto.[/]")
    console.print(
        "Responda pelo Claude Code: peça para ele ler o arquivo e seguir o "
        "campo [bold]como_responder[/]. Depois:\n"
        "  [bold]radar gerar --importar data/resposta_ia.json[/]",
        soft_wrap=True,
    )


def _salvar_pedido_de_niveis(materia: str | None) -> None:
    """O `--pedido --classificar-nivel` (decisao 151): uma materia por lote."""
    faltam = servico.manual.materias_sem_nivel()
    if not materia or materia not in faltam:
        if materia:
            console.print(f"[red]Nenhuma gerada de {escape(materia)!r} está sem nível.[/]")
        else:
            console.print("[red]Diga a matéria[/] (--materia): um lote por matéria.")
        if faltam:
            console.print("[dim]Sem nível, por matéria:[/]")
            for nome, n in faltam.items():
                console.print(f'  [dim]{n:4d}[/]  --materia "{escape(nome)}"')
        raise typer.Exit(code=1)

    lote = servico.manual.pedido_de_niveis(materia)
    destino = servico.manual.salvar_pedido(lote)
    total = sum(len(p["questoes"]) for p in lote["pedidos"])
    console.print(f"[green]{len(lote['pedidos'])} pedido(s) de nível[/] "
                  f"({total} questões de {escape(materia)}) em {destino}")
    console.print(f"[dim]Lote {lote['lote']}. Nada foi gasto.[/]")
    console.print(
        "Responda pelo Claude Code: peça para ele ler o arquivo e seguir o "
        "campo [bold]como_responder[/]. Depois:\n"
        f"  [bold]{escape(fichas_puras.COMANDO_DE_IMPORTAR)}[/]",
        soft_wrap=True,
    )


def _importar_resposta_da_ia(arquivo: Path) -> None:
    """O `--importar`: confere a resposta e diz em voz alta o que recusou."""
    if not arquivo.exists():
        console.print(f"[red]Não achei {arquivo}.[/]")
        raise typer.Exit(code=1)
    try:
        resultado = servico.manual.importar(arquivo)
    except ValueError as erro:
        console.print(f"[red]Nada importado:[/] {erro}")
        raise typer.Exit(code=1) from erro

    o_que = {"macetes": "macete(s)", "explicacoes": "explicação(ões)",
             "classificacao": "classificação(ões)",
             "associados": "conceito(s) associado(s)",
             "fichas": "ficha(s)", "resumos": "resumo(s)",
             "traducoes": "tradução(ões)",
             "niveis": "nível(is)",
             "partes_das_geradas": "questão(ões) com a pegadinha",
             "redacao_correcao": "correção(ões) de redação",
             "redacao_ideias": "lista(s) de ideias de redação"}.get(resultado["tipo"],
                                                               "questão(ões)")
    console.print(f"[green]{resultado['gravadas']} {o_que} gravado(s)[/]")
    console.print(f"[dim]Procedência: {resultado['modelo']}[/]")
    if "certos" in resultado:
        # O Certo/Errado gerado (PRF-40): a divisao que a instrucao pede.
        console.print(f"Aceitos: {resultado['certos']} certo(s) e "
                      f"{resultado['errados']} errado(s).")
        indice = resultado.get("indice_de_chute")
        if indice is not None:
            # PRF-94 (O-06): "mais comprido = Certo" acerta quanto neste lote?
            # Nas reais do Cebraspe, perto de 50%.
            from radar.servico.qualidade_das_geradas import LIMITE
            cor = "red" if indice >= LIMITE else "dim"
            console.print(f"[{cor}]Índice de chute pelo tamanho: {indice}% (nas reais, perto de "
                          f"50%; {LIMITE}% ou mais e o tamanho entrega o gabarito)[/]")
    if resultado["repetidas"]:
        console.print(f"[dim]{resultado['repetidas']} repetida(s), ignorada(s).[/]")
    if resultado.get("substituidas"):
        console.print(f"[dim]{resultado['substituidas']} ficha(s) não conferida(s) "
                      f"substituída(s) pela nova.[/]")
    fora = resultado.get("fora_do_edital") or []
    if fora:
        console.print(f"[dim]{len(fora)} questão(ões) de bloco genérico não são de "
                      "matéria nenhuma do meu edital: ficam sem linha, que já é o "
                      "estado de quem não tem classificação.[/]")
    if resultado.get("niveis"):
        # Conferida e contada, nunca completada (decisao 151).
        from radar import niveis

        pedi = niveis.descrever(resultado["niveis"]["pedi"])
        veio = niveis.descrever(resultado["niveis"]["veio"])
        igual = "[green](igual)[/]" if pedi == veio else "[yellow](diferente)[/]"
        console.print(f"Nível: pedi {pedi} (fácil/média/difícil), veio {veio}. {igual}")
    if resultado["recusas"]:
        console.print(f"[yellow]{len(resultado['recusas'])} recusada(s):[/]")
        for motivo in resultado["recusas"]:
            console.print(f"  - {motivo}")
    # A explicacao que entrou com uma parte a menos (PRF-31): o trecho da lei
    # que nao estava no texto oficial, ou o "como ficaria certo" do item Certo.
    if resultado.get("avisos"):
        console.print(f"[dim]{len(resultado['avisos'])} entraram com uma parte a menos:[/]")
        for aviso in resultado["avisos"]:
            console.print(f"  [dim]- {aviso}[/]")
    if resultado["tipo"] == "niveis":
        from radar import niveis

        console.print(f"Nível: fácil/média/difícil "
                      f"{niveis.descrever(resultado['distribuicao'])}")
        suspeitas = resultado.get("suspeitas") or []
        if suspeitas:
            # So listadas, para eu conferir: nada e rejeitado por elas.
            console.print(f"[yellow]{len(suspeitas)} suspeita(s), para conferir:[/]")
            for impressao, conteudo, motivo in suspeitas:
                console.print(f"  - {impressao[:8]} ({escape(conteudo or 'sem nó')}): "
                              f"{escape(motivo)}", soft_wrap=True)
        console.print("[dim]Em data/questoes_geradas.json (versionado).[/]")
    elif resultado["tipo"] == "partes_das_geradas":
        # As suspeitas so sao listadas (PRF-54): o gabarito nao muda por elas.
        for impressao, conteudo, motivo in resultado.get("suspeitas") or []:
            console.print(f"  [yellow]suspeita[/] {impressao[:8]} ({escape(conteudo or 'sem nó')}): "
                          f"{escape(motivo)}", soft_wrap=True)
        console.print("[dim]Em data/questoes_geradas.json (versionado).[/]")
    elif resultado["tipo"] == "classificacao":
        console.print("[dim]Em data/classificacoes.json (versionado). Confira em "
                      "radar web, Análises > Conferência.[/]")
    elif resultado["tipo"] == "associados":
        console.print("[dim]Em data/classificacoes.json (versionado), como classificação "
                      "associada: aparece em radar web, Análises > Incidência, e nunca "
                      "entra na contagem.[/]")
    elif resultado["tipo"] == "fichas":
        console.print("[dim]Em data/fichas.json (versionado). Confira cada uma em "
                      "radar web, Hoje > Fichas, ou com radar fichas --tema.[/]")
    elif resultado["tipo"] == "resumos":
        console.print("[dim]Dentro de cada ficha, em data/fichas.json (versionado). "
                      "Aparecem no botão Resumo de cada faixa; confira com radar "
                      "fichas --conferir-resumo.[/]")
    elif resultado["tipo"] == "traducoes":
        # A traducao mora na ficha; os termos novos, no glossario (decisao 161).
        console.print(f"{resultado.get('termos_novos', 0)} termo(s) novo(s) no glossário "
                      f"(data/glossario.json).")
        console.print("[dim]Dentro de cada ficha, em data/fichas.json (versionado). "
                      "Aparecem no \"Traduz pra mim\" de cada artigo do Resumo; "
                      "confira na ficha, em \"Conferi a tradução\".[/]")
    elif resultado["tipo"] == "macetes":
        console.print("[dim]Em data/macetes.json (versionado).[/]")
    elif resultado["tipo"] == "explicacoes":
        console.print("[dim]Em data/explicacoes.json (versionado). Aparecem no "
                      "painel depois da resposta e na Revisão do simulado (PRF-31).[/]")
    elif resultado["gravadas"]:
        console.print(
            "Responda em [bold]radar web[/], na aba Estudar - com o selo de "
            "gerada por IA, e o acerto separado do das reais."
        )


def _mostrar_pedido(pedido: dict) -> None:
    """O texto exato que iria para a IA, na simulacao.

    Existe porque "simular" nao pode significar "mostrar questao inventada":
    a questao so existe depois da chamada. O que da para conferir antes de
    gastar e isto - a instrucao e o pedido, palavra por palavra.
    """
    from radar import gerador

    if pedido.get("modo") == "do_zero":
        instrucao = gerador.INSTRUCAO_DO_ZERO
        corpo = gerador._montar_pedido_do_zero(
            pedido["materia"], pedido.get("assunto"),
            pedido.get("exemplos") or [], pedido["quantas"],
        )
    else:
        instrucao = gerador.INSTRUCAO_VARIACAO
        corpo = gerador._montar_pedido_variacao(
            pedido["questao"], pedido["quantas"]
        )

    # O mesmo bloco do nivel que o pedido em arquivo e a API levam.
    instrucao = gerador.instrucao_com_nivel(instrucao, pedido.get("niveis"))
    console.print()
    console.print("[bold]O primeiro pedido, como ele sai daqui:[/]")
    console.print(Panel(instrucao, title="instrução", border_style="dim"))
    console.print(Panel(corpo, title="pedido", border_style="dim"))


@app.command()
def padrao(
    cargo: str = typer.Option(None, help="Filtra por cargo, ex: Guarda"),
    banca: str = typer.Option(None, help="Filtra por banca, ex: FEPESE"),
    ano: int = typer.Option(None, help="Filtra por ano"),
) -> None:
    """O que a banca mais cobra, por materia - um bloco por evidencia.

    As provas do meu cargo, o acervo complementar FEPESE aceito e as outras
    bancas, cada um com a sua amostra, e nunca somados (regra inviolavel 1).
    """
    blocos, recusadas = servico.incidencia_por_evidencia(
        cargo=cargo, banca=banca, ano=ano)

    if not blocos:
        console.print(
            "[yellow]Sem questão no banco com esses filtros.[/] "
            "Rode [bold]radar provas[/] e depois [bold]radar questoes[/]."
        )
        return

    for bloco in blocos:
        titulo = _nome_da_evidencia(bloco.evidencia)
        if cargo:
            titulo += f" - cargo contendo \"{cargo}\""
        amostra = f"{bloco.questoes} questões · {bloco.provas} provas"
        if bloco.ocorrencias != bloco.questoes:
            amostra += f" ({bloco.ocorrencias} ocorrências em cadernos diferentes)"
        tabela = Table(title=f"{titulo} — {amostra}")
        tabela.add_column("Matéria")
        tabela.add_column("Questões", justify="right")
        tabela.add_column("Peso", justify="right")
        tabela.add_column("", width=22)
        for materia, quantas in bloco.linhas:
            fatia = quantas / bloco.questoes
            tabela.add_row(materia, str(quantas), f"{fatia*100:.1f}%",
                           "#" * max(1, round(fatia * 20)))
        console.print(tabela)

    console.print("[dim]Os blocos nunca se somam: cada um é uma evidência. "
                  "Questão anulada não conta.[/]")
    if recusadas:
        console.print(f"[dim]Ficaram de fora {recusadas} questões de provas "
                      "complementares que a validação recusou (Etapa 3B).[/]")


def _nome_da_evidencia(evidencia: str) -> str:
    """O titulo de cada bloco do `radar padrao`, uma evidencia por bloco: o
    alvo e a banca saem do config/alvo.yml (na PP, Policia Penal SC e FEPESE)."""
    return {"alvo": f"{alvos.nome_na_tela()} (as provas do meu cargo)",
            "complementar": f"Acervo complementar {alvos.banca_na_tela()} (provas aceitas)",
            "fora": "Outras bancas"}[evidencia]


@app.command()
def repetidas(
    minimo: int = typer.Option(2, help="Aparecer em pelo menos N provas"),
    limite: int = typer.Option(15, help="Quantas mostrar"),
) -> None:
    """Questoes que a banca reaproveitou em mais de uma prova.

    Banca que repete entrega o padrao de graca: sao as que mais valem estudar.
    """
    achadas = servico.questoes_repetidas(minimo=minimo)

    if not achadas:
        console.print("Nenhuma questão repetida até agora.")
        return

    console.print(f"[bold]{len(achadas)}[/] questão(ões) apareceram em {minimo}+ provas:\n")
    for _, vezes, enunciado in achadas[:limite]:
        console.print(f"[bold green]{vezes}x[/] {enunciado[:100]}")


def _tabela_do_gabarito(titulo: str, linhas) -> Table:
    """Certo x Errado de cada recorte, com a margem de 95% (PRF-28)."""
    from radar.servico.certo_errado import numero

    tabela = Table(title=titulo)
    for coluna in ("Recorte", "Certo", "Errado", "Anulados", "Cadernos", "% Errado",
                   "Margem 95%", "Chute cego/item"):
        tabela.add_column(coluna, justify="left" if coluna == "Recorte" else "right")
    for g in linhas:
        tabela.add_row(g.nome, str(g.certo), str(g.errado), str(g.anulados), str(g.cadernos),
                       numero(g.porcentagem_errado), "±" + numero(g.margem),
                       numero(g.chute_cego, 3, sinal=True))
    return tabela


@app.command()
def chute(
    gabaritos: bool = typer.Option(
        False, "--gabaritos",
        help="Conta tambem os gabaritos definitivos INTEIROS dos cadernos da lista (le os PDFs)"),
) -> None:
    """O Certo/Errado do Cebraspe: a nota liquida, a regra do chute e se a banca
    da mais Certo ou mais Errado, contado nas provas que o radar tem (PRF-28)."""
    certo_errado = servico.certo_errado

    console.print("[bold]A pontuação[/] (edital PRF 2021, item 9.12.2): certa +1, "
                  "errada −1, em branco 0.\n")
    nota = servico.metricas.nota_liquida_acumulada()
    console.print(nota.frase() + ".")
    if nota.frase_dos_chutes():
        console.print(nota.frase_dos_chutes() + ".")

    do_radar = certo_errado.gabarito_do_cebraspe()
    console.print()
    console.print(_tabela_do_gabarito(
        "Certo x Errado nos itens do Cebraspe do radar (uma vez por item, gabarito definitivo)",
        do_radar))
    if gabaritos:
        inteiros, falhas = certo_errado.gabaritos_inteiros()
        console.print(_tabela_do_gabarito(
            "Certo x Errado nos gabaritos definitivos inteiros dos cadernos da lista", inteiros))
        for falha in falhas:
            console.print(f"[yellow]não lido:[/] {escape(falha)}")

    console.print("\n[bold]A regra do chute[/]")
    tudo = do_radar[-1] if do_radar else None
    for passo in certo_errado.regra_do_chute(tudo, certo_errado.meus_chutes()):
        console.print(f"  • {escape(passo)}")


@app.command()
def favoritar(
    concurso_id: int = typer.Argument(..., help="O id que aparece em `radar listar`"),
    remover: bool = typer.Option(False, "--remover", help="Tira dos favoritos"),
) -> None:
    """Marca um concurso como favorito, para acompanhar de perto.

    Favorito e escolha sua: a coleta nunca mexe nele, e nenhum filtro o
    esconde - nem distancia, nem salario.
    """
    concurso = servico.favoritar(concurso_id, favorito=not remover)

    if concurso is None:
        console.print(f"[red]Não achei concurso com id {concurso_id}.[/]")
        raise typer.Exit(code=1)

    verbo = "removido dos" if remover else "adicionado aos"
    console.print(f"[green]{verbo} favoritos:[/] {concurso.titulo}")
    console.print(f"Agora são {servico.contar_favoritos()} favorito(s).")


@app.command()
def salario(
    concurso_id: int = typer.Argument(..., help="O id que aparece em `radar listar`"),
    valor: float = typer.Argument(None, help="Deixe vazio para limpar"),
) -> None:
    """Anota a remuneracao de um concurso, quando o titulo nao traz.

    O valor digitado fica travado: a proxima coleta nao o sobrescreve.
    """
    concurso = servico.definir_salario(concurso_id, valor)

    if concurso is None:
        console.print(f"[red]Não achei concurso com id {concurso_id}.[/]")
        raise typer.Exit(code=1)

    if valor is None:
        console.print(f"[green]Salário limpo:[/] {concurso.titulo[:60]}")
    else:
        formatado = f"{valor:,.0f}".replace(",", ".")
        console.print(f"[green]R$ {formatado}[/] gravado em: {concurso.titulo[:60]}")


@app.command()
def situacoes() -> None:
    """Recalcula o status de quem tem prazo conhecido.

    O tempo passa e "inscricoes abertas" vira "encerrado" sozinho. Roda
    automatico depois de coletar e de detalhar; este comando e para forcar.
    """
    contagem = servico.atualizar_situacoes()
    if not contagem:
        console.print("Nenhum status mudou.")
        return
    for situacao, quantos in sorted(contagem.items()):
        console.print(f"{SITUACAO_LEGIVEL.get(situacao, situacao)}: {quantos}")


@app.command()
def detalhar(
    limite: int = typer.Option(150, help="Quantas páginas ler nesta rodada"),
) -> None:
    """Le a pagina de cada concurso que interessa e completa o registro.

    Traz o prazo de inscricao (que e o que permite saber o que esta ABERTO
    hoje, e nao so o que foi publicado hoje), a banca, e o municipio de
    lotacao quando a pagina deixa claro.

    Nao le a pagina de todos: comeca pelo que ja esta perto, depois o orgao
    estadual de SC, depois os concursos de SC que ficaram indefinidos, e por
    fim os federais. O que e de outro estado fica de fora.
    """
    console.print(
        f"Vou ler até [bold]{limite}[/] página(s), com pausa de 1,5s entre "
        f"elas. Tempo estimado: [bold]{limite * 1.5 / 60:.0f} minuto(s)[/]."
    )

    with console.status("Lendo as páginas..."):
        resultado = servico.detalhar_pendentes(limite=limite)

    console.print(f"[green]{resultado}[/]")

    abertas = servico.contar_abertas()
    if abertas:
        console.print(
            f"\n[bold green]{abertas}[/] concurso(s) com inscrição aberta agora: "
            f"[bold]radar listar --abertas[/]"
        )


@app.command()
def avisar(
    limite: int = typer.Option(
        servico.LIMITE_DE_AVISOS, help="Máximo de mensagens nesta rodada"
    ),
    favoritos: bool = typer.Option(
        True, "--favoritos/--sem-favoritos",
        help="Também manda o que mudou nos concursos que eu sigo",
    ),
) -> None:
    """Manda no Telegram o que mudou nos favoritos e os concursos novos.

    Nesta ordem, e a ordem importa: se o teto do dia cortar alguma coisa, que
    corte a descoberta, e nao a mudanca no concurso que eu ja escolhi seguir.

    O aviso de favorito nao passa por filtro de distancia - eu marquei a
    estrela, eu quero saber. O de concurso novo avisa nucleo, proximo e
    indefinida. Os dois marcam o que saiu, para nao repetir amanha.

    Precisa de RADAR_TELEGRAM_TOKEN e RADAR_TELEGRAM_CHAT_ID no .env.
    """
    if favoritos:
        mudancas = servico.avisar_favoritos(limite=limite)
        if not mudancas.configurado:
            _falta_configurar_o_telegram()
            return
        console.print(f"[green]Favoritos:[/] {mudancas}")

    # As carreiras da aba Acompanhando (decisao 141): so o critico - banca,
    # edital, inscricao aberta, prova, retificacao. Depois do favorito, que
    # marca o que ja saiu: o mesmo evento nao vai duas vezes.
    carreiras = servico.avisar_acompanhamentos(limite=limite)
    if not carreiras.configurado:
        _falta_configurar_o_telegram()
        return
    console.print(f"[green]Carreiras acompanhadas:[/] {carreiras}")

    resultado = servico.avisar(limite=limite)

    if not resultado.configurado:
        _falta_configurar_o_telegram()
        return

    console.print(f"[green]Concursos novos:[/] {resultado}")


def _falta_configurar_o_telegram() -> None:
    console.print(
        "[yellow]Telegram não configurado.[/] Preencha no arquivo .env:\n"
        "  RADAR_TELEGRAM_TOKEN=...   (pegue com o @BotFather)\n"
        "  RADAR_TELEGRAM_CHAT_ID=... (pegue com o @userinfobot)"
    )


@app.command()
def testar_telegram() -> None:
    """Manda uma mensagem de teste, para conferir token e chat_id.

    Nao mexe no banco e nao marca nada como avisado.
    """
    if not config.telegram_configurado():
        console.print(
            "[red]Falta configurar.[/] No arquivo .env:\n"
            "  RADAR_TELEGRAM_TOKEN=...   (pegue com o @BotFather)\n"
            "  RADAR_TELEGRAM_CHAT_ID=... (pegue com o @userinfobot)"
        )
        raise typer.Exit(code=1)

    ok = avisos.enviar(
        "✅ <b>Radar de Concursos</b>\n"
        "Telegram configurado certo. Os avisos vão chegar aqui."
    )
    if ok:
        console.print("[green]Mensagem enviada.[/] Confira o Telegram.")
    else:
        console.print(
            "[red]Não consegui enviar.[/] Confira se o token está certo e se "
            "você já mandou /start para o seu bot."
        )
        raise typer.Exit(code=1)


@app.command()
def reclassificar() -> None:
    """Roda o classificador de novo no banco todo, sem ir a internet.

    Use depois de editar config/regioes.yml.
    """
    contagem = servico.reclassificar()
    for anel, quantos in sorted(contagem.items()):
        cor = CORES_DO_ANEL.get(anel, "")
        rotulo = ROTULO_DO_ANEL.get(anel, anel)
        console.print(f"[{cor}]{rotulo}[/]: {quantos}" if cor else f"{rotulo}: {quantos}")

    _mostrar_alvos()


# Quantos alvos principais listar depois de reclassificar. Sao poucos por
# natureza - se um dia forem muitos, e sinal de regra frouxa em
# config/alvo.yml, e ai eu quero justamente ver o corte.
ALVOS_A_LISTAR = 15


def _mostrar_alvos() -> None:
    """O que bateu em config/alvo.yml, para eu auditar a regra.

    O principal sai item por item porque e a lista que eu preciso conferir
    com o olho; o secundario sai so contado, porque sao dezenas.
    """
    contagem = servico.contar_por_alvo()
    if not contagem:
        return

    console.print()
    secundarios = contagem.get(alvos.SECUNDARIO, 0)
    if secundarios:
        console.print(f"[cyan]Alvo secundário[/]: {secundarios}")

    # O mesmo cargo em outro estado sai contado e separado: ele avisa como o
    # principal e nao entra em nada que seja estudo, e eu preciso ver essa
    # diferenca aqui para conferir se a regra continua fazendo sentido.
    fora = contagem.get(alvos.PRINCIPAL_FORA, 0)
    if fora:
        console.print(
            f"[yellow]Mesmo cargo, fora de SC[/]: {fora} "
            f"[dim](avisa; não entra no estudo)[/]"
        )

    principais = servico.concursos_do_alvo(alvos.PRINCIPAL)
    if not principais:
        return

    console.print(f"[bold red]Alvo principal[/]: {len(principais)}")
    for c in principais[:ALVOS_A_LISTAR]:
        rotulo = ROTULO_DO_ANEL.get(c.relevancia, c.relevancia)
        console.print(f"  [bold red]*[/] {c.titulo}")
        console.print(f"    [dim]{rotulo} · {c.motivo_alvo}[/]")
    if len(principais) > ALVOS_A_LISTAR:
        console.print(f"  [dim]... e mais {len(principais) - ALVOS_A_LISTAR}[/]")


ROTULO_DO_EVENTO = {
    "apareceu": "apareceu",
    "mudou_situacao": "situação",
    "inscricoes_abertas": "inscrição",
    "inscricoes_encerradas": "encerrou",
    "edital_retificado": "retificado",
    "prova_marcada": "prova",
}

CORES_DO_EVENTO = {
    "apareceu": "dim",
    "mudou_situacao": "cyan",
    "inscricoes_abertas": "bold green",
    "inscricoes_encerradas": "yellow",
    "edital_retificado": "bold red",
    "prova_marcada": "bold magenta",
}


@app.command()
def redacao(
    pedido: Path = typer.Option(
        None, "--pedido",
        help="Escreve data/pedido_ia.json com a correção da redação deste arquivo de texto",
    ),
    linhas: int = typer.Option(None, "--linhas", help="Com --pedido: quantas linhas a folha teve"),
    ideias: bool = typer.Option(
        False, "--ideias", help="Escreve data/pedido_ia.json com o pedido de ideias do tema",
    ),
    tema: str = typer.Option(None, "--tema", help="O tema (sem ele, o tema da vez)"),
    data: str = typer.Option(None, "--data", help="O dia (AAAA-MM-DD); sem ele, hoje"),
    importar: Path = typer.Option(
        None, "--importar",
        help="Lê a resposta (data/resposta_ia.json) e grava a correção ou as ideias",
    ),
    foto: bool = typer.Option(
        False, "--foto", help="Com --pedido: o texto foi transcrito da foto da folha"),
    reescrita: str = typer.Option(
        None, "--reescrita",
        help="Com --pedido: o id da redação cujo parágrafo mais fraco foi reescrito",
    ),
) -> None:
    """A redação da PMSC: o tema da vez, o histórico e os pedidos à IA.

    Sem opção, mostra o tema da vez e as redações corrigidas. A nota é do
    radar, pela fórmula do edital (NC - NE/TL, menos 0,20 por linha abaixo de
    20): a conta da IA não vale (decisão PMSC-5).
    """
    from radar import redacao as regras_da_redacao

    servico_redacao = servico.redacao
    try:
        dia = date.fromisoformat(data) if data else datetime.now(fuso_local()).date()
    except ValueError as erro:
        console.print(f"[red]Data inválida:[/] {data}")
        raise typer.Exit(code=1) from erro

    if importar:
        if not importar.exists():
            console.print(f"[red]Não achei {importar}.[/]")
            raise typer.Exit(code=1)
        try:
            resultado = servico.manual.importar(importar)
        except ValueError as erro:
            console.print(f"[red]Nada importado:[/] {erro}")
            raise typer.Exit(code=1) from erro
        if resultado["tipo"] == servico_redacao.TIPO_REESCRITA:
            console.print(f"[green]{resultado['gravadas']} avaliação(ões) da reescrita "
                          "gravada(s)[/] em data/redacoes.json")
            for motivo in resultado["recusas"]:
                console.print(f"  [yellow]-[/] {escape(motivo)}")
            return
        if resultado["tipo"] not in (servico_redacao.TIPO_CORRECAO, servico_redacao.TIPO_IDEIAS):
            console.print(f"[yellow]Esta resposta era de um pedido de {resultado['tipo']}, "
                          "e foi importada como tal.[/]")
            return
        o_que = ("correção(ões)" if resultado["tipo"] == servico_redacao.TIPO_CORRECAO
                 else "lista(s) de ideias")
        console.print(f"[green]{resultado['gravadas']} {o_que} gravada(s)[/] em data/redacoes.json")
        console.print(f"[dim]Procedência: {resultado['modelo']}[/]")
        for motivo in resultado["recusas"]:
            console.print(f"  [yellow]-[/] {escape(motivo)}")
        if resultado["tipo"] == servico_redacao.TIPO_CORRECAO and resultado["gravadas"]:
            ultima = servico_redacao.historico()[0]
            n = ultima["nota"]
            console.print(f"Nota final: [bold]{n['final']:.2f}[/] (NC {n['nc']:g} - "
                          f"{n['ne']} erro(s) / {n['tl']} linha(s) - desconto {n['desconto']:.2f})")
        return

    if reescrita:
        if not (pedido and pedido.exists()):
            console.print("[red]--reescrita pede o --pedido com o arquivo do parágrafo reescrito.[/]")
            raise typer.Exit(code=1)
        try:
            destino = servico_redacao.escrever_pedido_de_reescrita(
                reescrita, pedido.read_text(encoding="utf-8"))
        except ValueError as erro:
            console.print(f"[red]Pedido não escrito:[/] {erro}")
            raise typer.Exit(code=1) from erro
        console.print(f"[green]Pedido da reescrita gravado em {destino}[/]")
        return

    vez = servico_redacao.tema_da_vez(dia)
    escolhido = tema or (vez.tema if vez else None)

    if pedido or ideias:
        if not escolhido:
            console.print("[red]Sem tema:[/] passe --tema ou ponha temas no redacao.yml.")
            raise typer.Exit(code=1)
        try:
            if pedido:
                if not pedido.exists():
                    console.print(f"[red]Não achei {pedido}.[/]")
                    raise typer.Exit(code=1)
                texto = pedido.read_text(encoding="utf-8")
                destino = servico_redacao.escrever_pedido(
                    servico_redacao.TIPO_CORRECAO, escolhido, dia, texto, linhas,
                    "foto" if foto else "digitado")
            else:
                destino = servico_redacao.escrever_pedido(
                    servico_redacao.TIPO_IDEIAS, escolhido, dia)
        except ValueError as erro:
            console.print(f"[red]Pedido não escrito:[/] {erro}")
            raise typer.Exit(code=1) from erro
        console.print(f"[green]Pedido gravado em {destino}[/] (tema: {escolhido})")
        for numero, passo in enumerate(servico_redacao.passos_sem_api(), start=2):
            console.print(f"  {numero}) {escape(passo)}")
        return

    if vez:
        console.print(f"Tema da vez: [bold]{escape(vez.tema)}[/] [dim]({vez.origem})[/]")
    else:
        console.print("[dim]Sem tema da vez: confira a lista `temas` do redacao.yml.[/]")
    if not regras_da_redacao.carregar():
        console.print(f"[yellow]Falta o {regras_da_redacao.caminho()}.[/]")
    corrigidas = servico_redacao.historico()
    if not corrigidas:
        console.print("[dim]Nenhuma redação corrigida ainda.[/]")
        return
    for r in corrigidas:
        console.print(f"  {r.get('data')}  {r['nota']['final']:5.2f}  {r.get('linhas')} linhas  "
                      f"{escape(r.get('tema') or '')}")


@app.command()
def acompanhar(
    verificar: bool = typer.Option(
        False, "--verificar",
        help="Roda a coleta agora, como o botao da tela (sem Telegram)",
    ),
    pedido: bool = typer.Option(
        False, "--pedido",
        help="Escreve data/pedido_ia.json: a pesquisa para o Claude Code do VS Code",
    ),
    importar: Path = typer.Option(
        None, "--importar",
        help="Le a resposta da pesquisa (data/resposta_ia.json) e grava o que presta",
    ),
    visto: str = typer.Option(
        None, "--visto", help="Zera o sino deste cartao (o nome exato do YAML)",
    ),
    carreira: str = typer.Option(
        None, "--carreira",
        help="Com --pedido: pesquisa so esta carreira (o nome do YAML, acento opcional)",
    ),
) -> None:
    """As carreiras da aba Concursos > Acompanhando, um cartao cada.

    Sem opcao, mostra os cartoes: a situacao, os marcos (banca, edital,
    inscricoes, prova) e as novidades que eu ainda nao vi. A lista de
    carreiras mora em config/acompanhamentos.yml (decisao 141).
    """
    acompanhamentos = servico.acompanhamentos

    if visto:
        if not acompanhamentos.marcar_visto(visto):
            console.print(f"[red]Não há carreira {visto!r} em config/acompanhamentos.yml.[/]")
            raise typer.Exit(code=1)
        console.print(f"[green]{visto}: marcado como visto.[/]")
        return

    if importar:
        if not importar.exists():
            console.print(f"[red]Não achei {importar}.[/]")
            raise typer.Exit(code=1)
        try:
            resultado = servico.manual.importar(importar)
        except ValueError as erro:
            console.print(f"[red]Nada importado:[/] {erro}")
            raise typer.Exit(code=1) from erro
        if resultado["tipo"] != "novidades":
            console.print(
                f"[yellow]Esta resposta era de um pedido de {resultado['tipo']}, e foi "
                f"importada como tal.[/]"
            )
            return
        console.print(f"[green]{resultado['gravadas']} novidade(s) gravada(s)[/] "
                      f"em data/acompanhamentos.json, por conferir.")
        if resultado.get("ultimos"):
            console.print(f"[green]{resultado['ultimos']} último(s) concurso(s)[/] "
                          "guardado(s): a linha \"Último concurso\" do cartão.")
        console.print(f"[dim]Procedência: {resultado['modelo']}[/]")
        if resultado["rumores"]:
            console.print(f"[dim]{resultado['rumores']} delas é(são) previsão ou rumor: "
                          "ficam no histórico como não confirmado.[/]")
        if resultado["repetidas"]:
            console.print(f"[dim]{resultado['repetidas']} já conhecida(s), ignorada(s).[/]")
        if resultado["rebaixadas"]:
            console.print(f"[yellow]{len(resultado['rebaixadas'])} declarada(s) oficial "
                          "virou(viraram) notícia, pelo domínio do link:[/]")
            for motivo in resultado["rebaixadas"]:
                console.print(f"  - {escape(motivo)}")
        if resultado["recusas"]:
            console.print(f"[yellow]{len(resultado['recusas'])} recusada(s):[/]")
            for motivo in resultado["recusas"]:
                console.print(f"  - {motivo}")
        console.print("[dim]Confira cada uma em radar web, Concursos > Acompanhando.[/]")
        return

    if carreira and not pedido:
        console.print("[red]--carreira só vale com --pedido:[/] radar acompanhar "
                      "--pedido --carreira \"<nome>\"")
        raise typer.Exit(code=1)

    if pedido:
        try:
            lote = acompanhamentos.pedido_de_pesquisa([carreira] if carreira else None)
        except acompanhamentos.CarreiraDesconhecida as erro:
            # Nada e gravado: o pedido anterior continua valendo.
            console.print(f"[red]{escape(str(erro))}[/]")
            raise typer.Exit(code=1)
        destino = acompanhamentos.salvar_pedido(lote)
        console.print(f"[green]{len(lote['pedidos'])} carreira(s) no pedido[/] -> {destino}")
        console.print(
            "Agora, no Claude Code do VS Code: [bold]Leia data/pedido_ia.json e siga o "
            "como_responder[/]. Depois: [bold]radar acompanhar --importar "
            "data/resposta_ia.json[/]"
        )
        console.print(
            "[dim]Um pedido novo substitui o anterior: faça os 3 passos antes de "
            "pedir outra coisa.[/]"
        )
        return

    if verificar:
        espera = acompanhamentos.minutos_para_liberar()
        if espera:
            console.print(f"[yellow]A última verificação foi há pouco: espere {espera} "
                          f"minuto(s) (config/acompanhamentos.yml).[/]")
            raise typer.Exit(code=1)
        with console.status("Verificando as fontes..."):
            situacao = acompanhamentos.iniciar_verificacao(em_segundo_plano=False)
        if situacao != "iniciada":
            console.print(f"[yellow]Não rodou: {situacao}.[/]")
            raise typer.Exit(code=1)
        ultima = acompanhamentos.verificacao()
        for linha in ultima.get("resumo") or []:
            console.print(f"   {linha}")
        if ultima.get("erro"):
            console.print(f"[red]Falhou: {ultima['erro']}[/]")
        console.print()

    for cartao in acompanhamentos.cartoes():
        sino = f"  [bold cyan]🔔 {len(cartao.novidades)}[/]" if cartao.novidades else ""
        console.print(f"[bold]{cartao.nome}[/]{sino}")
        situacao = cartao.situacao
        if cartao.referencia:
            situacao += (f" (segundo {SELOS[cartao.referencia.selo].emoji} "
                         f"{formatar_data(cartao.referencia.data)})")
        console.print(f"   {situacao}")
        if cartao.proximo:
            previsao = (f": {cartao.previsao.texto} ({cartao.previsao.link})"
                        if cartao.previsao else "")
            console.print(f"   Próximo concurso: {cartao.proximo}{escape(previsao)}")
        if cartao.ultimo:
            u = cartao.ultimo
            partes = [str(u.ano)] + ([u.banca] if u.banca else [])
            if u.edital:
                partes.append(f"edital em {u.edital:%d/%m/%Y}")
            if u.prova:
                partes.append(f"prova em {u.prova:%d/%m/%Y}")
            console.print(f"   Último concurso: {escape(' · '.join(partes))} 🟣")
        else:
            console.print("   [dim]Último concurso: não sei ainda[/]")
        console.print("   " + " · ".join(
            f"{m.nome}: {m.valor}" + (f" {SELOS[m.selo].emoji}" if m.selo else "")
            + (f" ({m.ressalva})" if m.ressalva else "")
            for m in cartao.marcos
        ))
        for linha in cartao.novidades[:3]:
            estado = f" [{linha.estado}]" if linha.estado else ""
            console.print(f"   [cyan]{formatar_data(linha.data)}[/] "
                          f"{SELOS[linha.selo].emoji} {linha.texto}{estado}")
            if linha.link:
                console.print(f"     [dim]{linha.link}[/]")
        if len(cartao.novidades) > 3:
            console.print(f"   [dim]e mais {len(cartao.novidades) - 3} na tela[/]")
        console.print()


@app.command()
def eventos(
    concurso_id: int = typer.Argument(..., help="O id do concurso, como na lista"),
) -> None:
    """A linha do tempo do concurso: o que aconteceu com ele, e quando.

    O resto do radar mostra so como o concurso esta hoje. Aqui esta o caminho
    ate aqui - quando ele apareceu, quando a inscricao abriu, quantas vezes o
    edital foi retificado.
    """
    achado = servico.eventos_do_concurso(concurso_id)
    if achado is None:
        console.print(f"[red]Não achei concurso com id {concurso_id}.[/]")
        raise typer.Exit(code=1)

    concurso, linha = achado
    console.print(f"[bold]{concurso.titulo}[/]")
    console.print(f"[dim]{concurso.url}[/]\n")

    if not linha:
        console.print(
            "[yellow]Sem evento registrado.[/] A linha do tempo começa a ser "
            "gravada na primeira coleta depois que o concurso entra no radar."
        )
        return

    tabela = Table(box=None, pad_edge=False)
    tabela.add_column("Quando", style="dim", no_wrap=True)
    tabela.add_column("O que")
    tabela.add_column("Detalhe")

    for evento in linha:
        cor = CORES_DO_EVENTO.get(evento.tipo, "")
        rotulo = ROTULO_DO_EVENTO.get(evento.tipo, evento.tipo)
        tabela.add_row(
            formatar_data(evento.data),
            f"[{cor}]{rotulo}[/]" if cor else rotulo,
            # A descricao gravada e chave ("Situacao: a -> b"); a tela mostra
            # a frase, como a linha do tempo do site.
            escape(linha_do_tempo.para_tela(evento.descricao) or evento.descricao or ""),
        )

    console.print(tabela)


@app.command()
def exportar(caminho: str = typer.Option(None, help="Destino do JSON")) -> None:
    """Grava o banco em data/concursos.json e data/eventos.json.

    Os dois arquivos sao o que vai para o git. O segundo e a linha do tempo:
    sem ele, o robo do GitHub reconstroi o banco todo dia sem historico
    nenhum, e nao tem como avisar mudanca de favorito.
    """
    destino = Path(caminho) if caminho else acervo.caminho_padrao()
    total = acervo.exportar(destino)
    console.print(f"[green]{total}[/] concurso(s) exportado(s) para {destino}")

    # O caminho dos eventos acompanha o do concurso quando alguem escolhe
    # onde salvar: os dois sao o mesmo par, e separa-los so confundiria.
    destino_eventos = (
        destino.with_name("eventos.json") if caminho else acervo.caminho_dos_eventos()
    )
    eventos = acervo.exportar_eventos(destino_eventos)
    console.print(f"[green]{eventos}[/] evento(s) exportado(s) para {destino_eventos}")

    # O terceiro arquivo e o unico que custou dinheiro: o assunto que a IA
    # classificou. Perder ele e pagar de novo pela mesma questao.
    destino_assuntos = (
        destino.with_name("assuntos.json") if caminho
        else acervo.caminho_dos_assuntos()
    )
    assuntos_gravados = acervo.exportar_assuntos(destino_assuntos)
    console.print(
        f"[green]{assuntos_gravados}[/] assunto(s) exportado(s) para "
        f"{destino_assuntos}"
    )

    # A arvore de conteudos e as classificacoes (Etapa 2): o banco e
    # reconstruivel, e elas so voltam pelo arquivo.
    nos = servico.conteudos.exportar()
    classificadas = servico.classificacoes.exportar()
    console.print(f"[green]{nos}[/] nó(s) da árvore e [green]{classificadas}[/] "
                  f"classificação(ões) exportados")

    # O quarto tambem custou dinheiro: as questoes que a IA escreveu. Elas
    # sao treino, e nao acervo - mas perde-las e paga-las de novo.
    destino_geradas = (
        destino.with_name("questoes_geradas.json") if caminho
        else acervo.caminho_das_geradas()
    )
    geradas_gravadas = acervo.exportar_geradas(destino_geradas)
    console.print(
        f"[green]{geradas_gravadas}[/] questão(ões) gerada(s) exportada(s) "
        f"para {destino_geradas}"
    )

    # O quinto e o unico que nao se reconstroi de lugar nenhum: o que eu
    # respondi em cada simulado. Sem ele, o historico de treino morria junto
    # com o radar.db.
    destino_simulados = (
        destino.with_name("simulados.json") if caminho
        else acervo.caminho_dos_simulados()
    )
    simulados_gravados = acervo.exportar_simulados(destino_simulados)
    console.print(
        f"[green]{simulados_gravados}[/] simulado(s) exportado(s) para "
        f"{destino_simulados}"
    )

    # O diario do cronograma, pelo mesmo motivo: so existe nesta maquina.
    destino_registros = (
        destino.with_name("registro_estudo.json") if caminho
        else acervo.caminho_dos_registros()
    )
    dias_gravados = acervo.exportar_registros(destino_registros)
    console.print(
        f"[green]{dias_gravados}[/] dia(s) do cronograma exportado(s) para "
        f"{destino_registros}"
    )

    # Os checks de cada faixa, pelo mesmo motivo.
    destino_estados = (
        destino.with_name("estado_do_dia.json") if caminho
        else acervo.caminho_dos_estados()
    )
    estados_gravados = acervo.exportar_estados(destino_estados)
    console.print(
        f"[green]{estados_gravados}[/] dia(s) de faixas marcadas exportado(s) "
        f"para {destino_estados}"
    )

    # O caderno de erros, pelo mesmo motivo: e a unica copia dele fora do
    # radar.db, e o que esta escrito nele sou eu que escrevi.
    destino_erros = (
        destino.with_name("caderno_erros.json") if caminho
        else acervo.caminho_dos_erros()
    )
    erros_gravados = acervo.exportar_erros(destino_erros)
    console.print(
        f"[green]{erros_gravados}[/] erro(s) anotado(s) exportado(s) para "
        f"{destino_erros}"
    )

    # O estudo extra, pelo mesmo motivo: o tempo que eu estudei fora do plano
    # nao esta em nenhum outro lugar.
    destino_extras = (
        destino.with_name("estudo_extra.json") if caminho
        else acervo.caminho_dos_extras()
    )
    extras_gravados = acervo.exportar_extras(destino_extras)
    console.print(
        f"[green]{extras_gravados}[/] estudo(s) extra(s) exportado(s) para "
        f"{destino_extras}"
    )

    # A reflexao de cada semana, pelo mesmo motivo de tudo isto: e texto que so
    # eu escrevi, e nao existe em lugar nenhum fora deste banco.
    destino_notas = (
        destino.with_name("notas_semana.json") if caminho
        else acervo.caminho_das_notas()
    )
    notas_gravadas = acervo.exportar_notas(destino_notas)
    console.print(
        f"[green]{notas_gravadas}[/] reflexão(ões) de semana exportada(s) para "
        f"{destino_notas}"
    )


@app.command()
def importar(caminho: str = typer.Option(None, help="Origem do JSON")) -> None:
    """Reconstroi o banco a partir do JSON. Seguro rodar quantas vezes quiser.

    Le os dois arquivos: os concursos e a linha do tempo. O que e meu -
    favorito, anotacao, salario digitado - nunca e apagado por valor vazio do
    JSON, e evento que eu ja tenho nao entra duas vezes.
    """
    origem = Path(caminho) if caminho else acervo.caminho_padrao()
    total = acervo.importar(origem)
    if total == 0:
        console.print(f"[yellow]Nada a importar[/] (não achei {origem})")
    else:
        console.print(f"[green]{total}[/] concurso(s) importado(s) de {origem}")

    origem_eventos = (
        origem.with_name("eventos.json") if caminho else acervo.caminho_dos_eventos()
    )
    novos = acervo.importar_eventos(origem_eventos)
    if origem_eventos.exists():
        console.print(f"[green]{novos}[/] evento(s) novo(s) de {origem_eventos}")

    # A arvore antes de tudo que se liga a ela: o assunto antigo e as
    # classificacoes procuram o no pelo caminho.
    nos = servico.conteudos.importar()
    if nos:
        console.print(f"[green]{nos}[/] nó(s) da árvore de conteúdos de volta")

    origem_assuntos = (
        origem.with_name("assuntos.json") if caminho
        else acervo.caminho_dos_assuntos()
    )
    if origem_assuntos.exists():
        mudadas = acervo.importar_assuntos(origem_assuntos)
        console.print(
            f"[green]{mudadas}[/] questão(ões) reganharam o assunto já pago, "
            f"de {origem_assuntos}"
        )
        # Recusa em silencio seria o mesmo erro de novo: o arquivo importaria
        # menos do que tem e ninguem perguntaria por que.
        recusados = acervo.assuntos_sem_origem(origem_assuntos)
        if recusados:
            console.print(
                f"[red]{len(recusados)} assunto(s) recusados:[/] o arquivo não "
                f"diz de que modelo e de quando eles vieram. Assunto sem "
                f"procedência não entra no banco."
            )

    entraram, recusadas = servico.classificacoes.importar()
    if entraram or recusadas:
        console.print(f"[green]{entraram}[/] classificação(ões) de volta")
    if recusadas:
        console.print(f"[red]{recusadas} classificação(ões) recusadas:[/] sem "
                      f"procedência ou com um nó que a árvore não tem.")

    origem_geradas = (
        origem.with_name("questoes_geradas.json") if caminho
        else acervo.caminho_das_geradas()
    )
    if origem_geradas.exists():
        voltaram = acervo.importar_geradas(origem_geradas)
        console.print(
            f"[green]{voltaram}[/] questão(ões) gerada(s) de volta, "
            f"de {origem_geradas}"
        )

    origem_simulados = (
        origem.with_name("simulados.json") if caminho
        else acervo.caminho_dos_simulados()
    )
    if origem_simulados.exists():
        _importar_simulados(origem_simulados)

    origem_registros = (
        origem.with_name("registro_estudo.json") if caminho
        else acervo.caminho_dos_registros()
    )
    if origem_registros.exists():
        dias = acervo.importar_registros(origem_registros)
        console.print(f"   {dias} dia(s) do cronograma de volta ao banco")

    origem_estados = (
        origem.with_name("estado_do_dia.json") if caminho
        else acervo.caminho_dos_estados()
    )
    if origem_estados.exists():
        estados = acervo.importar_estados(origem_estados)
        console.print(f"   {estados} dia(s) de faixas marcadas de volta ao banco")

    origem_erros = (
        origem.with_name("caderno_erros.json") if caminho
        else acervo.caminho_dos_erros()
    )
    if origem_erros.exists():
        erros_de_volta = acervo.importar_erros(origem_erros)
        console.print(f"   {erros_de_volta} erro(s) anotado(s) de volta ao banco")

    origem_extras = (
        origem.with_name("estudo_extra.json") if caminho
        else acervo.caminho_dos_extras()
    )
    if origem_extras.exists():
        extras_de_volta = acervo.importar_extras(origem_extras)
        console.print(f"   {extras_de_volta} estudo(s) extra(s) de volta ao banco")

    origem_notas = (
        origem.with_name("notas_semana.json") if caminho
        else acervo.caminho_das_notas()
    )
    if origem_notas.exists():
        notas_de_volta = acervo.importar_notas(origem_notas)
        console.print(f"   {notas_de_volta} reflexão(ões) de semana de volta ao banco")

    # O concurso de uma prova pode ter chegado agora, e e ele que diz o
    # estado: a evidencia de cada questao e refeita pela regra unica.
    contagem = servico.evidencia.atualizar()
    console.print("   evidência: " + ", ".join(
        f"{quantas} {ev or 'sem evidência'}" for ev, quantas in sorted(
            contagem.items(), key=lambda par: str(par[0]))))

    # Uma linha por execucao, principalmente para o log do robo: e ela que
    # responde "voce esta vendo os meus favoritos?". Eles chegam la pelo
    # `radar sincronizar`, e numero menor do que o esperado quer dizer que
    # faltou sincronizar - nao e erro.
    console.print(f"Conhece [bold]{servico.contar_favoritos()}[/] favorito(s).")


def _importar_simulados(origem: Path | None = None) -> None:
    """Traz o historico de treino e diz em voz alta o que ficou de fora."""
    novos, de_fora = acervo.importar_simulados(origem)
    console.print(f"   {novos} simulado(s) de volta ao banco")
    if de_fora:
        # Fica de fora quando a questao ainda nao foi extraida neste banco.
        # Ele continua no arquivo; o remedio e extrair e importar de novo.
        console.print(
            f"   [yellow]{de_fora} simulado(s) ficaram de fora:[/] as questões "
            f"deles ainda não estão neste banco. Rode `radar questoes` e "
            f"importe de novo - o arquivo não perde nada enquanto isso."
        )


# Escutar em todas as placas de rede e o que deixa o celular chegar. So com
# --rede (ou --host explicito): o padrao continua sendo so este PC.
TODAS_AS_PLACAS = "0.0.0.0"  # noqa: S104 - so com --rede, escolha minha


def host_do_servidor(rede: bool, host: str) -> str:
    """Onde o servidor escuta: todas as placas com --rede, senao o --host."""
    return TODAS_AS_PLACAS if rede else host


@app.command()
def web(
    porta: int = typer.Option(automacao.PORTA_PADRAO, help="Porta do servidor"),
    host: str = typer.Option(
        "127.0.0.1",
        help="Endereço onde escutar. Para o celular, prefira --rede",
    ),
    rede: bool = typer.Option(
        False, "--rede",
        help="Abre também no celular, na mesma rede Wi-Fi (escuta em 0.0.0.0)",
    ),
    recarregar: bool = typer.Option(
        False, help="Reinicia sozinho ao salvar arquivo (só para desenvolver)"
    ),
) -> None:
    """Sobe a interface web em http://localhost:8002"""
    import uvicorn

    host = host_do_servidor(rede, host)

    if porta_ocupada(host, porta):
        # O erro cru do uvicorn (winerror 10048) nao diz o que fazer. Quase
        # sempre e um servidor que ficou aberto noutra janela.
        livre = primeira_porta_livre(host, porta + 1)
        console.print(
            f"[red]A porta {porta} já está em uso.[/]\n"
            f"Costuma ser um [bold]radar web[/] aberto em outra janela - "
            f"procure a janela e feche com Ctrl+C."
        )
        if livre:
            console.print(
                f"\nSe preferir subir outro agora, use uma porta livre:\n"
                f"  [bold]radar web --porta {livre}[/]"
            )
        raise typer.Exit(code=1)

    console.print(f"\nRadar no ar em [bold cyan]http://localhost:{porta}[/]")
    if host == TODAS_AS_PLACAS:
        ip = ip_local()
        if ip:
            console.print(f"Abra no celular (mesmo Wi-Fi): [bold cyan]http://{ip}:{porta}/hoje[/]")
        else:
            console.print(
                "Aberto na rede, mas não achei o IP deste PC. Rode [bold]ipconfig[/] "
                f"e use o \"Endereço IPv4\" do Wi-Fi: http://<esse IP>:{porta}/hoje"
            )
        console.print(f"[dim]{_frase_da_senha()}[/]")
    console.print("Ctrl+C para parar.\n")

    # O modo recarregar fica DESLIGADO por padrao de proposito. Ele faz o
    # uvicorn subir um segundo processo que reimporta tudo, e isso quebra no
    # Windows quando o caminho da pasta tem espaco no nome - que e exatamente
    # o caso aqui ("C:\Projeto concurso claude\..."). Sem ele, o servidor e
    # um processo so e simplesmente funciona.
    # O app vai atras da senha (decisao 185): quem vem pela rede entra com
    # usuario e senha; este PC, direto.
    if recarregar:
        uvicorn.run("radar.web.acesso:protegido", host=host, port=porta, reload=True,
                    factory=True)
    else:
        from radar.web import acesso

        uvicorn.run(acesso.protegido(), host=host, port=porta)


def _frase_da_senha() -> str:
    from radar.web import acesso

    if acesso.credenciais():
        return "Pela rede, o navegador pede o usuário e a senha do radar."
    return ("Pela rede está FECHADO até você definir a senha: rode "
            "radar senha. Neste PC abre direto.")


@app.command()
def senha(
    apagar: bool = typer.Option(
        False, "--apagar", help="Tira a senha: o acesso pela rede volta a ficar fechado"),
) -> None:
    """Define o usuario e a senha para entrar pelo celular (decisao 185).

    Neste PC o radar abre direto; pela rede, o navegador pede os dois. A senha
    nao e guardada: o .env (fora do git) fica com o usuario e o resumo dela.
    Vale na hora, sem reiniciar o servidor.
    """
    from dotenv import set_key, unset_key

    from radar.web import acesso

    arquivo = acesso.caminho_do_env()
    if apagar:
        if arquivo.exists():
            unset_key(str(arquivo), acesso.USUARIO)
            unset_key(str(arquivo), acesso.RESUMO)
        console.print("[green]Senha apagada.[/] O acesso pela rede está fechado; "
                      "neste PC continua abrindo direto.")
        return
    atual = acesso.credenciais()
    usuario = typer.prompt("Usuário", default=atual[0] if atual else None).strip()
    if not usuario:
        console.print("[red]O usuário não pode ficar vazio.[/]")
        raise typer.Exit(code=1)
    nova = typer.prompt("Senha", hide_input=True, confirmation_prompt="Repita a senha")
    if len(nova) < 6:
        console.print("[red]Senha curta demais:[/] use pelo menos 6 caracteres.")
        raise typer.Exit(code=1)
    arquivo.touch(exist_ok=True)
    set_key(str(arquivo), acesso.USUARIO, usuario, quote_mode="always")
    set_key(str(arquivo), acesso.RESUMO, acesso.resumir(nova), quote_mode="always")
    console.print(f"[green]Pronto.[/] Pelo celular, entre com o usuário [bold]{escape(usuario)}[/] "
                  f"e a senha que você digitou. Vale já, sem reiniciar o radar.")


# --- tudo automatico (etapa D1) ---------------------------------------------
#
# Quatro comandos para nunca mais precisar lembrar de nada: `subir` deixa a web
# no ar sem janela, `parar` desliga, `status` conta como esta, e `agendar` poe
# os dois no Agendador do Windows. O `backup` e o que a tarefa das 23h30 chama.
# A logica toda mora em radar/automacao.py; aqui so a conversa com a tela.


@app.command()
def subir(
    porta: int = typer.Option(automacao.PORTA_PADRAO, help="Porta do servidor"),
    abrir: bool = typer.Option(
        False, "--abrir", help="Abre a tela Hoje no navegador depois de subir",
    ),
    rede: bool = typer.Option(
        False, "--rede",
        help="Abre também no celular, na mesma rede Wi-Fi (sem login: qualquer aparelho da rede abre)",
    ),
) -> None:
    """Sobe a web em segundo plano, sem janela, e devolve o prompt.

    Diferente do `radar web`, que segura o terminal aberto: aqui o servidor
    fica rodando sozinho, sem janela nenhuma, e quem desliga e `radar parar`.
    """
    # Antes de tudo: com a config errada, o radar abriria como o da PP (P-14).
    recado = automacao.recado_da_config_errada()
    if recado:
        console.print(f"[red]Não subi.[/] {escape(recado)}")
        raise typer.Exit(code=1)
    servidor = automacao.no_ar()
    if servidor:
        console.print(
            f"[green]Já está no ar[/] em [bold cyan]{servidor.endereco}[/] "
            f"(processo {servidor.pid}). Não subi outro."
        )
    else:
        if porta_ocupada(automacao.HOST_PADRAO, porta):
            # Porta ocupada sem arquivo de PID meu: e um `radar web` aberto
            # em outra janela, e matar aquilo nao e tarefa deste comando.
            console.print(
                f"[red]A porta {porta} já está em uso[/], e não fui eu que subi.\n"
                f"Costuma ser um [bold]radar web[/] aberto em outra janela - "
                f"feche com Ctrl+C, ou suba noutra porta: "
                f"[bold]radar subir --porta {porta + 1}[/]."
            )
            raise typer.Exit(code=1)

        servidor = automacao.subir(porta, rede=rede)
        if not automacao.esperar_subir(servidor):
            console.print(
                "[red]Subiu e morreu.[/] Sem janela não há erro na tela, "
                f"então o que ele disse está em [bold]{automacao.caminho_do_log_da_web()}[/]:"
            )
            for linha in automacao.fim_do_log_da_web():
                console.print(f"  [dim]{escape(linha)}[/]")
            automacao.apagar_arquivo_do_pid()
            raise typer.Exit(code=1)

        console.print(
            f"[green]No ar[/] em [bold cyan]{servidor.endereco}[/] "
            f"(processo {servidor.pid}), sem janela."
        )
        # PRF-96 (P-54): so neste PC, salvo com --rede (o celular no Wi-Fi).
        ip = ip_local() if rede else None
        if ip:
            console.print(f"No celular (mesmo Wi-Fi): [bold cyan]http://{ip}:{porta}/hoje[/]")
        elif not rede:
            console.print("[dim]Só neste computador. Para abrir no celular: "
                          "[bold]radar parar[/] e [bold]radar subir --rede[/].[/]")
        console.print("[dim]Para desligar: [bold]radar parar[/][/]")

    if abrir:
        import webbrowser

        endereco = f"{servidor.endereco}/hoje"
        console.print(f"Abrindo {endereco}")
        webbrowser.open(endereco)


@app.command()
def parar() -> None:
    """Desliga a web que o `radar subir` deixou rodando."""
    servidor = automacao.parar()
    if servidor is None:
        console.print("Nada para desligar: nenhum servidor do `radar subir` rodando.")
        console.print(
            "[dim]Um [bold]radar web[/] aberto numa janela não entra aqui - "
            "esse para com Ctrl+C na própria janela.[/]"
        )
        return
    console.print(f"[green]Desligado[/] (processo {servidor.pid}).")


@app.command()
def status() -> None:
    """No ar ou nao, em que endereco, e como foi o ultimo backup."""
    servidor = automacao.no_ar()
    if servidor:
        console.print(f"Web: [green]no ar[/] em [bold cyan]{servidor.endereco}[/] "
                      f"(processo {servidor.pid})")
        if servidor.subiu_em:
            console.print(f"     [dim]desde {servidor.subiu_em:%d/%m/%Y às %H:%M}[/]")
    else:
        console.print("Web: [yellow]fora do ar.[/] Sobe com [bold]radar subir[/].")

    backup = automacao.ultimo_backup()
    if backup is None:
        console.print(
            "Backup: [yellow]nunca rodou.[/] O [bold]radar agendar[/] cria a "
            "tarefa que roda todo dia às 23:30."
        )
        return
    if backup.deu_certo:
        console.print(f"Backup: [green]deu certo[/] em {backup.dia:%d/%m/%Y}")
    else:
        console.print(f"Backup: [red]falhou[/] em {backup.dia:%d/%m/%Y} - "
                      f"{escape(backup.motivo or 'sem motivo no log')}")
    console.print(f"     [dim]{backup.caminho}[/]")


@app.command()
def backup() -> None:
    """Roda o `radar sincronizar` e guarda a saida em data/logs/.

    E o que a tarefa das 23h30 chama. Rodar na mao serve para conferir que o
    backup automatico funciona sem esperar a meia-noite.
    """
    console.print("Rodando o sincronizar e guardando a saída...")
    resultado = automacao.rodar_backup()
    if resultado.deu_certo:
        console.print(f"[green]Backup em dia.[/] Log em {resultado.caminho}")
    else:
        console.print(f"[red]O backup falhou:[/] {escape(resultado.motivo or '')}")
        console.print(f"[dim]A saída inteira está em {resultado.caminho}[/]")
        raise typer.Exit(code=1)


@app.command("vigia")
def vigia() -> None:
    """Confere as paginas oficiais do edital (PRF/config/vigia.yml) e diz o que mudou (PRF-95)."""
    situacao = servico.vigia.verificar()
    if not situacao.paginas:
        console.print("Nenhuma página no vigia.yml: acrescente as páginas oficiais do edital.")
        return
    if situacao.mudaram:
        console.print(f"[bold yellow]Mudou:[/] {', '.join(situacao.mudaram)} - abra a página e veja o que foi.")
    else:
        console.print(f"[green]{situacao.paginas} página(s) conferida(s): nada mudou[/] "
                      "(a primeira vez de cada uma só guarda o resumo).")
    if situacao.falharam:
        console.print(f"[yellow]Não abriu:[/] {', '.join(situacao.falharam)}")


@app.command()
def jurisprudencia(
    todas: bool = typer.Option(False, "--todas", help="Lista todas as teses, e nao so as 30 mais citadas"),
) -> None:
    """As teses do STF e do STJ citadas no material e se ha copia oficial (PRF-95).

    So le: as fichas, as explicacoes, os macetes e as geradas. A copia oficial
    e salva por voce em leis/jurisprudencia/ e anotada no manifesto.json (tese,
    arquivo, url, baixado_em); o radar nao baixa nem monta endereco (regra 2).
    """
    teses = servico.jurisprudencia.levantamento()
    if not teses:
        console.print("Nenhuma tese citada no material.")
        return
    com_copia = [t for t in teses if t.conferivel]
    console.print(f"{len(teses)} tese(s) citada(s) no material; "
                  f"[bold]{len(com_copia)}[/] com cópia oficial em leis/jurisprudencia/.")
    for tese in teses if todas else teses[:30]:
        lugares = ", ".join(f"{onde} ({n})" for onde, n in tese.onde.most_common(2))
        if len(tese.onde) > 2:
            lugares += f" e mais {len(tese.onde) - 2}"
        situacao = ("[green]cópia oficial[/]" if tese.conferivel
                    else "[yellow]o manifesto aponta um arquivo que não existe[/]" if tese.copia
                    else "[dim]por conferir[/]")
        console.print(f"  {tese.id}: {tese.citacoes}x · {situacao} · {escape(lugares)}")
    if not todas and len(teses) > 30:
        console.print(f"[dim]... e mais {len(teses) - 30} (use --todas)[/]")
    if len(com_copia) < len(teses):
        console.print("Para conferir uma tese: abra a página oficial do tribunal, salve em "
                      "leis/jurisprudencia/ e anote no manifesto.json a tese, o arquivo, o link e a data.")


@app.command("leis-conferir")
def leis_conferir(
    atualizar: bool = typer.Option(
        False, "--atualizar",
        help="Troca a cópia local da lei que mudou (a antiga vai para leis/anteriores/)"),
) -> None:
    """Baixa de novo cada lei de leis/ e compara artigo por artigo (PRF-95).

    Diz o que mudou e quantas questoes geradas citam cada artigo mudado. Nunca
    troca gabarito: so a copia da lei, e so com --atualizar.
    """
    from radar import monitor_de_leis

    console.print("Baixando cada lei da fonte oficial (robots.txt e espera entre requisições)...")
    mudou = False
    for conferencia in monitor_de_leis.conferir(atualizar=atualizar):
        nome = Path(conferencia.fonte.arquivo).name
        if conferencia.erro:
            console.print(f"[yellow]{nome}: não conferida - {escape(conferencia.erro)}[/]")
            continue
        diferenca = conferencia.diferenca
        if diferenca.vazia:
            console.print(f"[dim]{nome}: igual[/]")
            continue
        mudou = True
        console.print(f"[bold]{nome}[/]: {len(diferenca.mudados)} artigo(s) mudado(s), "
                      f"{len(diferenca.novos)} novo(s), {len(diferenca.sumidos)} que saiu(saíram)")
        for numero in diferenca.mudados:
            quantas = conferencia.citacoes.get(numero, 0)
            console.print(f"   art. {numero}" + (f" - {quantas} questão(ões) gerada(s) o citam"
                                                    if quantas else ""))
        if diferenca.novos:
            console.print(f"   novos: art. {', '.join(diferenca.novos)}")
    if mudou and not atualizar:
        console.print("Para trocar as cópias locais, rode de novo com --atualizar "
                      "(a antiga fica em leis/anteriores/). Gabarito nenhum muda sozinho.")


@app.command("infracoes-do-ctb")
def infracoes_do_ctb(
    gravar: bool = typer.Option(False, "--gravar", help="Grava os itens (sem isto, so mostra)"),
) -> None:
    """Itens de Certo/Errado da NATUREZA de cada infração do CTB, lidos da própria lei.

    O gabarito sai do texto vigente (leis/), sem IA (PRF-94). Os itens treinam
    e nao medem, como toda questao que nao e de prova. Sem --gravar, so diz o
    que leu e o que ficou de fora.
    """
    from radar import infracoes_do_ctb as ctb
    from radar.servico import cronograma as diario

    if not gravar:
        leitura = ctb.ler()
        console.print(f"{len(leitura.infracoes)} conduta(s) lida(s): "
                      f"{2 * len(leitura.infracoes)} item(ns) de Certo/Errado.")
    else:
        gravados, leitura = ctb.gravar(diario.hoje_local())
        console.print(f"[green]{gravados} item(ns) gravado(s)[/] de {2 * len(leitura.infracoes)} "
                      f"(o enunciado repetido não entra de novo).")
    for artigo, motivo in leitura.de_fora:
        console.print(f"[dim]  de fora: art. {artigo} - {escape(motivo)}[/]")


@app.command()
def copias(
    manter: int = typer.Option(5, "--manter", help="Quantas copias mais novas ficam"),
    apagar: bool = typer.Option(False, "--apagar", help="Apaga as que saem (sem volta)"),
) -> None:
    """As copias de antes de cada mudanca em data/copias/ (PRF-96).

    Ficam as mais novas e a de antes de zerar o historico; sem --apagar, so
    lista. Elas servem para desfazer a mudanca recente: a protecao de verdade
    e o `radar guardar`, fora deste disco.
    """
    from radar import copia_de_seguranca as copia
    from radar import migracoes

    plano = copia.retencao(migracoes.caminho_das_copias(), manter=manter)
    for caminho in plano.ficam:
        console.print(f"  [green]fica[/] {caminho.name}")
    for caminho in plano.saem:
        console.print(f"  [yellow]sai[/]  {caminho.name}")
    mega = plano.bytes_que_saem / 1024 / 1024
    if not plano.saem:
        console.print("Nada para apagar.")
    elif not apagar:
        console.print(f"{len(plano.saem)} cópia(s) sairiam ({mega:,.0f} MB). "
                      "Para apagar: [bold]radar copias --apagar[/] (sem volta).")
    else:
        console.print(f"[green]{copia.apagar_copias(plano)} cópia(s) apagada(s)[/] ({mega:,.0f} MB).")


@app.command()
def guardar(
    destino: Path | None = typer.Option(
        None, "--destino",
        help="Pasta FORA do projeto: pen drive, HD externo, pasta de nuvem privada",
    ),
    so_listar: bool = typer.Option(
        False, "--listar", help="Só diz quantos arquivos e quanto pesam, sem copiar",
    ),
) -> None:
    """Copia num .zip o que o git NÃO guarda: o banco, os PDFs, leis/, fontes/, o TAF.

    O `radar backup` so leva ao GitHub o que esta no git; sem esta copia, o
    radar de outra maquina abre sem questao nenhuma (PRF-91). O que vai e o
    que fica de fora estao em src/radar/copia_de_seguranca.py.
    """
    from radar import copia_de_seguranca

    if so_listar:
        copia = copia_de_seguranca.listar(config.RAIZ)
        console.print(f"Iriam {copia.arquivos} arquivo(s), {copia.bytes / 1e6:.0f} MB.")
        return
    if destino is None:
        console.print("[red]Diga para onde:[/] radar guardar --destino E:\\  "
                      "(ou --listar para só ver o tamanho)")
        raise typer.Exit(code=1)
    console.print("Copiando (o banco sai pela cópia do próprio SQLite)...")
    try:
        copia = copia_de_seguranca.guardar(destino, config.RAIZ)
    except ValueError as erro:
        console.print(f"[red]Não copiei:[/] {escape(str(erro))}")
        raise typer.Exit(code=1)
    console.print(f"[green]Pronto.[/] {copia.arquivos} arquivo(s), "
                  f"{copia.bytes / 1e6:.0f} MB, em [bold]{copia.caminho}[/]")


@app.command()
def agendar(
    mostrar: bool = typer.Option(
        False, "--status", help="Só mostra o que está criado, sem mexer em nada",
    ),
    remover: bool = typer.Option(
        False, "--remover", help="Apaga as duas tarefas e os dois atalhos",
    ),
) -> None:
    """Poe o radar no Agendador do Windows: web no logon, backup às 23:30.

    Duas tarefas no MEU usuario, sem pedir administrador, e dois atalhos .bat
    na Area de Trabalho. Nao e servico do Windows de proposito - o porque esta
    em docs/decisoes.md.
    """
    # Antes de tudo, ate do --status e do --remover: o --remover apagaria as
    # tarefas e os atalhos do radar da Policia Penal (decisao PRF-1).
    if automacao.COPIA_PRF:
        console.print(
            "[red]Na cópia PRF não se agenda: as tarefas do Windows e os "
            "atalhos são da Polícia Penal.[/]"
        )
        raise typer.Exit(code=1)

    if not automacao.e_windows():
        console.print(
            "[red]Este comando é do Windows.[/] O Agendador de Tarefas não "
            "existe aqui; no Linux o equivalente seria cron ou systemd --user."
        )
        raise typer.Exit(code=1)

    if mostrar:
        _mostrar_agendamento()
        return

    if remover:
        for nome in (automacao.TAREFA_WEB, automacao.TAREFA_BACKUP):
            resultado = automacao.remover_tarefa(nome)
            if resultado.returncode == 0:
                console.print(f"[green]Tarefa apagada:[/] {nome}")
            else:
                console.print(f"[dim]Nada a apagar em \"{nome}\".[/]")
        apagados = automacao.apagar_atalhos()
        for caminho in apagados:
            console.print(f"[green]Atalho apagado:[/] {caminho}")
        if not apagados:
            console.print("[dim]Nenhum atalho na Área de Trabalho.[/]")
        console.print(
            "\nO servidor que estiver no ar continua no ar: "
            "[bold]radar parar[/] desliga."
        )
        return

    for nome, xml in automacao.tarefas().items():
        resultado = automacao.criar_tarefa(nome, xml)
        if resultado.returncode == 0:
            console.print(f"[green]Tarefa criada:[/] {nome}")
        else:
            console.print(f"[red]Não consegui criar \"{nome}\".[/]")
            console.print(f"[dim]{escape((resultado.stderr or resultado.stdout).strip())}[/]")
            raise typer.Exit(code=1)

    for caminho in automacao.criar_atalhos():
        console.print(f"[green]Atalho criado:[/] {caminho}")

    console.print(
        f"\nPronto. A web sobe sozinha no próximo logon, e o backup roda todo "
        f"dia às {automacao.HORA_DO_BACKUP}.\n"
        f"Confira com [bold]radar agendar --status[/] e [bold]radar status[/]."
    )


def _mostrar_agendamento() -> None:
    """O `radar agendar --status`: o que o Agendador responde das duas tarefas.

    Mostra os campos como o Windows os escreve, sem traduzir: o schtasks fala
    no idioma do sistema, e procurar "Next Run Time" quebraria justamente
    nesta maquina, que esta em portugues.
    """
    for nome in (automacao.TAREFA_WEB, automacao.TAREFA_BACKUP):
        campos = automacao.consultar_tarefa(nome)
        if campos is None:
            console.print(f"[yellow]{nome}[/]: não está criada. "
                          f"Rode [bold]radar agendar[/].")
            continue
        console.print(f"[bold green]{nome}[/]")
        for chave, valor in campos.items():
            console.print(f"  [dim]{escape(chave)}:[/] {escape(valor)}")
        console.print()

    pasta = automacao.diretorio_da_area_de_trabalho()
    for atalho in automacao.ATALHOS:
        caminho = pasta / atalho
        marca = "[green]está lá[/]" if caminho.exists() else "[yellow]não está[/]"
        console.print(f"Atalho \"{atalho}\": {marca}")


def _descartar_vazios(sim: bool) -> None:
    """O `radar descartar --vazios`: mostra quais, pergunta, apaga."""
    candidatos = servico.simulados_vazios()
    if not candidatos:
        console.print("Nenhum simulado vazio com mais de 1 dia. Nada a limpar.")
        return
    console.print(f"{len(candidatos)} simulado(s) sem nenhuma resposta, criados há mais de 1 dia:")
    for ident, criado in candidatos:
        console.print(f"  #{ident}  criado em {para_local(criado):%d/%m/%Y às %H:%M}")
    resposta = "s" if sim else typer.prompt(
        "Apagar? Não tem volta [s/N]", default="n", show_default=False,
    )
    if resposta.strip().lower() not in ("s", "sim", "y", "yes"):
        console.print("Nada apagado.")
        raise typer.Exit(code=1)
    sairam = servico.descartar_vazios()
    console.print(f"[green]{len(sairam)} simulado(s) vazio(s) apagado(s)[/], "
                  f"do banco e do data/simulados.json.")


# --- sincronizar com o GitHub (etapa 11) ------------------------------------
#
# Um comando para o que antes eram cinco passos na ordem certa. A ordem e o
# que protege o dado, e por isso ela esta escrita aqui e nao na minha cabeca:
#
#   pull   - traz a coleta do robo e o que ele ja avisou
#   importar - o JSON entra no banco. ANTES de exportar, senao eu escreveria
#              por cima das marcas de aviso do robo e ele mandaria tudo de novo
#   exportar - o meu banco volta para o JSON, agora com os meus favoritos
#   commit + push - o robo passa a conhece-los na proxima execucao


def _pasta_do_git() -> Path:
    """Onde o git roda: a raiz do projeto. Funcao, e nao constante, para o
    teste com git de verdade apontar para um repositorio de mentira."""
    return config.RAIZ


def _git(*argumentos: str) -> subprocess.CompletedProcess:
    """Roda um comando git na pasta do projeto e devolve o resultado."""
    return subprocess.run(
        ["git", *argumentos],
        capture_output=True,
        text=True,
        cwd=_pasta_do_git(),
    )


def _saida_do_git(resultado: subprocess.CompletedProcess) -> str:
    return (resultado.stderr or resultado.stdout or "").strip()


def _mudados_sem_commit() -> list[str]:
    """Os arquivos versionados mudados e nao commitados (os novos nao contam:
    eles nao atrapalham o git)."""
    status = _git("status", "--porcelain", "--untracked-files=no")
    return [linha[3:] for linha in (status.stdout or "").splitlines() if linha.strip()]


def _trazer_do_github() -> str | None:
    """O passo 1: traz o que esta no GitHub. Devolve o erro, ou None.

    Ate 03/10/2026 era um `git pull --rebase`, e o rebase se recusa a rodar
    com QUALQUER arquivo versionado mudado na pasta: o codigo de uma etapa pela
    metade bastava, e o backup das 23h30 falhou assim todos os dias desde
    27/09. Agora sao dois caminhos, e nenhum mexe no que eu nao commitei:

    - o de todo dia: avancar ate o GitHub (`merge --ff-only`). O git deixa
      avancar com a pasta suja, desde que o que chega - a coleta do robo mexe
      so em data/concursos.json e data/eventos.json - nao caia em cima de um
      arquivo mudado aqui. Se cair, ele recusa sem tocar em nada;
    - quando ha commit meu que nao subiu e o robo subiu outro, as historias se
      separaram e so o rebase junta. Ele so roda com a pasta limpa e, se der
      conflito, volta tudo como estava (`rebase --abort`).
    """
    busca = _git("fetch", "origin", "main")
    if busca.returncode != 0:
        return _saida_do_git(busca)

    avanco = _git("merge", "--ff-only", "origin/main")
    if avanco.returncode == 0:
        return None

    mudados = _mudados_sem_commit()
    if mudados:
        lista = ", ".join(mudados[:5]) + (" e outros" if len(mudados) > 5 else "")
        return (f"{_saida_do_git(avanco)}\n"
                f"Há {len(mudados)} arquivo(s) mudado(s) sem commit ({lista}), e o "
                f"git não junta o GitHub por cima deles: commite ou guarde "
                f"(git stash) e rode de novo")

    rebase = _git("rebase", "origin/main")
    if rebase.returncode != 0:
        _git("rebase", "--abort")
        return (f"{_saida_do_git(rebase)}\n"
                f"O rebase deu conflito e foi desfeito: a pasta está como antes")
    return None


ARQUIVOS_DO_RADAR = ("data/concursos.json", "data/eventos.json",
                     "data/assuntos.json", "data/questoes_geradas.json",
                     "data/simulados.json", "data/macetes.json",
                     "data/explicacoes.json", "data/registro_estudo.json",
                     "data/estado_do_dia.json", "data/caderno_erros.json",
                     "data/estudo_extra.json", "data/notas_semana.json",
                     "data/conteudos.json", "data/classificacoes.json",
                     "data/fichas.json", "data/acompanhamentos.json",
                     # As redacoes corrigidas da copia PMSC (decisao PMSC-5):
                     # o arquivo e a fonte, como o de acompanhamentos.
                     "data/redacoes.json",
                     # O manifesto do acervo: o robo tambem o commita quando
                     # acha retificacao (decisao 153). Mudado aqui e nunca
                     # subido, ele ficava sujo na pasta e o robo conferia
                     # contra um sha velho.
                     "data/provas.json")


@app.command()
def sincronizar(
    empurrar: bool = typer.Option(
        True, "--empurrar/--sem-empurrar",
        help="Faz o push no fim. Desligado, para antes e só mostra o que mudou",
    ),
) -> None:
    """Troca com o GitHub o que cada lado sabe, e aplica a regra de hoje.

    Existe porque as duas pontas sabem coisas diferentes. O robo sabe o que
    apareceu na coleta e o que ele ja avisou; eu sei quais concursos marquei
    com a estrela e o que anotei neles. Sem este comando, nenhum dos dois
    ficava sabendo do outro - e o mesmo concurso chegava duas vezes no
    celular, enquanto o favorito que eu marquei aqui nunca virava aviso la.

    Os cinco passos, e a ordem e o que protege o dado:

        pull -> importar -> RECLASSIFICAR -> exportar -> commit e push

    O reclassificar no meio nao e enfeite. Sem ele, mudar `config/regioes.yml`
    ou `config/alvo.yml` nao adianta nada: eu reclassifico, sincronizo, e o
    importar do passo 2 traz de volta o JSON com a classificacao velha -
    desfazendo na hora o que eu tinha acabado de corrigir. Com ele dentro,
    todo sincronizar aplica a regra ATUAL e leva o resultado ate o robo.

    So mexe nos arquivos de `ARQUIVOS_DO_RADAR` - entre eles o
    `data/simulados.json`, a unica copia do meu historico de treino fora do
    radar.db. O que mais estiver mudado na pasta fica como esta: nem o pull
    nem o commit tocam nele.
    """
    console.print("[bold]1/6[/] Trazendo o que o robô coletou")
    erro = _trazer_do_github()
    if erro:
        console.print("[red]O pull falhou.[/] Resolva à mão e rode de novo:\n")
        console.print(f"[dim]{escape(erro)}[/]")
        raise typer.Exit(code=1)

    console.print("[bold]2/6[/] Lendo o JSON para dentro do banco")
    concursos = acervo.importar()
    eventos_novos = acervo.importar_eventos()
    console.print(
        f"   {concursos} concurso(s) lido(s), {eventos_novos} evento(s) novo(s)"
    )
    _importar_simulados()
    servico.conteudos.importar()
    servico.classificacoes.importar()
    dias = acervo.importar_registros()
    estados = acervo.importar_estados()
    erros_de_volta = acervo.importar_erros()
    extras_de_volta = acervo.importar_extras()
    notas_de_volta = acervo.importar_notas()
    console.print(f"   {dias} dia(s) do cronograma, {estados} dia(s) de faixas "
                  f"marcadas, {erros_de_volta} erro(s) anotado(s), "
                  f"{extras_de_volta} estudo(s) extra(s) e {notas_de_volta} "
                  f"reflexão(ões) de volta ao banco")

    # Depois de importar e ANTES de exportar: e a unica posicao que funciona.
    # Antes do importar, o JSON velho passaria por cima; depois do exportar, o
    # arquivo ja teria ido com a regra antiga.
    console.print("[bold]3/6[/] Aplicando a regra de hoje (reclassificar)")
    servico.evidencia.atualizar()
    contagem = servico.reclassificar()
    console.print(
        "   " + ", ".join(
            f"{quantos} {anel}" for anel, quantos in sorted(contagem.items())
        )
    )

    # Antes de exportar: o simulado vazio e antigo sai do banco e do arquivo,
    # sem perguntar - nao tem resposta nenhuma, entao nao ha o que perder.
    vazios = servico.descartar_vazios()
    if vazios:
        console.print(f"   {len(vazios)} simulado(s) vazio(s) com mais de 1 dia apagado(s)")

    console.print("[bold]4/6[/] Escrevendo o meu banco de volta no JSON")
    total = acervo.exportar()
    total_eventos = acervo.exportar_eventos()
    # O historico de treino vive so nesta maquina - o robo nunca faz
    # simulado. E aqui que ele ganha a copia que o radar.db nao tem.
    total_simulados = acervo.exportar_simulados()
    total_dias = acervo.exportar_registros()
    acervo.exportar_estados()
    total_erros = acervo.exportar_erros()
    total_extras = acervo.exportar_extras()
    total_notas = acervo.exportar_notas()
    servico.conteudos.exportar()
    servico.classificacoes.exportar()
    favoritos = servico.contar_favoritos()
    console.print(
        f"   {total} concurso(s), {total_eventos} evento(s), "
        f"{total_simulados} simulado(s), {total_dias} dia(s) do cronograma, "
        f"{total_erros} erro(s) anotado(s), {total_extras} estudo(s) extra(s) e "
        f"{total_notas} reflexão(ões), com [bold]{favoritos}[/] favorito(s)"
    )

    console.print("[bold]5/6[/] Commitando")
    # So os que existem. Um caminho que nao existe faz o `git add` parar com
    # erro SEM adicionar nenhum - e o backup dizia "nada mudou" sem ter
    # guardado nada. O data/macetes.json e o data/explicacoes.json so nascem
    # no primeiro import do Claude Code.
    arquivos = [a for a in ARQUIVOS_DO_RADAR
                if (config.diretorio_dados() / Path(a).name).exists()]
    adicao = _git("add", "--", *arquivos)
    if adicao.returncode != 0:
        console.print("[red]O git add falhou.[/]")
        console.print(f"[dim]{escape(_saida_do_git(adicao))}[/]")
        raise typer.Exit(code=1)
    mudou = _git("diff", "--staged", "--quiet", "--", *arquivos).returncode != 0
    if not mudou:
        console.print("   [dim]Nada mudou: não há o que commitar.[/]")
        console.print("\n[green]Em dia com o GitHub.[/]")
        return

    data = agora().strftime("%Y-%m-%d")
    # Com os caminhos no fim, o commit leva SO os arquivos do radar, mesmo que
    # eu tenha outra coisa no stage pela metade.
    commit = _git("commit", "-m", f"sincronizar: {data}", "--", *arquivos)
    if commit.returncode != 0:
        console.print("[red]O commit falhou.[/]")
        console.print(f"[dim]{(commit.stderr or commit.stdout).strip()}[/]")
        raise typer.Exit(code=1)

    if not empurrar:
        console.print("[bold]6/6[/] [yellow]Sem empurrar, a pedido.[/]")
        console.print("   O commit está feito; falta `git push`.")
        return

    console.print("[bold]6/6[/] Empurrando")
    push = _git("push", "origin", "HEAD:main")
    if push.returncode != 0:
        console.print("[red]O push falhou.[/] O commit está feito aqui:\n")
        console.print(f"[dim]{(push.stderr or push.stdout).strip()}[/]")
        raise typer.Exit(code=1)

    console.print(
        f"\n[green]Sincronizado.[/] O robô passa a conhecer {favoritos} "
        f"favorito(s) na próxima coleta."
    )


@app.command()
def hoje(
    data: str = typer.Option(None, help="Outro dia, em AAAA-MM-DD (padrão: hoje)"),
    marcar: str = typer.Option(
        None, help="Como foi o dia: ideal, reduzida, minima ou nao_fiz",
    ),
    feitas: int = typer.Option(
        None, help="Questões feitas fora do radar (vira estudo extra; pede --minutos)",
    ),
    acertos: int = typer.Option(None, help="Acertos nessas questões"),
    minutos: int = typer.Option(None, help="Minutos gastos nessas questões"),
    materia: str = typer.Option(None, help="Matéria dessas questões (opcional)"),
    anotacao: str = typer.Option(None, help="Um recado sobre o dia"),
    plano_b: int = typer.Option(
        None, "--plano-b", help="Mostra o Plano B do dia: 30 ou 60 (minutos)",
    ),
) -> None:
    """O que estudar no dia, com horario, materia e questoes.

    Com --marcar, anota a meta do dia. Com --feitas (e --minutos), anota
    questoes feitas fora do radar como estudo extra: elas entram no "Fiz hoje"
    como anotado, e em acerto medido nenhum do radar.
    """
    try:
        quando = (date.fromisoformat(data) if data
                  else datetime.now(fuso_local()).date())
    except ValueError:
        console.print(f"[red]Data inválida: {data!r}.[/] Use AAAA-MM-DD.")
        raise typer.Exit(code=1)

    try:
        plano = cronograma.carregar()
    except cronograma.ErroNoCronograma as erro:
        console.print(f"[red]Problema no config/cronograma.yml:[/] {erro}")
        raise typer.Exit(code=1)

    # O numero digitado nao vai mais para o registro do dia (Etapa 1C): ele
    # vira um estudo extra, e entra na conta do dia pela mesma porta da tela.
    if feitas is not None or acertos is not None:
        if minutos is None:
            console.print("[red]Faltou --minutos:[/] questão anotada vira estudo "
                          "extra, e estudo sem tempo não é estudo.")
            raise typer.Exit(code=1)
        try:
            servico.extra.anotar(data=quando, o_que="questoes", materia=materia,
                                 minutos=minutos, questoes=feitas, acertos=acertos,
                                 onde="qconcursos", plano=plano)
        except servico.extra.RegistroInvalido as erro:
            console.print(f"[red]Não anotei:[/] {erro}")
            raise typer.Exit(code=1)
        console.print("[green]Anotado como estudo extra.[/]")

    if marcar:
        try:
            servico.cronograma.registrar(quando, marcar, anotacao, plano=plano)
        except servico.cronograma.RegistroInvalido as erro:
            console.print(f"[red]Não marquei:[/] {erro}")
            raise typer.Exit(code=1)
        console.print("[green]Marcado.[/]")
    elif anotacao:
        console.print("[red]Faltou --marcar[/] (ideal, reduzida, minima ou nao_fiz).")
        raise typer.Exit(code=1)

    console.print(f"[bold]{cronograma.data_por_extenso(quando).capitalize()}[/]")

    if quando.weekday() == cronograma.DOMINGO:
        console.print("Domingo é descanso total.")
        return
    if quando < plano.inicio:
        faltam = (plano.inicio - quando).days
        console.print(
            f"O {plano.titulo} começa em {plano.inicio.strftime('%d/%m/%Y')} "
            f"(daqui a {faltam} dia(s))."
        )
        return
    if quando > plano.fim:
        console.print(
            f"O {plano.titulo} terminou em {plano.fim.strftime('%d/%m/%Y')}."
        )
        return

    gravado = plano.dia(quando)
    if gravado is None:
        console.print("[yellow]Esse dia está dentro do ciclo, mas não está no "
                      "cronograma.[/]")
        return

    # A mesma conta da tela: dia passado mostra a carga que valia naquele
    # dia, e semana que ainda nao chegou fica na carga do plano.
    nivel = servico.cronograma.nivel_do_dia(plano, quando)
    if plano_b is not None:
        _mostrar_plano_b(plano, quando, plano_b, nivel.efetivo)
        return
    dia = cronograma.montar_dia(plano, quando, nivel.efetivo)

    cabecalho = f"Semana {dia.semana}"
    if dia.semana in plano.semanas:
        cabecalho += f" — {plano.semanas[dia.semana]}"
    console.print(escape(cabecalho))
    console.print(f"[bold]Nível {nivel.efetivo}[/] · {escape(nivel.motivo)}")
    if dia.feriado:
        console.print(f"[bold dark_orange]{escape(dia.feriado)}[/]")

    # As faixas que eu risquei na tela, pela mesma regra dela: check cujo
    # titulo nao bate mais com o cronograma.yml nao conta.
    estado = servico.cronograma.estado_do_dia(quando)
    feitas = servico.cronograma.faixas_feitas(dia, estado)
    anotado = servico.cronograma.valores_das_faixas(dia, estado)
    # A ficha de cada tema do dia (Etapa 6B): a faixa ganha o 📋, e o fim da
    # saida diz como abrir. So le o data/fichas.json - nao conta nada.
    escritas = servico.fichas.carregar()
    fichas_do_dia: dict = {}
    # As geradas de cada faixa de treino (R6): o no e os passos para gerar.
    from types import SimpleNamespace
    geradas_do_dia = servico.geradas.das_faixas(
        [SimpleNamespace(chave=c, faixas=getattr(dia, c)) for c in cronograma.BLOCOS], plano)

    for chave in cronograma.BLOCOS:
        faixas = getattr(dia, chave)
        if not faixas:
            continue
        console.print(f"\n[bold cyan]{escape(plano.blocos[chave].nome)}[/]")
        for indice, faixa in enumerate(faixas):
            if faixa.desligada:
                console.print(f"[dim]{cronograma.FRASE_DO_ANKI_DESATIVADO}[/]")
                continue
            ficha_da_faixa = fichas_puras.da_faixa_no_dia(faixa, dia.faixas(), escritas)
            if ficha_da_faixa is not None:
                fichas_do_dia.setdefault(ficha_da_faixa.id, ficha_da_faixa)
            partes = [cronograma.TIPO_LEGIVEL[faixa.tipo]]
            if faixa.rotulo:
                partes[0] = faixa.rotulo
            if faixa.materia:
                partes.append(faixa.materia)
            if faixa.titulo != partes[0]:     # evita "Pausa · Pausa"
                partes.append(faixa.titulo)
            linha = (f"{faixa.inicio:%H:%M}-{faixa.fim:%H:%M}  "
                     + escape(" · ".join(partes)))
            if faixa.questoes:
                linha += f"  [bold]{faixa.questoes} questões[/]"
            if faixa.cronometrado:
                linha += "  [magenta]⏱ cronometrado[/]"
            if faixa.opcional:
                linha += "  [dim](bônus, fora do total)[/]"
            if ficha_da_faixa is not None:
                linha += "  📋"
            if faixa.tipo == "pausa":
                linha = f"[dim]{linha}[/]"
            if (chave, indice) in feitas:
                linha = f"[green]{escape('[✓]')}[/] {linha}"
                feita = anotado.get((chave, indice))
                if feita and feita.questoes:
                    resultado = (f"{feita.acertos}/{feita.questoes}"
                                 if feita.acertos is not None
                                 else f"{feita.questoes} feitas")
                    if feita.porcentagem is not None:
                        resultado += f" · {feita.porcentagem}%"
                    if feita.consulta:
                        resultado += " · com consulta"
                    linha += f"  [green]{escape(resultado)}[/]"
            console.print(linha)
            gf = geradas_do_dia.get((chave, indice))
            if gf is not None:
                _mostrar_geradas_da_faixa(gf)
            if servico.simulado_da_semana.aceita(faixa):
                _mostrar_simulado_da_semana(servico.simulado_da_semana.planejar(
                    quando, chave, indice, faixa, plano))

    console.print(f"\nTotal do dia: [bold]{dia.total_questoes} questões[/] "
                  f"e {dia.minutos_de_estudo} min de estudo de manhã")
    if fichas_do_dia:
        console.print("\n[bold]📋 Fichas de estudo do dia[/] (o que ler, como "
                      "pesquisar, como a FEPESE cobrou, quantas questões):")
        for ident, escrita in fichas_do_dia.items():
            console.print(f"  {escape(escrita.tema)}:")
            # Sem quebra de linha: e um comando para copiar e colar.
            console.print(f"    radar fichas --tema {ident} --data {quando.isoformat()}",
                          soft_wrap=True)
    if dia.reduzida:
        console.print(f"[yellow]Reduzida:[/] {escape(dia.reduzida)}")
    if dia.minima:
        console.print(f"[yellow]Mínima:[/] {escape(dia.minima)}")

    extras = servico.extra.do_dia(quando)
    if extras:
        console.print("\n[bold cyan]➕ Estudo extra[/]")
        for linha_extra in extras:
            console.print("  " + escape(_extra_legivel(linha_extra)))

    conta = servico.metricas.do_dia(quando, plano)
    if not conta.vazio:
        console.print(f"\n{escape(_totais_legiveis(conta))}")

    registro = servico.cronograma.registros(quando, quando).get(quando)
    if registro:
        console.print(f"\n[bold]Como foi:[/] {_registro_legivel(registro)}")


META_LEGIVEL = {"ideal": "Ideal", "reduzida": "Reduzida", "minima": "Mínima",
                "nao_fiz": "Não fiz"}


def _mostrar_plano_b(plano, quando, minutos: int, nivel: int) -> None:
    """O Plano B do dia no terminal: na ordem, sem horario. So mostra - quem
    ativa e a tela (ou o dia fica como estava)."""
    try:
        dia = cronograma.montar_plano_b(plano, quando, minutos, nivel)
    except cronograma.ErroNoCronograma as erro:
        console.print(f"[red]Sem Plano B:[/] {erro}")
        raise typer.Exit(code=1)

    console.print(f"[bold red]🆘 Plano B ({minutos} min) — o mínimo de hoje[/]")
    console.print("[dim]Dia corrido: sem teoria, só o essencial e questões de "
                  "prova do tema. Conta como Mínima.[/]")
    for ordem, faixa in enumerate(dia.plano_b, start=1):
        linha = f"{ordem}º  " + escape(faixa.titulo)
        if faixa.duracao:
            linha += f"  [dim]({faixa.duracao} min)[/]"
        if faixa.questoes:
            linha += f"  [bold]{faixa.questoes} questões[/]"
        if faixa.opcional:
            linha += "  [dim](se sobrar tempo)[/]"
        console.print(linha)
        for artigo in faixa.artigos:
            console.print(f"     • [bold]{escape(artigo.artigos)}[/] — {escape(artigo.porque)}")
        if faixa.aviso:
            console.print(f"     [dark_orange]⚠ {escape(faixa.aviso)}[/]")
        if faixa.filtro:
            console.print(f"     [dim]Filtro: {escape(faixa.filtro)}[/]")
        if faixa.detalhe and faixa.tipo != "essencial":
            console.print(f"     {escape(faixa.detalhe)}")
        if faixa.link:
            console.print(f"     [dim]{faixa.link}[/]")


def _extra_legivel(extra) -> str:
    """"Questoes · LEP · Progressao · 30 min · 12/15 · Qconcursos"."""
    partes = [servico.extra.O_QUE.get(extra.o_que, extra.o_que)]
    if extra.materia:
        partes.append(extra.materia)
    if extra.assunto:
        partes.append(extra.assunto)
    partes.append(cronograma.duracao_legivel(extra.minutos))
    if extra.questoes:
        feitas = (f"{extra.acertos}/{extra.questoes}" if extra.acertos is not None
                  else f"{extra.questoes} questões")
        if extra.consulta:
            feitas += " (com consulta)"
        partes.append(feitas)
    partes.append(servico.extra.ONDE.get(extra.onde, extra.onde))
    return " · ".join(partes)


def _totais_legiveis(conta) -> str:
    """As mesmas linhas da tela, pelas mesmas frases do `servico.metricas`:
    as reais, o treino de IA e o total, nunca numa linha so (decisao 138)."""
    linha = servico.metricas.frase_das_reais(conta.reais)
    if conta.radar.medidas and conta.anotado.medidas:
        linha += (f"\n  medido no radar: {conta.radar.porcentagem}% em "
                  f"{conta.radar.medidas} · anotado: "
                  f"{conta.anotado.porcentagem}% em {conta.anotado.medidas}")
    if conta.total.ia:
        linha += f"\n{servico.metricas.frase_da_ia(conta.total)}"
    questoes = conta.total.questoes
    partes = [f"Total do dia: {questoes} {'questão' if questoes == 1 else 'questões'}"]
    if conta.minutos:
        de_onde = []
        if conta.faixas.minutos:
            de_onde.append(f"{cronograma.duracao_legivel(conta.faixas.minutos)} do plano")
        if conta.extra.minutos:
            de_onde.append(f"{cronograma.duracao_legivel(conta.extra.minutos)} extra")
        tempo = cronograma.duracao_legivel(conta.minutos) + " de estudo"
        if len(de_onde) > 1:
            tempo += " (" + " + ".join(de_onde) + ")"
        partes.append(tempo)
    return linha + "\n" + " · ".join(partes)


def _registro_legivel(registro) -> str:
    """A meta e o recado. O numero do dia e o "Fiz hoje", calculado: a copia
    que o registro antigo guardava nao aparece mais (Etapa 1C)."""
    partes = [META_LEGIVEL.get(registro.meta, registro.meta)]
    partes.append(f"anotado em {formatar_data(registro.anotado_em)}")
    texto = escape(" · ".join(partes))
    if registro.anotacao:
        texto += f"\n  [dim]{escape(registro.anotacao)}[/]"
    return texto


@app.command()
def classificar(
    pedido: bool = typer.Option(
        False, "--pedido", help="Escreve data/pedido_ia.json com as questões do alvo"),
    materia: list[str] = typer.Option(
        None, help="Só estas matérias, pelo caminho do nó (pode repetir)"),
    evidencia: str = typer.Option(
        "alvo", help="De onde vem a questão: alvo, complementar ou fora (outras bancas)"),
    catalogo: bool = typer.Option(
        False, "--catalogo",
        help="No complementar: propõe o assunto pelo catálogo de palavras-chave "
             "(automático, 🟡, para conferir por amostra)"),
    genericos: bool = typer.Option(
        False, "--genericos",
        help="No complementar: as questões de bloco genérico (Conhecimentos "
             "Específicos), agrupadas pela matéria que o termo sugere. Nas outras "
             "bancas (--evidencia fora): o caderno sem matéria, um pedido por caderno"),
    banca: str = typer.Option(
        None, "--banca", help="Só as questões desta banca (ex.: Cebraspe)"),
    so_novas: bool = typer.Option(
        False, "--so-novas",
        help="Só as questões sem classificação nenhuma (as provas novas do acervo)"),
    nao_aceitas: bool = typer.Option(
        False, "--nao-aceitas",
        help="No complementar: a múltipla escolha das provas que o acervo não aceitou "
             "(só treina, em Outras bancas)"),
    associados: bool = typer.Option(
        False, "--associados",
        help="Com --pedido: os OUTROS conceitos que cada questão do alvo cobra "
             "(§14, item 7), além da classificação principal"),
    importar: Path = typer.Option(
        None, "--importar", help="Lê a resposta (data/resposta_ia.json) e grava"),
) -> None:
    """Classifica questoes na arvore de conteudos, pelo Claude Code.

    --pedido escreve o pedido (um por materia, com a arvore e as regras); a
    resposta volta com --importar, que recusa assunto fora do edital, tipo fora
    da lista, falta de justificativa e questao que nao estava no pedido.

    --evidencia complementar pede as provas FEPESE aceitas no acervo
    complementar, em vez das do alvo. Prova fora do acervo nao e classificada,
    e o que sai dai nunca entra na incidencia da Policia Penal.

    --evidencia fora pede as provas de OUTRAS BANCAS (decisao 166): elas
    treinam e medem o meu acerto no no, e nunca o que a FEPESE cobra.
    """
    if importar is not None:
        _importar_resposta_da_ia(importar)
        return
    if catalogo:
        if evidencia != "complementar" or not materia:
            console.print("[red]--catalogo pede --evidencia complementar e ao menos "
                          "uma --materia[/] (ex.: --materia \"Língua Portuguesa\").")
            raise typer.Exit(code=1)
        for nome in materia:
            r = servico.complementar.classificar_pelo_catalogo(nome)
            console.print(f"[green]{escape(nome)}: {r.propostas} proposta(s)[/] "
                          f"(automáticas, para conferir por amostra)")
            console.print(f"  [dim]sem linha: {r.sem_assunto} sem palavra do catálogo, "
                          f"{r.ambiguas} com mais de um assunto, {r.sem_par_no_edital} "
                          f"sem par no edital; {r.ja_classificadas} já tinham "
                          f"classificação[/]")
            for assunto, quantas in sorted(r.por_assunto.items(), key=lambda x: -x[1]):
                console.print(f"    {escape(assunto)}: {quantas}")
        return
    if not pedido:
        console.print("Use --pedido para escrever o pedido, ou --importar ARQUIVO.")
        raise typer.Exit(code=1)
    if associados:
        lote = servico.manual.pedido_de_associados(list(materia or []))
        if not lote["pedidos"]:
            console.print("[yellow]Nada a pedir:[/] nenhuma questão do alvo com "
                          "classificação principal.")
            return
        destino = servico.manual.salvar_pedido(lote)
        total = sum(len(p["questoes"]) for p in lote["pedidos"])
        console.print(f"[green]{len(lote['pedidos'])} pedido(s), {total} questão(ões)[/] "
                      f"em {destino} (conceitos associados)")
        for p in lote["pedidos"]:
            console.print(f"  {p['id']}: {escape(p['materia'])} - {len(p['questoes'])}")
        return
    try:
        lote = servico.manual.pedido_de_classificacao(
            list(materia or []), evidencia, genericos=genericos, so_novas=so_novas,
            banca=banca, nao_aceitas=nao_aceitas)
    except ValueError as erro:
        console.print(f"[red]{erro}[/]")
        raise typer.Exit(code=1)
    if not lote["pedidos"]:
        onde = " em " + ", ".join(materia) if materia else ""
        console.print(f"[yellow]Nada a pedir:[/] nenhuma questão do {evidencia} "
                      f"sem conferência{onde}.")
        return
    destino = servico.manual.salvar_pedido(lote)
    total = sum(len(p["questoes"]) for p in lote["pedidos"])
    console.print(f"[green]{len(lote['pedidos'])} pedido(s), {total} questão(ões)[/] "
                  f"em {destino}")
    for p in lote["pedidos"]:
        if p.get("bloco_generico"):
            marca = " [dim](bloco genérico: a matéria é suspeita do termo)[/]"
        else:
            marca = " [dim](fora do edital atual)[/]" if p["fora_do_edital"] else ""
        console.print(f"  {p['id']}: {escape(p['materia'])} - {len(p['questoes'])}{marca}")


@app.command()
def fichas(
    tema: str = typer.Option(
        None, "--tema", help="Mostra a ficha deste tema (o título ou o id da ficha)"),
    data: str = typer.Option(
        None, help="Com --tema: o dia do 'por que agora', AAAA-MM-DD (padrão: hoje)"),
    pedido: bool = typer.Option(
        False, "--pedido", help="Escreve data/pedido_ia.json com os temas sem ficha"),
    materia: str = typer.Option(None, help="Com --pedido: só os temas desta matéria"),
    desde: str = typer.Option(
        None, help="Os temas do cronograma de AAAA-MM-DD em diante (padrão: hoje)"),
    refazer: bool = typer.Option(
        False, "--refazer",
        help="Com --pedido: pede de novo os temas cuja ficha eu ainda não conferi"),
    importar: Path = typer.Option(
        None, "--importar", help="Lê a resposta (data/resposta_ia.json) e grava"),
    conferir: str = typer.Option(
        None, "--conferir", help="Marca como conferida por mim a ficha deste tema"),
    resumos: bool = typer.Option(
        False, "--resumos",
        help="Com --pedido: pede o RESUMO dos temas (todo o ciclo, ou os --id)"),
    ids: list[str] = typer.Option(
        None, "--id", help="Com --pedido --resumos: só este tema (repita para mais)"),
    conferir_resumo: str = typer.Option(
        None, "--conferir-resumo", help="Marca como conferido por mim o resumo deste tema"),
    verificar_resumos: bool = typer.Option(
        False, "--verificar-resumos",
        help="Confere de novo cada resumo gravado contra o acervo de hoje"),
    explicacoes: bool = typer.Option(
        False, "--explicacoes",
        help="Com --pedido: explicação de cada questão real do alvo que é exemplo de tema"),
    dos_resumos: bool = typer.Option(
        False, "--dos-resumos",
        help="Com --pedido --explicacoes: as questões do complementar que os resumos citam"),
    traducoes: bool = typer.Option(
        False, "--traducoes",
        help="Com --pedido: a TRADUÇÃO dos artigos (só matérias de lei; --tema, --materia)"),
) -> None:
    """A ficha de estudo de cada tema do cronograma (Etapa 6B, secao 11).

    Sem opcao, lista os temas de hoje em diante: com ficha ou sem, e a
    prioridade de cada um. --tema mostra a ficha inteira: o que ler, como
    pesquisar, o que entender e memorizar, as pegadinhas, como a FEPESE cobrou
    (alvo e complementar separados, com a amostra), as questoes reais, quantas
    fazer, o que refazer, quando revisar e por que agora.

    --pedido e --importar sao o caminho sem API (o texto e escrito pelo Claude
    Code e marcado como gerado por IA); --conferir marca a ficha como lida.
    --pedido --traducoes pede a traducao de cada artigo "do meu jeito" (decisao
    161), so nas materias de lei, pelo perfil do config/linguagem.yml.
    """
    def _data(texto: str | None, nome: str) -> date | None:
        if not texto:
            return None
        try:
            return date.fromisoformat(texto)
        except ValueError:
            console.print(f"[red]{nome} inválida: {texto!r}.[/] Use AAAA-MM-DD.")
            raise typer.Exit(code=1)

    if importar is not None:
        _importar_resposta_da_ia(importar)
        return
    if verificar_resumos:
        problemas = servico.fichas.verificar_resumos()
        escritas_ = servico.fichas.carregar()
        com = sum(1 for e in escritas_ if e.resumo)
        traduzidas = sum(1 for e in escritas_ if e.traducao)
        if not problemas:
            console.print(f"[green]{com} resumo(s) e {traduzidas} tradução(ões) conferido(s) "
                          f"contra o acervo de hoje:[/] nenhum problema.")
            return
        # A ficha que nenhuma faixa usa nao aparece no estudo (na copia da PMSC,
        # as da PP): o problema dela e listado a parte e nao derruba o comando
        # (decisao PMSC-21).
        do_plano = servico.fichas.temas_do_cronograma(escritas_)
        no_estudo = [(t, p) for t, p in problemas if t in do_plano]
        fora = [(t, p) for t, p in problemas if t not in do_plano]
        if no_estudo:
            console.print(f"[red]{len(no_estudo)} problema(s) em fichas do cronograma[/] "
                          f"(de {com} resumos):")
            for tema_, problema in no_estudo:
                console.print(f"  {escape(tema_)}: {escape(problema)}")
        else:
            console.print(f"[green]As fichas do cronograma estão sem problema[/] "
                          f"({len(do_plano)} tema(s), contra o acervo de hoje).")
        if fora:
            console.print(f"[yellow]{len(fora)} problema(s) em {len({t for t, _ in fora})} "
                          f"ficha(s) que nenhuma faixa do cronograma usa[/] (não aparecem "
                          f"no estudo):")
            for tema_, problema in fora:
                console.print(f"  {escape(tema_)}: {escape(problema)}")
        if no_estudo:
            raise typer.Exit(code=1)
        return
    if conferir_resumo:
        try:
            escrita = servico.fichas.conferir_resumo(conferir_resumo)
        except LookupError as erro:
            console.print(f"[red]{escape(str(erro))}[/]")
            raise typer.Exit(code=1)
        console.print(f"[green]Resumo conferido:[/] {escape(escrita.tema)} "
                      f"({escrita.resumo['conferido_em']}). Continua marcado como escrito "
                      f"por IA, com a procedência dele.")
        return
    if pedido and explicacoes:
        lote = (servico.manual.pedido_de_explicacoes_dos_resumos() if dos_resumos
                else servico.manual.pedido_de_explicacoes_dos_temas(_data(desde, "Data")))
        if not lote["pedidos"]:
            console.print("[yellow]Nada a pedir:[/] toda questão real dos temas já tem "
                          "explicação.")
            return
        destino = servico.manual.salvar_pedido(lote)
        console.print(f"[green]{len(lote['pedidos'])} pedido(s) de explicação[/] em {destino}")
        console.print(f"[dim]Lote {lote['lote']}. Responda pelo Claude Code e rode "
                      f"{escape(fichas_puras.RADAR_NO_WINDOWS)} fichas --importar "
                      f"data/resposta_ia.json[/]", soft_wrap=True)
        return
    if pedido and traducoes:
        lote = servico.manual.pedido_de_traducoes(tema, materia, refazer)
        if not lote["pedidos"]:
            console.print("[yellow]Nada a pedir:[/] as fichas de lei escolhidas já têm "
                          "tradução (use --refazer para pedir de novo a não conferida).")
            return
        destino = servico.manual.salvar_pedido(lote)
        console.print(f"[green]{len(lote['pedidos'])} pedido(s) de tradução[/] em {destino}")
        for p in lote["pedidos"]:
            console.print(f"  {p['id']}: {escape(p['materia'])} · {escape(p['tema'])}")
        console.print(f"[dim]Lote {lote['lote']}. Responda pelo Claude Code e rode "
                      f"{escape(fichas_puras.RADAR_NO_WINDOWS)} fichas --importar "
                      f"data/resposta_ia.json[/]", soft_wrap=True)
        return
    if pedido and resumos:
        lote = servico.manual.pedido_de_resumos(ids or None, _data(desde, "Data"), refazer)
        if not lote["pedidos"]:
            console.print("[yellow]Nada a pedir:[/] os temas escolhidos já têm resumo.")
            return
        destino = servico.manual.salvar_pedido(lote)
        console.print(f"[green]{len(lote['pedidos'])} pedido(s) de resumo[/] em {destino}")
        for p in lote["pedidos"]:
            console.print(f"  {p['id']}: {escape(p['materia'])} · {escape(p['tema'])}")
        console.print(f"[dim]Lote {lote['lote']}. Responda pelo Claude Code e rode "
                      f"{escape(fichas_puras.RADAR_NO_WINDOWS)} fichas --importar "
                      f"data/resposta_ia.json[/]", soft_wrap=True)
        return
    if conferir:
        try:
            escrita = servico.fichas.conferir(conferir)
        except LookupError as erro:
            console.print(f"[red]{escape(str(erro))}[/]")
            raise typer.Exit(code=1)
        console.print(f"[green]Conferida:[/] {escape(escrita.tema)} "
                      f"({escrita.conferida_em}). O texto continua marcado como "
                      f"escrito por IA, com a procedência dele.")
        return
    if pedido:
        lote = servico.manual.pedido_de_fichas(materia, _data(desde, "Data"), refazer)
        if not lote["pedidos"]:
            console.print("[yellow]Nada a pedir:[/] todo tema do cronograma "
                          "dali em diante já tem ficha.")
            return
        destino = servico.manual.salvar_pedido(lote)
        console.print(f"[green]{len(lote['pedidos'])} pedido(s) de ficha[/] em {destino}")
        for p in lote["pedidos"]:
            console.print(f"  {p['id']}: {escape(p['materia'])} · {escape(p['tema'])}")
        console.print(f"[dim]Lote {lote['lote']}. Responda pelo Claude Code e rode "
                      f"radar fichas --importar data/resposta_ia.json[/]")
        return
    if tema:
        ficha = servico.fichas.ficha(tema, _data(data, "Data") or
                                     servico.cronograma.hoje_local())
        if ficha is None:
            console.print(f"[red]Não há ficha para {tema!r}.[/] Veja os temas com "
                          f"[bold]radar fichas[/].")
            raise typer.Exit(code=1)
        _mostrar_ficha(ficha)
        return

    linhas = servico.fichas.lista(_data(desde, "Data"))
    if not linhas:
        console.print("Nenhum tema de estudo no cronograma dali em diante.")
        return
    com = sum(1 for l in linhas if l.tem_ficha)
    console.print(f"[bold]{len(linhas)} tema(s) do cronograma[/], {com} com ficha:")
    for linha in linhas:
        proxima = linha.tema.proxima(_data(desde, "Data") or servico.cronograma.hoje_local())
        quando_ = proxima.strftime("%d/%m") if proxima else "--/--"
        if linha.tem_ficha:
            p = linha.prioridade
            conferida = "conferida" if linha.escrita.conferida_em else "não conferida"
            console.print(
                f"  {quando_}  {escape(linha.tema.materia)} · {escape(linha.tema.tema)}"
                f"  [dim]{linha.escrita.id}[/]\n"
                f"         prioridade {fichas_puras.regra_de_prioridade.numero(p.valor, 2)} "
                f"({p.posicao}º de {p.de}) · alvo {linha.alvo.amostra} · "
                f"{escape(linha.complementar.frase)} · 🟣 {conferida}")
        else:
            console.print(f"  {quando_}  {escape(linha.tema.materia)} · "
                          f"{escape(linha.tema.tema)}  [yellow]sem ficha[/]")
    if com < len(linhas):
        console.print("[dim]Para pedir as que faltam: radar fichas --pedido[/]")


def _selo(origem: str) -> str:
    return SELOS[origem].emoji


def _mostrar_simulado_da_semana(sds) -> None:
    """O Simulado da semana (decisao 170; na PMSC, a PMSC-25), recuado embaixo
    da faixa: quantas de cada tema e de onde saem, tudo no radar."""
    partes = f"{sds.da_parte_da_semana} dos temas de {sds.inicio_da_semana:%d/%m} a {sds.fim_da_semana:%d/%m}"
    if sds.anteriores:
        partes += f" e {sds.anteriores} de semanas anteriores"
    geradas = f" + {sds.geradas} geradas onde não há real" if sds.geradas else ""
    faltam = f", faltam {sds.faltam}" if sds.faltam else ""
    console.print(f"     {_selo('automatico')} {escape(partes)}: [bold]{sds.do_radar} reais[/]"
                  f"{geradas}{faltam}. Treina, não mede.")
    if sds.a_rever:
        console.print(f"     {sds.a_rever} são questões que você errou ou marcou no chute: vêm primeiro.")
    for titulo, temas in (("Da semana", sds.da_semana), ("De semanas anteriores", sds.de_antes)):
        if not temas:
            continue
        console.print(f"     [dim]{titulo}:[/]")
        for t in temas:
            onde = []
            if t.fepese:
                onde.append(f"{t.fepese} {alvos.banca_na_tela()}")
            if t.outras:
                onde.append(f"{t.outras} de outras bancas")
            if t.geradas:
                onde.append(f"{t.geradas} geradas")
            if t.faltam:
                onde.append(f"faltam {t.faltam}")
            estudado = f", {t.estudado_em:%d/%m}" if t.estudado_em else ""
            console.print(f"       {t.pedidas} · {escape(t.tema)} [dim]({escape(t.materia)}{estudado})[/]: "
                          f"{escape(' · '.join(onde))}", soft_wrap=True)
    for r in sds.rodadas:
        nome = f"Simulado IA {r.vez}" if r.de_ia else f"Simulado {r.vez}"
        estado = "feito" if r.terminada else f"{r.respondidas} de {r.total}"
        console.print(f"     {nome} ({estado}): /simulado/{r.id}")
    if sds.liberado:
        console.print('     [dim]Na tela Hoje: "GERAR SIMULADO" e "GERAR SIMULADO IA".[/]')
    else:
        console.print(f"     [dim]Os botões aparecem na sexta, {sds.fim_da_semana:%d/%m}.[/]")


def _mostrar_geradas_da_faixa(gf) -> None:
    """O que a faixa de treino diz das geradas (R6), recuado embaixo dela.
    Os comandos saem inteiros, numa linha so: sao para copiar e colar."""
    onde = ("sem nó na árvore" if gf.sem_no
            else "; ".join(n.no for n in gf.nos))
    console.print(f"     [dim]Você estudou: {escape(gf.tema)}; na árvore: {escape(onde)}[/]")
    qconcursos = gf.filtro or f'procure pelo nome do tema: "{gf.tema}"'
    console.print(f"     [dim]1º No Qconcursos (as que medem): {escape(qconcursos)}[/]")
    if gf.sem_no:
        console.print("     [dim]2º Não há como gerar questão deste tema: a árvore não tem "
                      "nó para ele.[/]")
        return
    # O treino de IA do tema pela 1a vez em cada gerada (decisao 152), na
    # mesma frase da faixa da tela.
    treino = servico.metricas.treino_ia_dos_nos(n.no for n in gf.nos)
    if not treino.vazio:
        console.print(f"     [dim]{_selo('ia')} {escape(treino.frase_da_faixa())}.[/]",
                      soft_wrap=True)
    for n in gf.nos:
        if n.geradas:
            console.print(f"     [dim]2º {n.geradas} questões geradas de {escape(n.nome)}: "
                          f"Gerar questões > treinar (só treinam; acerto à parte)[/]")
        else:
            console.print(f"     [dim]2º Não há questão gerada de {escape(n.nome)} ainda.[/]")
    if gf.precisa_gerar:
        for comando in gf.passos[:-2]:
            console.print(f"     1) {escape(comando)}", soft_wrap=True)
        console.print(f'     2) no Claude Code do VS Code: "{fichas_puras.PASSO_NO_CLAUDE_CODE}"',
                      soft_wrap=True)
        console.print(f"     3) {escape(fichas_puras.COMANDO_DE_IMPORTAR)}", soft_wrap=True)
        console.print(f"     [dim]{fichas_puras.TROQUE_O_NIVEL}[/]")
        console.print(f"     [dim]{fichas_puras.AVISO_DO_PEDIDO}[/]")


def _mostrar_ficha(f) -> None:
    """A ficha no terminal, na ordem da secao 11, cada parte com o selo."""
    def titulo(texto: str) -> None:
        console.print(f"\n[bold cyan]{texto}[/]")

    def item(origem: str, texto: str, recuo: int = 2) -> None:
        console.print(" " * recuo + f"{_selo(origem)} {escape(texto)}")

    console.print(f"[bold]📋 Ficha de estudo — {escape(f.tema)}[/]")
    console.print(escape(" → ".join(f.caminho_exibido)))
    estado = (f"conferida por você em {f.escrita.conferida_em}" if f.conferida
              else f"ainda não conferida por você (radar fichas --conferir {f.id})")
    console.print(f"[dim]{_selo('ia')} texto escrito por {escape(f.procedencia)} · "
                  f"{estado}[/]")

    # R1: caiu ou nao caiu, prova a prova - a mesma conta da tela.
    titulo("Caiu ou não caiu")
    caiu = f.caiu
    item("acervo", f"{alvos.nome_na_tela()} ({alvos.provas_na_tela()}): {caiu.frase}")
    if not caiu.sem_contagem:
        console.print(f"     prova a prova: {caiu.por_prova}")
    for nota in caiu.notas:
        console.print(f"     {escape(nota)}")
    complementar = ("o tema não tem nó: não contado" if f.sem_no
                    else f.linha_complementar.frase.replace(f"Acervo complementar {alvos.banca_na_tela()}: ", ""))
    item("acervo", f"Outras provas {alvos.banca_na_tela()} (complementar aceito): {complementar}")

    titulo("Por que agora")
    for motivo in f.por_que_agora:
        item(motivo.origem, motivo.texto)

    titulo("Fonte principal")
    if f.fonte is None:
        console.print("  Sem fonte oficial cadastrada no config/leis.yml para este assunto.")
    else:
        item(f.fonte.origem, f.fonte.texto + (f" — {f.fonte.link}" if f.fonte.link else ""))
        if f.fonte.nota:
            console.print(f"     [dark_orange]⚠ {escape(f.fonte.nota)}[/]")

    titulo("O que ler exatamente")
    item("ia", f.ler_exatamente.texto)
    if f.artigos_chave:
        item("plano", "Artigos-chave do dia (seleção do plano, não é incidência):")
        for artigo in f.artigos_chave:
            console.print(f"     • [bold]{escape(artigo.artigos)}[/] — {escape(artigo.porque)}")

    for nome, campo in (("Como pesquisar", "como_pesquisar"),
                        ("Você precisa entender", "entender"),
                        ("Você precisa memorizar", "memorizar")):
        titulo(f"{nome} {_selo('ia')}")
        valores = getattr(f, campo)
        for valor in valores:
            console.print(f"  • {escape(valor)}")
        if not valores:
            console.print(f"  {f.vazio(campo)}")

    titulo("Pegadinhas")
    if f.pegadinhas_do_acervo:
        item("acervo", "No acervo (cada uma de uma questão real):")
        for q in f.pegadinhas_do_acervo:
            marca = "conferida" if q.conferida else "classificação não conferida"
            console.print(f"     • {q.codigo} ({q.onde}, {marca}): {escape(q.pegadinha)}")
    else:
        item("acervo", f.vazio("pegadinhas_do_acervo"))
    if f.pegadinhas_escritas:
        item("ia", "Confusões comuns neste conteúdo (texto de IA, não é padrão do acervo):")
        for texto in f.pegadinhas_escritas:
            console.print(f"     • {escape(texto)}")

    titulo(f"Como {alvos.banca_com_artigo()} cobrou (acervo analisado)")
    if f.sem_no:
        item("acervo", "Este tema não tem nó na árvore: nada do acervo é contado nele. "
             + f.vazio("padroes_do_alvo"))
    else:
        linha = f.linha_do_alvo
        item("acervo", f"{alvos.nome_na_tela()}: {linha.amostra} — {linha.rotulo}")
        padroes = f.padroes_do_alvo
        if not padroes.suficiente:
            console.print(f"     {padroes.frase}")
        else:
            console.print(f"     {escape(padroes.amostra)}")
            if padroes.tipos:
                console.print("     tipo de questão: " + escape(", ".join(
                    f"{t} ({n})" for t, n in padroes.tipos)))
            if padroes.comandos:
                console.print("     forma de perguntar: " + escape(", ".join(
                    f"{c.nome} ({c.quantas})" for c in padroes.comandos)))
            if padroes.gabarito:
                console.print("     gabarito: " + escape(" · ".join(
                    f"{letra}: {n}" for letra, n, _pct in padroes.gabarito)))
            if padroes.termos:
                console.print("     termos frequentes: " + escape(", ".join(
                    t.palavra for t in padroes.termos)))
        item("acervo", f"{f.linha_complementar.frase} (linha separada, nunca somada à do alvo)")
        complementares = f.padroes_complementares
        item("acervo", f"Padrões no acervo complementar {alvos.banca_na_tela()}: {complementares.amostra}")
        if not complementares.suficiente:
            console.print(f"     {complementares.frase}")
        else:
            if complementares.comandos:
                console.print("     forma de perguntar: " + escape(", ".join(
                    f"{c.nome} ({c.quantas})" for c in complementares.comandos)))
            if complementares.gabarito:
                console.print("     gabarito: " + escape(" · ".join(
                    f"{letra}: {n}" for letra, n, _pct in complementares.gabarito)))
            if complementares.termos:
                console.print("     termos frequentes: " + escape(", ".join(
                    t.palavra for t in complementares.termos)))
            if complementares.tipos:
                console.print("     tipo de questão: " + escape(", ".join(
                    f"{t} ({n})" for t, n in complementares.tipos)))
            console.print(f"     {escape(complementares.nota)}")

    titulo("Questões reais relacionadas")
    if f.questoes_reais:
        for q in f.questoes_reais:
            item("acervo", f"{q.codigo} · {q.onde} · gabarito {(q.resposta or '?').upper()} · {q.no}")
    else:
        item("acervo", f.vazio("questoes_reais"))
    for q in f.exemplos:
        if q.como == "pendente":
            item("oficial", f"{q.codigo} · {alvos.nome_na_tela()} · gabarito "
                 f"{(q.resposta or '?').upper()} · classificação pendente "
                 f"(o artigo gravado é do tema)")
        elif q.como == "artigo":
            item("oficial", f"{q.codigo} · {alvos.nome_na_tela()} · gabarito "
                 f"{(q.resposta or '?').upper()} · pelo artigo gravado na classificação")

    titulo("Quantas questões fazer")
    if f.meta_de_questoes:
        for p in f.meta_de_questoes:
            consulta = ", com consulta (fora da meta)" if p.consulta else ", sem consulta"
            filtro = f" — filtro: {p.filtro}" if p.filtro else ""
            item("plano", f"{p.data:%d/%m} · {p.rotulo}: {p.questoes} questões{consulta}{filtro}")
    else:
        item("plano", "O cronograma não tem faixa de questões deste tema.")
    alvo = sum(1 for q in f.questoes_reais if q.evidencia == "alvo")
    if f.questoes_reais:
        item("acervo", f"No radar: {len(f.questoes_reais)} questão(ões) real(is) "
             f"deste conteúdo ({alvo} do alvo, {len(f.questoes_reais) - alvo} do "
             f"complementar): comece por elas.")
    item("ia", f"Geradas por IA neste conteúdo: {len(f.geradas)} (não são questões "
         f"oficiais da FEPESE).")
    # O treino de IA do tema, pela 1a vez em cada gerada (decisao 152).
    for linha in servico.metricas.treino_ia_dos_nos(f.nos).linhas_da_ficha():
        console.print(f"     {escape(linha)}", soft_wrap=True)
    for no in f.nos:
        console.print(f"     {escape(fichas_puras.comando_de_gerar(no))}", soft_wrap=True)
    if f.nos:
        console.print(f"     [dim]{fichas_puras.TROQUE_O_NIVEL}[/]")

    titulo("Erros para revisar depois")
    r = f.refazer
    item("automatico", f"Erradas no radar (a última resposta): {len(r.do_radar)} · "
         f"no caderno de erros, para rever: {len(r.do_caderno)} (nunca somadas)")
    for erro in r.do_caderno:
        console.print(f"     • {escape(erro.regra)}")

    titulo("Quando revisar")
    for motivo in f.quando_revisar:
        item(motivo.origem, motivo.texto)

    titulo("Meu desempenho neste conteúdo")
    if f.estado is None:
        item("automatico", f"Ainda sem resposta neste conteúdo · {f.situacao}")
    else:
        texto = f"{f.desempenho.divisao()} · {f.estado.nome} · {f.estado.amostra}"
        item("automatico", f"{texto} · {f.situacao}")


@app.command()
def desempenho(
    materia: str = typer.Option(None, help="Só uma matéria, pelo nome do no"),
    desde_o_inicio: bool = typer.Option(
        False, "--desde-o-inicio",
        help="Tudo, e não só o ciclo em andamento (o padrão)"),
    revisar: bool = typer.Option(
        False, "--revisar", help="Só o que voltou para revisão hoje"),
) -> None:
    """O meu desempenho por no da arvore, com o estado e a amostra de cada um.

    Duas origens, NUNCA somadas num numero so: "radar" e questao real
    respondida aqui dentro, pela ultima resposta de cada; "anotado" e o que eu
    digitei das faixas e dos extras do Qconcursos. So o respondido sem consulta
    conta para o estado. Questao escrita por IA nao entra em nada disto.
    """
    from radar import amostra as regua
    from radar.servico import desempenho_por_conteudo as por_conteudo

    recorte = por_conteudo.SEMPRE if desde_o_inicio else por_conteudo.CICLO
    rotulo = "desde o início" if desde_o_inicio else "o ciclo em andamento"

    if revisar:
        fila = servico.estudo.para_revisar(recorte=recorte)
        if not fila:
            console.print("[green]Nada vencido.[/] Conteúdo que eu nunca "
                          "estudei não entra: revisar o que eu não vi não é "
                          "revisão.")
            return
        tabela = Table(title=f"Para revisar hoje ({len(fila)})", title_justify="left")
        for coluna in ("Conteudo", "Por que", "Atraso", "A refazer"):
            tabela.add_column(coluna)
        for r in fila:
            refazer = []
            if r.erradas:
                refazer.append(f"{len(r.erradas)} errada(s) no radar")
            if r.erros_do_caderno:
                refazer.append(f"{len(r.erros_do_caderno)} no caderno")
            tabela.add_row(escape(r.caminho), escape(r.porque),
                           f"{r.atraso} dia(s)" if r.atraso else "-",
                           escape(" · ".join(refazer)) or "-")
        console.print(tabela)
        return

    linhas = por_conteudo.tela(recorte, materia)
    if not linhas:
        console.print(f"[yellow]Nada respondido em {rotulo}[/], ou o que eu "
                      f"respondi não está classificado em conteúdo nenhum.")
        raise typer.Exit(code=1)

    minimos = regua.carregar()
    tabela = Table(title=f"Meu desempenho — {rotulo}", title_justify="left")
    for coluna in ("Conteudo", "Estado", "Acerto", "Radar x anotado", "Amostra"):
        tabela.add_column(coluna)
    for linha in linhas:
        recuo = "  " * linha.profundidade
        taxa = (f"{linha.estado.porcentagem}%"
                if linha.estado.porcentagem is not None else "-")
        tabela.add_row(escape(recuo + linha.nome), escape(linha.estado.nome),
                       taxa, escape(linha.divisao), escape(linha.estado.amostra))
    console.print(tabela)
    console.print(
        f"[dim]Mínimos do config/amostra.yml: {minimos.do_nivel('materia')} na "
        f"matéria, {minimos.do_nivel('assunto')} no assunto, "
        f"{minimos.do_nivel('subassunto')} no subassunto ou elemento. Abaixo do "
        f"mínimo o número aparece e não entra em ordenação nem em projeção.[/]")

    refazer = servico.estudo.refazer()
    console.print(f"[dim]A refazer: {len(refazer.do_radar)} errada(s) no radar · "
                  f"{len(refazer.do_caderno)} no caderno de erros (as duas listas "
                  f"nunca se somam).[/]")


@app.command()
def incidencia(
    materia: str = typer.Option(None, help="Só uma matéria, pelo nome do no"),
    padroes: bool = typer.Option(
        False, "--padroes", help="Mostra os padrões de cobrança de cada no"),
) -> None:
    """O mapa de incidencia do concurso-alvo, por no da arvore, com a amostra.

    So o alvo (2013 e 2019): o complementar nunca entra nesta conta. Anuladas
    e pendentes ficam fora da contagem e aparecem a parte, com o numero.
    """
    from radar import incidencia as regra

    mapas = servico.incidencia.mapa(materia)
    if not mapas:
        console.print("[yellow]Nada no mapa[/] (a árvore está vazia ou a matéria não existe).")
        raise typer.Exit(code=1)
    minimos = regra.carregar_minimos()
    # A linha do acervo complementar anda ao lado da do alvo, e nunca somada
    # a ela (secao 4 do pedido).
    do_complementar = servico.incidencia.ocorrencias_complementares()
    complementares = servico.incidencia.linhas_complementares(do_complementar)
    # Os padroes do complementar: so das provas com gabarito definitivo, e a
    # parte dos do alvo (decisao 78).
    dos_padroes = (servico.incidencia.ocorrencias_dos_padroes(do_complementar)
                   if padroes else [])
    juntos = servico.incidencia.associacoes(mapas) if padroes else {}
    for m in mapas:
        tabela = Table(title=f"{m.materia} — {m.topo.amostra} · {m.topo.rotulo}",
                       title_justify="left")
        for coluna in ("Conteúdo", alvos.nome_na_tela(), "O que aconteceu",
                       f"Complementar {alvos.banca_na_tela()}", "Anos", "Tipo"):
            tabela.add_column(coluna)
        for linha in m.linhas[1:]:
            recuo = "  " * (linha.profundidade - 1)
            tipos = ", ".join(f"{t} ({n})" for t, n in linha.tipos[:2])
            do_acervo = complementares.get(linha.caminho)
            tabela.add_row(escape(recuo + linha.nome), linha.amostra, linha.rotulo,
                           do_acervo.amostra if do_acervo and do_acervo.questoes else "—",
                           ", ".join(map(str, linha.anos)) or "—", escape(tipos) or "—")
        console.print(tabela)
        topo = complementares.get(m.topo.caminho)
        console.print(f"   {alvos.nome_na_tela()}: {m.topo.amostra} · "
                      f"{topo.frase if topo else 'Acervo complementar ' + alvos.banca_na_tela() + ': nada no acervo'}"
                      " (as duas nunca se somam)")
        console.print(f"   fora da conta: {m.anuladas} anulada(s) · {m.pendentes} pendente(s)"
                      f" · provas da matéria: {m.provas}")
        if padroes:
            abaixo = 0
            for linha in m.linhas:
                p = regra.padroes(linha, minimos)
                if not p.suficiente:
                    abaixo += 1
                    continue
                console.print(f"   [bold]{escape(linha.nome)}[/]: {p.amostra}")
                if p.comandos:
                    console.print("     comando: " + ", ".join(
                        f"{c.nome} ({c.quantas})" for c in p.comandos))
                if p.tipos:
                    console.print("     tipo: " + ", ".join(f"{t} ({n})" for t, n in p.tipos))
                if p.termos:
                    console.print("     termos: " + ", ".join(t.palavra for t in p.termos))
            if abaixo:
                console.print(f"   {abaixo} nó(s) abaixo do mínimo ({minimos.questoes} questões "
                              f"em {minimos.provas} provas): {regra.FRASE_SEM_EVIDENCIA}")
            abaixo = 0
            for linha in m.linhas:
                p = regra.padroes_complementares(linha.caminho, dos_padroes, minimos)
                if not p.suficiente:
                    abaixo += 1
                    continue
                console.print(f"   [bold]{escape(linha.nome)}[/] (complementar): "
                              f"{escape(p.amostra)}")
                if p.comandos:
                    console.print("     comando: " + escape(", ".join(
                        f"{c.nome} ({c.quantas})" for c in p.comandos)))
                if p.gabarito:
                    console.print("     gabarito: " + escape(" · ".join(
                        f"{letra}: {n}" for letra, n, _pct in p.gabarito)))
                if p.termos:
                    console.print("     termos: " + escape(", ".join(t.palavra for t in p.termos)))
                if p.tipos:
                    console.print("     tipo: " + escape(", ".join(f"{t} ({n})" for t, n in p.tipos)))
                console.print(f"     [dim]{escape(p.nota)}[/]")
            if abaixo:
                console.print(f"   complementar: {abaixo} nó(s) abaixo do mínimo: "
                              f"{regra.FRASE_SEM_EVIDENCIA}")
            # §14, item 7: os conceitos que caem juntos (decisao 86).
            for a in juntos.get(m.materia) or []:
                console.print(f"   junto: {escape(a.nome_principal)} + "
                              f"{escape(a.nome_associado)}: {len(a.questoes)} "
                              f"({escape(', '.join(a.questoes))}) "
                              f"[dim]- classificação do Claude Code, por conferir[/]")
        console.print()


@app.command()
def complementar(
    caminho: str = typer.Option(None, help="Onde gravar (padrão: docs/complementar.md)"),
    aplicar: bool = typer.Option(
        False, "--aplicar",
        help="Grava quais provas entram em data/acervo_complementar.json"),
) -> None:
    """Levanta o acervo complementar FEPESE: o que ha, e o que esta pronto.

    Sem --aplicar, so LE o banco e o manifesto e escreve o relatorio: nenhuma
    prova entra em estatistica. Com --aplicar, grava a lista das que entram -
    as que tem materia do edital de 2019 e passam na validacao minima. O
    complementar nunca se soma a incidencia do alvo.
    """
    from radar import complementar as regra

    destino = Path(caminho) if caminho else servico.complementar.caminho_do_relatorio()
    levantado = servico.complementar.escrever(destino)
    por_materia, validadas, cadernos = levantado
    if not cadernos:
        console.print("[yellow]Nenhuma prova complementar no banco.[/] Rode "
                      "`radar extrair` ou confira a evidência das provas.")
        raise typer.Exit(code=1)

    tabela = Table(title="Acervo complementar FEPESE, por matéria do meu edital",
                   title_justify="left")
    for coluna in ("Matéria", "Pelo nome", "Provas", "Por termo (indício)", "Provas"):
        tabela.add_column(coluna)
    for m in por_materia:
        tabela.add_row(escape(m.materia), str(m.pelo_nome), str(m.provas_pelo_nome),
                       str(m.por_termo), str(m.provas_por_termo))
    console.print(tabela)

    validadas_de_vez = sum(1 for v in validadas.values() if v.entra_nos_padroes)
    so_classificar = sum(1 for v in validadas.values()
                         if v.pode_classificar and not v.entra_nos_padroes)
    recusadas = sum(1 for v in validadas.values() if not v.pode_classificar)
    console.print(
        f"{len(cadernos)} prova(s) complementar(es): [green]{validadas_de_vez} "
        f"validada(s)[/] (extração inteira e gabarito {regra.DEFINITIVO}), "
        f"[yellow]{so_classificar} só para classificar[/] (gabarito provisório "
        f"ou ausente: fora dos padrões de cobrança), "
        f"[red]{recusadas} recusada(s)[/]."
    )
    console.print("A incidência do alvo NÃO muda com nada disto: as duas "
                  "evidências nunca se somam.")
    console.print(f"Relatório em {destino}")

    if not aplicar:
        decididas = servico.complementar.decidir_todas(levantado=levantado)
        entram = sum(1 for r in decididas if r.aceita)
        console.print(f"[dim]Pela regra do edital de 2019, {entram} prova(s) "
                      f"entrariam. Nada foi gravado: rode com --aplicar.[/]")
        return

    registros, mudanca = servico.complementar.aplicar(levantado=levantado)
    aceitas = [r for r in registros if r.aceita]
    nos_padroes = sum(1 for r in registros if r.entra_nos_padroes)
    console.print(f"[green]{len(aceitas)} prova(s) no acervo complementar[/] "
                  f"({nos_padroes} também nos padrões de cobrança), "
                  f"{len(registros) - len(aceitas)} fora, cada uma com o motivo. "
                  f"Gravado em {servico.complementar.caminho_do_registro()}")
    if mudanca["entraram"]:
        console.print(f"  entraram agora: {len(mudanca['entraram'])}")
    if mudanca["sairam"]:
        console.print(f"  [yellow]saíram: {len(mudanca['sairam'])}[/]")


@app.command("questoes-do-qconcursos")
def questoes_do_qconcursos(
    banco: str = typer.Option(
        None, help="O banco do script (padrão: vltool/questoes/questoes.db)"),
    aplicar: bool = typer.Option(
        False, "--aplicar", help="Grava no radar as questões que entram"),
    classificar: bool = typer.Option(
        False, "--classificar",
        help="Classifica as que entram pelo pmsc/config/qconcursos_nos.yml"),
) -> None:
    """Le as questoes que o script do Gabriel tirou do Qconcursos (PMSC-26).

    O radar nunca consulta o site: so le o banco que o script deixou. Sem
    --aplicar, mostra a triagem e nao grava nada. Entra a questao com o
    gabarito do proprio site e a com o gabarito que o Claude Code buscou
    (data/gabaritos_buscados.json, PMSC-27: "verificar a questao" ate voce
    conferir); a da AOCP vai para o acervo (complementar, fora da conta de
    quanto cai), o resto para outras bancas.
    Com --classificar, o no de cada uma sai do assunto do site de onde ela
    veio (o mapa), e grava data/classificacoes.json.
    """
    from collections import Counter

    qc = servico.questoes_do_qconcursos
    try:
        triagem = qc.importar(Path(banco) if banco else None, aplicar=aplicar)
    except (FileNotFoundError, ValueError) as erro:
        console.print(f"[red]{escape(str(erro))}[/]")
        raise typer.Exit(code=1)
    if classificar:
        contagem = qc.classificar_pelo_link(triagem.entram, qc.carregar_mapa())
        servico.classificacoes.exportar()
        console.print("[green]Classificadas pelo link da faixa:[/] "
                      + ", ".join(f"{n} {o}" for o, n in contagem.most_common()))
        return

    da_aocp = sum(1 for q in triagem.entram if qc.banca_do_radar(q.banca) == "Instituto AOCP")
    console.print(f"[bold]{len(triagem.entram)}[/] questão(ões) entram: {da_aocp} da AOCP "
                  f"(acervo) e {len(triagem.entram) - da_aocp} de outras bancas.")
    buscadas = [q.buscado for q in triagem.entram if q.buscado]
    if buscadas:
        a_conferir = [b for b in buscadas if not b.conferido_em]
        sem_link = sum(1 for b in a_conferir if not b.link)
        console.print(f"   {len(buscadas)} com o gabarito buscado pelo Claude Code: "
                      f"{len(a_conferir)} a conferir (\"verificar a questão\"), "
                      f"{sem_link} delas sem a página do gabarito (só treinam).")
    for materia, quantas in Counter(q.materia for q in triagem.entram).most_common():
        console.print(f"   {quantas:5}  {escape(materia)}")
    console.print(f"[bold]{len(triagem.fora)}[/] ficam fora:")
    for motivo, quantas in triagem.motivos().most_common():
        console.print(f"   {quantas:5}  {escape(motivo)}")
    if not aplicar:
        console.print("[dim]Nada foi gravado: rode com --aplicar.[/]")
        return
    console.print("[green]Gravadas no radar.[/] Sem classificação elas ainda não "
                  "aparecem no treino: o nó vem do link da faixa (PMSC-26).")


@app.command()
def migrar(
    desfazer: bool = typer.Option(
        False, "--desfazer",
        help="Devolve o banco à cópia da última migração (data/copias/)",
    ),
) -> None:
    """Leva o banco à estrutura atual, com cópia antes e "antes x depois".

    Qualquer comando do radar já migra sozinho na primeira vez; este mostra a
    conta. Rodar de novo num banco migrado não faz nada.
    """
    from radar import migracoes
    from radar.db import get_engine

    if desfazer:
        try:
            copia = migracoes.desfazer()
        except FileNotFoundError as erro:
            console.print(f"[red]{erro}[/]")
            raise typer.Exit(code=1)
        console.print(f"[green]Banco devolvido à cópia de {copia}[/] (versão "
                      f"{migracoes.versao(get_engine())}). Para ficar nela, volte "
                      f"também o código: o próximo comando do radar novo migra de novo.")
        return

    # Sem passar pelo `criar_tabelas`, que migraria em silêncio antes da conta.
    relatorio = migracoes.migrar(get_engine())
    if not relatorio.mudou:
        console.print(f"[green]Banco já está na versão {relatorio.para}.[/] Nada a migrar.")
        return
    tabela = Table(title=f"Migração da versão {relatorio.de} para a {relatorio.para}")
    for coluna in ("Tabela", "Antes", "Depois"):
        tabela.add_column(coluna)
    for nome in sorted(set(relatorio.antes) | set(relatorio.depois)):
        tabela.add_row(nome, str(relatorio.antes.get(nome, "—")),
                       str(relatorio.depois.get(nome, "—")))
    console.print(tabela)
    console.print(f"Nenhuma linha perdida. Cópia de antes em {relatorio.copia}")


@app.command()
def conteudos(
    pendentes: bool = typer.Option(
        False, "--pendentes", help="Lista as questões sem classificação, por prova"),
    semear: bool = typer.Option(
        False, "--semear", help="Põe na árvore o que o edital tem e ela ainda não"),
    edital: str = typer.Option(
        None, "--edital",
        help="Com --semear: o PDF do edital do Cebraspe (lê o item dos objetos de avaliação)"),
    juntar: str = typer.Option(
        None, "--juntar",
        help="Caminho do nó duplicado, que some (com --em). Grava, com cópia antes"),
    em: str = typer.Option(None, "--em", help="Com --juntar: o caminho do nó que fica"),
) -> None:
    """A árvore de conteúdos: matéria > assunto > subassunto > elemento.

    --juntar DUPLICADO --em MANTIDO leva o no duplicado, o que esta abaixo
    dele, as classificacoes, as geradas, os erros, os extras e as fichas para
    o no mantido (o mesmo conceito em dois nos). Copia o banco antes.
    """
    from rich.tree import Tree

    from radar import conteudos as arvore_de_conteudos
    from radar import foco

    if juntar or em:
        if not (juntar and em):
            console.print("[red]--juntar e --em andam juntos.[/]")
            raise typer.Exit(code=1)
        from radar import acervo, migracoes

        copia = migracoes.copiar_banco("juntar-nos")
        try:
            feito = servico.conteudos.juntar(juntar, em)
        except arvore_de_conteudos.ConteudoInvalido as erro:
            console.print(f"[red]{escape(str(erro))}[/]")
            raise typer.Exit(code=1) from erro
        servico.conteudos.exportar()
        servico.classificacoes.exportar()
        acervo.exportar_geradas()
        acervo.exportar_erros()
        acervo.exportar_extras()
        fichas_mudadas = servico.fichas.levar_no(juntar, em)
        console.print(f"[green]Juntado[/] em {escape(em)}")
        console.print(
            f"   {len(feito.nos_apagados)} nó(s) que saíram, {len(feito.nos_movidos)} "
            f"movido(s); {feito.classificacoes_movidas} classificação(ões) levada(s) e "
            f"{feito.classificacoes_juntadas} juntada(s) com a que já estava; "
            f"{feito.geradas} gerada(s), {feito.erros} erro(s), {feito.extras} "
            f"extra(s) e {fichas_mudadas} ficha(s) apontando o nó novo")
        console.print(f"[dim]Cópia do banco antes: {copia}[/]")
        return

    if semear and edital:
        # O edital do Cebraspe (a PRF, Etapa 1): o programa sai do PDF que eu
        # aponto, e nao do acervo do alvo - o alvo da PRF nao tem acervo.
        from radar import edital_cebraspe

        texto = edital_cebraspe.texto_do_pdf(Path(edital))
        materias = edital_cebraspe.ler_programa(texto)
        if not materias:
            console.print("[red]Não achei o programa neste PDF[/] (o item \"DOS OBJETOS "
                          "DE AVALIAÇÃO\" com os blocos). Nada mudou.")
            raise typer.Exit(code=1)
        nos_do_edital = edital_cebraspe.nos_da_arvore(
            materias, edital_cebraspe.procedencia(texto),
            arvore_de_conteudos.carregar_taxonomia())
        entraram = servico.conteudos.semear_nos(nos_do_edital)
        console.print(f"[green]{entraram}[/] nó(s) novo(s) de {len(nos_do_edital)} do "
                      f"edital ({len(materias)} matérias): "
                      f"{escape(edital_cebraspe.procedencia(texto))}")
    elif semear:
        entraram = servico.conteudos.semear(programa=foco.programa_do_alvo())
        console.print(f"[green]{entraram}[/] nó(s) novo(s) do edital")

    nos = servico.conteudos.nos()
    if not nos:
        console.print("[yellow]A árvore está vazia.[/] Rode `radar conteudos "
                      "--semear` com o edital do alvo no acervo.")
        raise typer.Exit(code=1)

    raiz = Tree("[bold]Conteúdos[/]")
    galhos = {None: raiz}
    for no in nos:
        rotulo = escape(no.nome)
        if no.fora_do_edital:
            rotulo += " [dim](fora do edital atual)[/]"
        if no.tipo_elemento:
            rotulo += f" [dim]· {escape(no.tipo_elemento)}[/]"
        galhos[no.caminho] = galhos[no.pai].add(rotulo)
    console.print(raiz)
    do_edital = sum(1 for no in nos if no.nivel == "materia" and not no.fora_do_edital)
    fora = sum(1 for no in nos if no.fora_do_edital)
    partes = [f"{do_edital} matéria(s) do edital"]
    if fora:
        partes.append(f"{fora} fora do edital atual")
    for nivel in arvore_de_conteudos.NIVEIS[1:]:
        quantos = sum(1 for no in nos if no.nivel == nivel)
        if quantos:
            partes.append(f"{quantos} {nivel}(s)")
    console.print("   " + " · ".join(partes))

    if pendentes:
        situacao = servico.conteudos.pendentes()
        console.print("\n[bold]Sem classificação (pendentes)[/], fora as anuladas")
        console.print("   " + " · ".join(
            f"{n} {ev}" for ev, n in sorted(situacao.por_evidencia.items())))
        # Prova a prova so o alvo: o complementar sao ~200 cadernos, e a lista
        # inteira esconderia as duas linhas que importam.
        tabela = Table(title="Provas do alvo")
        for coluna in ("Ano", "Cargo", "Pendentes"):
            tabela.add_column(coluna)
        complementares = []
        for ev, ano, cargo, n in situacao.por_prova:
            if ev == servico.evidencia.ALVO:
                tabela.add_row(str(ano or "—"), escape(cargo or "—"), str(n))
            else:
                complementares.append(n)
        console.print(tabela)
        if complementares:
            console.print(f"   complementar: {sum(complementares)} pendente(s) em "
                          f"{len(complementares)} prova(s) (cargo e ano)")


@app.command()
def conferir_dias(
    de: str = typer.Option(None, help="Primeiro dia, AAAA-MM-DD (padrão: início do ciclo)"),
    ate: str = typer.Option(None, help="Último dia, AAAA-MM-DD (padrão: hoje)"),
    aplicar: bool = typer.Option(
        False, "--aplicar",
        help="Corrige o que a conferência propõe, com cópia de segurança antes",
    ),
) -> None:
    """Confere os dias gravados contra a regra de contagem. So le.

    Uma linha por achado: o que esta gravado, o que a regra diz e o que fazer.
    Com --aplicar, e so depois de aprovar o relatorio: copia o banco e os JSON
    do diario, corrige o que a conferencia marcou e confere de novo.
    """
    try:
        inicio = date.fromisoformat(de) if de else None
        fim = date.fromisoformat(ate) if ate else None
    except ValueError:
        console.print("[red]Data inválida.[/] Use AAAA-MM-DD.")
        raise typer.Exit(code=1)
    try:
        plano = cronograma.carregar()
    except cronograma.ErroNoCronograma as erro:
        console.print(f"[red]Problema no config/cronograma.yml:[/] {erro}")
        raise typer.Exit(code=1)

    antes = servico.conferencia.conferir(inicio, fim, plano=plano)
    _mostrar_conferencia(antes)
    a_corrigir = sum(len(dia.a_corrigir) for dia in antes)
    if not aplicar:
        if a_corrigir:
            console.print(f"\n{a_corrigir} correção(ões) proposta(s). Nada mudou: "
                          "para aplicar, rode de novo com --aplicar.")
        else:
            console.print("\n[green]Nada a corrigir.[/]")
        return

    pasta = servico.conferencia.aplicar(antes)
    if pasta is None:
        console.print("\n[green]Nada a corrigir:[/] nada foi gravado.")
        return
    console.print(f"\n[green]{a_corrigir} correção(ões) aplicada(s).[/] "
                  f"Cópia de segurança em {pasta}")
    depois = servico.conferencia.conferir(inicio, fim, plano=plano)
    console.print("\n[bold]Depois da correção[/]")
    _mostrar_conferencia(depois)
    _mostrar_antes_e_depois(antes, depois)


def _mostrar_conferencia(dias) -> None:
    tabela = Table(title="Conferência dos dias gravados", show_lines=True)
    for coluna in ("Dia", "O que", "O que está gravado", "O que a regra diz", "Proposta"):
        tabela.add_column(coluna)
    for dia in dias:
        rotulo = f"{dia.data:%d/%m}"
        if not dia.gravado and not dia.achados:
            tabela.add_row(rotulo, "-", "nada gravado", "-", "-")
            continue
        for achado in dia.achados:
            proposta = escape(achado.proposta)
            if achado.corrige:
                proposta = f"[yellow]{proposta}[/]"
            tabela.add_row(rotulo, escape(achado.tipo), escape(achado.gravado),
                           escape(achado.regra), proposta)
        tabela.add_row(rotulo, "conta do dia", "-",
                       escape(f"{dia.conta} · "
                              f"{cronograma.duracao_legivel(dia.minutos)} de estudo"),
                       "-")
    console.print(tabela)


def _mostrar_antes_e_depois(antes, depois) -> None:
    tabela = Table(title="Totais antes x depois")
    for coluna in ("Dia", "Antes", "Depois"):
        tabela.add_column(coluna)
    for a, d in zip(antes, depois):
        if not (a.gravado or d.gravado):
            continue
        tabela.add_row(
            f"{a.data:%d/%m}",
            escape(f"{a.conta} · {cronograma.duracao_legivel(a.minutos)}"),
            escape(f"{d.conta} · {cronograma.duracao_legivel(d.minutos)}"),
        )
    console.print(tabela)


if __name__ == "__main__":
    app()
