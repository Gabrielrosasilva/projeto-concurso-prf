"""A retencao das copias de antes de cada mudanca (PRF-96, auditoria P-58).
Pastas e horas fixas em tmp_path."""
import os

from radar import copia_de_seguranca as copia


def _copia(pasta, nome, hora):
    destino = pasta / nome
    destino.mkdir(parents=True)
    banco = destino / "radar.db"
    banco.write_bytes(b"x" * 10)
    os.utime(banco, (hora, hora))
    return destino


def test_ficam_as_mais_novas_e_a_guardada_e_so_apaga_quando_pede(tmp_path):
    for i in range(8):
        _copia(tmp_path, f"migracao-{i}", 1_000_000 + i * 100)
    _copia(tmp_path, "antes-de-zerar-o-teste", 900_000)          # a mais velha, mas guardada
    (tmp_path / "explicacoes-antigas.json").write_text("[]", encoding="utf-8")
    os.utime(tmp_path / "explicacoes-antigas.json", (800_000, 800_000))

    plano = copia.retencao(tmp_path, manter=3)

    assert [p.name for p in plano.ficam] == ["migracao-7", "migracao-6", "migracao-5",
                                             "antes-de-zerar-o-teste"]
    assert len(plano.saem) == 6 and plano.bytes_que_saem == 5 * 10 + 2
    assert (tmp_path / "migracao-0").exists()                    # so listar nao apaga

    assert copia.apagar_copias(plano) == 6
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "antes-de-zerar-o-teste", "migracao-5", "migracao-6", "migracao-7"]


def test_sem_a_pasta_nada_sai(tmp_path):
    assert copia.retencao(tmp_path / "nao_existe").saem == []
