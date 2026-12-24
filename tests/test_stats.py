"""Testes unitários e de integração da análise estatística."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from reclamacoes_bcb.clean import consolidar_silver
from reclamacoes_bcb.stats import (
    analisar_estatisticas,
    bootstrap_diff_medianas,
    cliff_delta,
    corrigir_holm,
)
from reclamacoes_bcb.warehouse import construir_gold

CABECALHO = (
    "Ano;Trimestre;Categoria;Tipo;CNPJ IF;Instituição financeira;Índice;"
    "Quantidade total de reclamações respondidas;Quantidade de reclamações procedentes;"
    "Quantidade de reclamações procedentes extrapoladas;Quantidade total de reclamações analisadas;"
    "Quantidade total de clientes – CCS e SCR;"
    "Quantidade de clientes – CCS;Quantidade de clientes – SCR;"
)


def test_cliff_delta_separacao_completa() -> None:
    x = np.array([100.0, 110.0, 120.0, 130.0])
    y = np.array([10.0, 15.0, 20.0, 25.0])
    delta, mag = cliff_delta(x, y)
    assert delta == pytest.approx(1.0)
    assert mag == "grande"


def test_bootstrap_diff_medianas_reprodutivel() -> None:
    x = np.array([100.0, 120.0, 130.0, 140.0, 150.0])
    y = np.array([10.0, 15.0, 20.0, 25.0, 30.0])
    r1 = bootstrap_diff_medianas(x, y, n_resamples=500, seed=42)
    r2 = bootstrap_diff_medianas(x, y, n_resamples=500, seed=42)
    assert r1 == r2
    assert r1["diff_observada"] == pytest.approx(110.0)
    assert r1["ic95_inf"] > 0


def test_corrigir_holm() -> None:
    ajustados = corrigir_holm([0.01, 0.04, 0.03])
    assert ajustados[0] == pytest.approx(0.03)
    assert ajustados[2] == pytest.approx(0.06)
    assert ajustados[1] == pytest.approx(0.06)


def test_analisar_estatisticas_identifica_diferenca_entre_perfis(tmp_path: Path) -> None:
    dir_raw = tmp_path / "raw"
    dir_raw.mkdir(parents=True)
    linhas = [CABECALHO]
    # 6 instituições de crédito intensivo com índice alto (150-250)
    for i in range(6):
        ext = 300 + i * 40
        cli = 2_000_000
        idx = f"{(ext / cli * 1_000_000):.2f}".replace(".", ",")
        linhas.append(
            f"2025;4º;Demais;Conglomerado; ;CRED_{i};{idx};800;150;{ext};300;{cli};1000000;1600000;"
        )
    # 6 instituições de contas/pagamentos com índice baixo (10-35)
    for i in range(6):
        ext = 100 + i * 20
        cli = 10_000_000
        idx = f"{(ext / cli * 1_000_000):.2f}".replace(".", ",")
        linhas.append(
            f"2025;4º;Top 15 - Bancos;Conglomerado; ;PAY_{i};{idx};"
            f"500;50;{ext};200;{cli};9900000;300000;"
        )

    (dir_raw / "ranking_2025_t4.csv").write_bytes("\n".join(linhas).encode("cp1252"))
    silver = tmp_path / "silver.parquet"
    gold = tmp_path / "gold.duckdb"
    out_json = tmp_path / "resumo.json"

    consolidar_silver(dir_raw, silver)
    construir_gold(silver, gold)
    resumo = analisar_estatisticas(gold, out_json)

    assert out_json.exists()
    testes = resumo["testes_estatisticos"]
    assert testes["kruskal_wallis_perfis"]["p_valor"] < 0.01
    assert testes["correlacoes_spearman"]["scr_vs_indice"]["rho"] > 0.7


def test_binomial_negativa_proporcionalidade() -> None:
    import pandas as pd

    from reclamacoes_bcb.stats import ajustar_binomial_negativa

    rng = np.random.default_rng(7)
    clientes = np.geomspace(10_000, 10_000_000, 120)
    # Contagem aproximadamente proporcional aos clientes (beta ~ 1.0)
    mu = clientes * 0.00005
    y = rng.poisson(mu)
    df = pd.DataFrame(
        {
            "instituicao_sk": np.repeat(np.arange(30), 4),
            "clientes_total": clientes,
            "contagem": y,
        }
    )
    res = ajustar_binomial_negativa(df, "contagem")
    assert 0.85 <= float(res["beta_log_clientes"]) <= 1.15
    assert res["n_registros"] == 120
    assert res["n_instituicoes"] == 30


def test_calcular_curvas_funil_estreita_com_porte() -> None:
    from reclamacoes_bcb.stats import calcular_curvas_funil

    curvas = calcular_curvas_funil(
        taxa_global_por_milhao=50.0, n_min=10_000, n_max=10_000_000, n_pontos=10
    )
    assert len(curvas) == 10
    # Quanto maior a base, mais estreito o limite superior do funil
    assert curvas[0]["ic998_sup"] > curvas[-1]["ic998_sup"]
    assert curvas[-1]["ic95_sup"] > 50.0
