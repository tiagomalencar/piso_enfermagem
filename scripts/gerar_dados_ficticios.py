"""Gera as bases FICTÍCIAS de demonstração sobre os municípios reais do Base_BR.

    python scripts/gerar_dados_ficticios.py

Cria, na pasta dados/:
  * repasse_atual_FICTICIO.csv     — mesmo formato da base real de repasses do mês
  * profissionais_FICTICIO.csv.gz  — mesmo formato do script preparar_dados_cnes.py

Os indicadores (dados/indicadores_municipais.xlsx) são reais; os VALORES de
repasse e as CONTAGENS de profissionais são inventados. Para usar dados reais,
salve repasse_atual.csv / profissionais.csv.gz na mesma pasta — o app passa a
preferi-los automaticamente.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from simulador import dados  # noqa: E402

SEMENTE = 2026
TOTAL_MENSAL = 600_000_000.0  # R$ fictícios

CATEGORIAS = ["enfermeiro", "tecnico", "auxiliar", "parteira", "outros"]
P_CATEGORIA = [0.32, 0.55, 0.10, 0.003, 0.027]
VINCULOS = ["estatutario", "empregado_publico", "celetista", "prazo_determinado", "comissionado",
            "intermediado", "autonomo", "formacao", "informal", "outros"]
P_VINCULO = np.array([0.30, 0.05, 0.25, 0.12, 0.02, 0.15, 0.05, 0.03, 0.01, 0.02])
AJUSTE_PEQUENO = np.array([0.15, 0.0, -0.12, 0.08, 0.01, -0.08, -0.02, -0.02, 0.0, 0.0])
NATUREZAS = ["publica", "sem_fins_lucrativos", "empresarial"]
P_NATUREZA = [0.62, 0.24, 0.14]
P_SUS = {"publica": 0.99, "sem_fins_lucrativos": 0.88, "empresarial": 0.45}
VINCULO_FORMAL = {"estatutario", "empregado_publico", "celetista", "prazo_determinado", "comissionado"}
PESO_PISO = {"enfermeiro": 1.0, "tecnico": 0.7, "auxiliar": 0.5, "parteira": 0.5}
GAP_IED = {"1": 1.60, "2": 1.40, "3": 1.15, "4": 0.85}  # municípios mais vulneráveis pagam menos -> maior complementação


def gerar():
    rng = np.random.default_rng(SEMENTE)
    base = dados.montar_base(dados.ler_tabela(RAIZ / "dados" / "indicadores_municipais.xlsx"), None, None)
    mun = base.municipios
    prof, rep = [], []
    for _, m in mun.iterrows():
        taxa = 0.0092 * np.exp(rng.normal(0, 0.35)) * (1.15 if m["fx_capital"] == "sim" else 1.0)
        total = rng.poisson(max(m["populacao"], 500) * taxa)
        pv = P_VINCULO + (AJUSTE_PEQUENO if m["fx_porte"] == "1" else 0)
        pv = np.clip(pv, 0.001, None)
        pv /= pv.sum()
        gap = GAP_IED.get(m["fx_ied"], 1.0) * np.exp(rng.normal(0, 0.25))
        informou = rng.random() > 0.06  # ~6% dos municípios sem repasse no mês
        valor, qtd = 0.0, 0
        for cat, qc in zip(CATEGORIAS, rng.multinomial(total, P_CATEGORIA)):
            if not qc:
                continue
            for vin, qv in zip(VINCULOS, rng.multinomial(qc, pv)):
                if not qv:
                    continue
                for nat, qn in zip(NATUREZAS, rng.multinomial(qv, P_NATUREZA)):
                    if not qn:
                        continue
                    sus = rng.binomial(qn, P_SUS[nat])
                    for atende, q in ((True, sus), (False, qn - sus)):
                        if not q:
                            continue
                        prof.append((m["cod_ibge"], cat, vin, nat, atende, q,
                                     max(int(round(q * rng.uniform(0.86, 0.96))), 1), round(q * rng.uniform(0.75, 0.95), 1)))
                        if informou and atende and nat != "empresarial" and vin in VINCULO_FORMAL and cat in PESO_PISO:
                            valor += q * PESO_PISO[cat] * gap
                            qtd += q
        rep.append((m["cod_ibge"], m["municipio"], m["uf"], m["regiao"], valor, qtd if informou else 0))

    rep = pd.DataFrame(rep, columns=["cod_ibge", "municipio", "uf", "regiao", "valor_repassado", "qtd_enfermeiros"])
    rep["valor_repassado"] = (rep["valor_repassado"] / rep["valor_repassado"].sum() * TOTAL_MENSAL).round(2)
    prof = pd.DataFrame(prof, columns=dados.COLUNAS_PROFISSIONAIS)
    return rep, prof


if __name__ == "__main__":
    rep, prof = gerar()
    destino = RAIZ / "dados"
    rep.to_csv(destino / "repasse_atual_FICTICIO.csv", index=False, sep=";", decimal=",", encoding="utf-8-sig")
    prof.to_csv(destino / "profissionais_FICTICIO.csv.gz", index=False, compression="gzip")
    print(f"Repasse fictício: {len(rep):,} municípios, R$ {rep['valor_repassado'].sum():,.2f}")
    print(f"Profissionais fictícios: {len(prof):,} linhas, {prof['vinculos'].sum():,} vínculos")
