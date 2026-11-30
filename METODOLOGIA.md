### Como o valor de cada município é calculado

**1. Profissionais elegíveis.** Com a base do ElastiCNES, contam os profissionais de enfermagem lotados em estabelecimentos das naturezas jurídicas selecionadas (por padrão: administração pública e entidades sem fins lucrativos) e, opcionalmente, apenas os que atendem SUS. A contagem pode ser feita por **vínculo**, por **profissional único (CNS)** ou em **equivalente de tempo integral** (carga horária ÷ 40h, limitado a 1 por vínculo). Sem a base do ElastiCNES, usa-se a quantidade de profissionais informada na base de repasses. Nesse caso não há detalhe de vínculo nem de categoria.

**2. Profissionais ponderados.** Cada profissional é multiplicado pelo peso da sua **categoria** e pelo peso do seu **tipo de vínculo**:

> N\*ₘ = Σ (quantidade × peso da categoria × peso do vínculo)

Os pesos padrão de categoria seguem a proporção do piso legal (Lei 14.434/2022): técnico = 0,70 e auxiliar/parteira = 0,50 do enfermeiro. Os de vínculo dão mais peso a vínculos de menor risco de descontinuidade (estatutário 1,00 → informal 0,10).

**3. Fatores de bonificação.** O resultado é multiplicado pelos fatores ativos no cenário. Cada fator dá um multiplicador para a categoria do município (1,00 = neutro):

> Scoreₘ = N\*ₘ × fator IVS × fator IED × fator porte × fator Amazônia × fator ANS × fator capital

Fatores inativos valem 1,00. Municípios sem informação num fator também ficam com 1,00.

**4. Rateio.** O orçamento é dividido proporcionalmente ao score:

> Valorₘ = Orçamento × Scoreₘ ÷ Σ Score

Com escopo **por UF** ou **por região**, cada UF/região mantém o total que recebe hoje e o rateio acontece só entre seus municípios.

**5. Transição e garantias** (opcionais, exigem o valor atual na base):

- **Intensidade λ**: Valor = λ × nova regra + (1 − λ) × atual.
- **Perda máxima**: nenhum município recebe menos que (1 − p%) do valor atual.
- **Mínimo por município**: valor garantido a todo município com profissional elegível.

As garantias são financiadas pelos demais municípios do mesmo escopo, proporcionalmente ao valor de cada um, de forma que o total distribuído continue igual ao orçamento.

**Comparações com o atual.** Por padrão, o recurso distribuído em A e B é **igual ao total repassado no mês**. Assim a diferença em cada município (cenário − atual) mostra só o efeito da regra. Se outro valor for informado, o repasse atual é reescalado para ele.

---

### Dicionário de dados

**indicadores_municipais** (formato Base_BR) — `COD_MUN`, `NOME_MUN`, `UF`, `Região`, `POP_BRRASIL`, `PORTE_POP`, `Índice de Equidade e Dimensionamento (IED)`, `CLASS_IVS`/`DS_IVS` (ou `ivs` numérico), `MUN_AMAZONIA_LEGAL`, `CAPITAL`, `% Cobertura ANS`.

**repasse_atual** — `cod_ibge` (ou `municipio` + `uf`), `valor_repassado` e `qtd_enfermeiros`. Aceita CSV com `;` e número no formato brasileiro, ou Excel. Linhas repetidas do mesmo município são somadas.

**profissionais** (opcional) — `cod_ibge`, `categoria`, `grupo_vinculo`, `natureza`, `atende_sus`, `vinculos`, `profissionais`, `fte`. Gere com `python scripts/preparar_dados_cnes.py <csvs do ElastiCNES>`.
