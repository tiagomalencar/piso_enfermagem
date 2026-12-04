"""Gera dados/repasse_atual.csv a partir da base do InvestSUS (.sav, .csv ou .xlsx).

Uso:
    python scripts/preparar_repasse_investsus.py base_InvestSUS_2026_CNES.sav
    python scripts/preparar_repasse_investsus.py base.sav --mes Abril          # escolher outro mês
    python scripts/preparar_repasse_investsus.py base.sav --gestao M           # só estabelecimentos de gestão municipal

Por padrão usa o ÚLTIMO mês disponível (maior NU_ANO_COMPETENCIA e, dentro dele,
o mês mais recente em LEVANTAMENTO) e soma, por município:
  * valor_repassado  = VL_COMPLEMENTO_UNIAO_sum
  * qtd_enfermeiros  = vínculos_sum
"""

from __future__ import annotations

import argparse
import sys
import unicodedata
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from simulador import dados  # noqa: E402

MESES = ["JANEIRO", "FEVEREIRO", "MARCO", "ABRIL", "MAIO", "JUNHO", "JULHO", "AGOSTO", "SETEMBRO", "OUTUBRO",
         "NOVEMBRO", "DEZEMBRO"]
NOMES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro",
         "Novembro", "Dezembro"]


def numero_mes(texto) -> int | None:
    t = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode().upper().strip()
    if t.isdigit():
        return int(t)
    for i, m in enumerate(MESES, start=1):
        if len(t) >= 3 and m.startswith(t[:3]):  # aceita nomes truncados ("Feverei")
            return i
    return None


def ler(origem: Path) -> pd.DataFrame:
    if origem.suffix.lower() == ".sav":
        import pyreadstat

        df, _ = pyreadstat.read_sav(str(origem))
        return df
    return dados.ler_tabela(origem)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arquivo", type=Path)
    ap.add_argument("-o", "--saida", type=Path, default=RAIZ / "dados" / "repasse_atual.csv")
    ap.add_argument("--mes", help="Mês a usar (nome ou número). Padrão: o último disponível")
    ap.add_argument("--gestao", nargs="+", help="Filtrar TP_GESTAO_CNES (M, E, D). Padrão: todas")
    args = ap.parse_args()

    df = ler(args.arquivo)
    cols = {dados._chave(c): c for c in df.columns}
    c = lambda nome: cols[nome]  # noqa: E731
    df["_ano"] = pd.to_numeric(df[c("nu_ano_competencia")], errors="coerce").astype("Int64")
    df["_mes"] = df[c("levantamento")].map(numero_mes)
    if df["_mes"].isna().any():
        raise SystemExit(f"Meses não reconhecidos: {sorted(df.loc[df['_mes'].isna(), c('levantamento')].unique())}")

    if args.mes:
        mes = numero_mes(args.mes)
        ano = int(df.loc[df["_mes"] == mes, "_ano"].max())
    else:
        ano = int(df["_ano"].max())
        mes = int(df.loc[df["_ano"] == ano, "_mes"].max())
    ref = df[(df["_ano"] == ano) & (df["_mes"] == mes)]
    if args.gestao:
        ref = ref[ref[c("tp_gestao_cnes")].isin(args.gestao)]

    rep = ref.groupby([c("co_municipio_ibge"), c("no_municipio"), c("sg_uf")], as_index=False).agg(
        valor_repassado=(c("vl_complemento_uniao_sum"), "sum"), qtd_enfermeiros=(c("vinculos_sum"), "sum"))
    rep.columns = ["cod_ibge", "municipio", "uf", "valor_repassado", "qtd_enfermeiros"]
    rep["cod_ibge"] = dados.normalizar_cod_ibge(rep["cod_ibge"])
    rep["valor_repassado"] = rep["valor_repassado"].round(2)
    rep["qtd_enfermeiros"] = rep["qtd_enfermeiros"].round(0).astype(int)
    rep["competencia"] = f"{NOMES[mes - 1]}/{ano}" + (f" (gestão {'+'.join(args.gestao)})" if args.gestao else "")
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    rep.to_csv(args.saida, sep=";", decimal=",", index=False, encoding="utf-8-sig")

    meses = df.groupby(["_ano", "_mes"])[c("vl_complemento_uniao_sum")].sum()
    print("Meses na base:", ", ".join(f"{NOMES[m - 1]}/{a}" for a, m in meses.index))
    print(f"Referência usada: {rep['competencia'].iloc[0]}")
    print(f"OK: {args.saida} — {len(rep):,} municípios, R$ {rep['valor_repassado'].sum():,.2f}, "
          f"{rep['qtd_enfermeiros'].sum():,} vínculos")


if __name__ == "__main__":
    main()
