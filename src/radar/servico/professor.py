"""O "Me explique de outro jeito" (PRF-98, auditoria de 29/11/2026, O-14).

A explicacao do painel nem sempre basta. O professor IA da auditoria era o
ponto de maior risco de alucinacao (regra 2): por isso comeca pequeno, sem
API e sem gravar nada. O radar so MONTA o pedido - o item, o gabarito, a
minha resposta e o trecho da lei que o projeto guarda, ja conferido - para
eu colar no Claude. As instrucoes do pedido seguram o risco:

  * responder SO com base no trecho e no item; o que nao estiver la, dizer
    que nao sabe, em vez de completar de memoria;
  * perguntar antes de explicar (socratico): primeiro o que eu acho que o
    item cobra, depois a explicacao;
  * sem trecho de lei no projeto, o pedido diz isso, e o Claude tem de dizer
    que a explicacao nao foi conferida na lei.

A resposta fica no chat, fora do radar: nao vira dado, nao mede nada.
"""
from __future__ import annotations

from radar.questoes_certo_errado import EM_BRANCO, e_certo_errado

INSTRUCOES = (
    "Voce e um professor de concurso (Cebraspe, Certo/Errado) e eu nao entendi este item.\n"
    "Regras:\n"
    "1. Responda SO com base no item e no trecho de lei abaixo. O que nao estiver neles, "
    "diga que nao sabe - nao complete de memoria, nao cite artigo, sumula nem julgado que "
    "nao esteja aqui.\n"
    "2. Antes de explicar, me faca UMA pergunta para eu dizer o que acho que o item cobra; "
    "espere a minha resposta.\n"
    "3. Depois explique de outro jeito, curto, com um exemplo do dia a dia de um policial "
    "rodoviario, e aponte a palavra do item que decide o gabarito."
)


def pedido(questao, escolhida: str | None, painel) -> str:
    """O texto para colar no Claude. `painel` e o da explicacao (real ou
    gerada); `escolhida`, a letra que eu marquei (ou o branco)."""
    alternativas = getattr(questao, "alternativas", None) or {}
    ce = e_certo_errado(alternativas)
    gabarito = getattr(painel, "gabarito", None) or (getattr(questao, "resposta", None) or "?")
    em_branco = not escolhida or escolhida == EM_BRANCO
    marcada = None if em_branco else (alternativas.get(escolhida) if ce else escolhida)
    linhas = [INSTRUCOES, "", "ITEM:", (getattr(questao, "enunciado", None) or "").strip()]
    if not ce:
        linhas += [f"({letra}) {texto}" for letra, texto in sorted(alternativas.items())]
    linhas += ["", f"GABARITO: {gabarito}"
               + ("" if not getattr(painel, "gerada", False) else " (escrito por IA, sem gabarito oficial)"),
               f"EU RESPONDI: {marcada or 'deixei em branco'}"]

    explicacao = getattr(painel, "explicacao", None)
    trecho = getattr(explicacao, "trecho_da_lei", None) if explicacao else None
    if trecho:
        fonte = getattr(explicacao, "lei_do_trecho", None) or "texto oficial do projeto"
        linhas += ["", f"TRECHO DA LEI (conferido no texto oficial do projeto, {fonte}):", trecho.strip()]
    else:
        dispositivo = getattr(painel, "dispositivo", None)
        linhas += ["", "TRECHO DA LEI: o projeto nao tem o trecho conferido para este item"
                   + (f" (o item cita {dispositivo})" if dispositivo else "")
                   + ". Diga que a explicacao nao foi conferida na lei."]
    veredito = getattr(explicacao, "veredito", None) if explicacao else None
    if veredito:
        linhas += ["", "A EXPLICACAO QUE O RADAR JA ME DEU (nao entendi):", veredito.strip()]
    return "\n".join(linhas)
