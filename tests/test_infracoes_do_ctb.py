"""As infracoes do CTB lidas da propria lei (PRF-94, O-05).

O texto e um pedaco de mentira do Capitulo XV, no formato da pagina da
Camara (com as notas de redacao no meio): nada aqui le o `leis/` de verdade.
"""
from datetime import date

from radar import infracoes_do_ctb as ctb

PAGINA = """<html><body>
<p>Art. 161. Constitui infração de trânsito a inobservância de qualquer preceito deste Código.</p>
<p>Art. 162. Dirigir veículo:</p>
<p>I - sem possuir Carteira Nacional de Habilitação:</p>
<p>Infração - gravíssima;</p>
<p>Penalidade - multa (três vezes);</p>
<p>Medida administrativa - retenção do veículo;</p>
<p>(Inciso com redação dada pela Lei nº 13.281, de 4/5/2016)</p>
<p>IV - (VETADO)</p>
<p>V - com Carteira Nacional de Habilitação vencida há mais de 30 (trinta) dias:</p>
<p>Infração - gravíssima;</p>
<p>Penalidade - multa;</p>
<p>Art. 165. Dirigir sob a influência de álcool:</p>
<p>(“Caput” do artigo com redação dada pela Lei nº 11.705, de 19/6/2008)</p>
<p>Infração - gravíssima;</p>
<p>Penalidade - multa (dez vezes) e suspensão do direito de dirigir por 12 (doze) meses.</p>
<p>Art. 252. Dirigir o veículo:</p>
<p>I - com o braço do lado de fora;</p>
<p>V - com apenas uma das mãos;</p>
<p>Infração - média;</p>
<p>Penalidade - multa.</p>
<p>Parágrafo único. A hipótese prevista no inciso V caracterizar-se-á como infração gravíssima no caso de o condutor estar segurando telefone celular.</p>
<p>Art. 253. Bloquear a via com veículo:</p>
<p>Infração - gravíssima;</p>
<p>Art. 256. A autoridade de trânsito aplicará as penalidades.</p>
</body></html>"""


def _leitura(tmp_path):
    arquivo = tmp_path / "ctb.html"
    arquivo.write_text(PAGINA, encoding="utf-8")
    return ctb.ler(arquivo)


def test_cada_conduta_fica_com_a_natureza_do_seu_bloco(tmp_path):
    leitura = _leitura(tmp_path)
    lidas = {(i.artigo, i.inciso): (i.natureza, i.conduta) for i in leitura.infracoes}

    assert lidas[("162", "I")] == ("gravíssima",
                                   "Dirigir veículo sem possuir Carteira Nacional de Habilitação")
    assert lidas[("165", None)][0] == "gravíssima"
    assert lidas[("252", "I")] == ("média", "Dirigir o veículo com o braço do lado de fora")
    assert lidas[("253", None)][0] == "gravíssima"
    # O caput com dois-pontos nao e conduta sozinho, o inciso vetado some e a
    # nota de redacao nao entra no texto.
    assert ("162", None) not in lidas and ("162", "IV") not in lidas
    assert "Redação" not in lidas[("162", "I")][1]
    infracao = next(i for i in leitura.infracoes if i.artigo == "165")
    assert infracao.penalidade.startswith("multa (dez vezes) e suspensão")


def test_o_inciso_que_um_paragrafo_muda_fica_de_fora(tmp_path):
    """252, V: o paragrafo unico torna gravissima com o celular na mao - o
    item "e media" seria enganoso."""
    leitura = _leitura(tmp_path)

    assert ("252", "V") not in {(i.artigo, i.inciso) for i in leitura.infracoes}
    assert any(a == "252" and "inciso V" in m for a, m in leitura.de_fora)


def test_dois_itens_por_conduta_a_natureza_certa_e_a_vizinha(tmp_path):
    leitura = _leitura(tmp_path)
    infracao = next(i for i in leitura.infracoes if i.artigo == "165")

    certo, errado = ctb.itens([infracao])

    assert certo.resposta == "c" and certo.enunciado.endswith("natureza gravíssima.")
    assert errado.resposta == "e" and errado.enunciado.endswith("natureza grave.")
    assert errado.como_ficaria_certo == certo.enunciado
    assert "CTB, art. 165" in errado.explicacao and "multa (dez vezes)" in errado.explicacao


def test_o_item_vai_para_o_no_do_artigo_com_a_procedencia_do_radar(tmp_path):
    leitura = _leitura(tmp_path)
    capitulo = "Legislação de Trânsito > CTB > " + ctb.FIM_DO_CAPITULO
    caminhos = {capitulo, capitulo + " > CTB, art. 165"}

    novas = ctb.questoes_novas(ctb.itens(leitura.infracoes), date(2026, 11, 29), caminhos)

    por_artigo = {q.artigo: q.conteudo for q in novas}
    assert por_artigo["CTB, art. 165"] == capitulo + " > CTB, art. 165"
    assert por_artigo["CTB, art. 162, I"] == capitulo
    assert all(q.modo == "da_lei" and "sem IA" in q.modelo and "29/11/2026" in q.modelo
               for q in novas)
