"""Núcleo de cálculo da distribuição.

Para cada município *m* e cenário de pesos:

    N*_m   = Σ_c Σ_v  p_c · w_v · N_{m,c,v}         (profissionais ponderados)
    F_m    = Π_k  f_k(categoria do município em k)  (fatores ativos: IVS, IED, porte…)
    S_m    = N*_m · F_m                             (score)
    V⁰_m   = E_g · S_m / Σ_{k∈g} S_k                (rateio dentro do envelope g)
    V¹_m   = λ · V⁰_m + (1 − λ) · Atual*_m           (transição)
    V_m    = max(L_m, c_g · V¹_m)                    (piso mínimo / perda máxima)

onde p_c é o peso da categoria, w_v o peso do grupo de vínculo, E_g o
orçamento do envelope (nacional, região ou UF), Atual*_m o valor atual
reescalado para o orçamento simulado, L_m o limite inferior por município e
c_g a constante que fecha o orçamento do envelope.

Todas as funções são puras (sem Streamlit) para facilitar testes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config
from .dados import Base


@dataclass
class Resultado:
    municipios: pd.DataFrame  # uma linha por município
    por_grupo: pd.DataFrame  # valor atribuído por município × categoria × vínculo
    avisos: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Etapas
# ---------------------------------------------------------------------------
def filtrar_elegiveis(prof: pd.DataFrame, globais: dict) -> pd.DataFrame:
    """Regra padrão: natureza pública OU profissional atende SUS = SIM OU convênio SUS = SIM."""
    sempre = globais.get("naturezas_sempre", ["publica"])
    f = prof["natureza"].isin(sempre)
    if globais.get("outras_se_atende_sus", True):
        f |= prof["atende_sus"]
    if globais.get("outras_se_convenio_sus", True):
        f |= prof["convenio_sus"]
    return prof[f]


def profissionais_ponderados(base: Base, globais: dict, cenario: dict) -> pd.DataFrame:
    """Contagem e contagem ponderada por município × categoria × vínculo."""
    col = globais.get("base_contagem", "vinculos")
    if col == "repasse" or not base.tem_detalhe:
        m = base.municipios
        g = pd.DataFrame({"cod_ibge": m["cod_ibge"], "categoria": "outros", "grupo_vinculo": "nao_detalhado",
                          "quantidade": m["qtd_atual"].fillna(0).astype(float)})
        g = g[g["quantidade"] > 0]
        g["peso_categoria"] = 1.0
        g["peso_vinculo"] = 1.0
    else:
        p = filtrar_elegiveis(base.profissionais, globais)
        g = p.groupby(["cod_ibge", "categoria", "grupo_vinculo"], as_index=False)[col].sum()
        g = g.rename(columns={col: "quantidade"})
        g["peso_categoria"] = g["categoria"].map(cenario["pesos_categoria"]).fillna(0.0)
        g["peso_vinculo"] = g["grupo_vinculo"].map(cenario["pesos_vinculo"]).fillna(0.0)
    g["ponderado"] = g["quantidade"] * g["peso_categoria"] * g["peso_vinculo"]
    return g


def fatores(mun: pd.DataFrame, cenario: dict) -> pd.DataFrame:
    """Multiplicador de cada fator ativo (1,00 para inativos ou sem informação)."""
    out = pd.DataFrame(index=mun.index)
    for k in config.FATORES:
        f = cenario.get("fatores", {}).get(k, {})
        if f.get("ativo"):
            out[f"fator_{k}"] = mun[f"fx_{k}"].map(f.get("pesos", {})).fillna(1.0).astype(float)
        else:
            out[f"fator_{k}"] = 1.0
    out["fator_total"] = out.prod(axis=1)
    return out


def _chave_envelope(mun: pd.DataFrame, escopo: str) -> pd.Series:
    if escopo == "uf":
        return mun["uf"]
    if escopo == "regiao":
        return mun["regiao"]
    return pd.Series("BR", index=mun.index)


def _fechar_orcamento(valor: np.ndarray, piso: np.ndarray, total: float) -> tuple[np.ndarray, bool]:
    """Resolve V = max(L, c·valor) com ΣV = total. Retorna (V, viável)."""
    if total <= 0:
        return np.zeros_like(valor), True
    if piso.sum() >= total:  # pisos sozinhos estouram o orçamento: rateia proporcional aos pisos
        return piso * total / piso.sum(), False
    if valor.sum() <= 0:
        return piso + (total - piso.sum()) * (piso > 0) / max((piso > 0).sum(), 1), True
    fixo = np.zeros(len(valor), dtype=bool)
    for _ in range(200):
        livre = ~fixo
        resto = total - piso[fixo].sum()
        base_livre = valor[livre].sum()
        c = resto / base_livre if base_livre > 0 else 0.0
        novo_fixo = piso > c * valor
        if (novo_fixo == fixo).all():
            break
        fixo = novo_fixo | fixo
    out = np.where(fixo, piso, c * valor)
    return out, True


# ---------------------------------------------------------------------------
# Simulação
# ---------------------------------------------------------------------------
def simular(base: Base, globais: dict, cenario: dict) -> Resultado:
    avisos: list[str] = []
    mun = base.municipios.copy()
    orcamento = float(globais.get("orcamento") or 0)
    escopo = globais.get("escopo", "nacional")
    tem_atual = base.tem_valor_atual

    if escopo != "nacional" and not tem_atual:
        avisos.append("Escopo por UF/região exige 'valor_atual' na base de municípios — usado escopo nacional.")
        escopo = "nacional"

    grupos = profissionais_ponderados(base, globais, cenario)
    agg = grupos.groupby("cod_ibge").agg(n_base=("quantidade", "sum"), n_ponderado=("ponderado", "sum"))
    mun = mun.merge(agg, left_on="cod_ibge", right_index=True, how="left")
    mun[["n_base", "n_ponderado"]] = mun[["n_base", "n_ponderado"]].fillna(0.0)

    elegivel = mun["n_ponderado"] > 0
    mun = pd.concat([mun, fatores(mun, cenario)], axis=1)
    mun["score"] = mun["n_ponderado"] * mun["fator_total"]

    # Valor atual reescalado para o orçamento simulado (permite comparar mesma "massa")
    if tem_atual:
        atual = mun["valor_atual"].fillna(0.0)
        soma_atual = atual.sum()
        mun["atual_escalado"] = atual * (orcamento / soma_atual) if soma_atual > 0 else 0.0
    else:
        mun["atual_escalado"] = 0.0

    env = _chave_envelope(mun, escopo)
    if escopo == "nacional":
        orc_env = pd.Series(orcamento, index=mun.index)
    else:
        orc_env = mun.groupby(env)["atual_escalado"].transform("sum")

    soma_score_env = mun.groupby(env)["score"].transform("sum")
    mun["valor_regra"] = np.where(soma_score_env > 0, orc_env * mun["score"] / soma_score_env.replace(0, np.nan), 0.0)
    mun["valor_regra"] = mun["valor_regra"].fillna(0.0)

    # Transição
    lam = float(cenario.get("transicao", 1.0))
    if tem_atual and lam < 1:
        mun["valor_transicao"] = lam * mun["valor_regra"] + (1 - lam) * mun["atual_escalado"]
    else:
        mun["valor_transicao"] = mun["valor_regra"]

    # Limites inferiores
    minimo = float(cenario.get("minimo_municipio") or 0)
    piso = np.where(elegivel, minimo, 0.0)
    perda = cenario.get("perda_maxima_pct")
    if tem_atual and perda is not None and not (isinstance(perda, float) and math.isnan(perda)):
        piso = np.maximum(piso, mun["atual_escalado"].to_numpy() * (1 - float(perda) / 100))

    valor = np.zeros(len(mun))
    inviaveis = []
    for chave, idx in mun.groupby(env).indices.items():
        v, ok = _fechar_orcamento(mun["valor_transicao"].to_numpy()[idx], piso[idx], float(orc_env.iloc[idx[0]]))
        valor[idx] = v
        if not ok:
            inviaveis.append(str(chave))
    if inviaveis:
        avisos.append(
            "O piso mínimo/limite de perda soma mais que o orçamento em: "
            + ", ".join(inviaveis[:10])
            + (" …" if len(inviaveis) > 10 else "")
            + ". Os limites foram reduzidos proporcionalmente."
        )
    mun["valor"] = valor
    # Município cujo valor foi definido pelo piso mínimo ou pelo limite de perda
    mun["limitado"] = (piso > 0) & np.isclose(valor, piso, rtol=1e-9, atol=0.01)

    mun["participacao"] = mun["valor"] / orcamento if orcamento > 0 else 0.0
    mun["valor_por_profissional"] = np.where(mun["n_base"] > 0, mun["valor"] / mun["n_base"].replace(0, np.nan), np.nan)
    mun["valor_per_capita"] = np.where(mun["populacao"] > 0, mun["valor"] / mun["populacao"].replace(0, np.nan), np.nan)
    mun["rank"] = mun["valor"].rank(ascending=False, method="min").astype(int)

    # Atribuição do valor de cada município aos grupos (proporcional ao ponderado)
    por_grupo = grupos.merge(mun[["cod_ibge", "valor", "n_ponderado"]], on="cod_ibge", how="left")
    por_grupo["valor_atribuido"] = np.where(
        por_grupo["n_ponderado"] > 0, por_grupo["valor"] * por_grupo["ponderado"] / por_grupo["n_ponderado"], 0.0
    )
    return Resultado(mun, por_grupo, avisos)


# ---------------------------------------------------------------------------
# Indicadores e comparações
# ---------------------------------------------------------------------------
def indicadores(res: Resultado) -> dict:
    m = res.municipios
    total = m["valor"].sum()
    com = m[m["valor"] > 0]
    ivs_alto = m[m["fx_ivs"].isin(["alto", "muito_alto"])]
    pg = res.por_grupo
    estaveis = pg[pg["grupo_vinculo"].isin(["estatutario", "empregado_publico"])]["valor_atribuido"].sum()
    baixo = m[m["fx_ivs"].isin(["muito_baixo", "baixo"])]
    pp_alto = ivs_alto["valor"].sum() / ivs_alto["n_base"].sum() if ivs_alto["n_base"].sum() else np.nan
    pp_baixo = baixo["valor"].sum() / baixo["n_base"].sum() if baixo["n_base"].sum() else np.nan
    ordenado = np.sort(m["valor"].to_numpy())[::-1]
    top10 = ordenado[: max(1, int(len(ordenado) * 0.10))].sum()
    return {
        "total": total,
        "municipios_com_recurso": int((m["valor"] > 0).sum()),
        "pct_ivs_alto": ivs_alto["valor"].sum() / total * 100 if total else 0.0,
        "pct_vinculo_estavel": estaveis / total * 100 if total else 0.0,
        "valor_medio_profissional": total / m["n_base"].sum() if m["n_base"].sum() else 0.0,
        "razao_prof_ivs": pp_alto / pp_baixo if pp_baixo else np.nan,
        "pct_top10": top10 / total * 100 if total else 0.0,
        "gini_per_capita": gini(com["valor_per_capita"].dropna().to_numpy()),
    }


def gini(x: np.ndarray) -> float:
    x = np.sort(x[np.isfinite(x)])
    if len(x) == 0 or x.sum() == 0:
        return 0.0
    n = len(x)
    return float((2 * np.arange(1, n + 1) - n - 1).dot(x) / (n * x.sum()))


def comparar(res_a: Resultado, res_b: Resultado) -> pd.DataFrame:
    cols = ["cod_ibge", "municipio", "uf", "regiao", "populacao"] + [f"fx_{k}" for k in config.FATORES] + ["n_base"]
    a = res_a.municipios
    df = a[cols].copy()
    df["brasil"] = "Brasil"
    if "atual_escalado" in a and a["atual_escalado"].sum() > 0:
        df["valor_atual"] = a["atual_escalado"]
    for sufixo, r in (("a", res_a), ("b", res_b)):
        m = r.municipios
        df[f"score_{sufixo}"] = m["score"].to_numpy()
        df[f"valor_{sufixo}"] = m["valor"].to_numpy()
        df[f"por_prof_{sufixo}"] = m["valor_por_profissional"].to_numpy()
        df[f"rank_{sufixo}"] = m["rank"].to_numpy()
    df["dif_b_a"] = df["valor_b"] - df["valor_a"]
    df["dif_b_a_pct"] = np.where(df["valor_a"] > 0, df["dif_b_a"] / df["valor_a"].replace(0, np.nan) * 100, np.nan)
    if "valor_atual" in df:
        for s_ in ("a", "b"):
            df[f"dif_{s_}_atual"] = df[f"valor_{s_}"] - df["valor_atual"]
            df[f"dif_{s_}_atual_pct"] = np.where(df["valor_atual"] > 0,
                                                 df[f"dif_{s_}_atual"] / df["valor_atual"].replace(0, np.nan) * 100, np.nan)
    return df


def estatisticas_vs_atual(comp: pd.DataFrame, por: str, tolerancia: float = 1.0) -> pd.DataFrame:
    """Estatísticas das diferenças entre A/B e o valor atual, por grupo.

    ``tolerancia`` (R$): diferenças menores que isso contam como "sem mudança".
    """
    linhas = []
    for grupo, d in comp.groupby(por, observed=True, dropna=False):
        lin = {
            por: grupo, "municipios": len(d), "populacao": d["populacao"].sum(),
            "profissionais": d["n_base"].sum(), "valor_atual": d["valor_atual"].sum(),
        }
        for s_ in ("a", "b"):
            dif = d[f"dif_{s_}_atual"]
            pct = d[f"dif_{s_}_atual_pct"].replace([np.inf, -np.inf], np.nan).dropna()
            lin[f"valor_{s_}"] = d[f"valor_{s_}"].sum()
            lin[f"dif_{s_}"] = dif.sum()
            lin[f"dif_{s_}_pct"] = dif.sum() / lin["valor_atual"] * 100 if lin["valor_atual"] else np.nan
            lin[f"ganham_{s_}"] = int((dif > tolerancia).sum())
            lin[f"perdem_{s_}"] = int((dif < -tolerancia).sum())
            lin[f"mediana_pct_{s_}"] = pct.median() if len(pct) else np.nan
            lin[f"p10_pct_{s_}"] = pct.quantile(0.10) if len(pct) else np.nan
            lin[f"p90_pct_{s_}"] = pct.quantile(0.90) if len(pct) else np.nan
            lin[f"maior_ganho_{s_}"] = dif.max()
            lin[f"maior_perda_{s_}"] = dif.min()
        for c in ("atual", "a", "b"):
            v = lin["valor_atual"] if c == "atual" else lin[f"valor_{c}"]
            lin[f"per_capita_{c}"] = v / lin["populacao"] if lin["populacao"] else np.nan
            lin[f"por_prof_{c}"] = v / lin["profissionais"] if lin["profissionais"] else np.nan
        linhas.append(lin)
    out = pd.DataFrame(linhas)
    for c in ("atual", "a", "b"):
        col = "valor_atual" if c == "atual" else f"valor_{c}"
        out[f"part_{c}"] = out[col] / comp[col].sum() * 100
    return out


def agregar(comp: pd.DataFrame, por: str) -> pd.DataFrame:
    cols = [c for c in ["valor_atual", "valor_a", "valor_b"] if c in comp]
    g = comp.groupby(por, observed=True).agg(
        municipios=("cod_ibge", "count"), profissionais=("n_base", "sum"), populacao=("populacao", "sum"),
        **{c: (c, "sum") for c in cols},
    )
    for c in cols:
        g[f"{c}_por_prof"] = g[c] / g["profissionais"].replace(0, np.nan)
        g[f"{c}_pct"] = g[c] / g[c].sum() * 100
    g["dif_b_a"] = g["valor_b"] - g["valor_a"]
    return g.reset_index()


def decompor_diferenca(res: Resultado, cod_1: str, cod_2: str) -> dict:
    """Explica por que o município 1 tem score diferente do 2 (decomposição em log)."""
    m = res.municipios.set_index("cod_ibge")
    a, b = m.loc[cod_1], m.loc[cod_2]

    def lr(x, y):
        return math.log(x / y) if x > 0 and y > 0 else float("nan")

    partes = {"Profissionais ponderados": lr(a["n_ponderado"], b["n_ponderado"])}
    for k, f in config.FATORES.items():
        if a[f"fator_{k}"] != 1 or b[f"fator_{k}"] != 1:
            partes[f["rotulo"].split(" —")[0]] = lr(a[f"fator_{k}"], b[f"fator_{k}"])
    return {"m1": a, "m2": b, "partes_log": partes, "razao_score": a["score"] / b["score"] if b["score"] else float("nan")}


def descrever_cenario(c: dict) -> list[str]:
    linhas = []
    for k, v in c["pesos_vinculo"].items():
        linhas.append(f"{config.GRUPOS_VINCULO.get(k, k)}: {v:.2f}")
    return linhas
