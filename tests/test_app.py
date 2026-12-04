"""Teste de fumaça da interface com o AppTest do Streamlit."""

import os

from streamlit.testing.v1 import AppTest


def _app(tmp_path):
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_path/'app.db'}"
    at = AppTest.from_file("../app.py", default_timeout=180)
    at.run()
    assert not at.exception, at.exception
    return at


def _metric(at, rotulo):
    return [m for m in at.metric if m.label == rotulo][0].value


def test_app_carrega_e_calcula(tmp_path):
    at = _app(tmp_path)
    textos = " ".join(m.value for m in at.markdown)
    assert "Pesos e parâmetros" in textos
    assert "Distribuição atual × cenários A e B" in textos


def test_copiar_a_para_b_zera_diferenca(tmp_path):
    at = _app(tmp_path)
    at.button[0].click().run()  # "A → B"
    assert not at.exception
    assert _metric(at, "B vs A: ganham / perdem") == "0 / 0"


def test_desligar_fator(tmp_path):
    at = _app(tmp_path)
    at.toggle(key="at_amazonia_B_1").set_value(False).run()
    assert not at.exception


def _simular(at):
    [b for b in at.button if "Simular" in b.label][0].click().run()
    assert not at.exception


def test_contar_pela_base_de_repasses(tmp_path):
    at = _app(tmp_path)
    at.radio(key="bc_1").set_value("repasse")
    _simular(at)
    assert any("quantidade da base de repasses" in i.value for i in at.info)


def _igualar_fatores(at):
    for k in ("ivs", "ied", "porte", "amazonia", "cobertura_ans", "capital"):
        at.toggle(key=f"at_{k}_B_1").set_value(at.toggle(key=f"at_{k}_A_1").value)


def test_sem_simular_nada_muda(tmp_path):
    at = _app(tmp_path)
    antes = _metric(at, "B vs A: ganham / perdem")
    _igualar_fatores(at)
    at.run()
    assert _metric(at, "B vs A: ganham / perdem") == antes != "0 / 0"


def test_simular_aplica_alteracoes(tmp_path):
    at = _app(tmp_path)
    _igualar_fatores(at)
    _simular(at)
    assert _metric(at, "B vs A: ganham / perdem") == "0 / 0"


def test_salvar_e_carregar_simulacao(tmp_path):
    at = _app(tmp_path)
    at.text_input(key="sv_nome").input("Teste automatizado")
    [b for b in at.button if "Salvar simulação" in b.label][0].click().run()
    assert not at.exception
    assert any("salva" in s.value for s in at.success)
    at.button[0].click().run()  # A -> B
    assert _metric(at, "B vs A: ganham / perdem") == "0 / 0"
    at.selectbox(key="acao_sim").set_value("tudo").run()
    [b for b in at.button if "Carregar" in b.label][0].click().run()
    assert not at.exception
    assert _metric(at, "B vs A: ganham / perdem") != "0 / 0"
