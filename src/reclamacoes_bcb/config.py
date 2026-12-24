"""Configurações do pipeline de reclamações de instituições financeiras do BCB."""

from __future__ import annotations

from pathlib import Path

# Série homogênea da nova metodologia oficial do BCB (amostragem + extrapolação),
# iniciada com esquema completo a partir do 3º trimestre de 2024.
PERIODOS_SERIE_HOMOGENEA: tuple[tuple[int, int], ...] = (
    (2024, 3),
    (2024, 4),
    (2025, 1),
    (2025, 2),
    (2025, 3),
    (2025, 4),
    (2026, 1),
    (2026, 2),
    (2026, 3),
)

URL_BASE_BCB = "https://www3.bcb.gov.br/rdrweb/rest/ext/ranking/arquivo"
FONTE_PORTAL_BCB = (
    "https://dadosabertos.bcb.gov.br/dataset/"
    "ranking-de-instituicoes-por-indice-de-reclamacoes"
)
LICENCA_DADOS = "Open Data Commons Open Database License (ODbL)"

# Mapeamento explícito e auditável de renomeações conhecidas no cadastro do BCB
# ao longo dos trimestres analisados, garantindo continuidade longitudinal.
ALIASES_INSTITUICAO: dict[str, str] = {
    "99PAY (CONGLOMERADO)": "99PAY IP (CONGLOMERADO)",
    "CLOUDWALK (CONGLOMERADO)": "CLOUDWALK IP (CONGLOMERADO)",
    "EBANX (CONGLOMERADO)": "EBANX IP (CONGLOMERADO)",
    "MERCADO PAGO (CONGLOMERADO)": "MERCADO PAGO IP (CONGLOMERADO)",
    "PICPAY (CONGLOMERADO)": "PICPAY BANK (CONGLOMERADO)",
    "SUMUP (CONGLOMERADO)": "SUMUP IP (CONGLOMERADO)",
}

PERFIS_CARTEIRA_VALIDOS: frozenset[str] = frozenset(
    {
        "credito_intensivo",
        "carteira_mista",
        "contas_pagamentos",
        "nao_informado",
    }
)


def raiz_padrao() -> Path:
    return Path.cwd()
