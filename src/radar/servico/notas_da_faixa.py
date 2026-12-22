"""A nota de cada faixa: como eu fui, quantas chutei e se entendi (decisao 142).

O acerto diz QUANTO eu acertei; a nota diz COMO. "Acertei 7, mas 3 foram no
chute e eu ainda nao entendi" e um tema que fica no Ciclo 2, e o numero
sozinho nao conta isso.

Mora em `estados_do_dia.notas_das_faixas`, ao lado do `faixas_feitas` e nao
dentro dele: desmarcar a faixa nao apaga a nota, e da para escrever antes de
marcar. Como o check, a nota e reconhecida por bloco + indice + titulo - se o
cronograma.yml mudar a faixa daquela posicao, a nota antiga continua com o
titulo dela, e a faixa nova nao a herda.

E diario, como o caderno de erros: nao entra em acerto medido nenhum. Os
chutes daqui sao os de FORA do radar (os do Qconcursos, como o "fiz"); no
radar cada questao ja grava o seu "vou no chute".

Os erros por motivo (decisao 174) tambem sao os de fora do radar, so em
numeros ("dos 9 erros: Nao sabia 3, Confundi 2"): a soma nao passa dos erros
do "fiz" da faixa. Sem o "fiz", a nota grava e a soma espera por ele; se o
"fiz" chega depois com menos erros, ele grava assim mesmo - o numero que
conta nao espera a nota -, e a nota fica marcada ate eu corrigir.
"""
import re
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select

from radar import cronograma as plano_de_estudo
from radar import fichas
from radar.db import criar_tabelas, sessao
from radar.models import EstadoDoDia, agora
from radar.servico import cronograma as diario
from radar.servico.comum import RegistroInvalido
from radar.servico.erros import MOTIVOS

#: As respostas do "entendi o assunto?", na ordem da tela.
ENTENDI = {
    "sim": "Entendi",
    "mais_ou_menos": "Mais ou menos",
    "nao": "Não entendi",
}

#: O mesmo limite da anotacao do dia.
TAMANHO_DA_NOTA = 2000


@dataclass
class NotaDaFaixa:
    """O que eu disse de uma faixa num dia."""

    data: date
    bloco: str
    indice: int
    titulo: str
    materia: str | None = None
    #: Quantas questoes de fora do radar eu chutei. None: nao disse.
    chutes: int | None = None
    #: Uma chave de ENTENDI, ou None.
    entendi: str | None = None
    nota: str = ""
    #: Os erros de fora do radar por motivo (decisao 174): {chave de MOTIVOS:
    #: quantos}, so os maiores que zero.
    motivos: dict = field(default_factory=dict)
    #: O "fiz" da faixa: as questoes e, com os acertos, os erros. None: o
    #: "fiz" nao disse (ou ainda nao existe).
    questoes_do_fiz: int | None = None
    erros_do_fiz: int | None = None

    @property
    def tema(self) -> str:
        """O tema pelo titulo, sem o prefixo: e assim que a ficha o acha."""
        return fichas.tema_da_faixa(self.titulo, self.materia)

    @property
    def entendi_texto(self) -> str | None:
        return ENTENDI.get(self.entendi)

    @property
    def soma_dos_motivos(self) -> int:
        return sum(self.motivos.values())

    @property
    def teto_dos_motivos(self) -> int | None:
        """Quantos erros o "fiz" permite: os erros, ou as questoes quando o
        "fiz" nao tem os acertos. None: ainda sem "fiz"."""
        return self.erros_do_fiz if self.erros_do_fiz is not None else self.questoes_do_fiz

    @property
    def motivos_passam(self) -> bool:
        """O "fiz" chegou depois com menos erros que a soma: a nota fica
        marcada, e a conta do Historico deixa os motivos dela de fora."""
        teto = self.teto_dos_motivos
        return bool(self.motivos) and teto is not None and self.soma_dos_motivos > teto

    @property
    def sem_motivo(self) -> int | None:
        """Os erros do "fiz" a que eu nao dei motivo, ou None sem os erros."""
        if self.erros_do_fiz is None or self.motivos_passam:
            return None
        return self.erros_do_fiz - self.soma_dos_motivos

    @property
    def motivos_texto(self) -> str:
        """"Nao sabia 3 · Confundi 2", na ordem dos MOTIVOS."""
        return " · ".join(f"{nome} {self.motivos[chave]}"
                          for chave, nome in MOTIVOS.items() if self.motivos.get(chave))


def anotar(data: date, bloco: str, indice: int, titulo: str,
           chutes=None, entendi: str | None = None, nota: str | None = None,
           motivos: dict | None = None,
           *, plano=None, hoje: date | None = None) -> NotaDaFaixa | None:
    """Grava (ou troca) a nota da faixa. Tudo vazio tira a nota.

    Devolve a nota gravada, ou None quando ela saiu. A faixa e conferida pela
    mesma regra do check: dia que ainda nao chegou, pausa, faixa desligada ou
    titulo que mudou desde que a tela abriu sao recusados em voz alta.

    `motivos` e {chave de MOTIVOS: quantos} (decisao 174). A soma nao passa
    dos erros do "fiz" (ou das questoes, se ele nao tem os acertos), e o
    "Chutei" nao passa dos chutes que eu disse.
    """
    hoje = hoje or diario.hoje_local()
    plano = plano or plano_de_estudo.carregar()
    # A mesma conferencia do check: e a faixa que a tela mostrou.
    faixa = diario._faixa_para_marcar(data, bloco, indice, titulo, plano, hoje)

    chutes = _chutes(chutes)
    entendi = (entendi or "").strip() or None
    if entendi is not None and entendi not in ENTENDI:
        raise RegistroInvalido(
            f"Entendi {entendi!r} não existe. Escolha uma destas: {', '.join(ENTENDI)}.")
    nota = (nota or "").strip()
    if len(nota) > TAMANHO_DA_NOTA:
        raise RegistroInvalido(
            f"A nota passou de {TAMANHO_DA_NOTA} caracteres ({len(nota)}).")
    motivos = _motivos(motivos)
    if motivos.get("chutei") and chutes is not None and motivos["chutei"] > chutes:
        raise RegistroInvalido(
            f"Os erros por chute ({motivos['chutei']}) passam dos chutes que você "
            f"disse ({chutes}).")

    nova = None
    if chutes is not None or entendi or nota or motivos:
        nova = {"bloco": bloco, "indice": indice, "titulo": faixa.titulo,
                "materia": faixa.materia, "chutes": chutes, "entendi": entendi,
                "nota": nota, "anotado_em": agora().isoformat()}
        # So com valor: as notas antigas e as sem motivo ficam como eram.
        if motivos:
            nova["motivos"] = motivos

    criar_tabelas()
    with sessao() as s:
        estado = s.scalar(select(EstadoDoDia).where(EstadoDoDia.data == data))
        check = _check_da_posicao(estado, bloco, indice, faixa.titulo)
        teto = _teto(check)
        if motivos and teto is not None and sum(motivos.values()) > teto:
            raise RegistroInvalido(
                f"Os motivos somam {sum(motivos.values())}, e o “fiz” da faixa diz "
                f"{teto} {'erros' if check.get('acertos') is not None else 'questões'}"
                f" fora do radar: a soma não pode passar disso.")
        if estado is None:
            if nova is None:
                return None
            estado = EstadoDoDia(data=data, faixas_feitas=[])
            s.add(estado)
        # Sai so a nota desta faixa (mesma posicao E mesmo titulo). A de outro
        # titulo na mesma posicao e de uma faixa que o cronograma.yml trocou:
        # ela fica, com o tema dela, porque anotacao nao se apaga (PRF-122). A
        # tela nao a confunde: a chave da nota tem o titulo.
        ficam = [n for n in (estado.notas_das_faixas or [])
                 if not _e_desta_faixa(n, bloco, indice, faixa.titulo)]
        if nova is not None:
            ficam.append(nova)
        # Lista nova: o SQLAlchemy so percebe a coluna JSON trocada.
        estado.notas_das_faixas = ficam or None
        estado.atualizado_em = agora()
    return _da_linha(data, nova, check) if nova else None


def _e_desta_faixa(linha: dict, bloco: str, indice: int, titulo: str) -> bool:
    return (linha.get("bloco") == bloco and linha.get("indice") == indice
            and (linha.get("titulo") or "") == titulo)


def gravar_texto(data: date, bloco: str, indice: int, titulo: str, texto: str | None,
                 *, plano=None, hoje: date | None = None) -> NotaDaFaixa | None:
    """Grava SO o texto da nota, sem mexer no resto (PRF-122).

    E o que a tela chama enquanto eu escrevo: o texto nao espera o botao. Os
    chutes, o "entendi" e os motivos ficam como estavam - eles continuam no
    botao Salvar, porque a soma dos motivos e conferida com o "fiz", e uma
    recusa dela nao pode levar o texto junto.

    Texto vazio numa nota que so tinha texto tira a nota (a mesma regra do
    `anotar`: tudo vazio). Devolve a nota como ficou, ou None.
    """
    hoje = hoje or diario.hoje_local()
    plano = plano or plano_de_estudo.carregar()
    faixa = diario._faixa_para_marcar(data, bloco, indice, titulo, plano, hoje)
    texto = (texto or "").strip()
    if len(texto) > TAMANHO_DA_NOTA:
        raise RegistroInvalido(
            f"A nota passou de {TAMANHO_DA_NOTA} caracteres ({len(texto)}).")

    criar_tabelas()
    with sessao() as s:
        estado = s.scalar(select(EstadoDoDia).where(EstadoDoDia.data == data))
        if estado is None:
            if not texto:
                return None
            estado = EstadoDoDia(data=data, faixas_feitas=[])
            s.add(estado)
        notas = [dict(n) for n in (estado.notas_das_faixas or [])]
        atual = next((n for n in notas if _e_desta_faixa(n, bloco, indice, faixa.titulo)), None)
        if atual is None:
            if not texto:
                return None
            atual = {"bloco": bloco, "indice": indice, "titulo": faixa.titulo,
                     "materia": faixa.materia, "chutes": None, "entendi": None}
            notas.append(atual)
        atual["nota"] = texto
        atual["anotado_em"] = agora().isoformat()
        sobrou = (atual.get("chutes") is not None or atual.get("entendi")
                  or atual.get("motivos") or texto)
        if not sobrou:
            notas.remove(atual)
        # Lista nova: o SQLAlchemy so percebe a coluna JSON trocada.
        estado.notas_das_faixas = notas or None
        estado.atualizado_em = agora()
        check = _check_da_posicao(estado, bloco, indice, faixa.titulo)
    return _da_linha(data, atual, check) if sobrou else None


def _motivos(valores: dict | None) -> dict:
    """{chave: quantos}, so os maiores que zero; recusa o que nao e numero."""
    saida = {}
    for chave, valor in (valores or {}).items():
        if chave not in MOTIVOS:
            raise RegistroInvalido(
                f"Motivo {chave!r} não existe. Escolha um destes: {', '.join(MOTIVOS)}.")
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            continue
        try:
            numero = int(str(valor).strip())
        except ValueError:
            raise RegistroInvalido(
                f"Os erros por “{MOTIVOS[chave]}” precisam ser um número inteiro "
                f"(veio {valor!r}).")
        if numero < 0:
            raise RegistroInvalido(
                f"Os erros por “{MOTIVOS[chave]}” não podem ser negativos ({numero}).")
        if numero:
            saida[chave] = numero
    return saida


def _check_da_posicao(estado: EstadoDoDia | None, bloco: str, indice: int,
                      titulo: str) -> dict | None:
    """O "fiz" daquela faixa, pela mesma chave da nota."""
    return next((c for c in (estado.faixas_feitas if estado else None) or []
                 if c.get("bloco") == bloco and c.get("indice") == indice
                 and c.get("titulo") == titulo), None)


def _teto(check: dict | None) -> int | None:
    """Os erros do "fiz" (questoes - acertos), ou as questoes sem os acertos.
    None: sem "fiz", ou "fiz" sem numero - a soma espera."""
    if check is None or check.get("questoes") is None:
        return None
    if check.get("acertos") is not None:
        return check["questoes"] - check["acertos"]
    return check["questoes"]


def _chutes(valor) -> int | None:
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    try:
        numero = int(str(valor).strip())
    except ValueError:
        raise RegistroInvalido(f"Os chutes precisam ser um número inteiro (veio {valor!r})")
    if numero < 0:
        raise RegistroInvalido(f"Os chutes não podem ser negativos ({numero})")
    return numero


def _da_linha(data: date, linha: dict, check: dict | None = None) -> NotaDaFaixa:
    questoes = (check or {}).get("questoes")
    acertos = (check or {}).get("acertos")
    return NotaDaFaixa(data=data, bloco=linha.get("bloco"), indice=linha.get("indice"),
                       titulo=linha.get("titulo") or "", materia=linha.get("materia"),
                       chutes=linha.get("chutes"), entendi=linha.get("entendi"),
                       nota=linha.get("nota") or "",
                       motivos={k: v for k, v in (linha.get("motivos") or {}).items()
                                if k in MOTIVOS and v},
                       questoes_do_fiz=questoes,
                       erros_do_fiz=(questoes - acertos
                                     if questoes is not None and acertos is not None else None))


def do_dia(estado: EstadoDoDia | None) -> dict[tuple[str, int, str], NotaDaFaixa]:
    """As notas de um dia, pela chave (bloco, indice, titulo) - a mesma do
    check. A tela so mostra a que bate com o titulo da faixa de hoje. Cada
    nota sabe o "fiz" da faixa dela, para a soma dos motivos (decisao 174)."""
    if estado is None:
        return {}
    notas = {}
    for linha in estado.notas_das_faixas or []:
        check = _check_da_posicao(estado, linha.get("bloco"), linha.get("indice"),
                                  linha.get("titulo") or "")
        nota = _da_linha(estado.data, linha, check)
        notas[(nota.bloco, nota.indice, nota.titulo)] = nota
    return notas


def todas() -> list[NotaDaFaixa]:
    """Todas as notas, da mais nova para a mais velha."""
    criar_tabelas()
    with sessao() as s:
        estados = list(s.scalars(
            select(EstadoDoDia).where(EstadoDoDia.notas_das_faixas.is_not(None))))
    notas = [nota for estado in estados for nota in do_dia(estado).values()]
    notas.sort(key=lambda n: (n.data, n.bloco, n.indice), reverse=True)
    return notas


@dataclass
class NotasDoTema:
    """As notas de um tema juntas: e a lista que o Ciclo 2 le."""

    tema: str
    materia: str | None
    notas: list
    #: Soma dos chutes que eu disse (fora do radar). None: nenhuma nota disse.
    chutes: int | None = None
    #: A nota liquida MEDIDA no tema (PRF-93, P-33): as reais de C/E dos nos
    #: da ficha dele, pela resposta que vale. None sem ficha ou sem resposta.
    medido: object = None

    @property
    def disse_e_nao_mediu(self) -> bool:
        """Disse que entendeu, e a nota medida ficou abaixo de 50% com pelo
        menos 5 itens: a ilusao de dominio que so o confronto mostra."""
        ultimo = next((n.entendi for n in self.notas if n.entendi), None)
        return (ultimo == "sim" and self.medido is not None and self.medido.itens >= 5
                and self.medido.porcentagem < 50)

    @property
    def ultima(self) -> NotaDaFaixa:
        return self.notas[0]

    @property
    def entendi(self) -> str | None:
        """O "entendi" da nota mais nova que disse alguma coisa."""
        return next((n.entendi_texto for n in self.notas if n.entendi), None)

    @property
    def ainda_nao_entendi(self) -> bool:
        return next((n.entendi for n in self.notas if n.entendi), None) in (
            "nao", "mais_ou_menos")


def por_tema(notas: list[NotaDaFaixa] | None = None) -> list[NotasDoTema]:
    """As notas agrupadas por tema. Primeiro os que eu ainda nao entendi (o
    que o Ciclo 2 precisa rever), depois pela nota mais nova."""
    notas = todas() if notas is None else notas
    grupos: dict[str, NotasDoTema] = {}
    for nota in notas:
        chave = fichas.chave_do_tema(nota.tema)
        grupo = grupos.setdefault(chave, NotasDoTema(nota.tema, nota.materia, []))
        grupo.notas.append(nota)
        if nota.chutes is not None:
            grupo.chutes = (grupo.chutes or 0) + nota.chutes
    saida = sorted(grupos.values(), key=lambda g: g.ultima.data, reverse=True)
    # `sorted` e estavel: dentro de cada grupo fica a ordem por data.
    return sorted(saida, key=lambda g: not g.ainda_nao_entendi)


def com_o_medido(grupos: list[NotasDoTema]) -> list[NotasDoTema]:
    """Poe ao lado de cada tema a nota liquida medida nele (PRF-93, auditoria
    de 29/11/2026, P-33): o "Entendi?" que eu escrevo nunca era confrontado com
    o acerto, e a ilusao de dominio passava. Os nos sao os da ficha do tema; as
    respostas, as reais de Certo/Errado pela resposta que vale (PRF-92)."""
    if not grupos:
        return grupos
    from radar.servico import desempenho_por_conteudo, metricas
    from radar.servico import fichas as servico_fichas
    from radar.servico.classificacoes import chave_de

    escritas = {fichas.chave_do_tema(e.tema): e for e in servico_fichas.carregar() if e.nos}
    no_da_chave = desempenho_por_conteudo.nos_das_questoes()
    criar_tabelas()
    with sessao() as s:
        from radar.models import QuestaoDeProva

        respostas = metricas.certo_errado_que_vale(s)
        questoes = {q.id: q for q in s.scalars(select(QuestaoDeProva).where(
            QuestaoDeProva.id.in_([r.questao_id for r in respostas])))} if respostas else {}
    onde = [(r, no_da_chave.get(chave_de(questoes[r.questao_id]), ""))
            for r in respostas if r.questao_id in questoes]
    for grupo in grupos:
        escrita = escritas.get(fichas.chave_do_tema(grupo.tema))
        if escrita is None:
            continue
        dentro = fichas.dentro_de(list(escrita.nos))
        do_tema = [r for r, caminho in onde if caminho and dentro(caminho)]
        if do_tema:
            grupo.medido = metricas.nota_liquida(do_tema)
    return grupos


def do_tema(tema: str) -> NotasDoTema | None:
    """As notas de um tema (o da ficha), ou None."""
    chave = fichas.chave_do_tema(tema)
    return next((g for g in por_tema() if fichas.chave_do_tema(g.tema) == chave), None)


# --- a anotacao que volta com o tema (PRF-122) -----------------------------------
# O que eu escrevi de um tema volta quando o tema volta: na faixa da Hoje (a
# fixacao, a revisao R+n, a manutencao), na pagina do resumo, na ficha e em
# Meus erros. O tema e o titulo da faixa sem o prefixo ("Fixação: X" e
# "R+7: X" sao o mesmo X), a mesma chave que a ficha usa - e a ficha carrega os
# nos do tema. O no da faixa (`conteudo`) nao serve de chave: varios temas
# dividem o mesmo (todo capitulo do CTB cai em "Lei nº 9.503/1997").
#
# Nada e gravado de novo para isso: a ligacao e feita na leitura, das notas
# das faixas e das anotacoes do dia como estao no banco.

#: O rotulo da anotacao do "Como foi o dia" na lista do tema.
ROTULO_DO_DIA = "Anotação do dia"

#: O nome curto do tema (o pedaco antes de " - ", ": " ou " (") so conta com
#: pelo menos isto de letras: "CTB" ou "Lei" sozinhos casariam com qualquer
#: anotacao.
MINIMO_DO_NOME_CURTO = 8


@dataclass
class AnotacaoDoTema:
    """Uma anotacao minha sobre um tema: a nota de uma faixa dele, ou a
    anotacao do dia em que ele estava no plano (`do_dia`)."""

    data: date
    texto: str
    do_dia: bool
    #: O titulo da faixa, ou ROTULO_DO_DIA.
    titulo: str
    entendi_texto: str | None = None
    chutes: int | None = None
    bloco: str | None = None
    indice: int | None = None
    #: Quando a nota foi gravada (ISO), para ordenar duas do mesmo dia.
    anotado_em: str = ""
    #: O tema, escrito como na faixa (sem o prefixo).
    tema: str = ""


@dataclass
class HistoricoDoTema:
    """As anotacoes de um tema, da mais nova para a mais velha."""

    tema: str
    anotacoes: list

    @property
    def ultima(self) -> AnotacaoDoTema:
        """A que aparece a vista: a nota de faixa mais nova. A anotacao do dia
        fala do dia inteiro (varios temas), entao so vem na frente quando o
        tema nao tem nota de faixa nenhuma."""
        return next((a for a in self.anotacoes if not a.do_dia), self.anotacoes[0])

    @property
    def anteriores(self) -> list[AnotacaoDoTema]:
        """As outras, para o "ver as anteriores"."""
        ultima = self.ultima
        return [a for a in self.anotacoes if a is not ultima]


def _anotacoes_das_faixas(estado: EstadoDoDia) -> list[tuple[str, AnotacaoDoTema]]:
    """(chave do tema, anotacao) de cada nota de faixa do dia que diz algo."""
    saida = []
    for linha in estado.notas_das_faixas or []:
        nota = _da_linha(estado.data, linha)
        if not (nota.nota or nota.entendi or nota.chutes is not None):
            continue
        chave = fichas.chave_do_tema(nota.tema)
        if not chave:
            continue
        saida.append((chave, AnotacaoDoTema(
            data=estado.data, texto=nota.nota, do_dia=False, titulo=nota.titulo,
            entendi_texto=nota.entendi_texto, chutes=nota.chutes,
            bloco=nota.bloco, indice=nota.indice,
            anotado_em=linha.get("anotado_em") or "", tema=nota.tema)))
    return saida


def _cita(texto_normalizado: str, chave_do_tema: str) -> bool:
    """A anotacao cita o tema pelo nome: o nome inteiro ("CTB, Capítulo
    III-A - Da condução...") ou o curto ("CTB, Capítulo III-A"), sem caixa
    e sem acento."""
    curto = re.split(r" - |: | \(", chave_do_tema, maxsplit=1)[0].strip(" ,.;")
    nomes = [chave_do_tema] + ([curto] if len(curto) >= MINIMO_DO_NOME_CURTO else [])
    return any(nome in texto_normalizado for nome in nomes)


def _anotacao_do_dia(estado: EstadoDoDia, plano) -> list[tuple[str, AnotacaoDoTema]]:
    """(chave do tema, anotacao) da anotacao do dia, uma para cada tema do
    plano daquele dia que ela CITA pelo nome.

    Por que so os citados: o dia tem varios temas, e a anotacao costuma falar
    de um ("CTB, Capítulo III-A ... não tem mais questões"). Ligada a todos, a
    de 21/12 sobre o CTB aparecia no Portugues de todo dia (o ensaio de
    22/12). A que nao cita tema nenhum fica no dia, na Hoje dele. Sem o dia no
    cronograma, ela nao tem tema e fica de fora.
    """
    texto = (estado.anotacao_do_dia or "").strip()
    dia = plano.dia(estado.data) if texto and plano is not None else None
    if dia is None:
        return []
    normalizado = fichas.chave_do_tema(texto)
    saida, vistas = [], set()
    for faixa in dia.faixas():
        if faixa.tipo == "pausa" or not faixa.materia:
            continue
        tema = fichas.tema_da_faixa(faixa.titulo, faixa.materia)
        chave = fichas.chave_do_tema(tema)
        if chave and chave not in vistas and _cita(normalizado, chave):
            vistas.add(chave)
            saida.append((chave, AnotacaoDoTema(
                data=estado.data, texto=texto, do_dia=True, titulo=ROTULO_DO_DIA,
                tema=tema)))
    return saida


def historicos(plano=None) -> dict[str, HistoricoDoTema]:
    """{chave do tema: HistoricoDoTema} de todo tema com alguma anotacao.

    Uma leitura do banco por tela. A mais nova primeiro; no mesmo dia, a nota
    da faixa antes da anotacao do dia, e entre notas, a gravada por ultimo.
    """
    if plano is None:
        try:
            plano = plano_de_estudo.carregar()
        except plano_de_estudo.ErroNoCronograma:
            plano = None    # sem cronograma, so as notas das faixas
    criar_tabelas()
    with sessao() as s:
        estados = list(s.scalars(select(EstadoDoDia).where(
            EstadoDoDia.notas_das_faixas.is_not(None)
            | EstadoDoDia.anotacao_do_dia.is_not(None))))
    por_chave: dict[str, list] = {}
    temas: dict[str, str] = {}
    for estado in estados:
        for chave, anotacao in _anotacoes_das_faixas(estado) + _anotacao_do_dia(estado, plano):
            por_chave.setdefault(chave, []).append(anotacao)
            temas.setdefault(chave, anotacao.tema)
    saida = {}
    for chave, lista in por_chave.items():
        lista.sort(key=lambda a: (a.data, not a.do_dia, a.anotado_em), reverse=True)
        saida[chave] = HistoricoDoTema(temas.get(chave, chave), lista)
    return saida


def do_tema_com_o_dia(tema: str, todos: dict | None = None,
                      sem: tuple | None = None) -> HistoricoDoTema | None:
    """O historico de um tema (o da ficha ou o titulo de uma faixa, com ou
    sem prefixo), ou None.

    `sem` = (data, bloco, indice) tira a nota daquela faixa e a anotacao
    daquele dia: e a faixa que esta aberta, e o que eu escrevo nela aparece
    na caixa dela, nao como "ultima vez".
    """
    todos = historicos() if todos is None else todos
    achado = todos.get(fichas.chave_do_tema(fichas.tema_da_faixa(tema)))
    if achado is None:
        return None
    anotacoes = achado.anotacoes
    if sem is not None:
        data, bloco, indice = sem
        anotacoes = [a for a in anotacoes
                     if not (a.data == data and (a.do_dia or (a.bloco, a.indice) == (bloco, indice)))]
    return HistoricoDoTema(achado.tema, anotacoes) if anotacoes else None


def historico_das_faixas(blocos, data: date, todos: dict | None = None) -> dict:
    """{(bloco, indice): HistoricoDoTema} das faixas do dia cujo tema ja tem
    anotacao - a de outra faixa ou de outro dia. E o "Última vez" da Hoje."""
    todos = historicos() if todos is None else todos
    if not todos:
        return {}
    saida = {}
    for bloco in blocos:
        for indice, faixa in enumerate(bloco.faixas):
            if faixa.tipo == "pausa" or not faixa.materia:
                continue
            achado = do_tema_com_o_dia(fichas.tema_da_faixa(faixa.titulo, faixa.materia),
                                       todos, sem=(data, bloco.chave, indice))
            if achado is not None:
                saida[(bloco.chave, indice)] = achado
    return saida
