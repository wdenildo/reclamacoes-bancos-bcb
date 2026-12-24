"""Testes unitários da etapa de limpeza e padronização."""

from __future__ import annotations

from pathlib import Path

import pytest

from reclamacoes_bcb.clean import (
    classificar_perfil_carteira,
    ler_csv_trimestre,
    normalizar_instituicao,
)

CSV_AMOSTRA = (
    "Ano;Trimestre;Categoria;Tipo;CNPJ IF;Instituição financeira;Índice;"
    "Quantidade total de reclamações respondidas;Quantidade de reclamações procedentes;"
    "Quantidade de reclamações procedentes extrapoladas;Quantidade total de reclamações analisadas;"
    "Quantidade total de clientes – CCS e SCR;"
    "Quantidade de clientes – CCS;Quantidade de clientes – SCR;\n"
    "2025;4º;Top 15 - Bancos, Financeiras e Instituições de Pagamento;Conglomerado; ;"
    "99PAY (conglomerado);16,00;1777;134;418;570;26108586;26108584;2;\n"
    "2025;4º;Demais Bancos, Financeiras e Instituições de Pagamento;Conglomerado; ;"
    "BANCO CREDITO EXEMPLO (conglomerado);250,50;1000;200;500;400;2000000;1000000;1600000;\n"
    "2025;4º;Demais Bancos, Financeiras e Instituições de Pagamento;Conglomerado; ;"
    "BANCO SEM INDICE (conglomerado); ;10;1;2;5;50000;45000;10000;\n"
)


def test_normalizar_instituicao_aplica_alias() -> None:
    canonico, chave = normalizar_instituicao("  99PAY  (conglomerado) ")
    assert canonico == "99PAY IP (CONGLOMERADO)"
    assert chave == "99PAY IP (CONGLOMERADO)"


@pytest.mark.parametrize(
    ("razao", "esperado"),
    [
        (0.75, "credito_intensivo"),
        (0.50, "credito_intensivo"),
        (0.30, "carteira_mista"),
        (0.15, "carteira_mista"),
        (0.05, "contas_pagamentos"),
        (0.0, "contas_pagamentos"),
        (None, "nao_informado"),
    ],
)
def test_classificar_perfil_carteira(razao: float | None, esperado: str) -> None:
    assert classificar_perfil_carteira(razao) == esperado


def test_ler_csv_trimestre_cp1252_e_metricas(tmp_path: Path) -> None:
    arq = tmp_path / "ranking_2025_t4.csv"
    arq.write_bytes(CSV_AMOSTRA.encode("cp1252"))

    df = ler_csv_trimestre(arq)
    assert len(df) == 3
    assert set(df["trimestre"]) == {4}

    pay = df[df["instituicao_chave"] == "99PAY IP (CONGLOMERADO)"].iloc[0]
    assert pay["categoria_grupo"] == "Top 15"
    assert pay["perfil_carteira"] == "contas_pagamentos"
    assert pay["indice_oficial"] == pytest.approx(16.0)
    assert pay["indice_recalculado"] == pytest.approx(418 / 26108586 * 1_000_000, rel=1e-4)
    assert pay["taxa_procedencia"] == pytest.approx(134 / 570, rel=1e-4)

    cred = df[df["instituicao_chave"] == "BANCO CREDITO EXEMPLO (CONGLOMERADO)"].iloc[0]
    assert cred["perfil_carteira"] == "credito_intensivo"
    assert cred["razao_scr_clientes"] == pytest.approx(0.80)

    sem_idx = df[df["instituicao_chave"] == "BANCO SEM INDICE (CONGLOMERADO)"].iloc[0]
    assert bool(sem_idx["tem_indice_oficial"]) is False
