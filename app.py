"""SimPiso — Simulador de distribuição de recursos do Piso da Enfermagem.

Execute localmente com:
    streamlit run app.py
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # garante que a pasta simulador/ seja encontrada

from simulador import config, dados, metodologia, ui  # noqa: E402
from simulador.persistencia import Repositorio

st.set_page_config(page_title="SimPiso · Piso da Enfermagem", page_icon="🩺", layout="wide")
ss = st.session_state
RAIZ = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# Estilo
# ---------------------------------------------------------------------------
st.markdown(
    """
<style>
  .block-container {padding-top: 3rem; max-width: 1560px;}
  .sp-header {background:#14213d; color:#fff; border-radius:10px; padding:14px 22px; display:flex;
              align-items:center; justify-content:space-between; margin-bottom:6px;}
  .sp-logo {font-size:1.6rem; font-weight:300; letter-spacing:.5px;}
  .sp-logo b {color:#7cb2ff; font-weight:800;}
  .sp-logo small {display:block; font-size:.62rem; opacity:.7; margin-top:-4px; letter-spacing:.3px;}
  .sp-title {font-size:1.15rem; font-weight:700; margin-left:24px;}
  .sp-badge {background:#3b6fd8; border-radius:4px; font-size:.7rem; padding:1px 6px; margin-left:6px;}
  .sp-fict {background:#f59e0b; color:#1f2937; border-radius:4px; font-size:.72rem; padding:2px 7px; font-weight:700;}
  .sp-src {font-size:.8rem; opacity:.9; text-align:right; line-height:1.5;}
  .sp-card {border:1px solid #e5e9f0; border-radius:10px; padding:14px 16px; background:#fff;}
  .sp-kpi-l {font-size:.78rem; color:#475569;} .sp-kpi-v {font-size:1.35rem; font-weight:700;}
  .sp-a {color:#2563EB;} .sp-b {color:#EA580C;} .sp-muted {color:#64748b; font-size:.82rem;}
  .sp-pos {color:#15803D; font-weight:700;} .sp-neg {color:#B91C1C; font-weight:700;}
  .sp-explica {border-left:4px solid #2563EB; background:#f5f8ff; padding:10px 14px; border-radius:6px; margin:6px 0 12px;}
  div[data-testid="stMetricValue"] {font-size:1.3rem;}
  .stTabs [data-baseweb="tab-list"] {gap: 6px;}
  .stTabs [data-baseweb="tab"] {font-weight:600;}
</style>
""",
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Senha opcional (defina APP_SENHA no Render)
# ---------------------------------------------------------------------------
_senha = os.environ.get("APP_SENHA", "")
if _senha and not ss.get("autenticado"):
    st.markdown("### 🔒 SimPiso — acesso restrito")
    with st.form("login"):
        s = st.text_input("Senha", type="password")
        if st.form_submit_button("Entrar"):
            if s == _senha:
                ss.autenticado = True
                st.rerun()
            st.error("Senha incorreta.")
    st.stop()


# ---------------------------------------------------------------------------
# Dados
# ---------------------------------------------------------------------------
class _Arq:  # imita um arquivo enviado para reaproveitar dados.ler_tabela
    def __init__(self, nome: str, conteudo: bytes):
        self.name, self._b = nome, conteudo

    def read(self):
        return self._b


@st.cache_resource(show_spinner="Carregando bases…", max_entries=6)
def carregar_base(chave: str, _arquivos: dict) -> dados.Base:
    tabelas = {k: (dados.ler_tabela(_Arq(*v[:2])) if v else None) for k, v in _arquivos.items()}
    origens = {k: (v[0] if v else "—") for k, v in _arquivos.items()}
    ficticio = {k: bool(v and v[2]) for k, v in _arquivos.items()}
    return dados.montar_base(tabelas["indicadores"], tabelas["repasse"], tabelas["profissionais"], origens, ficticio)


@st.cache_resource
def repositorio() -> Repositorio:
    return Repositorio()


def _j(x: dict) -> str:
    return json.dumps(x, sort_keys=True, default=float)


@st.cache_resource(show_spinner="Simulando…", max_entries=16)
def calcular(_base: dados.Base, assinatura: str, gj: str, aj: str, bj: str) -> dict:
    """Roda A e B e prepara a comparação. Só é refeito quando os parâmetros simulados mudam."""
    res_a = metodologia.simular(_base, json.loads(gj), json.loads(aj))
    res_b = metodologia.simular(_base, json.loads(gj), json.loads(bj))
    comp = metodologia.comparar(res_a, res_b)
    ind_atual = None
    if "valor_atual" in comp:
        ma = res_a.municipios.assign(valor=res_a.municipios["atual_escalado"])
        ind_atual = metodologia.indicadores(metodologia.Resultado(ma, res_a.por_grupo.assign(valor_atribuido=0)))
    return {"res_a": res_a, "res_b": res_b, "comp": comp, "ind_a": metodologia.indicadores(res_a),
            "ind_b": metodologia.indicadores(res_b), "ind_atual": ind_atual}


@st.cache_resource(max_entries=64)
def estatisticas_cache(_comp: pd.DataFrame, chave: str, dim: str) -> pd.DataFrame:
    return metodologia.estatisticas_vs_atual(_comp, dim)


@st.cache_data(show_spinner="Preparando o Excel…", max_entries=16)
def excel_cache(_planilhas: dict, _params: dict, chave: str) -> bytes:
    return ui.exportar_excel(_planilhas, _params)


ROTULOS_ARQ = {
    "indicadores": ("Indicadores municipais", "Base_BR: município, UF, região, população, porte, IED, IVS, Amazônia, ANS…"),
    "repasse": ("Repasse atual (mês)", "Município (código IBGE ou nome + UF), valor repassado e quantidade de enfermeiros"),
    "profissionais": ("Profissionais por vínculo (ElastiCNES)", "Gerado por scripts/preparar_dados_cnes.py — opcional"),
}

# ---------------------------------------------------------------------------
# Barra lateral: bases
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🗂️ Bases de dados")
    st.caption("O app usa os arquivos da pasta `dados/`. Envie um arquivo abaixo para substituí-lo nesta sessão.")
    arquivos, partes_chave = {}, []
    for slot, nome_padrao in dados.ARQUIVOS.items():
        rot, ajuda = ROTULOS_ARQ[slot]
        caminho, fict = dados.achar_arquivo(nome_padrao)
        up = st.file_uploader(rot, type=["csv", "xlsx", "gz"], key=f"up_{slot}", help=ajuda)
        if up is not None:
            arquivos[slot] = (up.name, up.getvalue(), False)
            partes_chave.append(f"{slot}:{up.file_id}")
            st.caption(f"↑ usando **{up.name}** (enviado)")
        elif caminho:
            arquivos[slot] = (caminho.name, caminho.read_bytes(), fict)
            partes_chave.append(f"{slot}:{caminho.name}:{caminho.stat().st_mtime_ns}")
            st.caption(f"{'🟧 FICTÍCIO · ' if fict else '✅ '}`{caminho.name}`")
        else:
            arquivos[slot] = None
            partes_chave.append(f"{slot}:-")
            st.caption("— não encontrado")
    try:
        base = carregar_base(hashlib.sha1("|".join(partes_chave).encode()).hexdigest(), arquivos)
    except (ValueError, FileNotFoundError) as e:
        st.error(str(e))
        st.stop()
    for a in base.avisos:
        st.warning(a, icon="⚠️")
    st.divider()
    repo = repositorio()
    st.caption("💾 Simulações salvas no banco Postgres." if repo.persistente else
               "💾 Simulações em SQLite local. No Render, use `DATABASE_URL` (Postgres) para não perdê-las a cada deploy.")

# ---------------------------------------------------------------------------
# Estado
# ---------------------------------------------------------------------------
total_mes = float(base.municipios["valor_atual"].sum())
FATORES_DISP = dados.fatores_disponiveis(base.municipios)
BASES_DISP = list(config.BASES_CONTAGEM) if base.tem_detalhe else ["repasse"]
if not base.municipios["qtd_atual"].fillna(0).gt(0).any():
    BASES_DISP = [b for b in BASES_DISP if b != "repasse"]

if ss.get("assinatura_base") != base.assinatura:
    g = config.completar_globais(ss.get("globais") or config.globais_padrao())
    g["orcamento"] = round(total_mes, 2) if total_mes > 0 else (g["orcamento"] or 600_000_000.0)
    if g["base_contagem"] not in BASES_DISP:
        g["base_contagem"] = BASES_DISP[0]
    if not base.tem_valor_atual:
        g["escopo"] = "nacional"
    ss.globais = g
    ss.assinatura_base = base.assinatura
    ss.versao = ss.get("versao", 0) + 1
ss.setdefault("A", config.cenario_a_exemplo())
ss.setdefault("B", config.cenario_b_exemplo())
ss.setdefault("versao", 0)


def _novo_estado():
    ss.versao += 1
    ss.ultima_simulacao = datetime.now().strftime("%d/%m %H:%M:%S")


def copiar(origem: str, destino: str):
    nome = ss[destino]["nome"]
    ss[destino] = copy.deepcopy(ss[origem])
    ss[destino]["nome"] = nome
    _novo_estado()


def restaurar():
    ss.A, ss.B = config.cenario_a_exemplo(), config.cenario_b_exemplo()
    g = config.globais_padrao()
    g["orcamento"] = round(total_mes, 2) if total_mes > 0 else 600_000_000.0
    g["base_contagem"] = g["base_contagem"] if g["base_contagem"] in BASES_DISP else BASES_DISP[0]
    ss.globais = g
    _novo_estado()


def usar_total_mes():
    ss.globais["orcamento"] = round(total_mes, 2)
    _novo_estado()


V = ss.versao

# ---------------------------------------------------------------------------
# Cabeçalho
# ---------------------------------------------------------------------------
fict_txt = " · ".join(ROTULOS_ARQ[k][0].split(" (")[0] for k, v in base.ficticio.items() if v)
st.markdown(
    f"""
<div class="sp-header">
  <div style="display:flex;align-items:center">
    <div class="sp-logo">Sim<b>Piso</b><small>Simulador do Piso da Enfermagem</small></div>
    <div class="sp-title">Distribuição de recursos aos municípios <span class="sp-badge">v2</span></div>
  </div>
  <div class="sp-src">{'<span class="sp-fict">DADOS FICTÍCIOS: ' + fict_txt + '</span><br>' if fict_txt else ''}
  {ui.num(len(base.municipios))} municípios · repasse atual {ui.brl(total_mes)}{' (' + base.referencia + ')' if base.referencia else ''} ·
  {ui.num(base.profissionais['vinculos'].sum()) + ' vínculos' if base.tem_detalhe else 'sem detalhe de vínculo'}</div>
</div>
""",
    unsafe_allow_html=True,
)

abas = st.tabs(["⚖️ 1. Pesos e parâmetros", "📈 2. Atual × A × B", "📋 3. Por município", "📊 4. Comparar A × B",
                "🔍 5. Explicar município", "💾 6. Simulações salvas", "📘 7. Dados e metodologia"])


# ---------------------------------------------------------------------------
# Editor de pesos (tabela A | B)
# ---------------------------------------------------------------------------
def _get(cen: str, caminho: tuple) -> dict:
    d = ss[cen]
    for p in caminho:
        d = d[p]
    return d


def _aplicar_edicoes(chave: str, codigos: list[str], caminho: tuple):
    est = ss.get(chave)
    if not est:
        return
    for idx, mud in est.get("edited_rows", {}).items():
        cod = codigos[int(idx)]
        for col, cen in (("Peso A", "A"), ("Peso B", "B")):
            if col in mud:
                _get(cen, caminho)[cod] = float(mud[col] or 0.0)


def editor_pesos(caminho: tuple, itens: dict[str, str], chave: str, extra: pd.DataFrame | None = None,
                 maximo: float = 5.0, mostrar_pct: bool = True):
    codigos = list(itens)
    k = f"{chave}_{V}"
    _aplicar_edicoes(k, codigos, caminho)
    a = [float(_get("A", caminho).get(c, 0.0)) for c in codigos]
    b = [float(_get("B", caminho).get(c, 0.0)) for c in codigos]
    df = pd.DataFrame({"Item": list(itens.values())})
    if extra is not None:
        df = pd.concat([df, extra.reset_index(drop=True)], axis=1)
    df["Peso A"] = a
    if mostrar_pct:
        df["A (%)"] = [x / (sum(a) or 1) * 100 for x in a]
    df["Peso B"] = b
    if mostrar_pct:
        df["B (%)"] = [x / (sum(b) or 1) * 100 for x in b]
    cc = {
        "Item": st.column_config.TextColumn(width=230 if mostrar_pct else 260, disabled=True),
        "Qtd.": st.column_config.NumberColumn(width=78, format="localized"),
        "Municípios": st.column_config.NumberColumn(width=86, format="localized"),
        "Peso A": st.column_config.NumberColumn("✏️ Peso A", width=82, min_value=0.0, max_value=maximo, step=0.05, format="%.2f"),
        "Peso B": st.column_config.NumberColumn("✏️ Peso B", width=82, min_value=0.0, max_value=maximo, step=0.05, format="%.2f"),
        "A (%)": st.column_config.NumberColumn(width=58, format="%.0f%%"),
        "B (%)": st.column_config.NumberColumn(width=58, format="%.0f%%"),
    }
    desabilitar = [c for c in df.columns if c not in ("Peso A", "Peso B")]
    st.data_editor(df, key=k, hide_index=True, width="stretch", column_config=cc, disabled=desabilitar)
    return codigos, a, b


def _contagem_por(coluna: str) -> pd.Series:
    p = metodologia.filtrar_elegiveis(base.profissionais, ss.globais)
    return p.groupby(coluna)[ss.globais["base_contagem"]].sum()


DIMS = ["brasil", "regiao", "uf"] + [f"fx_{k}" for k in FATORES_DISP]

# ===========================================================================
# ABA 1 — Pesos e parâmetros
# ===========================================================================
with abas[0]:
    st.markdown("## Pesos e parâmetros")
    st.markdown(
        '<span class="sp-muted">Ajuste os dois cenários (A e B) e clique em <b>▶ Simular</b> para recalcular. '
        "O valor de cada município é proporcional a <b>profissionais de enfermagem × peso da categoria × peso do vínculo × fatores de bonificação "
        "(IVS, IED, porte, Amazônia…)</b>.</span>",
        unsafe_allow_html=True,
    )

    # ---- Ações fora do formulário (agem na hora) ------------------------------
    ac1, ac2, ac3, ac4, ac5 = st.columns([0.8, 0.8, 0.8, 1.4, 3])
    ac1.button("A → B", on_click=copiar, args=("A", "B"), help="Copia os pesos de A para B e simula", width="stretch")
    ac2.button("B → A", on_click=copiar, args=("B", "A"), help="Copia os pesos de B para A e simula", width="stretch")
    ac3.button("↺ Padrão", on_click=restaurar, help="Restaura todos os parâmetros padrão e simula", width="stretch")
    if total_mes > 0 and abs(ss.globais["orcamento"] - total_mes) >= 0.01:
        ac4.button("Usar o total do mês", on_click=usar_total_mes, key="btn_total", width="stretch")
    status_sim = ac5.empty()

    faixa_resultado = st.container(border=True)

    with st.form("form_parametros", border=False, enter_to_submit=False):
        f1, f2 = st.columns([1, 4])
        if f1.form_submit_button("▶ Simular", type="primary", width="stretch"):
            ss.ultima_simulacao = datetime.now().strftime("%d/%m %H:%M:%S")
        f2.caption("As alterações de pesos e parâmetros abaixo só são calculadas quando você clica em **Simular**.")

        # ---- Parâmetros gerais -------------------------------------------------
        with st.container(border=True):
            st.markdown("**Parâmetros gerais** — valem para A e B")
            g = ss.globais
            c1, c2, c3 = st.columns([1, 1.2, 1.6])
            with c1:
                g["orcamento"] = st.number_input(
                    "Recurso a distribuir (R$)", min_value=0.0, value=float(g["orcamento"]), step=1_000_000.0,
                    format="%.2f", key=f"orc_{V}",
                    help="Padrão: total repassado no mês na base de repasses — assim A e B distribuem o MESMO recurso "
                         "que o atual e as diferenças mostram só o efeito da regra.",
                )
                if total_mes > 0:
                    igual = abs(g["orcamento"] - total_mes) < 0.01
                    st.caption(f"= {ui.brl(g['orcamento'])} · " + ("✅ igual ao total repassado no mês" if igual else
                               f"⚠️ diferente do total do mês ({ui.brl(total_mes)})"))
            with c2:
                g["base_contagem"] = st.radio(
                    "O que contar", BASES_DISP, format_func=config.BASES_CONTAGEM.get,
                    index=BASES_DISP.index(g["base_contagem"]) if g["base_contagem"] in BASES_DISP else 0, key=f"bc_{V}",
                )
            detalhado = base.tem_detalhe and g["base_contagem"] != "repasse"
            with c3:
                st.markdown("**Quem é elegível**", help="Regra padrão: estabelecimento público OU profissional que atende "
                            "SUS OU estabelecimento com convênio SUS.")
                g["naturezas_sempre"] = st.multiselect(
                    "Sempre elegíveis (natureza jurídica)", list(config.NATUREZAS), default=g["naturezas_sempre"],
                    format_func=config.NATUREZAS.get, key=f"nat_{V}", disabled=not detalhado, placeholder="Nenhuma")
                st.caption("Demais naturezas entram quando:")
                q1, q2 = st.columns(2)
                g["outras_se_atende_sus"] = q1.checkbox("profissional atende SUS = SIM", value=g["outras_se_atende_sus"],
                                                        key=f"elas_{V}", disabled=not detalhado)
                g["outras_se_convenio_sus"] = q2.checkbox("convênio SUS = SIM", value=g["outras_se_convenio_sus"],
                                                          key=f"elcs_{V}", disabled=not detalhado)
                if detalhado:
                    elig = metodologia.filtrar_elegiveis(base.profissionais, g)["vinculos"].sum()
                    st.caption(f"Elegíveis: {ui.num(elig)} de {ui.num(base.profissionais['vinculos'].sum())} vínculos "
                               f"({ui.pct(elig / base.profissionais['vinculos'].sum() * 100)})")
            opcoes_esc = list(config.ESCOPOS) if base.tem_valor_atual else ["nacional"]
            e1, e2 = st.columns([2.6, 1.4])
            with e1:
                esc = st.segmented_control(
                    "Escopo da redistribuição — onde o recurso pode circular", opcoes_esc, format_func=config.ESCOPOS.get,
                    default=g["escopo"] if g["escopo"] in opcoes_esc else "nacional", key=f"esc_{V}",
                )
                g["escopo"] = esc or "nacional"
            with e2:
                st.write("")
                st.caption({
                    "nacional": "ℹ️ O recurso pode migrar entre UFs e regiões.",
                    "regiao": "ℹ️ Cada região mantém o total que recebe hoje; a redistribuição é interna.",
                    "uf": "ℹ️ Cada UF mantém o total que recebe hoje; a redistribuição é entre seus municípios.",
                }[g["escopo"]])

        # ---- Pesos --------------------------------------------------------------
        col_esq, col_dir = st.columns([1.55, 1])
        with col_esq:
            with st.container(border=True):
                n1, n2 = st.columns(2)
                ss.A["nome"] = n1.text_input("Nome do cenário A", ss.A["nome"], key=f"nomeA_{V}")
                ss.B["nome"] = n2.text_input("Nome do cenário B", ss.B["nome"], key=f"nomeB_{V}")

                ed_v = None
                if detalhado:
                    st.markdown("#### Tipo de vínculo")
                    st.caption("Quanto menor o risco de descontinuidade do vínculo, maior o peso. Peso 0 exclui o vínculo.")
                    itens_v = {k: v for k, v in config.GRUPOS_VINCULO.items() if k != "nao_detalhado"}
                    cont_v = _contagem_por("grupo_vinculo")
                    ed_v = editor_pesos(("pesos_vinculo",), itens_v, "ed_vinc",
                                        pd.DataFrame({"Qtd.": [cont_v.get(k, 0) for k in itens_v]}))

                    st.markdown("#### Categoria profissional")
                    st.caption("Padrão proporcional ao piso legal: técnico 70% e auxiliar/parteira 50% do enfermeiro.")
                    cont_c = _contagem_por("categoria")
                    editor_pesos(("pesos_categoria",), config.CATEGORIAS, "ed_cat",
                                 pd.DataFrame({"Qtd.": [cont_c.get(k, 0) for k in config.CATEGORIAS]}))
                else:
                    st.info("Contando pela **quantidade da base de repasses**: ela não detalha vínculo nem categoria, então "
                            "esses pesos não se aplicam. Para usá-los, carregue a base de profissionais do ElastiCNES.")

                st.markdown("#### Fatores de bonificação")
                st.caption("Cada fator ativo multiplica o valor do município. 1,00 = neutro; 1,20 = +20%. "
                           "O fator total é o produto dos fatores ativos.")
                for k in FATORES_DISP:
                    f = config.FATORES[k]
                    with st.container(border=True):
                        h1, h2, h3 = st.columns([2.4, 0.6, 0.6])
                        h1.markdown(f"**{f['rotulo']}**<br><span class='sp-muted'>{f['descricao']}</span>", unsafe_allow_html=True)
                        for col, cen in ((h2, "A"), (h3, "B")):
                            ss[cen]["fatores"][k]["ativo"] = col.toggle(
                                f"Em {cen}", value=ss[cen]["fatores"][k]["ativo"], key=f"at_{k}_{cen}_{V}")
                        cont = base.municipios[f"fx_{k}"].value_counts()
                        itens = dict(f["categorias"])
                        editor_pesos(("fatores", k, "pesos"), itens, f"ed_f_{k}",
                                     pd.DataFrame({"Municípios": [cont.get(c, 0) for c in itens]}), mostrar_pct=False)

                st.markdown("#### Regras de garantia e transição")
                r1, r2 = st.columns(2)
                for col, cen in ((r1, "A"), (r2, "B")):
                    c = ss[cen]
                    with col:
                        st.markdown(f"<b class='sp-{cen.lower()}'>Cenário {cen}</b>", unsafe_allow_html=True)
                        if base.tem_valor_atual:
                            c["transicao"] = st.slider(
                                "Intensidade da nova regra", 0.0, 1.0, float(c["transicao"]), 0.05, key=f"tr{cen}_{V}",
                                help="0 = mantém a distribuição atual · 1 = 100% pela nova metodologia")
                            lim = st.checkbox("Limitar perda em relação ao atual", value=c["perda_maxima_pct"] is not None,
                                              key=f"limp{cen}_{V}")
                            pm = st.number_input("Perda máxima (%) — vale se a opção acima estiver marcada", 0.0, 100.0,
                                                 float(c["perda_maxima_pct"] or 20.0), 5.0, key=f"pm{cen}_{V}")
                            c["perda_maxima_pct"] = pm if lim else None
                        c["minimo_municipio"] = st.number_input(
                            "Valor mínimo por município (R$)", 0.0, value=float(c["minimo_municipio"]), step=1000.0,
                            key=f"min{cen}_{V}", help="Garantido a todo município com ao menos um profissional elegível")

                st.write("")
                if st.form_submit_button("▶ Simular", type="primary", key="simular_baixo"):
                    ss.ultima_simulacao = datetime.now().strftime("%d/%m %H:%M:%S")

    # ---- Cálculo (só muda quando os parâmetros simulados mudam) --------------
    gj, aj, bj = _j(ss.globais), _j(ss.A), _j(ss.B)
    CHAVE = hashlib.sha1(f"{base.assinatura}|{gj}|{aj}|{bj}".encode()).hexdigest()[:16]
    calc = calcular(base, base.assinatura, gj, aj, bj)
    res_a, res_b, comp = calc["res_a"], calc["res_b"], calc["comp"]
    ind_a, ind_b, ind_atual = calc["ind_a"], calc["ind_b"], calc["ind_atual"]
    tem_atual = "valor_atual" in comp
    status_sim.caption(f"🕒 Última simulação: {ss.get('ultima_simulacao', 'parâmetros iniciais')}")

    with faixa_resultado:
        st.markdown(f"**Resultado da simulação** &nbsp; <span class='sp-a'>■ {ss.A['nome'] or 'A'}</span> &nbsp; "
                    f"<span class='sp-b'>■ {ss.B['nome'] or 'B'}</span>", unsafe_allow_html=True)
        for aviso in set(res_a.avisos + res_b.avisos):
            st.warning(aviso, icon="⚠️")
        cols_m = st.columns(4)
        if tem_atual:
            for col, s_ in zip(cols_m[:2], ("a", "b")):
                d_ = comp[f"dif_{s_}_atual"]
                col.markdown(
                    f"<div class='sp-kpi-l'>Cenário {s_.upper()} vs atual</div>"
                    f"<div style='font-size:1rem'><span class='sp-pos'>▲ {ui.num((d_ > 1).sum())}</span> ganham&nbsp; "
                    f"<span class='sp-neg'>▼ {ui.num((d_ < -1).sum())}</span> perdem</div>"
                    f"<div class='sp-muted'>{ui.brl(d_.clip(lower=0).sum())} mudam de município</div>",
                    unsafe_allow_html=True)
        cols_m[2].metric("B vs A: ganham / perdem",
                         f"{ui.num((comp['dif_b_a'] > 1).sum())} / {ui.num((comp['dif_b_a'] < -1).sum())}")
        cols_m[3].metric("Recurso que muda de A para B", ui.brl(comp["dif_b_a"].clip(lower=0).sum()))
        linhas = [
            ("% do recurso para IVS alto/muito alto", "pct_ivs_alto", ui.pct),
            ("% atribuído a vínculos estáveis¹", "pct_vinculo_estavel", ui.pct),
            ("R$/profissional: IVS alto ÷ IVS baixo²", "razao_prof_ivs", lambda v: ui.num(v, 2) + "×"),
            ("% nos 10% maiores municípios", "pct_top10", ui.pct),
            ("Gini do R$ per capita³", "gini_per_capita", lambda v: ui.num(v, 3)),
        ]
        for col, (rot, chave, fmt) in zip(st.columns(len(linhas)), linhas):
            atual_txt = (f"<div class='sp-muted'>Atual: {fmt(ind_atual[chave])}</div>"
                         if ind_atual and chave != "pct_vinculo_estavel" else "")
            col.markdown(f"<div class='sp-kpi-l'>{rot}</div><div style='font-size:1.15rem;font-weight:700'>"
                         f"<span class='sp-a'>{fmt(ind_a[chave])}</span> · <span class='sp-b'>{fmt(ind_b[chave])}</span>"
                         f"</div>{atual_txt}", unsafe_allow_html=True)
        st.caption("¹ Estatutário + empregado público. ² Quanto vale, em R$, um profissional em município de IVS "
                   "alto/muito alto frente a um de IVS baixo/muito baixo. ³ 0 = todos recebem o mesmo per capita.")

    with col_dir:
        if ed_v:
            with st.container(border=True):
                st.markdown("**Peso relativo dos tipos de vínculo** <span class='sp-a'>■ A</span> <span class='sp-b'>■ B</span>", unsafe_allow_html=True)
                st.plotly_chart(ui.grafico_pesos([config.GRUPOS_VINCULO[c] for c in ed_v[0]], ed_v[1], ed_v[2]),
                                width="stretch", config={"displayModeBar": False}, key="graf_1")
        with st.container(border=True):
            st.markdown("**Fatores ativos**")
            tab_f = pd.DataFrame({
                "Fator": [config.FATORES[k]["rotulo"].split(" —")[0] for k in FATORES_DISP],
                "A": ["✅" if ss.A["fatores"][k]["ativo"] else "—" for k in FATORES_DISP],
                "B": ["✅" if ss.B["fatores"][k]["ativo"] else "—" for k in FATORES_DISP],
            })
            st.dataframe(tab_f, hide_index=True, width="stretch")
            fa, fb = res_a.municipios["fator_total"], res_b.municipios["fator_total"]
            st.caption(f"Fator total por município — A: {ui.num(fa.min(), 2)} a {ui.num(fa.max(), 2)} · "
                       f"B: {ui.num(fb.min(), 2)} a {ui.num(fb.max(), 2)}")
        with st.container(border=True):
            st.markdown("**Fator total médio por região**")
            fr = pd.DataFrame({"regiao": res_a.municipios["regiao"], "a": fa, "b": fb}).groupby("regiao")[["a", "b"]].mean()
            fr = fr.reindex([r for r in ui.ORDEM_REGIAO if r in fr.index])
            st.plotly_chart(ui.grafico_multiplicadores(list(fr.index), list(fr["a"]), list(fr["b"])),
                            width="stretch", config={"displayModeBar": False}, key="graf_2")

rot_a = ss.A["nome"] or "A"
rot_b = ss.B["nome"] or "B"
params = {"globais": ss.globais, "A": ss.A, "B": ss.B}


def _fmt_tabela_est(est: pd.DataFrame, dim: str) -> tuple[pd.DataFrame, dict]:
    t = pd.DataFrame({ui.DIMENSOES[dim]: ui.rotular(dim, est[dim])})
    t["Municípios"] = est["municipios"]
    t["Atual (R$)"] = est["valor_atual"].round(0)
    for s_, n in (("a", "A"), ("b", "B")):
        t[f"{n} (R$)"] = est[f"valor_{s_}"].round(0)
        t[f"{n} − atual (R$)"] = est[f"dif_{s_}"].round(0)
        t[f"{n} − atual (%)"] = est[f"dif_{s_}_pct"]
    for s_, n in (("a", "A"), ("b", "B")):
        t[f"Ganham {n}"] = est[f"ganham_{s_}"]
        t[f"Perdem {n}"] = est[f"perdem_{s_}"]
        t[f"Mediana {n} (%)"] = est[f"mediana_pct_{s_}"]
        t[f"P10–P90 {n} (%)"] = [f"{ui.num(a, 1)} a {ui.num(b, 1)}" for a, b in zip(est[f"p10_pct_{s_}"], est[f"p90_pct_{s_}"])]
    t["Atual R$/prof."] = est["por_prof_atual"].round(0)
    t["A R$/prof."] = est["por_prof_a"].round(0)
    t["B R$/prof."] = est["por_prof_b"].round(0)
    cc = {c: st.column_config.NumberColumn(format="localized") for c in t.columns if "(R$)" in c or "R$/prof" in c}
    cc.update({c: st.column_config.NumberColumn(format="%+.1f%%") for c in t.columns if c.endswith("(%)")})
    return t, cc


# ===========================================================================
# ABA 2 — Atual × A × B
# ===========================================================================
with abas[1]:
    st.markdown("## Distribuição atual × cenários A e B")
    if not tem_atual:
        st.info("Carregue a base de repasses do mês para comparar com a distribuição atual.")
    else:
        mesmo = abs(ss.globais["orcamento"] - total_mes) < 0.01
        st.markdown(
            f"<div class='sp-explica'>Comparação com <b>a mesma quantidade de recurso</b>: {ui.brl(ss.globais['orcamento'], False)}"
            + ((f" (= total repassado em {base.referencia})." if base.referencia else " (= total repassado no mês).") if mesmo else
               f". O repasse atual ({ui.brl(total_mes)}) foi reescalado para esse valor, para isolar o efeito da regra.")
            + " Diferença = valor no cenário − valor atual.</div>", unsafe_allow_html=True)

        # ---- Resumo por cenário
        r1, r2 = st.columns(2)
        for col, s_, nome in ((r1, "a", rot_a), (r2, "b", rot_b)):
            d_ = comp[f"dif_{s_}_atual"]
            pct = comp[f"dif_{s_}_atual_pct"].replace([np.inf, -np.inf], np.nan).dropna()
            novos = ((comp["valor_atual"] <= 0) & (comp[f"valor_{s_}"] > 0)).sum()
            sem = ((comp["valor_atual"] > 0) & (comp[f"valor_{s_}"] <= 0)).sum()
            est_reg = estatisticas_cache(comp, CHAVE, "regiao")
            mais = est_reg.loc[est_reg[f"dif_{s_}_pct"].idxmax()]
            menos = est_reg.loc[est_reg[f"dif_{s_}_pct"].idxmin()]
            with col:
                with st.container(border=True):
                    st.markdown(f"<b class='sp-{s_}'>■ {nome}</b>", unsafe_allow_html=True)
                    k = st.columns(4)
                    k[0].metric("Ganham", ui.num((d_ > 1).sum()))
                    k[1].metric("Perdem", ui.num((d_ < -1).sum()))
                    k[2].metric("Realocado", ui.brl(d_.clip(lower=0).sum()),
                                help="Soma dos ganhos (= soma das perdas, pois o total é o mesmo)")
                    k[3].metric("Mediana", ui.pct(pct.median()), help="Mediana da variação % por município")
                    st.markdown(
                        f"<span class='sp-muted'>{ui.pct((pct.abs() > 10).mean() * 100, 0)} dos municípios variam mais de ±10% · "
                        f"{ui.num(novos)} passam a receber · {ui.num(sem)} deixam de receber.<br>"
                        f"Região que mais ganha: <b>{mais['regiao']}</b> ({mais[f'dif_{s_}_pct']:+.1f}%, {ui.brl(mais[f'dif_{s_}'])}) · "
                        f"mais perde: <b>{menos['regiao']}</b> ({menos[f'dif_{s_}_pct']:+.1f}%, {ui.brl(menos[f'dif_{s_}'])}).</span>"
                        , unsafe_allow_html=True)

        # ---- Por dimensão
        with st.container(border=True):
            dim = st.segmented_control("Estatísticas por", DIMS[1:], default="regiao", format_func=ui.DIMENSOES.get,
                                       key="dim_atual") or "regiao"
            est = estatisticas_cache(comp, CHAVE, dim)
            est = est.set_index(dim).loc[ui.ordem_dim(dim, list(est[dim]))].reset_index()
            if dim == "uf":
                est = est.sort_values("dif_b_pct", ascending=False)
            t_est, cc_est = _fmt_tabela_est(est, dim)
            st.dataframe(t_est, hide_index=True, width="stretch", column_config=cc_est,
                         height=min(38 * (len(t_est) + 1) + 4, 600))
            g1, g2 = st.columns(2)
            with g1:
                st.markdown("**Variação do total recebido pelo grupo**")
                st.plotly_chart(ui.grafico_dif_grupos(est, dim), width="stretch", config={"displayModeBar": False}, key="graf_3")
            with g2:
                st.markdown("**Variação por município dentro do grupo** (caixa = 50% centrais)")
                st.plotly_chart(ui.grafico_box_variacao(comp, dim), width="stretch", config={"displayModeBar": False}, key="graf_4")
            g3, g4 = st.columns(2)
            for col, s_ in ((g3, "a"), (g4, "b")):
                with col:
                    st.markdown(f"**Municípios que ganham e perdem — cenário {s_.upper()}**")
                    st.plotly_chart(ui.grafico_ganha_perde(est, dim, s_), width="stretch",
                                    config={"displayModeBar": False}, key=f"graf_5_{s_}")

        # ---- Municípios
        with st.container(border=True):
            c1, c2, c3 = st.columns([1, 1, 2])
            cen_top = c1.segmented_control("Cenário", ["a", "b"], default="b", format_func=str.upper, key="cen_top") or "b"
            medida = c2.segmented_control("Ordenar por", ["rs", "pct"], default="rs",
                                          format_func={"rs": "R$", "pct": "%"}.get, key="med_top") or "rs"
            col_ord = f"dif_{cen_top}_atual" + ("_pct" if medida == "pct" else "")
            base_top = comp[comp["valor_atual"] > 0] if medida == "pct" else comp
            cols_t = ["municipio", "uf", "populacao", "valor_atual", f"valor_{cen_top}", f"dif_{cen_top}_atual",
                      f"dif_{cen_top}_atual_pct"]
            cc_t = {"municipio": "Município", "uf": "UF",
                    "populacao": st.column_config.NumberColumn("População", format="localized"),
                    "valor_atual": st.column_config.NumberColumn("Atual", format="localized"),
                    f"valor_{cen_top}": st.column_config.NumberColumn(cen_top.upper(), format="localized"),
                    f"dif_{cen_top}_atual": st.column_config.NumberColumn("Diferença (R$)", format="localized"),
                    f"dif_{cen_top}_atual_pct": st.column_config.NumberColumn("Diferença (%)", format="%+.1f%%")}
            t1, t2 = st.columns(2)
            for col, titulo, asc in ((t1, "🔺 Maiores ganhos", False), (t2, "🔻 Maiores perdas", True)):
                with col:
                    st.markdown(f"**{titulo} — cenário {cen_top.upper()} vs atual**")
                    top = base_top.sort_values(col_ord, ascending=asc).head(15)[cols_t].round(
                        {"valor_atual": 0, f"valor_{cen_top}": 0, f"dif_{cen_top}_atual": 0})
                    st.dataframe(top, hide_index=True, width="stretch", column_config=cc_t)
            st.markdown(f"**Repasse atual × cenário {cen_top.upper()}** (escala log; pontos acima da linha ganham)")
            st.plotly_chart(ui.grafico_atual_vs_novo(comp, cen_top), width="stretch",
                            config={"displayModeBar": False}, key="graf_6")

        if st.toggle("Preparar Excel com todas as estatísticas", key="prep_xlsx_est"):
            planilhas = {"Municipios": comp}
            for dd in DIMS:
                planilhas[f"Est_{ui.DIMENSOES[dd]}"] = _fmt_tabela_est(estatisticas_cache(comp, CHAVE, dd), dd)[0]
            st.download_button("⬇️ Baixar estatísticas (xlsx)", data=excel_cache(planilhas, params, f"est|{CHAVE}"),
                               file_name=f"simpiso_atual_x_AB_{datetime.now():%Y%m%d_%H%M}.xlsx", type="primary",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ===========================================================================
# ABA 3 — Por município
# ===========================================================================
with abas[2]:
    st.markdown("## Resultado por município")
    filtros_dim = ["regiao", "uf"] + [f"fx_{k}" for k in FATORES_DISP if k != "capital"]
    cols_f = st.columns(len(filtros_dim) + 1)
    d = comp.copy()
    for col, dm in zip(cols_f, filtros_dim):
        valores = ui.ordem_dim(dm, list(d[dm].dropna().unique()))
        rot = ui.rotulos_dim(dm)
        sel = col.multiselect(ui.DIMENSOES[dm], valores, format_func=lambda v, r=rot: r.get(v, v),
                              key=f"f_{dm}", placeholder="Todos")
        if sel:
            d = d[d[dm].isin(sel)]
    busca = cols_f[-1].text_input("Buscar", key="f_busca", placeholder="Município ou IBGE")
    if busca:
        b_ = busca.strip().lower()
        d = d[d["municipio"].str.lower().str.contains(b_, regex=False) | d["cod_ibge"].str.contains(b_, regex=False)]

    k = st.columns(5)
    k[0].metric("Municípios", ui.num(len(d)))
    k[1].metric("Profissionais (base)", ui.num(d["n_base"].sum()))
    if tem_atual:
        k[2].metric("Atual", ui.brl(d["valor_atual"].sum()))
        for col, s_ in ((k[3], "a"), (k[4], "b")):
            dif = d[f"dif_{s_}_atual"].sum()
            col.metric(f"Cenário {s_.upper()}", ui.brl(d[f"valor_{s_}"].sum()),
                       delta=(ui.brl(dif) + " vs atual") if abs(dif) >= 1 else None)
    else:
        k[3].metric("Cenário A", ui.brl(d["valor_a"].sum()))
        k[4].metric("Cenário B", ui.brl(d["valor_b"].sum()), delta=ui.brl(d["dif_b_a"].sum()) + " vs A")

    exib = d.copy()
    for dm in [f"fx_{k_}" for k_ in FATORES_DISP]:
        exib[dm] = ui.rotular(dm, exib[dm])
    money = [c for c in exib.columns if c.startswith(("valor_", "dif_")) and not c.endswith("_pct")]
    exib[money] = exib[money].round(0)
    colunas = (["cod_ibge", "municipio", "uf", "populacao", "n_base"] + (["valor_atual"] if tem_atual else [])
               + ["valor_a", "valor_b"]
               + (["dif_a_atual", "dif_a_atual_pct", "dif_b_atual", "dif_b_atual_pct"] if tem_atual else [])
               + ["dif_b_a", "por_prof_a", "por_prof_b"] + [f"fx_{k_}" for k_ in FATORES_DISP])
    cc = {"cod_ibge": "IBGE", "municipio": st.column_config.TextColumn("Município", width="medium"), "uf": "UF",
          "populacao": st.column_config.NumberColumn("População", format="localized"),
          "n_base": st.column_config.NumberColumn("Profissionais", format="localized"),
          "valor_atual": st.column_config.NumberColumn("Atual (R$)", format="localized"),
          "valor_a": st.column_config.NumberColumn("A (R$)", format="localized"),
          "valor_b": st.column_config.NumberColumn("B (R$)", format="localized"),
          "dif_a_atual": st.column_config.NumberColumn("A − atual (R$)", format="localized"),
          "dif_a_atual_pct": st.column_config.NumberColumn("A − atual (%)", format="%+.1f%%"),
          "dif_b_atual": st.column_config.NumberColumn("B − atual (R$)", format="localized"),
          "dif_b_atual_pct": st.column_config.NumberColumn("B − atual (%)", format="%+.1f%%"),
          "dif_b_a": st.column_config.NumberColumn("B − A (R$)", format="localized"),
          "por_prof_a": st.column_config.NumberColumn("R$/prof. A", format="localized"),
          "por_prof_b": st.column_config.NumberColumn("R$/prof. B", format="localized"),
          **{f"fx_{k_}": config.FATORES[k_]["rotulo"].split(" —")[0] for k_ in FATORES_DISP}}
    exib["por_prof_a"], exib["por_prof_b"] = exib["por_prof_a"].round(0), exib["por_prof_b"].round(0)
    st.dataframe(exib[colunas].sort_values("valor_b", ascending=False), hide_index=True, width="stretch",
                 height=560, column_config=cc)
    if st.toggle("Preparar Excel dos municípios filtrados", key="prep_xlsx_mun"):
        chave_f = hashlib.sha1((CHAVE + "|" + "|".join(d["cod_ibge"])).encode()).hexdigest()[:16]
        st.download_button("⬇️ Baixar municípios (xlsx)", data=excel_cache({"Municipios": d}, params, f"mun|{chave_f}"),
                           file_name=f"simpiso_municipios_{datetime.now():%Y%m%d_%H%M}.xlsx", type="primary",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ===========================================================================
# ABA 4 — Comparar A × B
# ===========================================================================
with abas[3]:
    st.markdown("## Comparar cenários A × B")
    st.markdown(f"<span class='sp-a'>■</span> **{rot_a}** &nbsp; × &nbsp; <span class='sp-b'>■</span> **{rot_b}**"
                + (" &nbsp; × &nbsp; ■ Atual" if tem_atual else ""), unsafe_allow_html=True)
    c1, c2 = st.columns([1, 1])
    with c1:
        with st.container(border=True):
            dim4 = st.segmented_control("Agrupar por", DIMS[1:], default="regiao", format_func=ui.DIMENSOES.get,
                                        key="dim_comp") or "regiao"
            metr = st.segmented_control("Medida", ["pct", "por_prof", "total"], default="pct",
                                        format_func={"pct": "% do recurso", "por_prof": "R$ por profissional",
                                                     "total": "R$ total"}.get, key="met_comp") or "pct"
            ag = metodologia.agregar(comp, dim4)
            ag = ag.set_index(dim4).loc[ui.ordem_dim(dim4, list(ag[dim4]))].reset_index()
            st.plotly_chart(ui.grafico_agregado(ag, dim4, metr), width="stretch", config={"displayModeBar": False}, key="graf_7")
    with c2:
        with st.container(border=True):
            if base.tem_detalhe and ss.globais["base_contagem"] != "repasse":
                st.markdown("**Para onde vai o recurso, por tipo de vínculo**")
                st.plotly_chart(ui.grafico_vinculos(res_a.por_grupo, res_b.por_grupo), width="stretch",
                                config={"displayModeBar": False}, key="graf_8")
            else:
                st.markdown("**Distribuição da variação B vs A**")
                st.plotly_chart(ui.grafico_histograma_delta(comp), width="stretch", config={"displayModeBar": False}, key="graf_9")
    g1, g2 = st.columns(2)
    for col, titulo, asc in ((g1, "🔺 Maiores ganhos de B em relação a A", False), (g2, "🔻 Maiores perdas de B em relação a A", True)):
        with col:
            st.markdown(f"**{titulo}**")
            top = comp.sort_values("dif_b_a", ascending=asc).head(15).round({"valor_a": 0, "valor_b": 0, "dif_b_a": 0})
            st.dataframe(top[["municipio", "uf", "valor_a", "valor_b", "dif_b_a", "dif_b_a_pct"]], hide_index=True,
                         width="stretch", column_config={
                             "municipio": "Município", "uf": "UF",
                             "valor_a": st.column_config.NumberColumn("A", format="localized"),
                             "valor_b": st.column_config.NumberColumn("B", format="localized"),
                             "dif_b_a": st.column_config.NumberColumn("B − A", format="localized"),
                             "dif_b_a_pct": st.column_config.NumberColumn("%", format="%+.1f%%")})

# ===========================================================================
# ABA 5 — Explicar município
# ===========================================================================
with abas[4]:
    st.markdown("## Explicar um município")
    ordem_exp = comp.sort_values("dif_b_a", key=np.abs, ascending=False)
    nomes = dict(zip(ordem_exp["cod_ibge"], ordem_exp["municipio"] + " (" + ordem_exp["uf"] + ") · " + ordem_exp["cod_ibge"]))
    e1, e2, e3 = st.columns([1.5, 1.5, 0.8])
    cod1 = e1.selectbox("Município", list(nomes), format_func=nomes.get, key="exp_m1")
    cod2 = e2.selectbox("Comparar com", list(nomes), index=1, format_func=nomes.get, key="exp_m2")
    cen_exp = e3.segmented_control("Cenário", ["A", "B"], default="A", key="exp_cen") or "A"
    res_x = res_a if cen_exp == "A" else res_b

    m = res_x.municipios.set_index("cod_ibge").loc[cod1]
    lc = comp.set_index("cod_ibge").loc[cod1]
    k = st.columns(6)
    k[0].metric("População", ui.num(m["populacao"]))
    k[1].metric("Profissionais", ui.num(m["n_base"]))
    if tem_atual:
        k[2].metric("Atual", ui.brl(lc["valor_atual"]))
        k[3].metric("Cenário A", ui.brl(lc["valor_a"]), delta=ui.brl(lc["dif_a_atual"]) + " vs atual")
        k[4].metric("Cenário B", ui.brl(lc["valor_b"]), delta=ui.brl(lc["dif_b_atual"]) + " vs atual")
    else:
        k[3].metric("Cenário A", ui.brl(lc["valor_a"]))
        k[4].metric("Cenário B", ui.brl(lc["valor_b"]), delta=ui.brl(lc["dif_b_a"]) + " vs A")
    k[5].metric(f"Rank no cenário {cen_exp}", f"{int(m['rank'])}º")

    st.markdown(f"#### Como o score do cenário {cen_exp} é formado")
    x1, x2 = st.columns([1.9, 1])
    with x1:
        pg = res_x.por_grupo[res_x.por_grupo["cod_ibge"] == cod1].copy()
        pg["Categoria"] = pg["categoria"].map(config.CATEGORIAS).where(pg["grupo_vinculo"] != "nao_detalhado", "Todas")
        pg["Vínculo"] = pg["grupo_vinculo"].map(config.GRUPOS_VINCULO)
        pg["valor_atribuido"] = pg["valor_atribuido"].round(0)
        st.dataframe(pg.sort_values("ponderado", ascending=False)[
            ["Categoria", "Vínculo", "quantidade", "peso_categoria", "peso_vinculo", "ponderado", "valor_atribuido"]],
            hide_index=True, width="stretch", column_config={
                "Categoria": st.column_config.TextColumn(width=125), "Vínculo": st.column_config.TextColumn(width=165),
                "quantidade": st.column_config.NumberColumn("Qtd.", format="localized"),
                "peso_categoria": st.column_config.NumberColumn("Peso cat.", format="%.2f"),
                "peso_vinculo": st.column_config.NumberColumn("Peso vínc.", format="%.2f"),
                "ponderado": st.column_config.NumberColumn("Ponderado", format="%.1f"),
                "valor_atribuido": st.column_config.NumberColumn("R$ atribuído", format="localized")})
    with x2:
        linhas_f, inativos = "", []
        for k_ in FATORES_DISP:
            f = config.FATORES[k_]
            if not ss[cen_exp]["fatores"][k_]["ativo"]:
                inativos.append(f["rotulo"].split(" —")[0])
                continue
            rot_cat = dict(f["categorias"]).get(m[f"fx_{k_}"], "sem informação")
            linhas_f += f"× <b>{f['rotulo'].split(' —')[0]}</b> ({rot_cat}): {ui.num(m[f'fator_{k_}'], 2)}<br>"
        if inativos:
            linhas_f += f"<span class='sp-muted'>Inativos neste cenário: {', '.join(inativos)}</span><br>"
        soma_s = res_x.municipios["score"].sum()
        st.markdown(f"""
<div class="sp-card">
<b>Profissionais ponderados</b>: {ui.num(m['n_ponderado'], 1)}<br>
{linhas_f}= <b>Fator total</b>: {ui.num(m['fator_total'], 3)}<br>
= <b>Score</b>: {ui.num(m['score'], 1)} <span class="sp-muted">({ui.num(m['score'] / soma_s * 100 if soma_s else 0, 4)}% do total)</span>
<hr style="margin:8px 0">
Valor pela regra: {ui.brl(m['valor_regra'], False)}<br>
{'Após transição: ' + ui.brl(m['valor_transicao'], False) + '<br>' if tem_atual and ss[cen_exp]['transicao'] < 1 else ''}
<b>Valor final</b>: {ui.brl(m['valor'], False)}
{'<br><span class="sp-muted">⚠️ definido pelo valor mínimo / limite de perda</span>' if m['limitado'] else ''}
<br><span class="sp-muted">{ui.brl(m['valor_por_profissional'], False) if m['n_base'] else '–'} por profissional</span>
</div>""", unsafe_allow_html=True)

    if cod2 != cod1:
        st.markdown(f"#### Por que {nomes[cod1].split(' ·')[0]} e {nomes[cod2].split(' ·')[0]} recebem diferente (cenário {cen_exp})")
        dec = metodologia.decompor_diferenca(res_x, cod1, cod2)
        a_, b_ = dec["m1"], dec["m2"]
        partes = {k_: v for k_, v in dec["partes_log"].items() if not np.isnan(v)}
        if a_["score"] > 0 and b_["score"] > 0:
            maior = max(partes, key=lambda k_: abs(partes[k_])) if partes else None
            texto = (f"No cenário {cen_exp}, <b>{a_['municipio']}</b> tem score {ui.num(a_['score'], 1)} e "
                     f"<b>{b_['municipio']}</b> tem {ui.num(b_['score'], 1)} — razão de {ui.num(dec['razao_score'], 2)}×. "
                     f"Profissionais ponderados: {ui.num(a_['n_ponderado'], 1)} vs {ui.num(b_['n_ponderado'], 1)}; "
                     f"fator total: {ui.num(a_['fator_total'], 2)} vs {ui.num(b_['fator_total'], 2)}. "
                     + (f"O que mais pesa na diferença: <b>{maior}</b>. " if maior else "")
                     + f"Por profissional: {ui.brl(a_['valor_por_profissional'], False)} vs {ui.brl(b_['valor_por_profissional'], False)}.")
            st.markdown(f"<div class='sp-explica'>{texto}</div>", unsafe_allow_html=True)
            st.plotly_chart(ui.grafico_diferenca(list(partes), list(partes.values()),
                                                 "Contribuição para a diferença (log da razão; verde favorece o 1º)"),
                            width="stretch", config={"displayModeBar": False}, key="graf_10")
        else:
            st.info("Um dos municípios não tem profissionais elegíveis com peso > 0 neste cenário.")

# ===========================================================================
# ABA 6 — Simulações salvas
# ===========================================================================
with abas[5]:
    st.markdown("## Simulações salvas")
    with st.form("form_salvar", clear_on_submit=True, border=True):
        st.markdown("**Salvar a simulação atual** (parâmetros gerais + cenários A e B)")
        s1, s2 = st.columns([2, 1])
        nome_sim = s1.text_input("Nome *", placeholder="Ex.: Proposta CIT — IED forte, transição 50%", key="sv_nome")
        autor_sim = s2.text_input("Autor", key="sv_autor")
        desc_sim = st.text_area("Descrição / justificativa", key="sv_desc", height=80)
        if st.form_submit_button("💾 Salvar simulação", type="primary"):
            if not nome_sim.strip():
                st.error("Dê um nome à simulação.")
            else:
                resumo = {"A": ind_a, "B": ind_b, "nome_A": ss.A["nome"], "nome_B": ss.B["nome"]}
                if tem_atual:
                    for s_ in ("a", "b"):
                        resumo[f"realocado_{s_}"] = float(comp[f"dif_{s_}_atual"].clip(lower=0).sum())
                sid = repo.salvar(nome_sim, copy.deepcopy(params), resumo, desc_sim, autor_sim,
                                  f"{base.origens.get('repasse', '')} · {base.assinatura}")
                st.success(f"Simulação #{sid} salva.")

    sims = repo.listar()
    if not sims:
        st.info("Nenhuma simulação salva ainda.")
    else:
        tab = pd.DataFrame([{
            "#": s_["id"], "Nome": s_["nome"], "Autor": s_["autor"],
            "Criada em": pd.to_datetime(s_["criado_em"]).strftime("%d/%m/%Y %H:%M") if s_["criado_em"] else "",
            "Cenário A": s_["resumo"].get("nome_A", ""), "Cenário B": s_["resumo"].get("nome_B", ""),
            "Realocado A (R$)": s_["resumo"].get("realocado_a"), "Realocado B (R$)": s_["resumo"].get("realocado_b"),
            "% IVS alto (A)": s_["resumo"].get("A", {}).get("pct_ivs_alto"),
            "% IVS alto (B)": s_["resumo"].get("B", {}).get("pct_ivs_alto"),
            "Base": s_["base_dados"],
        } for s_ in sims])
        st.dataframe(tab, hide_index=True, width="stretch", column_config={
            "Realocado A (R$)": st.column_config.NumberColumn(format="localized"),
            "Realocado B (R$)": st.column_config.NumberColumn(format="localized"),
            "% IVS alto (A)": st.column_config.NumberColumn(format="%.1f%%"),
            "% IVS alto (B)": st.column_config.NumberColumn(format="%.1f%%")})

        with st.container(border=True):
            l1, l2 = st.columns([2, 2])
            por_id = {s_["id"]: s_ for s_ in sims}
            sel = l1.selectbox("Simulação", list(por_id), format_func=lambda i: f"#{i} — {por_id[i]['nome']}", key="sel_sim")
            acoes = {"tudo": "Carregar tudo (gerais + A + B)", "AA": "Cenário A dela → A", "BB": "Cenário B dela → B",
                     "AB": "Cenário A dela → B", "BA": "Cenário B dela → A"}
            acao = l2.selectbox("O que carregar", list(acoes), format_func=acoes.get, key="acao_sim")
            sim = por_id[sel]
            if sim["descricao"]:
                st.caption(f"📝 {sim['descricao']}")
            if base.assinatura not in sim["base_dados"]:
                st.caption(f"ℹ️ Salva com outra base ({sim['base_dados']}); os pesos se aplicam à base atual.")
            b1, b2, b3, _ = st.columns([1, 1, 1, 2])

            def _carregar(sim=sim, acao=acao):
                p = copy.deepcopy(sim["parametros"])
                if acao == "tudo":
                    ss.globais = config.completar_globais({**ss.globais, **p["globais"]})
                    if ss.globais["base_contagem"] not in BASES_DISP:
                        ss.globais["base_contagem"] = BASES_DISP[0]
                    ss.A, ss.B = config.completar_cenario(p["A"], "A"), config.completar_cenario(p["B"], "B")
                else:
                    ss[acao[1]] = config.completar_cenario(p[acao[0]], acao[1])
                _novo_estado()

            b1.button("📂 Carregar", on_click=_carregar, type="primary", width="stretch")
            b2.download_button("⬇️ JSON", json.dumps(sim["parametros"], ensure_ascii=False, indent=2, default=float),
                               file_name=f"simpiso_{sim['id']}.json", mime="application/json", width="stretch")
            confirma = b3.checkbox("Confirmar exclusão", key=f"conf_del_{sel}")
            if b3.button("🗑️ Excluir", disabled=not confirma, width="stretch"):
                repo.excluir(sel)
                st.rerun()

    with st.expander("Importar parâmetros de um arquivo JSON"):
        arq = st.file_uploader("Arquivo .json exportado pelo SimPiso", type=["json"], key="imp_json")
        if arq is not None and st.button("Importar para A e B"):
            p = json.loads(arq.getvalue())
            ss.globais = config.completar_globais({**ss.globais, **p.get("globais", {})})
            ss.A = config.completar_cenario(p.get("A", ss.A), "A")
            ss.B = config.completar_cenario(p.get("B", ss.B), "B")
            _novo_estado()
            st.rerun()

# ===========================================================================
# ABA 7 — Dados e metodologia
# ===========================================================================
with abas[6]:
    st.markdown("## Dados e metodologia")
    c1, c2 = st.columns([1, 1])
    with c1:
        with st.container(border=True):
            st.markdown("**Bases em uso**")
            for slot, (rot, ajuda) in ROTULOS_ARQ.items():
                marca = "🟧 FICTÍCIO" if base.ficticio.get(slot) else ("✅ real" if base.origens.get(slot, "—") != "—" else "—")
                st.markdown(f"- **{rot}**: `{base.origens.get(slot, '—')}` {marca}  \n  <span class='sp-muted'>{ajuda}</span>",
                            unsafe_allow_html=True)
            mun = base.municipios
            st.markdown(
                f"- Municípios: **{ui.num(len(mun))}** · com repasse no mês: **{ui.num((mun['valor_atual'] > 0).sum())}** · "
                f"total repassado: **{ui.brl(total_mes)}**\n"
                f"- Fatores disponíveis na base: {', '.join(config.FATORES[k]['rotulo'].split(' —')[0] for k in FATORES_DISP)}")
            if base.algum_ficticio:
                st.warning("Há bases **fictícias** em uso (repasses e/ou profissionais). Os indicadores municipais são "
                           "reais; os valores e contagens não. Use só para apresentar o funcionamento.")
            st.markdown("**Como trocar pelos dados reais**: salve na pasta `dados/` os arquivos `repasse_atual.csv` (ou "
                        "`.xlsx`) e `profissionais.csv.gz`. O app passa a preferi-los aos `_FICTICIO`. Para testar sem "
                        "deploy, envie-os pela barra lateral.")
        if base.tem_detalhe:
            with st.container(border=True):
                st.markdown("**Profissionais por categoria e vínculo** (todas as naturezas)")
                piv = base.profissionais.pivot_table(index="grupo_vinculo", columns="categoria", values="vinculos",
                                                     aggfunc="sum", fill_value=0)
                piv = piv.reindex(index=[k for k in config.GRUPOS_VINCULO if k in piv.index],
                                  columns=[k for k in config.CATEGORIAS if k in piv.columns])
                piv.index = piv.index.map(config.GRUPOS_VINCULO).rename("Vínculo")
                piv.columns = piv.columns.map(config.CATEGORIAS)
                st.dataframe(piv, width="stretch")
        with st.container(border=True):
            st.markdown((RAIZ / "docs" / "VARIAVEIS.md").read_text(encoding="utf-8"))
    with c2:
        with st.container(border=True):
            st.markdown((RAIZ / "docs" / "METODOLOGIA.md").read_text(encoding="utf-8"))
