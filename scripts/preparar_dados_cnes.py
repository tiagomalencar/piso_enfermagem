"""Agrega os CSVs exportados do ElastiCNES (painel Profissionais) na base do simulador.

Uso:
    python scripts/preparar_dados_cnes.py caminho/para/csvs/*.csv -o dados/profissionais.csv.gz

Aceita vários arquivos (ex.: um por região ou por UF) e os junta. Linhas
repetidas entre arquivos são descartadas. Gera também, ao lado da saída:

  * ``mapa_vinculos.csv`` – cada texto de vínculo encontrado e o grupo atribuído
  * ``mapa_cbo.csv``      – cada CBO encontrado e a categoria atribuída

Revise esses dois arquivos: se algum vínculo/CBO cair no grupo errado, ajuste
``simulador/config.py`` (VINCULO_PREFIXOS / CBO_CATEGORIA) e rode de novo.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from simulador import dados  # noqa: E402

# Nomes das colunas no CSV do ElastiCNES (comparados sem acento/maiúsculas)
COLUNAS = {
    "cod_ibge": ["ibge"],
    "cbo": ["profissional_cbo", "cbo"],
    "vinculo": ["profissional_vinculo", "vinculo"],
    "natureza": ["natureza_juridica"],
    "atende_sus": ["profissional_atende_sus", "atende_sus"],
    "cns": ["profissional_cns", "cns"],
    "cnes": ["cnes"],
    "competencia": ["competencia"],
    "ch_hosp": ["carga_horaria_hospitalar_sus"],
    "ch_amb": ["carga_horaria_ambulatorial_sus"],
    "ch_outros": ["carga_horaria_outros"],
}


def ler(arquivo: Path, tamanho_lote: int = 200_000):
    sep = ";" if arquivo.open(encoding="utf-8-sig", errors="ignore").readline().count(";") > 1 else ","
    for lote in pd.read_csv(arquivo, sep=sep, dtype=str, chunksize=tamanho_lote, encoding="utf-8-sig",
                            on_bad_lines="warn", low_memory=False):
        lote = dados.renomear_por_apelido(lote, COLUNAS)
        faltando = [c for c in ("cod_ibge", "cbo", "vinculo") if c not in lote]
        if faltando:
            raise SystemExit(f"{arquivo.name}: colunas não encontradas: {faltando}. Colunas: {list(lote.columns)}")
        yield lote


def processar(arquivos: list[Path]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    partes = []
    for arq in arquivos:
        n = 0
        for lote in ler(arq):
            n += len(lote)
            df = pd.DataFrame({"cod_ibge": dados.normalizar_cod_ibge(lote["cod_ibge"])})
            df["cbo"] = lote["cbo"].fillna("")
            df["vinculo"] = lote["vinculo"].fillna("")
            df["natureza_txt"] = lote["natureza"].fillna("") if "natureza" in lote else ""
            df["atende_sus"] = lote["atende_sus"].fillna("").str.upper().str.startswith("S") if "atende_sus" in lote else True
            df["cns"] = lote["cns"].fillna("") if "cns" in lote else ""
            df["cnes"] = lote["cnes"].fillna("") if "cnes" in lote else ""
            df["competencia"] = lote["competencia"].fillna("") if "competencia" in lote else ""
            ch = sum(pd.to_numeric(lote[c], errors="coerce").fillna(0) for c in ("ch_hosp", "ch_amb", "ch_outros") if c in lote)
            df["fte"] = np.minimum(ch / 40, 1.0) if not isinstance(ch, int) else 1.0
            partes.append(df)
        print(f"  {arq.name}: {n:,} linhas")
    bruto = pd.concat(partes, ignore_index=True)

    antes = len(bruto)
    bruto = bruto.drop_duplicates(["competencia", "cnes", "cns", "cbo", "vinculo", "cod_ibge"])
    if antes != len(bruto):
        print(f"  {antes - len(bruto):,} linhas repetidas entre arquivos removidas")

    competencias = sorted(set(bruto["competencia"]) - {""})
    if len(competencias) > 1:
        print(f"  ATENÇÃO: há mais de uma competência nos arquivos: {competencias}")

    bruto["categoria"] = bruto["cbo"].map(dados.categoria_do_cbo)
    bruto["grupo_vinculo"] = bruto["vinculo"].map(dados.grupo_do_vinculo)
    bruto["natureza"] = bruto["natureza_txt"].map(dados.natureza_do_codigo) if bruto["natureza_txt"].ne("").any() else "publica"

    chaves = ["cod_ibge", "categoria", "grupo_vinculo", "natureza", "atende_sus"]
    agg = bruto.groupby(chaves).agg(vinculos=("cbo", "size"), fte=("fte", "sum")).reset_index()
    if bruto["cns"].ne("").any():
        unicos = bruto[bruto["cns"] != ""].groupby(chaves)["cns"].nunique().rename("profissionais")
        agg = agg.merge(unicos, left_on=chaves, right_index=True, how="left")
        agg["profissionais"] = agg["profissionais"].fillna(agg["vinculos"]).astype(int)
    else:
        agg["profissionais"] = agg["vinculos"]
    agg["fte"] = agg["fte"].round(2)

    mapa_v = bruto.groupby(["vinculo", "grupo_vinculo"]).size().rename("linhas").reset_index().sort_values("linhas", ascending=False)
    mapa_c = bruto.groupby(["cbo", "categoria"]).size().rename("linhas").reset_index().sort_values("linhas", ascending=False)
    return agg[dados.COLUNAS_PROFISSIONAIS], mapa_v, mapa_c


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arquivos", nargs="+", type=Path)
    ap.add_argument("-o", "--saida", type=Path, default=RAIZ / "dados" / "profissionais.csv.gz")
    args = ap.parse_args()

    print("Lendo arquivos do ElastiCNES…")
    agg, mapa_v, mapa_c = processar(args.arquivos)
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    agg.to_csv(args.saida, index=False, compression="gzip" if args.saida.suffix == ".gz" else None)
    mapa_v.to_csv(args.saida.parent / "mapa_vinculos.csv", index=False)
    mapa_c.to_csv(args.saida.parent / "mapa_cbo.csv", index=False)
    print(f"\nOK: {args.saida} — {agg['vinculos'].sum():,} vínculos em {agg['cod_ibge'].nunique():,} municípios")
    print("Revise mapa_vinculos.csv e mapa_cbo.csv na mesma pasta.")


if __name__ == "__main__":
    main()
