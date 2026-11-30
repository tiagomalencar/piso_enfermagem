### Variáveis candidatas para bonificar o repasse

**Já disponíveis no Base_BR (ativáveis no simulador)**

| Variável | Lógica da bonificação |
|---|---|
| IVS (IPEA) | Mais recurso onde a vulnerabilidade social é maior |
| IED (estratos 1–4) | Estratificação já usada no financiamento da APS; estrato 1 = mais vulnerável |
| Porte populacional | Municípios pequenos têm menos escala e mais dificuldade de fixar profissionais |
| Amazônia Legal | Custo logístico e de provimento maiores |
| Cobertura de planos (ANS) | Baixa cobertura = população mais dependente do SUS |
| Capital | Permite um redutor (ou bônus) específico para capitais |

IVS e IED medem coisas parecidas. Ativar os dois com pesos cheios dobra o efeito da vulnerabilidade; prefira um deles ou reduza os pesos.

**Outras que valem a pena buscar**

| Variável | Fonte | Lógica |
|---|---|---|
| Tipologia rural-urbana (urbano, intermediário, rural adjacente/remoto) | IBGE | Remoto = maior dificuldade de provimento |
| Profissionais de enfermagem por mil habitantes | CNES + IBGE | Bônus para quem tem escassez, equilibrando a contagem |
| Capacidade fiscal (receita corrente per capita) | Siconfi/STN | Menos receita = menos capacidade de pagar o piso |
| Despesa com pessoal / RCL (limite da LRF) | Siconfi | Municípios no limite têm menos margem para absorver o piso |
| Diferença média entre o piso e a remuneração | Base do repasse atual / RAIS | É o que a regra atual compensa; útil como fator de transição |
| IDHM ou renda per capita | PNUD/IBGE | Alternativas ao IVS |
| Semiárido, faixa de fronteira, terra indígena e quilombola | IBGE/Funai/Incra | Bônus para territórios específicos |
| Cobertura da APS / ESF | e-Gestor | Prioriza onde a enfermagem sustenta a atenção primária |

Para incluir uma nova variável no simulador, acrescente a coluna em `indicadores_municipais.xlsx` e uma entrada em `FATORES` (`simulador/config.py`). Variáveis contínuas devem ser transformadas em faixas.
