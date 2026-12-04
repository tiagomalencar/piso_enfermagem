import copy

import numpy as np
import pandas as pd
import pytest

from simulador import config, dados, metodologia
from simulador.persistencia import Repositorio


def indicadores():
    # mesmo formato do Base_BR
    return pd.DataFrame({
        "UF": ["RO", "RO", "BA", "BA"],
        "COD_MUN": [110001, 110002, 290001, 290002],
        "NOME_MUN": ["ALFA", "BETA", "GAMA", "DELTA"],
        "Região": ["Norte", "Norte", "Nordeste", "Nordeste"],
        "POP_BRRASIL": [3_000, 60_000, 8_000, 600_000],
        "PORTE_POP": ["1-Até 20mil hab.", "3-Acima de 50mil até 100mil hab.", "1-Até 20mil hab.", "4-Acima de 100mil hab."],
        "Índice de Equidade e Dimensionamento (IED)": [1, 3, 2, 4],
        "DS_IVS": ["Muito alta vulnerabilidade", "Baixa vulnerabilidade", "Alta vulnerabilidade", "Muito baixa vulnerabilidade"],
        "CLASS_IVS": [1, 4, 2, 5],
        "MUN_AMAZONIA_LEGAL": ["Amazônia Legal", "Amazônia Legal", "Fora da Amazônia Legal", "Fora da Amazônia Legal"],
        "CAPITAL": ["Não Capital", "Não Capital", "Não Capital", "Capital"],
        "% Cobertura ANS": [0.01, 0.08, 0.02, 0.35],
    })


def repasse():
    return pd.DataFrame({
        "municipio": ["Alfa", "Beta", "Gama", "Delta"],
        "uf": ["RO", "RO", "BA", "BA"],
        "valor_repassado": ["100,00", "300,00", "200,00", "400,00"],
        "qtd_enfermeiros": [5, 10, 8, 20],
    })


def profissionais():
    return pd.DataFrame({
        "cod_ibge": ["110001", "110001", "110002", "290001", "290002", "290002"],
        "categoria": ["enfermeiro", "tecnico", "enfermeiro", "auxiliar", "enfermeiro", "tecnico"],
        "grupo_vinculo": ["estatutario", "intermediado", "celetista", "prazo_determinado", "estatutario", "autonomo"],
        "natureza": ["publica"] * 6,
        "atende_sus": [True] * 6,
        "convenio_sus": [True] * 6,
        "vinculos": [10, 10, 20, 10, 50, 40],
        "profissionais": [10, 10, 20, 10, 50, 40],
        "fte": [10, 10, 20, 10, 50, 40],
    })


def base_pequena(com_repasse=True, com_prof=True):
    return dados.montar_base(indicadores(), repasse() if com_repasse else None, profissionais() if com_prof else None)


def globais(orc=1000.0, **kw):
    g = config.globais_padrao()
    g["orcamento"] = orc
    g.update(kw)
    return g


def cen(letra="A", **fatores_ativos):
    c = config.cenario_padrao(letra, letra)
    for k in c["fatores"]:
        c["fatores"][k]["ativo"] = fatores_ativos.get(k, False)
    return c


def test_leitura_formato_base_br():
    b = base_pequena()
    m = b.municipios.set_index("cod_ibge")
    assert list(m["fx_ivs"]) == ["muito_alto", "baixo", "alto", "muito_baixo"]
    assert list(m["fx_ied"]) == ["1", "3", "2", "4"]
    assert list(m["fx_porte"]) == ["1", "3", "1", "4"]
    assert list(m["fx_amazonia"]) == ["sim", "sim", "nao", "nao"]
    assert list(m["fx_capital"]) == ["nao", "nao", "nao", "sim"]
    assert list(m["fx_cobertura_ans"]) == ["ate5", "5a15", "ate5", "acima30"]
    # repasse casado por nome + UF, número no formato brasileiro
    assert m.loc["110002", "valor_atual"] == 300.0 and m.loc["290002", "qtd_atual"] == 20


def test_fecha_orcamento_e_formula():
    b = base_pequena()
    c = cen(ivs=True, porte=True)
    r = metodologia.simular(b, globais(), c)
    m = r.municipios.set_index("cod_ibge")
    assert m["valor"].sum() == pytest.approx(1000.0)
    # ALFA: 10 enf. estatutários (1·1) + 10 técnicos intermediados (0,7·0,5) = 13,5
    assert m.loc["110001", "n_ponderado"] == pytest.approx(13.5)
    assert m.loc["110001", "fator_ivs"] == config.FATORES["ivs"]["pesos"]["muito_alto"]
    assert m.loc["110001", "fator_porte"] == config.FATORES["porte"]["pesos"]["1"]
    assert m.loc["110001", "fator_ied"] == 1.0  # inativo
    assert np.allclose(m["valor"], m["score"] / m["score"].sum() * 1000)


def test_fatores_multiplicam():
    b = base_pequena()
    c = cen(ied=True, amazonia=True, cobertura_ans=True)
    r = metodologia.simular(b, globais(), c)
    m = r.municipios.set_index("cod_ibge")
    f = config.FATORES
    esperado = f["ied"]["pesos"]["1"] * f["amazonia"]["pesos"]["sim"] * f["cobertura_ans"]["pesos"]["ate5"]
    assert m.loc["110001", "fator_total"] == pytest.approx(esperado)


def test_pesos_zero_zeram_municipio():
    b = base_pequena()
    c = cen()
    c["pesos_categoria"]["auxiliar"] = 0.0
    r = metodologia.simular(b, globais(), c)
    assert r.municipios.set_index("cod_ibge").loc["290001", "valor"] == 0


def test_base_contagem_repasse_sem_detalhe():
    b = base_pequena(com_prof=False)
    r = metodologia.simular(b, globais(base_contagem="vinculos"), cen())
    m = r.municipios.set_index("cod_ibge")
    assert m["n_base"].sum() == 43  # usa a quantidade da base de repasses
    assert m["valor"].sum() == pytest.approx(1000.0)


def test_minimo_por_municipio():
    b = base_pequena()
    c = cen()
    c["minimo_municipio"] = 150.0
    v = metodologia.simular(b, globais(), c).municipios["valor"]
    assert v.sum() == pytest.approx(1000.0) and (v >= 150 - 1e-6).all()


def test_perda_maxima():
    c = cen()
    c["perda_maxima_pct"] = 10
    m = metodologia.simular(base_pequena(), globais(), c).municipios
    assert m["valor"].sum() == pytest.approx(1000.0)
    assert (m["valor"] >= m["atual_escalado"] * 0.9 - 1e-6).all()


def test_transicao_zero_mantem_atual():
    c = cen()
    c["transicao"] = 0.0
    m = metodologia.simular(base_pequena(), globais(), c).municipios
    assert np.allclose(m["valor"], m["atual_escalado"])


@pytest.mark.parametrize("escopo,col", [("uf", "uf"), ("regiao", "regiao")])
def test_escopo_preserva_total(escopo, col):
    m = metodologia.simular(base_pequena(), globais(escopo=escopo), cen()).municipios
    assert np.allclose(m.groupby(col)["valor"].sum(), m.groupby(col)["atual_escalado"].sum())


def test_escopo_sem_atual_volta_para_nacional():
    r = metodologia.simular(base_pequena(com_repasse=False), globais(escopo="uf"), cen())
    assert r.avisos and r.municipios["valor"].sum() == pytest.approx(1000.0)


def test_filtro_elegibilidade():
    """Regra: público OU atende SUS OU convênio SUS."""
    b = base_pequena()
    p = b.profissionais
    p.loc[0, ["natureza", "atende_sus", "convenio_sus"]] = ["empresarial", False, False]  # sai
    p.loc[1, ["natureza", "atende_sus", "convenio_sus"]] = ["empresarial", False, True]  # entra (convênio)
    p.loc[2, ["natureza", "atende_sus", "convenio_sus"]] = ["sem_fins_lucrativos", True, False]  # entra (atende)
    p.loc[3, ["natureza", "atende_sus", "convenio_sus"]] = ["publica", False, False]  # entra (público)
    m = metodologia.simular(b, globais(), cen()).municipios.set_index("cod_ibge")
    assert m.loc["110001", "n_base"] == 10 and m.loc["110002", "n_base"] == 20 and m.loc["290001", "n_base"] == 10
    # desligando as condições, só o público fica
    m = metodologia.simular(b, globais(outras_se_atende_sus=False, outras_se_convenio_sus=False), cen()).municipios
    assert m["n_base"].sum() == 10 + 50 + 40


def test_comparar_e_estatisticas():
    b = base_pequena()
    g = globais(orc=1000.0)
    ra = metodologia.simular(b, g, cen("A", ivs=True))
    rb = metodologia.simular(b, g, cen("B", ied=True, amazonia=True))
    comp = metodologia.comparar(ra, rb)
    assert comp["dif_b_a"].sum() == pytest.approx(0, abs=1e-6)
    assert comp["dif_a_atual"].sum() == pytest.approx(0, abs=1e-6)  # mesmo orçamento: soma das diferenças é zero
    est = metodologia.estatisticas_vs_atual(comp, "regiao")
    assert est["municipios"].sum() == 4
    assert est["dif_a"].sum() == pytest.approx(0, abs=1e-6)
    assert est["part_atual"].sum() == pytest.approx(100)
    assert (est["ganham_a"] + est["perdem_a"] <= est["municipios"]).all()
    br = metodologia.estatisticas_vs_atual(comp, "brasil")
    assert len(br) == 1 and br["valor_atual"].iloc[0] == pytest.approx(1000)


def test_atribuicao_por_grupo_soma_valor():
    r = metodologia.simular(base_pequena(), globais(), cen())
    assert r.por_grupo["valor_atribuido"].sum() == pytest.approx(r.municipios["valor"].sum())


def test_classificacoes():
    assert dados.grupo_do_vinculo("010101 VINCULO EMPREGATICIO ESTATUTARIO EFETIVO SERVIDOR PROPRIO") == "estatutario"
    assert dados.grupo_do_vinculo("080400 INTERMEDIADO CELETISTA NAO SE APLICA") == "intermediado"
    assert dados.grupo_do_vinculo("100200 SERVIDOR PUBLICO CEDIDO PARA INICIATIVA PRIVADA EMPREGADO PUBLICO") == "empregado_publico"
    assert dados.grupo_do_vinculo("990000 QUALQUER") == "outros"
    assert dados.categoria_do_cbo("223505 - ENFERMEIRO") == "enfermeiro"
    assert dados.categoria_do_cbo("223570 - PERFUSIONISTA") == "outros"
    assert dados.natureza_do_codigo("1244 - MUNICIPIO") == "publica"
    assert dados.natureza_do_codigo("PÚBLICO") == "publica"
    assert dados.natureza_do_codigo("SEM FINS LUCRATIVOS") == "sem_fins_lucrativos"
    assert dados.natureza_do_codigo("PRIVADO") == "empresarial"
    assert dados.grupo_do_vinculo("010301 VINCULO EMPREGATICIO CONTRATADO TEMPORÁRIO OU POR PRAZO/TEMPO DETERMINADO PUBLICO") == "prazo_determinado"
    assert list(dados.normalizar_cod_ibge(pd.Series(["5300108", "530010", 110001]))) == ["530010", "530010", "110001"]


def test_ivs_numerico_vira_faixa():
    ind = indicadores().drop(columns=["CLASS_IVS", "DS_IVS"]).assign(ivs=[0.55, 0.25, 0.42, 0.18])
    b = dados.montar_base(ind, None, None)
    assert list(b.municipios["fx_ivs"]) == ["muito_alto", "baixo", "alto", "muito_baixo"]


def test_base_padrao_roda():
    b = dados.carregar_padrao()
    assert len(b.municipios) == 5571
    g = globais(orc=b.municipios["valor_atual"].sum())
    r = metodologia.simular(b, g, config.cenario_b_exemplo())
    assert r.municipios["valor"].sum() == pytest.approx(g["orcamento"], rel=1e-9)


def test_repositorio(tmp_path):
    repo = Repositorio(f"sqlite:///{tmp_path/'t.db'}")
    params = {"globais": config.globais_padrao(), "A": config.cenario_a_exemplo(), "B": config.cenario_b_exemplo()}
    sid = repo.salvar("teste", copy.deepcopy(params), {"x": 1.0}, autor="Tiago")
    assert repo.listar()[0]["nome"] == "teste"
    assert repo.obter(sid)["parametros"]["B"]["fatores"]["ied"]["ativo"] is True
    repo.excluir(sid)
    assert repo.listar() == []


def test_completar_globais_antigos():
    g = config.completar_globais({"orcamento": 1.0, "naturezas": ["publica"], "somente_atende_sus": True})
    assert "naturezas" not in g and g["naturezas_sempre"] == ["publica"] and g["outras_se_convenio_sus"]


def test_referencia_do_repasse():
    b = dados.carregar_padrao()
    assert b.referencia == "Maio/2026" and round(b.municipios["valor_atual"].sum(), 2) == 815123217.54


def test_completar_cenario_antigo():
    antigo = {"nome": "x", "pesos_categoria": {}, "pesos_vinculo": {}, "fatores": {}}
    c = config.completar_cenario(antigo)
    assert "ied" in c["fatores"] and "nao_detalhado" in c["pesos_vinculo"]
