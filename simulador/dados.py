"""Leitura, validação e preparo das bases do simulador.

Três arquivos alimentam o simulador (pasta ``dados/``):

1. ``indicadores_municipais`` — uma linha por município, no formato do Base_BR:
   código IBGE, nome, UF, região, população, porte, IED, IVS, Amazônia Legal,
   capital, cobertura ANS…
2. ``repasse_atual`` — o repasse do mês por município:
   código IBGE (ou município + UF), valor repassado e quantidade de profissionais.
3. ``profissionais`` (opcional) — contagens do ElastiCNES por município ×
   categoria × vínculo, geradas por ``scripts/preparar_dados_cnes.py``.

Para cada arquivo o app procura primeiro a versão REAL (ex.:
``repasse_atual.csv``) e, se não houver, a versão de demonstração
(``repasse_atual_FICTICIO.csv``).
"""

from __future__ import annotations

import gzip
import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import config

PASTA_DADOS = Path(__file__).resolve().parent.parent / "dados"

COLUNAS_PROFISSIONAIS = [
    "cod_ibge", "categoria", "grupo_vinculo", "natureza", "atende_sus", "convenio_sus", "vinculos", "profissionais", "fte",
]

# Apelidos aceitos para as colunas (comparados sem acento, minúsculos, com _)
APELIDOS_MUNICIPIOS = {
    "cod_ibge": ["cod_ibge", "cod_mun", "ibge", "codigo_ibge", "cod_municipio", "codmun", "co_municipio",
                 "id_municipio", "co_ibge", "codigo_municipio"],
    "municipio": ["municipio", "nome_mun", "nome_municipio", "no_municipio", "nome", "cidade"],
    "uf": ["uf", "sigla_uf", "sg_uf", "estado"],
    "regiao": ["regiao", "nome_regiao", "no_regiao", "grande_regiao"],
    "populacao": ["populacao", "pop_brrasil", "pop_brasil", "pop", "populacao_total", "habitantes", "pop_total"],
    "porte_txt": ["porte_pop", "porte", "porte_populacional"],
    "ied": ["ied", "indice_de_equidade_e_dimensionamento_ied", "indice_de_equidade_e_dimensionamento", "estrato_ied"],
    "ivs": ["ivs", "indice_vulnerabilidade_social", "ivs_municipio", "valor_ivs"],
    "class_ivs": ["class_ivs", "classe_ivs"],
    "ds_ivs": ["ds_ivs", "faixa_ivs", "descricao_ivs"],
    "amazonia_txt": ["mun_amazonia_legal", "amazonia_legal", "amazonia"],
    "capital_txt": ["capital"],
    "cobertura_ans": ["cobertura_ans", "perc_cobertura_ans", "pct_cobertura_ans", "cobertura_planos"],
}

APELIDOS_REPASSE = {
    "cod_ibge": APELIDOS_MUNICIPIOS["cod_ibge"],
    "municipio": APELIDOS_MUNICIPIOS["municipio"],
    "uf": APELIDOS_MUNICIPIOS["uf"],
    "valor_atual": ["valor_repassado", "valor_repasse", "vl_repasse", "valor", "repasse", "valor_total",
                    "valor_homologado", "valor_atual", "total_repassado", "vl_total"],
    "competencia": ["competencia", "referencia", "levantamento", "mes_referencia"],
    "qtd_atual": ["qtd_enfermeiros", "quantidade_enfermeiros", "qt_enfermeiros", "enfermeiros", "qtd_profissionais",
                  "quantidade_profissionais", "profissionais", "qtd", "quantidade"],
}

UF_REGIAO = {
    "AC": "Norte", "AP": "Norte", "AM": "Norte", "PA": "Norte", "RO": "Norte", "RR": "Norte", "TO": "Norte",
    "AL": "Nordeste", "BA": "Nordeste", "CE": "Nordeste", "MA": "Nordeste", "PB": "Nordeste",
    "PE": "Nordeste", "PI": "Nordeste", "RN": "Nordeste", "SE": "Nordeste",
    "DF": "Centro-Oeste", "GO": "Centro-Oeste", "MT": "Centro-Oeste", "MS": "Centro-Oeste",
    "ES": "Sudeste", "MG": "Sudeste", "RJ": "Sudeste", "SP": "Sudeste",
    "PR": "Sul", "RS": "Sul", "SC": "Sul",
}


# ---------------------------------------------------------------------------
# Utilitários
# ---------------------------------------------------------------------------
def _chave(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", texto.lower()).strip("_")


def normalizar_nome(serie: pd.Series) -> pd.Series:
    return serie.astype(str).map(lambda t: re.sub(r"[^A-Z0-9]", "", unicodedata.normalize("NFKD", t)
                                                  .encode("ascii", "ignore").decode().upper()))


def normalizar_cod_ibge(serie: pd.Series) -> pd.Series:
    """Deixa o código IBGE com 6 dígitos (remove o dígito verificador se vier com 7)."""
    s = serie.astype(str).str.replace(r"\.0$", "", regex=True).str.extract(r"(\d+)")[0].fillna("")
    s = s.where(s.str.len() != 7, s.str[:6])
    return s.str.zfill(6)


def renomear_por_apelido(df: pd.DataFrame, apelidos: dict[str, list[str]]) -> pd.DataFrame:
    mapa = {}
    chaves = {_chave(c): c for c in df.columns}
    for destino, lista in apelidos.items():
        for apelido in lista:
            if apelido in chaves and chaves[apelido] not in mapa:
                mapa[chaves[apelido]] = destino
                break
    return df.rename(columns=mapa)


def ler_tabela(origem) -> pd.DataFrame:
    """Lê CSV (; ou ,), CSV.GZ ou Excel a partir de caminho ou arquivo enviado."""
    nome = getattr(origem, "name", str(origem)).lower()
    bruto = origem.read() if hasattr(origem, "read") else Path(origem).read_bytes()
    if isinstance(bruto, str):
        bruto = bruto.encode()
    if nome.endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(bruto), dtype=str)
    if nome.endswith(".gz") or bruto[:2] == b"\x1f\x8b":
        bruto = gzip.decompress(bruto)
    for enc in ("utf-8-sig", "latin-1"):
        try:
            texto = bruto.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    primeira = texto.splitlines()[0] if texto else ""
    sep = ";" if primeira.count(";") > primeira.count(",") else ","
    return pd.read_csv(io.StringIO(texto), sep=sep, dtype=str)


def _numero(serie: pd.Series) -> pd.Series:
    """Converte números escritos em padrão BR (1.234,56) ou internacional (1234.56)."""
    s = serie.astype(str).str.strip().str.replace("R$", "", regex=False).str.replace(" ", "", regex=False)
    br = s.str.contains(",", regex=False)
    s = s.where(~br, s.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
    return pd.to_numeric(s, errors="coerce")


# ---------------------------------------------------------------------------
# Classificações
# ---------------------------------------------------------------------------
def categoria_do_cbo(cbo: str) -> str:
    codigo = re.sub(r"\D", "", str(cbo))[:6]
    if codigo in config.CBO_CATEGORIA:
        return config.CBO_CATEGORIA[codigo]
    if codigo.startswith("2235"):
        return "enfermeiro"
    if codigo.startswith("3222"):
        return "tecnico"
    return "outros"


def grupo_do_vinculo(vinculo: str) -> str:
    codigo = re.sub(r"\D", "", str(vinculo).split(" ")[0])
    for tamanho in (4, 2):
        grupo = config.VINCULO_PREFIXOS.get(codigo[:tamanho])
        if grupo:
            return grupo
    return "outros"


def natureza_do_codigo(natureza: str) -> str:
    """Aceita o texto do ElastiCNES (PÚBLICO, PRIVADO, SEM FINS LUCRATIVOS) ou o código da natureza (1xxx…)."""
    texto = unicodedata.normalize("NFKD", str(natureza)).encode("ascii", "ignore").decode().upper().strip()
    if texto in config.NATUREZA_TEXTO:
        return config.NATUREZA_TEXTO[texto]
    codigo = re.sub(r"\D", "", texto)
    return config.NATUREZA_PREFIXO.get(codigo[:1], "outros")


def eh_sim(serie: pd.Series) -> pd.Series:
    return serie.astype(str).str.strip().str.upper().isin(["SIM", "S", "TRUE", "1", "YES"])


def faixa_ivs_numerico(ivs: pd.Series) -> pd.Series:
    rotulos = [k for k, _ in config.FAIXAS_IVS_NUMERICO]
    limites = [-0.001] + [lim for _, lim in config.FAIXAS_IVS_NUMERICO]
    return pd.cut(ivs.clip(0, 1), bins=limites, labels=rotulos, right=True).astype(str)


def _faixa_ivs(df: pd.DataFrame) -> pd.Series:
    if "class_ivs" in df and df["class_ivs"].notna().any():  # Base_BR: 1 = muito alta … 5 = muito baixa
        m = {1: "muito_alto", 2: "alto", 3: "medio", 4: "baixo", 5: "muito_baixo"}
        return _numero(df["class_ivs"]).map(m)
    if "ds_ivs" in df and df["ds_ivs"].notna().any():
        t = df["ds_ivs"].map(_chave)
        return np.select(
            [t.str.contains("muito_alt"), t.str.contains("muito_baix"), t.str.contains("alt"),
             t.str.contains("baix"), t.str.contains("medi")],
            ["muito_alto", "muito_baixo", "alto", "baixo", "medio"], default=None)
    if "ivs" in df:
        return faixa_ivs_numerico(_numero(df["ivs"])).replace("nan", None)
    return pd.Series(None, index=df.index)


def _faixa_porte(df: pd.DataFrame) -> pd.Series:
    if "porte_txt" in df and df["porte_txt"].notna().any():
        dig = df["porte_txt"].astype(str).str.extract(r"^\s*(\d)")[0]
        if dig.notna().mean() > 0.9:
            return dig
    pop = df["populacao"]
    return pd.Series(np.select([pop <= 20_000, pop <= 50_000, pop <= 100_000, pop > 100_000],
                               ["1", "2", "3", "4"], default=None), index=df.index)


def _sim_nao(serie: pd.Series, palavra: str) -> pd.Series:
    t = serie.map(_chave)
    neg = t.str.contains("fora|nao|^0$|false|^n$", regex=True)
    pos = t.str.contains(palavra) | t.isin(["1", "true", "s", "sim"])
    return pd.Series(np.where(neg, "nao", np.where(pos, "sim", None)), index=serie.index)


def _faixa_ans(cob: pd.Series) -> pd.Series:
    c = cob.copy()
    if c.max(skipna=True) and c.max(skipna=True) > 1.5:  # veio em %
        c = c / 100
    return pd.Series(np.select([c <= 0.05, c <= 0.15, c <= 0.30, c > 0.30], ["ate5", "5a15", "15a30", "acima30"],
                               default=None), index=cob.index)


# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------
@dataclass
class Base:
    municipios: pd.DataFrame
    profissionais: pd.DataFrame | None
    origens: dict[str, str]
    ficticio: dict[str, bool]
    avisos: list[str] = field(default_factory=list)
    referencia: str = ""  # mês de referência do repasse atual (ex.: "Maio/2026")

    @property
    def tem_valor_atual(self) -> bool:
        return "valor_atual" in self.municipios and self.municipios["valor_atual"].fillna(0).sum() > 0

    @property
    def tem_detalhe(self) -> bool:
        return self.profissionais is not None and len(self.profissionais) > 0

    @property
    def algum_ficticio(self) -> bool:
        return any(self.ficticio.values())

    @property
    def origem(self) -> str:
        return " · ".join(f"{k}: {v}" for k, v in self.origens.items())

    @property
    def assinatura(self) -> str:
        h = hashlib.sha1()
        h.update(pd.util.hash_pandas_object(self.municipios, index=False).values.tobytes())
        if self.tem_detalhe:
            h.update(pd.util.hash_pandas_object(self.profissionais, index=False).values.tobytes())
        return h.hexdigest()[:12]


def preparar_municipios(df: pd.DataFrame, avisos: list[str]) -> pd.DataFrame:
    df = renomear_por_apelido(df, APELIDOS_MUNICIPIOS)
    faltando = [c for c in ["cod_ibge", "municipio", "uf", "populacao"] if c not in df]
    if faltando:
        raise ValueError("A base de indicadores precisa das colunas: " + ", ".join(faltando)
                         + f". Colunas encontradas: {', '.join(map(str, df.columns))}")
    df = df.copy()
    df["cod_ibge"] = normalizar_cod_ibge(df["cod_ibge"])
    df["uf"] = df["uf"].astype(str).str.strip().str.upper()
    df["municipio"] = df["municipio"].astype(str).str.strip()
    if "regiao" not in df or df["regiao"].isna().all():
        df["regiao"] = df["uf"].map(UF_REGIAO)
    df["populacao"] = _numero(df["populacao"]).fillna(0)

    dup = df["cod_ibge"].duplicated().sum()
    if dup:
        avisos.append(f"{dup} código(s) IBGE duplicado(s) nos indicadores — mantida a primeira ocorrência.")
        df = df.drop_duplicates("cod_ibge")

    df["fx_ivs"] = _faixa_ivs(df)
    df["fx_ied"] = _numero(df["ied"]).astype("Int64").astype(str).replace("<NA>", None) if "ied" in df else None
    df["fx_porte"] = _faixa_porte(df)
    df["fx_amazonia"] = _sim_nao(df["amazonia_txt"], "amaz") if "amazonia_txt" in df else None
    df["fx_capital"] = _sim_nao(df["capital_txt"], "capital") if "capital_txt" in df else None
    if "cobertura_ans" in df:
        df["cobertura_ans"] = _numero(df["cobertura_ans"])
        df["fx_cobertura_ans"] = _faixa_ans(df["cobertura_ans"])
    else:
        df["cobertura_ans"] = np.nan
        df["fx_cobertura_ans"] = None

    for k, f in config.FATORES.items():
        col = f"fx_{k}"
        validas = {c for c, _ in f["categorias"]}
        df.loc[~df[col].isin(validas), col] = None
        sem = df[col].isna().sum()
        if 0 < sem < len(df):
            avisos.append(f"{f['rotulo']}: {sem} município(s) sem informação — fator neutro (1,00) para eles.")

    cols = ["cod_ibge", "municipio", "uf", "regiao", "populacao", "cobertura_ans"] + [f"fx_{k}" for k in config.FATORES]
    return df[cols].reset_index(drop=True)


def fatores_disponiveis(mun: pd.DataFrame) -> list[str]:
    return [k for k in config.FATORES if mun[f"fx_{k}"].notna().any()]


def juntar_repasse(mun: pd.DataFrame, rep: pd.DataFrame, avisos: list[str]) -> pd.DataFrame:
    rep = renomear_por_apelido(rep, APELIDOS_REPASSE)
    if "valor_atual" not in rep:
        raise ValueError("A base de repasses precisa de uma coluna de valor (ex.: valor_repassado). "
                         f"Colunas encontradas: {', '.join(map(str, rep.columns))}")
    rep = rep.copy()
    rep["valor_atual"] = _numero(rep["valor_atual"]).fillna(0)
    rep["qtd_atual"] = _numero(rep["qtd_atual"]).fillna(0) if "qtd_atual" in rep else np.nan

    if "cod_ibge" in rep and rep["cod_ibge"].notna().any():
        rep["cod_ibge"] = normalizar_cod_ibge(rep["cod_ibge"])
        chave = "cod_ibge"
    elif {"municipio", "uf"} <= set(rep.columns):
        nomes = mun.assign(_k=mun["uf"] + "|" + normalizar_nome(mun["municipio"]))[["cod_ibge", "_k"]]
        rep["_k"] = rep["uf"].astype(str).str.strip().str.upper() + "|" + normalizar_nome(rep["municipio"])
        rep = rep.merge(nomes, on="_k", how="left")
        chave = "cod_ibge"
    else:
        raise ValueError("A base de repasses precisa do código IBGE ou de município + UF.")

    sem_par = rep["cod_ibge"].isna() | ~rep["cod_ibge"].isin(mun["cod_ibge"])
    if sem_par.any():
        exemplos = ", ".join(rep.loc[sem_par].get("municipio", rep.loc[sem_par, chave]).astype(str).head(5))
        avisos.append(f"{int(sem_par.sum())} linha(s) do repasse não casaram com os municípios "
                      f"({rep.loc[sem_par, 'valor_atual'].sum():,.2f} R$) e ficaram de fora. Ex.: {exemplos}"
                      .replace(",", "X").replace(".", ",").replace("X", "."))
    rep = rep[~sem_par]
    agg = rep.groupby("cod_ibge", as_index=False)[["valor_atual", "qtd_atual"]].sum(min_count=1)
    if len(agg) < len(rep):
        avisos.append("Havia mais de uma linha de repasse por município — os valores foram somados.")
    out = mun.merge(agg, on="cod_ibge", how="left")
    out["valor_atual"] = out["valor_atual"].fillna(0.0)
    sem_repasse = (out["valor_atual"] <= 0).sum()
    if sem_repasse:
        avisos.append(f"{sem_repasse} município(s) sem repasse no mês (valor atual = 0).")
    return out


def preparar_profissionais(df: pd.DataFrame, municipios: pd.DataFrame, avisos: list[str]) -> pd.DataFrame:
    df = df.copy()
    df.columns = [_chave(c) for c in df.columns]
    faltando = [c for c in ["cod_ibge", "categoria", "grupo_vinculo"] if c not in df]
    if faltando:
        raise ValueError("A base de profissionais precisa das colunas cod_ibge, categoria e grupo_vinculo "
                         "(gere-a com scripts/preparar_dados_cnes.py). Faltando: " + ", ".join(faltando))
    df["cod_ibge"] = normalizar_cod_ibge(df["cod_ibge"])
    for col in ("vinculos", "profissionais", "fte"):
        df[col] = _numero(df[col]) if col in df else np.nan
    if df["vinculos"].isna().all():
        raise ValueError("A base de profissionais precisa de ao menos a coluna 'vinculos'.")
    df["vinculos"] = df["vinculos"].fillna(0)
    df["profissionais"] = df["profissionais"].fillna(df["vinculos"])
    df["fte"] = df["fte"].fillna(df["vinculos"])
    df["natureza"] = df["natureza"].fillna("publica") if "natureza" in df else "publica"
    df["atende_sus"] = eh_sim(df["atende_sus"]) if "atende_sus" in df else True
    df["convenio_sus"] = eh_sim(df["convenio_sus"]) if "convenio_sus" in df else df["atende_sus"]

    for col, catalogo in (("categoria", config.CATEGORIAS), ("grupo_vinculo", config.GRUPOS_VINCULO)):
        desconhecidas = set(df[col]) - set(catalogo)
        if desconhecidas:
            avisos.append(f"Valores desconhecidos em {col} tratados como 'outros': {', '.join(sorted(map(str, desconhecidas)))}")
            df.loc[df[col].isin(desconhecidas), col] = "outros"

    fora = ~df["cod_ibge"].isin(municipios["cod_ibge"])
    if fora.any():
        avisos.append(f"{fora.sum()} linha(s) de profissionais com código IBGE fora dos indicadores foram ignoradas.")
        df = df[~fora]
    return df[COLUNAS_PROFISSIONAIS].reset_index(drop=True)


def montar_base(indicadores: pd.DataFrame, repasse: pd.DataFrame | None, profissionais: pd.DataFrame | None,
                origens: dict[str, str] | None = None, ficticio: dict[str, bool] | None = None) -> Base:
    avisos: list[str] = []
    mun = preparar_municipios(indicadores, avisos)
    referencia = ""
    if repasse is not None:
        rr = renomear_por_apelido(repasse, APELIDOS_REPASSE)
        if "competencia" in rr:
            refs = sorted(set(rr["competencia"].dropna().astype(str)))
            referencia = " / ".join(refs)
            if len(refs) > 1:
                avisos.append(f"A base de repasses tem mais de uma competência ({referencia}); os valores foram somados.")
        mun = juntar_repasse(mun, repasse, avisos)
    else:
        mun["valor_atual"] = 0.0
        mun["qtd_atual"] = np.nan
    prof = preparar_profissionais(profissionais, mun, avisos) if profissionais is not None else None
    return Base(mun, prof, origens or {}, ficticio or {}, avisos, referencia)


# ---------------------------------------------------------------------------
# Arquivos padrão da pasta dados/
# ---------------------------------------------------------------------------
ARQUIVOS = {
    "indicadores": "indicadores_municipais",
    "repasse": "repasse_atual",
    "profissionais": "profissionais",
}


def achar_arquivo(nome: str, pasta: Path = PASTA_DADOS) -> tuple[Path | None, bool]:
    """Procura a versão real; se não houver, a _FICTICIO. Retorna (caminho, é_fictício)."""
    for sufixo, fict in (("", False), ("_FICTICIO", True)):
        for ext in (".xlsx", ".csv", ".csv.gz"):
            p = pasta / f"{nome}{sufixo}{ext}"
            if p.exists():
                return p, fict
    return None, False


def carregar_padrao(pasta: Path = PASTA_DADOS) -> Base:
    tabelas, origens, ficticio = {}, {}, {}
    for chave, nome in ARQUIVOS.items():
        p, fict = achar_arquivo(nome, pasta)
        tabelas[chave] = ler_tabela(p) if p else None
        origens[chave] = p.name if p else "—"
        ficticio[chave] = fict
    if tabelas["indicadores"] is None:
        raise FileNotFoundError(f"Coloque a base de indicadores em {pasta}/indicadores_municipais.xlsx")
    return montar_base(tabelas["indicadores"], tabelas["repasse"], tabelas["profissionais"], origens, ficticio)
