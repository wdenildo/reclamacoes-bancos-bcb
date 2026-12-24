"""Testes unitários e de integração da análise estatística."""

from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

from reclamacoes_bcb.clean import consolidar_silver
from reclamacoes_bcb.stats import (
    analisar_estatisticas,
    bootstrap_diff_medianas,
    cliff_delta,
    corrigir_holm,
    grupo_por_instituicao,
    moda_com_desempate,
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


def _pipeline_real(tmp_path: Path) -> tuple[Path, dict]:
    """Roda o pipeline sobre os 9 CSVs oficiais versionados em data/raw."""
    raiz = Path(__file__).resolve().parents[1]
    raw = raiz / "data" / "raw"
    if not list(raw.glob("ranking_*_t*.csv")):
        pytest.skip("CSVs oficiais ausentes em data/raw")
    silver = tmp_path / "silver.parquet"
    gold = tmp_path / "gold.duckdb"
    consolidar_silver(raw, silver)
    construir_gold(silver, gold)
    return gold, analisar_estatisticas(gold, tmp_path / "resumo.json")


def test_moda_com_desempate_e_estavel_e_alfabetica() -> None:
    assert moda_com_desempate(pd.Series(["b", "a", "b", "a"])) == "a"
    assert moda_com_desempate(pd.Series(["a", "b", "a", "b"][::-1])) == "a"
    assert moda_com_desempate(pd.Series(["Top 15", "Demais"])) == "Demais"
    assert moda_com_desempate(pd.Series(["x", "y", "y"])) == "y"
    # empatados em ordens diferentes de aparição: o desempate continua alfabético
    assert moda_com_desempate(pd.Series(["zeta", "alfa", "zeta", "alfa"])) == "alfa"
    assert moda_com_desempate(pd.Series(["alfa", "zeta", "alfa", "zeta"])) == "alfa"
    assert (
        moda_com_desempate(pd.Series(["credito_intensivo", "carteira_mista"] * 3))
        == "carteira_mista"
    )


def test_grupo_unico_por_instituicao_nos_dois_recortes(tmp_path: Path) -> None:
    gold, resumo = _pipeline_real(tmp_path)
    con = duckdb.connect(gold.as_posix(), read_only=True)
    try:
        df = con.execute(
            "SELECT instituicao_sk, categoria_grupo FROM fato_reclamacao_trimestre"
        ).df()
        alertas = con.execute(
            "SELECT instituicao_sk, categoria_grupo, perfil_carteira FROM vw_piora_estrutural"
        ).df()
    finally:
        con.close()
    esperado = grupo_por_instituicao(df).to_dict()

    anon = "Instituição de micro-base (< 10 mil clientes)"
    publicados = {
        d["instituicao_canonica"]: d["categoria_grupo"]
        for d in resumo["dispersao_instituicoes"]
        if d["instituicao_canonica"] != anon
    }
    todos = {
        d["instituicao_canonica"]: d["categoria_grupo"]
        for d in resumo["funil_porte"]["pontos_instituicoes"]
        if d["instituicao_canonica"] != anon
    }

    pub = resumo["testes_estatisticos"]["comparacao_top15_vs_demais"]
    sens = resumo["sensibilidade_base_completa"]["comparacao_top15_vs_demais"]
    n_top_pub = sum(1 for d in resumo["dispersao_instituicoes"] if d["categoria_grupo"] == "Top 15")
    n_top_todos = sum(
        1 for d in resumo["funil_porte"]["pontos_instituicoes"] if d["categoria_grupo"] == "Top 15"
    )
    # Mesmo critério: quem está nos dois recortes tem o mesmo grupo
    for nome, grupo in publicados.items():
        if nome in todos:
            assert grupo == todos[nome], nome
    assert pub["n_a"] == n_top_pub
    assert sens["n_a"] == n_top_todos
    assert n_top_todos == sum(1 for v in esperado.values() if v == "Top 15")
    # View SQL usa o perfil mais frequente com o mesmo desempate
    assert len(alertas) > 0


def test_criterio_grupo_resultados_esperados(tmp_path: Path) -> None:
    _, resumo = _pipeline_real(tmp_path)
    pub = resumo["testes_estatisticos"]["comparacao_top15_vs_demais"]
    sens = resumo["sensibilidade_base_completa"]["comparacao_top15_vs_demais"]
    assert (pub["n_a"], pub["n_b"]) == (22, 118)
    assert round(pub["mediana_a"], 2) == 31.33
    assert round(pub["mediana_b"] + 1e-9, 2) == 73.39
    assert pub["p_valor"] == pytest.approx(0.000293, abs=1e-6)
    assert (sens["n_a"], sens["n_b"]) == (22, 403)
    assert round(sens["mediana_a"], 2) == 31.33
    assert round(sens["mediana_b"], 2) == 33.75
    assert sens["p_valor"] == pytest.approx(0.442, abs=5e-4)


def test_view_piora_estrutural_deterministica(tmp_path: Path) -> None:
    gold, _ = _pipeline_real(tmp_path)
    resultados = []
    for threads in (1, 2, 4, 8):
        con = duckdb.connect(gold.as_posix(), read_only=True)
        try:
            con.execute(f"SET threads={threads}")
            resultados.append(
                con.execute(
                    "SELECT instituicao_sk, categoria_grupo, perfil_carteira "
                    "FROM vw_piora_estrutural ORDER BY instituicao_sk"
                ).fetchall()
            )
        finally:
            con.close()
    assert all(r == resultados[0] for r in resultados)

    caminho_sql = Path(__file__).resolve().parents[1] / "sql" / "02_analises_sql.sql"
    sql = caminho_sql.read_text(encoding="utf-8")
    assert "ANY_VALUE(perfil_carteira)" not in sql
    assert "ANY_VALUE(categoria_grupo)" not in sql
