"""Agrega os CSVs exportados do ElastiCNES (painel Profissionais) na base do simulador.

Uso:
    python scripts/preparar_dados_cnes.py "C:/Users/voce/Downloads/CNES - EXTRATO*.csv" -o dados/profissionais.csv.gz

Aceita vários arquivos (ex.: um por região) e os junta. O que o script faz:

1. Mantém só os 26 CBOs de enfermagem (config.CBOS_ENFERMAGEM). Assim, um arquivo
   exportado sem o filtro de CBO também serve.
2. Remove repetições: o mesmo profissional (CNS) no mesmo estabelecimento, CBO e
   vínculo aparece uma vez por equipe na exportação, mas conta uma vez só.
3. Classifica CBO → categoria, vínculo → grupo de risco e natureza jurídica.
4. Guarda as marcas de elegibilidade (natureza, atende SUS, convênio SUS). A regra
   (público OU atende SUS OU convênio SUS) é aplicada no app, onde dá para mudá-la.
5. Agrega por município × categoria × vínculo × natureza × atende SUS × convênio SUS,
   contando vínculos, profissionais únicos (CNS) e equivalente de tempo integral.

A saída não tem nome nem CNS. Ao lado dela saem ``mapa_vinculos.csv`` e ``mapa_cbo.csv``,
para conferir a classificação.
"""

from __future__ import annotations

import argparse
import glob
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from simulador import config, dados  # noqa: E402

# Nome no simulador -> nomes aceitos no CSV (comparados sem acento, minúsculos, com _)
COLUNAS = {
    "cod_ibge": ["ibge", "cod_ibge", "co_municipio_ibge"],
    "regiao": ["regiao"],
    "cbo": ["profissional_cbo", "cbo"],
    "vinculo": ["profissional_vinculo", "vinculo"],
    "natureza": ["natureza_juridica"],
    "atende_sus": ["profissional_atende_sus", "atende_sus"],
    "convenio_sus": ["convenio_sus"],
    "cns": ["profissional_cns", "cns"],
    "cnes": ["cnes"],
    "competencia": ["dt_comp", "competencia"],
    "ch_hosp": ["carga_horaria_hospitalar_sus"],
    "ch_amb": ["carga_horaria_ambulatorial_sus"],
    "ch_outros": ["carga_horaria_outros"],
}
OBRIGATORIAS = ("cod_ibge", "cbo", "vinculo")


def _colunas_do_arquivo(arquivo: Path, sep: str) -> dict[str, str]:
    cabecalho = pd.read_csv(arquivo, sep=sep, nrows=0, encoding="utf-8-sig").columns
    por_chave = {dados._chave(c): c for c in cabecalho}
    mapa = {}
    for destino, apelidos in COLUNAS.items():
        for a in apelidos:
            if a in por_chave:
                mapa[por_chave[a]] = destino
                break
    faltando = [c for c in OBRIGATORIAS if c not in mapa.values()]
    if faltando:
        raise SystemExit(f"{arquivo.name}: colunas não encontradas {faltando}. Cabeçalho: {list(cabecalho)}")
    return mapa


def ler(arquivo: Path, tamanho_lote: int = 250_000) -> pd.DataFrame:
    with open(arquivo, encoding="utf-8-sig", errors="ignore") as f:
        primeira = f.readline()
    sep = ";" if primeira.count(";") > primeira.count(",") else ","
    mapa = _colunas_do_arquivo(arquivo, sep)
    partes, lidas = [], 0
    for lote in pd.read_csv(arquivo, sep=sep, dtype=str, usecols=list(mapa), chunksize=tamanho_lote,
                            encoding="utf-8-sig", on_bad_lines="warn", low_memory=False):
        lote = lote.rename(columns=mapa)
        lidas += len(lote)
        cbo6 = lote["cbo"].fillna("").str.extract(r"(\d{6})")[0]
        lote = lote[cbo6.isin(config.CBOS_ENFERMAGEM)].copy()
        lote["cbo"] = lote["cbo"].str.strip()
        partes.append(lote)
    df = pd.concat(partes, ignore_index=True)
    print(f"  {arquivo.name}: {lidas:,} linhas lidas, {len(df):,} de enfermagem")
    return df


def processar(arquivos: list[Path]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    bruto = pd.concat([ler(a) for a in arquivos], ignore_index=True)
    for c in COLUNAS:
        if c not in bruto:
            bruto[c] = np.nan

    chave = ["competencia", "cnes", "cns", "cbo", "vinculo", "cod_ibge"]
    antes = len(bruto)
    bruto = bruto.drop_duplicates(chave)
    print(f"  {antes - len(bruto):,} linhas repetidas removidas (mesmo profissional/estabelecimento/CBO/vínculo)")

    comps = sorted(set(bruto["competencia"].dropna()))
    if len(comps) > 1:
        print(f"  ATENÇÃO: mais de uma competência nos arquivos: {comps}")

    df = pd.DataFrame({"cod_ibge": dados.normalizar_cod_ibge(bruto["cod_ibge"])})
    df["categoria"] = bruto["cbo"].map(dados.categoria_do_cbo).to_numpy()
    df["grupo_vinculo"] = bruto["vinculo"].map(dados.grupo_do_vinculo).to_numpy()
    df["natureza"] = bruto["natureza"].map(dados.natureza_do_codigo).to_numpy()
    df["atende_sus"] = dados.eh_sim(bruto["atende_sus"]).to_numpy()
    df["convenio_sus"] = dados.eh_sim(bruto["convenio_sus"]).to_numpy()
    ch = sum(pd.to_numeric(bruto[c], errors="coerce").fillna(0) for c in ("ch_hosp", "ch_amb", "ch_outros"))
    df["fte"] = np.minimum(ch.to_numpy() / 40, 1.0)
    df["cns"] = bruto["cns"].fillna("").to_numpy()
    df["regiao"] = bruto["regiao"].fillna("").to_numpy()

    chaves = ["cod_ibge", "categoria", "grupo_vinculo", "natureza", "atende_sus", "convenio_sus"]
    agg = df.groupby(chaves).agg(vinculos=("fte", "size"), fte=("fte", "sum")).reset_index()
    unicos = df[df["cns"] != ""].groupby(chaves)["cns"].nunique().rename("profissionais")
    agg = agg.merge(unicos, left_on=chaves, right_index=True, how="left")
    agg["profissionais"] = agg["profissionais"].fillna(agg["vinculos"]).astype(int)
    agg["fte"] = agg["fte"].round(2)

    elegivel = (df["natureza"] == "publica") | df["atende_sus"] | df["convenio_sus"]
    resumo = (df.assign(elegivel=elegivel).groupby("regiao")
              .agg(vinculos=("cod_ibge", "size"), elegiveis=("elegivel", "sum"), municipios=("cod_ibge", "nunique")))
    bruto["grupo_vinculo"] = df["grupo_vinculo"].to_numpy()
    bruto["categoria"] = df["categoria"].to_numpy()
    mapa_v = bruto.groupby(["vinculo", "grupo_vinculo"]).size().rename("linhas").reset_index().sort_values("linhas", ascending=False)
    mapa_c = bruto.groupby(["cbo", "categoria"]).size().rename("linhas").reset_index().sort_values("linhas", ascending=False)
    return agg[dados.COLUNAS_PROFISSIONAIS], mapa_v, mapa_c, resumo


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arquivos", nargs="+", help="CSVs do ElastiCNES (aceita curingas como *.csv)")
    ap.add_argument("-o", "--saida", type=Path, default=RAIZ / "dados" / "profissionais.csv.gz")
    args = ap.parse_args()
    arquivos = sorted({Path(p) for padrao in args.arquivos for p in (glob.glob(padrao) or [padrao])})

    print(f"Lendo {len(arquivos)} arquivo(s) do ElastiCNES…")
    agg, mapa_v, mapa_c, resumo = processar(arquivos)
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    agg.to_csv(args.saida, index=False, compression="gzip" if args.saida.suffix == ".gz" else None)
    mapa_v.to_csv(args.saida.parent / "mapa_vinculos.csv", index=False)
    mapa_c.to_csv(args.saida.parent / "mapa_cbo.csv", index=False)
    print("\nResumo por região (elegível = público OU atende SUS OU convênio SUS):")
    print(resumo.to_string())
    print(f"\nOK: {args.saida} — {agg['vinculos'].sum():,} vínculos em {agg['cod_ibge'].nunique():,} municípios")
    print("Confira mapa_vinculos.csv e mapa_cbo.csv na mesma pasta.")


if __name__ == "__main__":
    main()
