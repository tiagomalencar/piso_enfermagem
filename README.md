# SimPiso — Simulador de distribuição do Piso da Enfermagem

Ferramenta para gestores testarem **novas metodologias de distribuição** dos recursos do Piso da Enfermagem aos municípios. A base é a força de trabalho de enfermagem, ponderada por:

- **tipo de vínculo** (mais peso a vínculos de menor risco, como o de servidor estatutário);
- **categoria profissional**;
- **fatores de bonificação**: IVS, IED, porte populacional, Amazônia Legal, cobertura de planos (ANS) e capital.

O simulador compara dois cenários (**A e B**) com a **distribuição atual**, usando o mesmo volume de recurso. Mostra estatísticas das diferenças por região, UF, IVS, IED, porte e demais fatores, e permite salvar as simulações.

## Bases (pasta `dados/`)

| Arquivo | Conteúdo | Situação no repositório |
|---|---|---|
| `indicadores_municipais.xlsx` | Base_BR: município, UF, região, população, porte, IED, IVS, Amazônia Legal, capital, cobertura ANS | **real** |
| `repasse_atual_FICTICIO.csv` | Repasse do mês: município, UF, região, valor repassado e quantidade de enfermeiros | **fictício** |
| `profissionais_FICTICIO.csv.gz` | Profissionais por município × categoria × vínculo (formato do ElastiCNES agregado) | **fictício** |

**Para usar dados reais**, salve na mesma pasta `repasse_atual.csv` (ou `.xlsx`) e `profissionais.csv.gz`, sem o sufixo `_FICTICIO`. O app passa a preferi-los automaticamente e o aviso "DADOS FICTÍCIOS" some. Também dá para enviá-los pela barra lateral, valendo só para a sessão.

- **Repasse**: aceita código IBGE (6 ou 7 dígitos) ou município + UF; separador `;` ou `,`; números no formato brasileiro. Nomes de coluna parecidos (`valor`, `vl_repasse`, `qtd_profissionais`…) também são reconhecidos.
- **Profissionais**: é opcional. Sem ele, o simulador conta a quantidade informada na base de repasses, e os pesos de vínculo e de categoria ficam desligados.

Para recriar as bases fictícias: `python scripts/gerar_dados_ficticios.py`.

## Telas

| Aba | O que faz |
|---|---|
| 1. Pesos e parâmetros | Botão **▶ Simular** (nada é recalculado antes dele); recurso (padrão = total do mês), elegibilidade, escopo, pesos de vínculo/categoria, fatores de bonificação liga/desliga por cenário e resultado ao vivo |
| 2. Atual × A × B | Mesma quantidade de recurso: quem ganha e quem perde, realocado, mediana, estatísticas por região/UF/IVS/IED/porte/Amazônia/ANS/capital, gráficos e exportação |
| 3. Por município | Tabela com filtros e diferenças de A e B em relação ao atual |
| 4. Comparar A × B | Agregados, destino por tipo de vínculo, maiores ganhos e perdas de B em relação a A |
| 5. Explicar município | Mostra como o score de um município é formado e compara dois municípios |
| 6. Simulações salvas | Salvar, listar, carregar (tudo ou só A/B), excluir e exportar/importar JSON |
| 7. Dados e metodologia | Bases em uso (real/fictícia), fórmulas e variáveis candidatas |

## Metodologia (resumo)

```
N*ₘ    = Σ quantidade × peso_categoria × peso_vínculo
Scoreₘ = N*ₘ × Π fatores ativos (IVS, IED, porte, Amazônia, ANS, capital)
Valorₘ = Recurso × Scoreₘ / Σ Score          (dentro do escopo: Brasil, região ou UF)
Diferençaₘ = Valorₘ − Repasse atualₘ          (com Recurso = total repassado no mês)
```

As variáveis candidatas a bônus estão em [`docs/VARIAVEIS.md`](docs/VARIAVEIS.md).

Regras opcionais: intensidade de transição λ (mistura com o valor atual), perda máxima em relação ao atual e valor mínimo por município. Todas preservam o orçamento total. Os detalhes estão em [`docs/METODOLOGIA.md`](docs/METODOLOGIA.md).

Os pesos padrão ficam em [`simulador/config.py`](simulador/config.py).

---

## Rodar localmente

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Para rodar os testes: `pip install pytest && pytest`.

## Gerar a base de profissionais a partir do ElastiCNES

Exporte os CSVs do painel **Profissionais** com os CBOs de enfermagem (um arquivo por região, se for grande) e rode:

```bash
python scripts/preparar_dados_cnes.py dados/brutos/*.csv -o dados/profissionais.csv.gz
```

O script junta os arquivos, remove linhas repetidas e classifica CBO, vínculo e natureza jurídica. Ele conta vínculos, profissionais únicos (CNS) e equivalente de tempo integral. Também gera `mapa_vinculos.csv` e `mapa_cbo.csv` para você conferir a classificação. A saída é agregada por município, sem nomes nem CNS.

---

## Deploy no Render

1. Suba o projeto para um repositório no GitHub.
2. No Render: **New → Blueprint** → escolha o repositório. O `render.yaml` cria:
   - o serviço web `simpiso` (Streamlit);
   - o banco Postgres `simpiso-db`, onde ficam as simulações salvas. A variável `DATABASE_URL` é ligada automaticamente.
3. *(Opcional)* No serviço web, defina `APP_SENHA` para pedir uma senha de acesso.

Observações:

- Sem `DATABASE_URL`, as simulações vão para um SQLite local. No Render esse disco é apagado a cada deploy, então use o Postgres.
- O Postgres do plano gratuito do Render expira em 30 dias. Por isso o blueprint usa o plano `basic-256mb`, que é pago.
- O serviço web está no plano `starter`. O plano `free` também funciona, mas hiberna após um tempo sem uso.

## Estrutura

```
app.py                       interface Streamlit
simulador/config.py          catálogos e pesos padrão
simulador/dados.py           leitura, validação e classificação
simulador/metodologia.py     cálculo (funções puras, testadas)
simulador/persistencia.py    simulações salvas (SQLAlchemy)
simulador/ui.py              gráficos, formatação, exportação
scripts/preparar_dados_cnes.py   ElastiCNES → base agregada
scripts/gerar_dados_ficticios.py repasses e profissionais fictícios
tests/                       pytest (cálculo + interface)
```
