"""Catálogos e parâmetros padrão do simulador.

Tudo o que o gestor pode ajustar na tela nasce daqui. Para mudar um padrão
institucional (ex.: um novo peso de vínculo), altere este arquivo.
"""

from __future__ import annotations

import copy

# ---------------------------------------------------------------------------
# Categorias profissionais (CBO -> categoria)
# ---------------------------------------------------------------------------
# Pesos padrão seguem a proporção do piso legal (Lei 14.434/2022):
# técnico = 70% e auxiliar/parteira = 50% do piso do enfermeiro.
CATEGORIAS = {
    "enfermeiro": "Enfermeiro(a)",
    "tecnico": "Técnico(a) de enfermagem",
    "auxiliar": "Auxiliar de enfermagem",
    "parteira": "Parteira",
    "outros": "Outras ocupações de enfermagem",
}

PESOS_CATEGORIA_PADRAO = {
    "enfermeiro": 1.00,
    "tecnico": 0.70,
    "auxiliar": 0.50,
    "parteira": 0.50,
    "outros": 0.00,
}

# CBOs explicitamente mapeados; o restante cai em regras por prefixo (ver dados.py)
CBO_CATEGORIA = {
    # Técnicos
    "322205": "tecnico",
    "322210": "tecnico",
    "322215": "tecnico",
    "322220": "tecnico",
    "322245": "tecnico",
    # Auxiliares
    "322230": "auxiliar",
    "322235": "auxiliar",
    "322250": "auxiliar",
    # Parteiras
    "515115": "parteira",
    # Fora do piso (atendente, professores, perfusionista, instrumentador etc.)
    "515110": "outros",
    "234415": "outros",
    "233125": "outros",
    "223570": "outros",
    "322225": "outros",
}

# ---------------------------------------------------------------------------
# Grupos de vínculo (código CNES -> grupo de risco)
# ---------------------------------------------------------------------------
# O código de vínculo do CNES/ElastiCNES tem 6 dígitos (ex.: "010101 VINCULO
# EMPREGATICIO ESTATUTARIO EFETIVO SERVIDOR PROPRIO"). O mapeamento abaixo usa
# o prefixo mais longo que casar.
GRUPOS_VINCULO = {
    "estatutario": "Estatutário (servidor efetivo)",
    "empregado_publico": "Empregado público (CLT)",
    "celetista": "Celetista (CLT privado)",
    "prazo_determinado": "Contrato por prazo determinado",
    "comissionado": "Cargo comissionado",
    "intermediado": "Intermediado (OS, empresa, cooperativa)",
    "autonomo": "Autônomo",
    "formacao": "Residente / estagiário / bolsista",
    "informal": "Informal",
    "outros": "Outros / não identificado",
    "nao_detalhado": "Não detalhado (contagem da base de repasses)",
}

# Menor risco de descontinuidade -> maior peso
PESOS_VINCULO_PADRAO = {
    "estatutario": 1.00,
    "empregado_publico": 0.90,
    "celetista": 0.75,
    "prazo_determinado": 0.60,
    "comissionado": 0.50,
    "intermediado": 0.50,
    "autonomo": 0.35,
    "formacao": 0.00,
    "informal": 0.10,
    "outros": 0.30,
    "nao_detalhado": 1.00,
}

VINCULO_PREFIXOS = {
    "0101": "estatutario",
    "0102": "empregado_publico",
    "0103": "prazo_determinado",
    "0104": "comissionado",
    "0105": "celetista",
    "02": "autonomo",
    "05": "formacao",
    "06": "formacao",
    "07": "formacao",
    "08": "intermediado",
    "09": "informal",
    "1001": "estatutario",  # servidor cedido para iniciativa privada
    "1002": "empregado_publico",
    "1003": "comissionado",
}

# ---------------------------------------------------------------------------
# Natureza jurídica do estabelecimento (elegibilidade, art. 1120-B)
# ---------------------------------------------------------------------------
NATUREZAS = {
    "publica": "Administração pública",
    "sem_fins_lucrativos": "Entidade sem fins lucrativos",
    "empresarial": "Entidade empresarial",
    "outros": "Pessoa física / outros",
}
NATUREZA_PREFIXO = {"1": "publica", "3": "sem_fins_lucrativos", "2": "empresarial", "4": "outros"}
# Texto usado pelo ElastiCNES na coluna natureza_juridica
NATUREZA_TEXTO = {"PUBLICO": "publica", "SEM FINS LUCRATIVOS": "sem_fins_lucrativos", "PRIVADO": "empresarial"}

# Os 26 CBOs de enfermagem usados no simulador (os demais são descartados ao preparar a base)
CBOS_ENFERMAGEM = {
    "223505", "223510", "223515", "223520", "223525", "223530", "223535", "223540", "223545", "223550",
    "223555", "223560", "223565", "223580", "223585",
    "322205", "322210", "322215", "322220", "322230", "322235", "322245", "322250",
    "515110", "234415", "233125",
}

# ---------------------------------------------------------------------------
# Fatores de bonificação (multiplicadores por município)
# ---------------------------------------------------------------------------
# Cada fator é uma variável categórica do município. O cenário escolhe quais
# fatores ficam ativos e o multiplicador de cada categoria (1,00 = neutro).
# O fator total do município é o PRODUTO dos fatores ativos.
FATORES = {
    "ivs": {
        "rotulo": "IVS — Índice de Vulnerabilidade Social (IPEA)",
        "descricao": "Mais recurso onde a vulnerabilidade social é maior.",
        "categorias": [
            ("muito_alto", "Muito alta vulnerabilidade"),
            ("alto", "Alta vulnerabilidade"),
            ("medio", "Média vulnerabilidade"),
            ("baixo", "Baixa vulnerabilidade"),
            ("muito_baixo", "Muito baixa vulnerabilidade"),
        ],
        "pesos": {"muito_alto": 1.30, "alto": 1.15, "medio": 1.00, "baixo": 0.90, "muito_baixo": 0.80},
        "ativo": {"A": True, "B": False},
    },
    "ied": {
        "rotulo": "IED — Índice de Equidade e Dimensionamento",
        "descricao": "Estratificação da APS (estrato 1 = maior vulnerabilidade). Evite ativar junto com o IVS sem "
                     "reduzir os pesos: os dois medem vulnerabilidade e o efeito se soma.",
        "categorias": [
            ("1", "Estrato 1 (maior vulnerabilidade)"),
            ("2", "Estrato 2"),
            ("3", "Estrato 3"),
            ("4", "Estrato 4 (menor vulnerabilidade)"),
        ],
        "pesos": {"1": 1.25, "2": 1.10, "3": 1.00, "4": 0.90},
        "ativo": {"A": False, "B": True},
    },
    "porte": {
        "rotulo": "Porte populacional",
        "descricao": "Municípios pequenos têm menos escala e mais dificuldade de fixar profissionais.",
        "categorias": [
            ("1", "Até 20 mil hab."),
            ("2", "20 a 50 mil hab."),
            ("3", "50 a 100 mil hab."),
            ("4", "Acima de 100 mil hab."),
        ],
        "pesos": {"1": 1.15, "2": 1.05, "3": 1.00, "4": 0.95},
        "ativo": {"A": True, "B": True},
    },
    "amazonia": {
        "rotulo": "Amazônia Legal",
        "descricao": "Custo logístico e dificuldade de provimento maiores.",
        "categorias": [("sim", "Amazônia Legal"), ("nao", "Fora da Amazônia Legal")],
        "pesos": {"sim": 1.15, "nao": 1.00},
        "ativo": {"A": False, "B": True},
    },
    "cobertura_ans": {
        "rotulo": "Cobertura de planos de saúde (ANS)",
        "descricao": "Menor cobertura de planos = maior dependência do SUS.",
        "categorias": [
            ("ate5", "Até 5% da população"),
            ("5a15", "5% a 15%"),
            ("15a30", "15% a 30%"),
            ("acima30", "Acima de 30%"),
        ],
        "pesos": {"ate5": 1.10, "5a15": 1.05, "15a30": 1.00, "acima30": 0.90},
        "ativo": {"A": False, "B": True},
    },
    "capital": {
        "rotulo": "Capital",
        "descricao": "Permite tratar capitais de forma diferente (ex.: redutor).",
        "categorias": [("sim", "Capital"), ("nao", "Não capital")],
        "pesos": {"sim": 1.00, "nao": 1.00},
        "ativo": {"A": False, "B": False},
    },
}

# Faixas oficiais do Atlas da Vulnerabilidade Social (usadas quando a base traz o IVS numérico)
FAIXAS_IVS_NUMERICO = [("muito_baixo", 0.200), ("baixo", 0.300), ("medio", 0.400), ("alto", 0.500), ("muito_alto", 1.0001)]

BASES_CONTAGEM = {
    "vinculos": "Vínculos (cada linha do CNES)",
    "profissionais": "Profissionais únicos (CNS) no município",
    "fte": "Equivalente tempo integral (carga horária ÷ 40h, máx. 1)",
    "repasse": "Quantidade informada na base de repasses (sem detalhe de vínculo)",
}

ESCOPOS = {
    "nacional": "Nacional (livre)",
    "regiao": "Manter o total de cada região",
    "uf": "Manter o total de cada UF",
}

# ---------------------------------------------------------------------------
# Parâmetros padrão
# ---------------------------------------------------------------------------
PARAMETROS_GLOBAIS_PADRAO = {
    "orcamento": 0.0,  # 0 = usar o total repassado na base de repasses atual
    "base_contagem": "vinculos",
    "escopo": "nacional",
    # Elegibilidade: natureza "sempre elegível" OU (demais naturezas com atende SUS / convênio SUS = SIM)
    "naturezas_sempre": ["publica"],
    "outras_se_atende_sus": True,
    "outras_se_convenio_sus": True,
}


def _fatores_padrao(letra: str) -> dict:
    return {k: {"ativo": f["ativo"][letra], "pesos": dict(f["pesos"])} for k, f in FATORES.items()}


def cenario_padrao(nome: str = "", letra: str = "A") -> dict:
    return {
        "nome": nome,
        "pesos_categoria": dict(PESOS_CATEGORIA_PADRAO),
        "pesos_vinculo": dict(PESOS_VINCULO_PADRAO),
        "fatores": _fatores_padrao(letra),
        "transicao": 1.0,  # 1 = 100% nova regra; 0 = mantém o atual
        "minimo_municipio": 0.0,  # R$ garantidos a todo município com profissional elegível
        "perda_maxima_pct": None,  # ex.: 20 => ninguém perde mais de 20% do valor atual
    }


def cenario_a_exemplo() -> dict:
    return cenario_padrao("A — IVS + porte", "A")


def cenario_b_exemplo() -> dict:
    return cenario_padrao("B — IED + porte + Amazônia + ANS", "B")


def completar_cenario(c: dict, letra: str = "A") -> dict:
    """Completa um cenário salvo numa versão antiga com as chaves que faltarem."""
    base = cenario_padrao(c.get("nome", ""), letra)
    for k, v in base.items():
        c.setdefault(k, copy.deepcopy(v))
    for k, v in base["fatores"].items():
        c["fatores"].setdefault(k, copy.deepcopy(v))
        for cat, w in v["pesos"].items():
            c["fatores"][k]["pesos"].setdefault(cat, w)
    for k, v in base["pesos_vinculo"].items():
        c["pesos_vinculo"].setdefault(k, v)
    return c


def globais_padrao() -> dict:
    return copy.deepcopy(PARAMETROS_GLOBAIS_PADRAO)


def completar_globais(g: dict) -> dict:
    """Completa/atualiza parâmetros gerais salvos numa versão antiga."""
    g = dict(g)
    for k, v in PARAMETROS_GLOBAIS_PADRAO.items():
        g.setdefault(k, copy.deepcopy(v))
    g.pop("naturezas", None)
    g.pop("somente_atende_sus", None)
    return g
