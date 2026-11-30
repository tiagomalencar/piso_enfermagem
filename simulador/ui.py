"""Formatação, gráficos e exportação usados pela interface."""

from __future__ import annotations

import io
import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from . import config

COR_A = "#2563EB"
COR_B = "#EA580C"
COR_ATUAL = "#94A3B8"
COR_POS = "#15803D"
COR_NEG = "#B91C1C"

DIMENSOES = {
    "brasil": "Brasil",
    "regiao": "Região",
    "uf": "UF",
    "fx_ivs": "IVS",
    "fx_ied": "IED",
    "fx_porte": "Porte populacional",
    "fx_amazonia": "Amazônia Legal",
    "fx_cobertura_ans": "Cobertura ANS",
    "fx_capital": "Capital",
}
ORDEM_REGIAO = ["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"]


def rotulos_dim(dim: str) -> dict:
    if dim.startswith("fx_"):
        return dict(config.FATORES[dim[3:]]["categorias"])
    return {}


def ordem_dim(dim: str, valores) -> list:
    if dim.startswith("fx_"):
        ordem = [c for c, _ in config.FATORES[dim[3:]]["categorias"]]
    elif dim == "regiao":
        ordem = ORDEM_REGIAO
    else:
        ordem = sorted(v for v in valores if isinstance(v, str))
    resto = [v for v in valores if v not in ordem]
    return [v for v in ordem if v in set(valores)] + resto


def rotular(dim: str, valores) -> list[str]:
    r = rotulos_dim(dim)
    return [r.get(v, "Sem informação" if v is None or (isinstance(v, float) and np.isnan(v)) else v) for v in valores]


def num(x: float, casas: int = 0) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "–"
    s = f"{x:,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def brl(x: float, compacto: bool = True) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "–"
    sinal = "-" if x < 0 else ""
    a = abs(x)
    if compacto:
        if a >= 1e9:
            return f"{sinal}R$ {num(a / 1e9, 2)} bi"
        if a >= 1e6:
            return f"{sinal}R$ {num(a / 1e6, 1)} mi"
        if a >= 1e4:
            return f"{sinal}R$ {num(a / 1e3, 1)} mil"
    return f"{sinal}R$ {num(a, 2)}"


def pct(x: float, casas: int = 1) -> str:
    return "–" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{num(x, casas)}%"


def _layout(fig: go.Figure, altura: int = 360, **kw) -> go.Figure:
    fig.update_layout(
        height=altura,
        margin=dict(l=10, r=10, t=30, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        font=dict(family="Inter, Segoe UI, sans-serif", size=12),
        plot_bgcolor="white",
        separators=",.",
        **kw,
    )
    fig.update_xaxes(gridcolor="#EEF2F7", zerolinecolor="#CBD5E1")
    fig.update_yaxes(gridcolor="#EEF2F7", zerolinecolor="#CBD5E1")
    return fig


def grafico_pesos(itens: list[str], a: list[float], b: list[float], titulo: str = "") -> go.Figure:
    """Barras horizontais com o peso relativo (%) de cada item em A e B."""
    sa, sb = sum(a) or 1, sum(b) or 1
    ra = [x / sa * 100 for x in a]
    rb = [x / sb * 100 for x in b]
    fig = go.Figure()
    fig.add_bar(y=itens, x=ra, orientation="h", name="Cenário A", marker_color=COR_A,
                text=[f"{v:.0f}%" for v in ra], textposition="outside")
    fig.add_bar(y=itens, x=rb, orientation="h", name="Cenário B", marker_color=COR_B,
                text=[f"{v:.0f}%" for v in rb], textposition="outside")
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(ticksuffix="%", range=[0, max(ra + rb + [1]) * 1.3])
    return _layout(fig, altura=max(220, 46 * len(itens)), barmode="group", title=titulo, bargap=0.25, showlegend=False)


def grafico_multiplicadores(itens: list[str], a: list[float], b: list[float], titulo: str = "") -> go.Figure:
    fig = go.Figure()
    fig.add_bar(x=itens, y=a, name="Cenário A", marker_color=COR_A, hovertemplate="%{x}: %{y:.2f}<extra>A</extra>")
    fig.add_bar(x=itens, y=b, name="Cenário B", marker_color=COR_B, hovertemplate="%{x}: %{y:.2f}<extra>B</extra>")
    fig.add_hline(y=1, line_dash="dot", line_color="#64748B")
    vals = [v for v in a + b if v == v]
    lo = min(vals + [1]) * 0.85
    fig.update_yaxes(range=[lo, max(vals + [1]) * 1.08])
    fig.update_xaxes(tickangle=-20)
    return _layout(fig, altura=280, barmode="group", title=titulo)


def grafico_agregado(ag: pd.DataFrame, por: str, metrica: str) -> go.Figure:
    x = rotular(por, ag[por])
    fig = go.Figure()
    sufixo = {"total": "", "por_prof": "_por_prof", "pct": "_pct"}[metrica]
    if f"valor_atual{sufixo}" in ag:
        fig.add_bar(x=x, y=ag[f"valor_atual{sufixo}"], name="Atual", marker_color=COR_ATUAL)
    fig.add_bar(x=x, y=ag[f"valor_a{sufixo}"], name="Cenário A", marker_color=COR_A)
    fig.add_bar(x=x, y=ag[f"valor_b{sufixo}"], name="Cenário B", marker_color=COR_B)
    titulo_y = {"total": "R$", "por_prof": "R$ por profissional", "pct": "% do orçamento"}[metrica]
    fig.update_yaxes(title=titulo_y)
    return _layout(fig, altura=380, barmode="group")


def grafico_diferenca(nomes: list[str], valores: list[float], titulo: str) -> go.Figure:
    cores = [COR_POS if v >= 0 else COR_NEG for v in valores]
    fig = go.Figure(go.Bar(x=valores, y=nomes, orientation="h", marker_color=cores,
                           text=[f"{v:+.3f}" for v in valores], textposition="outside"))
    fig.update_yaxes(autorange="reversed")
    return _layout(fig, altura=max(200, 60 * len(nomes)), title=titulo, showlegend=False)


def grafico_histograma_delta(comp: pd.DataFrame) -> go.Figure:
    d = comp["dif_b_a_pct"].replace([np.inf, -np.inf], np.nan).dropna().clip(-100, 100)
    fig = go.Figure(go.Histogram(x=d, nbinsx=60, marker_color="#64748B"))
    fig.add_vline(x=0, line_color="#0F172A")
    fig.update_xaxes(title="Variação B vs A (%) — limitada a ±100%")
    fig.update_yaxes(title="Municípios")
    return _layout(fig, altura=300, showlegend=False)


def grafico_vinculos(por_grupo_a: pd.DataFrame, por_grupo_b: pd.DataFrame) -> go.Figure:
    ga = por_grupo_a.groupby("grupo_vinculo")["valor_atribuido"].sum()
    gb = por_grupo_b.groupby("grupo_vinculo")["valor_atribuido"].sum()
    ordem = [k for k in config.GRUPOS_VINCULO if ga.get(k, 0) > 0 or gb.get(k, 0) > 0]
    nomes = [config.GRUPOS_VINCULO[k] for k in ordem]
    va = [ga.get(k, 0) / ga.sum() * 100 for k in ordem]
    vb = [gb.get(k, 0) / gb.sum() * 100 for k in ordem]
    fig = go.Figure()
    fig.add_bar(y=nomes, x=va, orientation="h", name="Cenário A", marker_color=COR_A, text=[f"{v:.1f}%" for v in va], textposition="outside")
    fig.add_bar(y=nomes, x=vb, orientation="h", name="Cenário B", marker_color=COR_B, text=[f"{v:.1f}%" for v in vb], textposition="outside")
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(ticksuffix="%", title="% do orçamento", range=[0, max(va + vb + [1]) * 1.2])
    return _layout(fig, altura=max(280, 42 * len(nomes)), barmode="group")


def grafico_dif_grupos(est: pd.DataFrame, dim: str) -> go.Figure:
    x = rotular(dim, est[dim])
    fig = go.Figure()
    for s_, nome, cor in (("a", "Cenário A", COR_A), ("b", "Cenário B", COR_B)):
        fig.add_bar(x=x, y=est[f"dif_{s_}_pct"], name=nome, marker_color=cor,
                    text=[f"{v:+.1f}%" for v in est[f"dif_{s_}_pct"]], textposition="outside",
                    customdata=est[f"dif_{s_}"], hovertemplate="%{x}<br>%{y:+.1f}%<br>R$ %{customdata:,.0f}<extra>" + nome + "</extra>")
    fig.add_hline(y=0, line_color="#0F172A", line_width=1)
    fig.update_yaxes(title="Variação do total do grupo vs atual (%)", ticksuffix="%")
    return _layout(fig, altura=400, barmode="group")


def grafico_box_variacao(comp: pd.DataFrame, dim: str) -> go.Figure:
    d = comp[comp["valor_atual"] > 0]
    ordem = ordem_dim(dim, list(d[dim].dropna().unique()))
    rot = rotulos_dim(dim)
    fig = go.Figure()
    for s_, nome, cor in (("a", "Cenário A", COR_A), ("b", "Cenário B", COR_B)):
        y = d[f"dif_{s_}_atual_pct"].clip(-100, 200)
        fig.add_box(x=d[dim].map(lambda v: rot.get(v, v)), y=y, name=nome, marker_color=cor, boxpoints=False)
    fig.add_hline(y=0, line_color="#0F172A", line_width=1)
    fig.update_xaxes(categoryorder="array", categoryarray=[rot.get(v, v) for v in ordem])
    fig.update_yaxes(title="Variação por município vs atual (%)", ticksuffix="%")
    return _layout(fig, altura=400, boxmode="group")


def grafico_ganha_perde(est: pd.DataFrame, dim: str, s_: str) -> go.Figure:
    x = rotular(dim, est[dim])
    sem = est["municipios"] - est[f"ganham_{s_}"] - est[f"perdem_{s_}"]
    fig = go.Figure()
    fig.add_bar(x=x, y=est[f"ganham_{s_}"], name="Ganham", marker_color=COR_POS)
    fig.add_bar(x=x, y=sem, name="Sem mudança", marker_color="#CBD5E1")
    fig.add_bar(x=x, y=est[f"perdem_{s_}"], name="Perdem", marker_color=COR_NEG)
    fig.update_yaxes(title="Municípios")
    return _layout(fig, altura=340, barmode="stack")


def grafico_atual_vs_novo(comp: pd.DataFrame, s_: str) -> go.Figure:
    d = comp[(comp["valor_atual"] > 0) & (comp[f"valor_{s_}"] > 0)]
    cor = COR_A if s_ == "a" else COR_B
    fig = go.Figure()
    fig.add_scattergl(x=d["valor_atual"], y=d[f"valor_{s_}"], mode="markers",
                      marker=dict(color=cor, size=5, opacity=0.45),
                      text=d["municipio"] + " (" + d["uf"] + ")",
                      hovertemplate="%{text}<br>Atual R$ %{x:,.0f}<br>Novo R$ %{y:,.0f}<extra></extra>", showlegend=False)
    lo, hi = d[["valor_atual", f"valor_{s_}"]].min().min(), d[["valor_atual", f"valor_{s_}"]].max().max()
    fig.add_scatter(x=[lo, hi], y=[lo, hi], mode="lines", line=dict(color="#0F172A", dash="dot"), name="Sem mudança")
    fig.update_xaxes(title="Repasse atual (R$)", type="log")
    fig.update_yaxes(title=f"Cenário {s_.upper()} (R$)", type="log")
    return _layout(fig, altura=380)


def _achatar(d: dict, prefixo: str = "") -> list[tuple[str, object]]:
    out = []
    for k, v in d.items():
        chave = f"{prefixo}.{k}" if prefixo else str(k)
        if isinstance(v, dict):
            out += _achatar(v, chave)
        else:
            out.append((chave, json.dumps(v, ensure_ascii=False) if isinstance(v, list) else v))
    return out


def exportar_excel(planilhas: dict[str, pd.DataFrame], parametros: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter") as xw:
        for nome, df in planilhas.items():
            df.to_excel(xw, sheet_name=nome[:31], index=False)
        linhas = [(bloco, k, v) for bloco in ("globais", "A", "B") for k, v in _achatar(parametros[bloco])]
        pd.DataFrame(linhas, columns=["bloco", "parametro", "valor"]).to_excel(xw, sheet_name="Parametros", index=False)
        for ws in xw.sheets.values():
            ws.set_column(0, 40, 16)
    return buf.getvalue()
