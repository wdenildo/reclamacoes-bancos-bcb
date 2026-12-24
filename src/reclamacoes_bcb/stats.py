"""Análise estatística sobre o Ranking de Reclamações do BCB.

Inclui testes não-paramétricos, modelo de contagem Binomial Negativa com erro
padrão agrupado por instituição, análise de sensibilidade incluindo registros
sem índice oficial publicado e limites de gráfico de funil por porte.
"""

from __future__ import annotations

import json
from itertools import combinations
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import optimize
from scipy import stats as sp_stats


def _sanitizar_json(obj: object) -> object:
    """Converte NaN/Inf em None para gerar JSON estrito compatível com navegadores."""
    if isinstance(obj, float):
        if np.isnan(obj) or np.isinf(obj):
            return None
        return obj
    if isinstance(obj, np.floating):
        val = float(obj)
        return None if (np.isnan(val) or np.isinf(val)) else val
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, dict):
        return {k: _sanitizar_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitizar_json(v) for v in obj]
    return obj


def moda_com_desempate(valores: pd.Series) -> str:
    """Valor mais frequente; em empate, o primeiro em ordem alfabética.

    Desempate fixo e documentado, igual ao usado nas views SQL: o resultado não
    depende da ordem das linhas nem do número de threads do DuckDB.
    """
    contagem = valores.dropna().astype(str).value_counts()
    if contagem.empty:
        return ""
    maior = int(contagem.max())
    return sorted(str(v) for v in contagem[contagem == maior].index)[0]


def grupo_por_instituicao(df: pd.DataFrame) -> pd.Series:
    """Grupo (Top 15 ou Demais) de cada instituição, calculado uma única vez.

    Critério único para o recorte publicado e para a base com clientes informados:
    a categoria mais frequente entre todos os registros da instituição (com ou sem
    índice publicado). Em empate, vale a primeira categoria em ordem alfabética.
    """
    return df.groupby("instituicao_sk")["categoria_grupo"].agg(moda_com_desempate)


def cliff_delta(x: np.ndarray, y: np.ndarray) -> tuple[float, str]:
    """Calcula o tamanho de efeito Cliff's delta e a magnitude (Romano et al., 2006)."""
    arr_x = np.asarray(x, dtype=float)
    arr_y = np.asarray(y, dtype=float)
    if arr_x.size == 0 or arr_y.size == 0:
        raise ValueError("Amostras não podem ser vazias para Cliff's delta.")

    diff = arr_x[:, None] - arr_y[None, :]
    gt = np.sum(diff > 0)
    lt = np.sum(diff < 0)
    delta = float((gt - lt) / (arr_x.size * arr_y.size))
    abs_d = abs(delta)
    if abs_d < 0.147:
        mag = "desprezivel"
    elif abs_d < 0.33:
        mag = "pequeno"
    elif abs_d < 0.474:
        mag = "medio"
    else:
        mag = "grande"
    return delta, mag


def bootstrap_diff_medianas(
    x: np.ndarray,
    y: np.ndarray,
    n_resamples: int = 2000,
    seed: int = 42,
) -> dict[str, float]:
    """Calcula IC 95% via bootstrap percentil para median(x) - median(y)."""
    arr_x = np.asarray(x, dtype=float)
    arr_y = np.asarray(y, dtype=float)
    if arr_x.size == 0 or arr_y.size == 0:
        raise ValueError("Amostras não podem ser vazias para bootstrap.")

    rng = np.random.default_rng(seed)
    idx_x = rng.integers(0, arr_x.size, size=(n_resamples, arr_x.size))
    idx_y = rng.integers(0, arr_y.size, size=(n_resamples, arr_y.size))
    diffs = np.median(arr_x[idx_x], axis=1) - np.median(arr_y[idx_y], axis=1)
    ic_inf, ic_sup = np.percentile(diffs, [2.5, 97.5])
    return {
        "diff_observada": float(np.median(arr_x) - np.median(arr_y)),
        "ic95_inf": float(ic_inf),
        "ic95_sup": float(ic_sup),
    }


def corrigir_holm(p_valores: list[float]) -> list[float]:
    """Aplica correção de Holm-Bonferroni para múltiplas comparações."""
    m = len(p_valores)
    if m == 0:
        return []
    ordem = np.argsort(p_valores)
    ajustados = np.empty(m, dtype=float)
    anterior = 0.0
    for pos, idx in enumerate(ordem):
        bruto = p_valores[idx] * (m - pos)
        valor = min(1.0, max(anterior, bruto))
        ajustados[idx] = valor
        anterior = valor
    return [float(v) for v in ajustados]


def ajustar_binomial_negativa(
    df: pd.DataFrame,
    col_y: str,
    col_clientes: str = "clientes_total",
    col_grupo: str = "instituicao_sk",
) -> dict[str, object]:
    """Ajusta GLM Binomial Negativa de contagem ~ log(clientes) com EP agrupado.

    Estima o parâmetro de dispersão alpha por máxima verossimilhança de perfil
    e calcula erro padrão robusto agrupado por instituição (tratando trimestres
    repetidos). Testa H0: beta = 1 (proporcionalidade constante entre reclamações
    e tamanho da base).
    """
    sub = df[[col_y, col_clientes, col_grupo]].dropna().copy()
    sub = sub[sub[col_clientes] > 0]
    if len(sub) < 10 or sub[col_grupo].nunique() < 3:
        return {"erro": "amostra_insuficiente", "n_registros": len(sub)}

    y = sub[col_y].astype(float).to_numpy()
    log_cli = np.log(sub[col_clientes].astype(float).to_numpy())
    matriz_x = sm.add_constant(log_cli)

    def neg_ll(log_alpha: float) -> float:
        alpha_val = float(np.exp(log_alpha))
        res_tmp = sm.GLM(
            y, matriz_x, family=sm.families.NegativeBinomial(alpha=alpha_val)
        ).fit()
        return -float(res_tmp.llf)

    opt = optimize.minimize_scalar(neg_ll, bounds=(-4.0, 4.0), method="bounded")
    alpha_mle = float(np.exp(opt.x))

    glm = sm.GLM(y, matriz_x, family=sm.families.NegativeBinomial(alpha=alpha_mle))
    res = glm.fit(cov_type="cluster", cov_kwds={"groups": sub[col_grupo].to_numpy()})

    beta = float(res.params[1])
    se_cluster = float(res.bse[1])
    z_vs_1 = (beta - 1.0) / se_cluster if se_cluster > 0 else float("nan")
    p_vs_1 = float(2.0 * (1.0 - sp_stats.norm.cdf(abs(z_vs_1))))
    ci_inf = beta - 1.96 * se_cluster
    ci_sup = beta + 1.96 * se_cluster

    return {
        "variavel_resposta": col_y,
        "n_registros": len(sub),
        "n_instituicoes": int(sub[col_grupo].nunique()),
        "alpha_mle": round(alpha_mle, 4),
        "beta_log_clientes": round(beta, 4),
        "erro_padrao_cluster": round(se_cluster, 4),
        "ic95_inf": round(ci_inf, 4),
        "ic95_sup": round(ci_sup, 4),
        "z_contra_1": round(float(z_vs_1), 3),
        "p_valor_contra_1": p_vs_1,
        "difere_de_1_5pct": bool(p_vs_1 < 0.05),
    }


def calcular_curvas_funil(
    taxa_global_por_milhao: float,
    n_min: float = 1_000.0,
    n_max: float = 200_000_000.0,
    n_pontos: int = 40,
) -> list[dict[str, float]]:
    """Calcula limites de controle de gráfico de funil (95% e 99,8%) por porte.

    Sob Poisson com taxa p = taxa_global / 1e6, o desvio-padrão da taxa por
    milhão em uma base de N clientes é sqrt(taxa_global * 1e6 / N).
    """
    grade = np.geomspace(n_min, n_max, n_pontos)
    curvas: list[dict[str, float]] = []
    for n_cli in grade:
        dp = float(np.sqrt(taxa_global_por_milhao * 1_000_000.0 / n_cli))
        curvas.append(
            {
                "clientes": round(float(n_cli), 0),
                "taxa_referencia": round(taxa_global_por_milhao, 2),
                "ic95_sup": round(taxa_global_por_milhao + 1.96 * dp, 2),
                "ic95_inf": round(max(0.0, taxa_global_por_milhao - 1.96 * dp), 2),
                "ic998_sup": round(taxa_global_por_milhao + 3.09 * dp, 2),
                "ic998_inf": round(max(0.0, taxa_global_por_milhao - 3.09 * dp), 2),
            }
        )
    return curvas


def _comparar_dois_grupos(
    nome_a: str,
    valores_a: np.ndarray,
    nome_b: str,
    valores_b: np.ndarray,
) -> dict[str, object]:
    u_stat, p_val = sp_stats.mannwhitneyu(valores_a, valores_b, alternative="two-sided")
    delta, magnitude = cliff_delta(valores_a, valores_b)
    boot = bootstrap_diff_medianas(valores_a, valores_b)
    return {
        "grupo_a": nome_a,
        "grupo_b": nome_b,
        "n_a": int(valores_a.size),
        "n_b": int(valores_b.size),
        "mediana_a": float(np.median(valores_a)),
        "mediana_b": float(np.median(valores_b)),
        "mann_whitney_u": float(u_stat),
        "p_valor": float(p_val),
        "cliff_delta": round(delta, 4),
        "magnitude_efeito": magnitude,
        "bootstrap_diff_medianas": {
            "diff_observada": round(boot["diff_observada"], 2),
            "ic95_inf": round(boot["ic95_inf"], 2),
            "ic95_sup": round(boot["ic95_sup"], 2),
        },
    }


def analisar_estatisticas(
    duckdb_path: Path,
    destino_json: Path | None = None,
) -> dict[str, object]:
    """Executa testes estatísticos, modelos de contagem e sensibilidade."""
    if not duckdb_path.exists():
        raise FileNotFoundError(f"Banco DuckDB não encontrado: {duckdb_path}")

    con = duckdb.connect(duckdb_path.as_posix(), read_only=True)
    try:
        df_full = con.execute(
            """
            SELECT
                i.instituicao_sk,
                i.instituicao_canonica,
                p.periodo_codigo,
                f.categoria_grupo,
                f.perfil_carteira,
                f.tem_indice_oficial,
                f.indice_oficial,
                f.indice_recalculado,
                f.razao_scr_clientes,
                f.clientes_total,
                f.taxa_procedencia,
                f.reclamacoes_respondidas,
                f.reclamacoes_analisadas,
                f.reclamacoes_procedentes,
                f.reclamacoes_procedentes_extrapoladas
            FROM fato_reclamacao_trimestre AS f
            INNER JOIN dim_instituicao AS i ON f.instituicao_sk = i.instituicao_sk
            INNER JOIN dim_periodo AS p ON f.periodo_sk = p.periodo_sk
            """
        ).df()

        df_inst = con.execute(
            """
            WITH base AS (
                SELECT
                    i.instituicao_sk,
                    i.instituicao_canonica,
                    f.categoria_grupo,
                    f.perfil_carteira,
                    f.indice_oficial,
                    f.razao_scr_clientes,
                    f.clientes_total,
                    f.taxa_procedencia,
                    f.reclamacoes_procedentes_extrapoladas
                FROM fato_reclamacao_trimestre AS f
                INNER JOIN dim_instituicao AS i ON f.instituicao_sk = i.instituicao_sk
                WHERE f.tem_indice_oficial = TRUE
            )
            SELECT
                instituicao_sk,
                instituicao_canonica,
                COUNT(*) AS trimestres_com_indice,
                MEDIAN(indice_oficial) AS indice_mediano,
                MEDIAN(razao_scr_clientes) AS razao_scr_mediana,
                MEDIAN(clientes_total) AS clientes_mediano,
                MEDIAN(taxa_procedencia) AS taxa_procedencia_mediana,
                SUM(reclamacoes_procedentes_extrapoladas) AS total_extrapoladas
            FROM base
            GROUP BY instituicao_sk, instituicao_canonica
            ORDER BY indice_mediano DESC, instituicao_sk ASC
            """
        ).df()

        totais = con.execute(
            """
            SELECT
                COUNT(*) AS total_registros_fato,
                COUNT(DISTINCT f.periodo_sk) AS total_trimestres,
                COUNT(DISTINCT instituicao_sk) AS total_instituicoes,
                SUM(CASE WHEN tem_indice_oficial THEN 1 ELSE 0 END) AS registros_com_indice,
                SUM(COALESCE(reclamacoes_respondidas, 0)) AS total_respondidas,
                SUM(COALESCE(reclamacoes_procedentes_extrapoladas, 0)) AS total_extrapoladas,
                MIN(p.periodo_codigo) AS periodo_inicio,
                MAX(p.periodo_codigo) AS periodo_fim
            FROM fato_reclamacao_trimestre AS f
            INNER JOIN dim_periodo AS p ON f.periodo_sk = p.periodo_sk
            """
        ).fetchone()

        ultimo_periodo = totais[7]

        evolucao_perfis = con.execute(
            """
            SELECT
                periodo_codigo,
                perfil_carteira,
                qtd_instituicoes,
                ROUND(indice_mediano, 2) AS indice_mediano,
                ROUND(indice_p25, 2) AS indice_p25,
                ROUND(indice_p75, 2) AS indice_p75,
                ROUND(indice_ponderado_clientes, 2) AS indice_ponderado_clientes,
                ROUND(taxa_procedencia_agregada, 4) AS taxa_procedencia_agregada,
                CAST(total_clientes AS BIGINT) AS total_clientes,
                CAST(total_extrapoladas AS BIGINT) AS total_extrapoladas
            FROM vw_perfil_carteira_trimestre
            ORDER BY ordem_cronologica, perfil_carteira
            """
        ).df().to_dict(orient="records")

        top_ultimo = con.execute(
            """
            SELECT
                CASE
                    WHEN clientes_total < 10000 THEN 'Instituição com base < 10 mil clientes'
                    ELSE instituicao_canonica
                END AS instituicao_canonica,
                categoria_grupo,
                perfil_carteira,
                ROUND(indice_oficial, 2) AS indice_oficial,
                ROUND(delta_qoq, 2) AS delta_qoq,
                ROUND(media_movel_4t, 2) AS media_movel_4t,
                CAST(clientes_total AS BIGINT) AS clientes_total,
                CAST(reclamacoes_procedentes_extrapoladas AS BIGINT) AS extrapoladas,
                ROUND(razao_scr_clientes, 4) AS razao_scr_clientes,
                ROUND(taxa_procedencia, 4) AS taxa_procedencia
            FROM vw_ranking_historico
            WHERE periodo_codigo = ? AND clientes_total >= 10000
            ORDER BY indice_oficial DESC, instituicao_canonica ASC
            LIMIT 15
            """,
            [ultimo_periodo],
        ).df().to_dict(orient="records")

        top15_oficial = con.execute(
            """
            SELECT
                instituicao_canonica,
                perfil_carteira,
                ROUND(indice_oficial, 2) AS indice_oficial,
                ROUND(delta_qoq, 2) AS delta_qoq,
                ROUND(media_movel_4t, 2) AS media_movel_4t,
                CAST(clientes_total AS BIGINT) AS clientes_total,
                CAST(reclamacoes_procedentes_extrapoladas AS BIGINT) AS extrapoladas,
                ROUND(razao_scr_clientes, 4) AS razao_scr_clientes,
                ROUND(taxa_procedencia, 4) AS taxa_procedencia
            FROM vw_ranking_historico
            WHERE periodo_codigo = ? AND categoria_grupo = 'Top 15'
            ORDER BY indice_oficial DESC, instituicao_canonica ASC
            """,
            [ultimo_periodo],
        ).df().to_dict(orient="records")

        pareto_ultimo = con.execute(
            """
            SELECT
                instituicao_canonica,
                categoria_grupo,
                perfil_carteira,
                CAST(extrapoladas AS BIGINT) AS extrapoladas,
                ordem_volume,
                total_instituicoes_com_reclamacao,
                ROUND(pct_instituicoes_acum, 4) AS pct_instituicoes_acum,
                ROUND(pct_reclamacoes, 4) AS pct_reclamacoes,
                ROUND(pct_reclamacoes_acum, 4) AS pct_reclamacoes_acum
            FROM vw_pareto_reclamacoes
            WHERE periodo_codigo = ?
            ORDER BY ordem_volume ASC
            LIMIT 25
            """,
            [ultimo_periodo],
        ).df().to_dict(orient="records")

        alertas = con.execute(
            """
            SELECT
                instituicao_canonica,
                categoria_grupo,
                perfil_carteira,
                trimestres_com_indice,
                ROUND(indice_mediano_historico, 2) AS indice_mediano_historico,
                ROUND(primeiro_indice, 2) AS primeiro_indice,
                ROUND(ultimo_indice, 2) AS ultimo_indice,
                ROUND(delta_primeiro_ultimo, 2) AS delta_primeiro_ultimo,
                trimestres_acima_p75
            FROM vw_piora_estrutural
            WHERE alerta_estrutural = TRUE
              AND instituicao_canonica IN (
                  SELECT d.instituicao_canonica
                  FROM fato_reclamacao_trimestre AS f
                  INNER JOIN dim_instituicao AS d ON f.instituicao_sk = d.instituicao_sk
                  WHERE f.clientes_total IS NOT NULL
                  GROUP BY d.instituicao_canonica
                  HAVING MEDIAN(f.clientes_total) >= 10000
              )
            ORDER BY indice_mediano_historico DESC, instituicao_canonica ASC
            LIMIT 15
            """
        ).df().to_dict(orient="records")
    finally:
        con.close()

    # Critério único de grupo: categoria mais frequente da instituição em todos os registros
    grupos_inst = grupo_por_instituicao(df_full)
    df_inst["categoria_grupo"] = df_inst["instituicao_sk"].map(grupos_inst)
    df_inst["perfil_carteira"] = df_inst["instituicao_sk"].map(
        df_full[df_full["tem_indice_oficial"]]
        .groupby("instituicao_sk")["perfil_carteira"]
        .agg(moda_com_desempate)
    )

    # 1. Testes no recorte publicado (n = 592 registros, 140 instituições)
    indices = df_inst["indice_mediano"].dropna().to_numpy(dtype=float)
    shapiro_res: dict[str, object] = {}
    if 3 <= indices.size <= 5000:
        w_stat, p_val = sp_stats.shapiro(indices)
        shapiro_res = {
            "w": round(float(w_stat), 4),
            "p_valor": float(p_val),
            "n": int(indices.size),
            "assimetria": round(float(sp_stats.skew(indices)), 3),
            "normal_5pct": bool(p_val >= 0.05),
        }

    ordem_perfis = ["credito_intensivo", "carteira_mista", "contas_pagamentos"]
    grupos_perfil: dict[str, np.ndarray] = {}
    resumo_perfis: list[dict[str, object]] = []
    for perfil in ordem_perfis:
        sub = df_inst[df_inst["perfil_carteira"] == perfil]["indice_mediano"].dropna()
        vals = sub.to_numpy(dtype=float)
        if vals.size > 0:
            grupos_perfil[perfil] = vals
            q25, q50, q75 = np.percentile(vals, [25, 50, 75])
            resumo_perfis.append(
                {
                    "perfil_carteira": perfil,
                    "n_instituicoes": int(vals.size),
                    "mediana": round(float(q50), 2),
                    "p25": round(float(q25), 2),
                    "p75": round(float(q75), 2),
                    "media": round(float(np.mean(vals)), 2),
                }
            )

    kruskal_res: dict[str, object] = {}
    grupos_validos = [v for v in grupos_perfil.values() if v.size >= 3]
    if len(grupos_validos) >= 2:
        h_stat, p_kw = sp_stats.kruskal(*grupos_validos)
        kruskal_res = {
            "h_stat": round(float(h_stat), 4),
            "p_valor": float(p_kw),
            "grupos_comparados": [k for k, v in grupos_perfil.items() if v.size >= 3],
        }

    comparacoes_pareadas: list[dict[str, object]] = []
    nomes_validos = [
        k for k in ordem_perfis if k in grupos_perfil and grupos_perfil[k].size >= 2
    ]
    for a, b in combinations(nomes_validos, 2):
        comparacoes_pareadas.append(
            _comparar_dois_grupos(a, grupos_perfil[a], b, grupos_perfil[b])
        )
    if comparacoes_pareadas:
        p_ajust = corrigir_holm([float(c["p_valor"]) for c in comparacoes_pareadas])
        for comp, pa in zip(comparacoes_pareadas, p_ajust, strict=True):
            comp["p_valor_holm"] = float(pa)

    top15_vals = (
        df_inst[df_inst["categoria_grupo"] == "Top 15"]["indice_mediano"]
        .dropna()
        .to_numpy(dtype=float)
    )
    demais_vals = (
        df_inst[df_inst["categoria_grupo"] == "Demais"]["indice_mediano"]
        .dropna()
        .to_numpy(dtype=float)
    )
    comp_top15: dict[str, object] = {}
    if top15_vals.size >= 2 and demais_vals.size >= 2:
        comp_top15 = _comparar_dois_grupos("Top 15", top15_vals, "Demais", demais_vals)

    correlacoes: dict[str, object] = {}
    df_scr = df_inst[["razao_scr_mediana", "indice_mediano"]].dropna()
    if len(df_scr) >= 3:
        rho, p_val = sp_stats.spearmanr(
            df_scr["razao_scr_mediana"], df_scr["indice_mediano"]
        )
        correlacoes["scr_vs_indice"] = {
            "rho": round(float(rho), 4),
            "p_valor": float(p_val),
            "n": len(df_scr),
        }

    df_cli = df_inst[df_inst["clientes_mediano"] > 0][
        ["clientes_mediano", "indice_mediano"]
    ].dropna()
    if len(df_cli) >= 3:
        rho, p_val = sp_stats.spearmanr(
            np.log10(df_cli["clientes_mediano"]),
            df_cli["indice_mediano"],
        )
        correlacoes["log_clientes_vs_indice"] = {
            "rho": round(float(rho), 4),
            "p_valor": float(p_val),
            "n": len(df_cli),
        }

    # 2. Diagnóstico do corte de 30 procedentes e sensibilidade na base completa
    df_sem_idx = df_full[~df_full["tem_indice_oficial"]]
    df_pos = df_full[df_full["clientes_total"] > 0].copy()
    df_idx_pos = df_pos[df_pos["tem_indice_oficial"]].copy()

    inst_all = (
        df_pos.groupby(["instituicao_sk", "instituicao_canonica"], as_index=False)
        .agg(
            perfil_carteira=("perfil_carteira", moda_com_desempate),
            trimestres_total=("periodo_codigo", "count"),
            trimestres_publicados=("tem_indice_oficial", "sum"),
            indice_mediano=("indice_recalculado", "median"),
            clientes_mediano=("clientes_total", "median"),
            extrapoladas_total=("reclamacoes_procedentes_extrapoladas", "sum"),
            procedentes_obs_total=("reclamacoes_procedentes", "sum"),
        )
    )
    inst_all["categoria_grupo"] = inst_all["instituicao_sk"].map(grupos_inst)
    inst_all["eh_top15"] = inst_all["categoria_grupo"] == "Top 15"

    sens_top = inst_all[inst_all["eh_top15"]]["indice_mediano"].to_numpy(dtype=float)
    sens_dem = inst_all[~inst_all["eh_top15"]]["indice_mediano"].to_numpy(dtype=float)
    comp_sens = (
        _comparar_dois_grupos("Top 15", sens_top, "Demais (base completa)", sens_dem)
        if sens_top.size >= 2 and sens_dem.size >= 2
        else {}
    )
    rho_sens, p_sens = sp_stats.spearmanr(
        np.log10(inst_all["clientes_mediano"]),
        inst_all["indice_mediano"],
    )

    bins = [0, 10_000, 100_000, 1_000_000, 10_000_000, 1_000_000_000]
    rotulos_faixa = ["< 10 mil", "10 mil a 100 mil", "100 mil a 1 M", "1 M a 10 M", "> 10 M"]
    df_pos["faixa_porte"] = pd.cut(df_pos["clientes_total"], bins=bins, labels=rotulos_faixa)
    faixas_porte: list[dict[str, object]] = []
    for faixa in rotulos_faixa:
        s_all = df_pos[df_pos["faixa_porte"] == faixa]
        s_pub = s_all[s_all["tem_indice_oficial"]]
        tot_cli_f = float(s_all["clientes_total"].sum())
        tot_ext_f = float(s_all["reclamacoes_procedentes_extrapoladas"].sum())
        taxa_agreg = (tot_ext_f / tot_cli_f * 1_000_000.0) if tot_cli_f > 0 else None
        faixas_porte.append(
            {
                "faixa": faixa,
                "n_registros_total": len(s_all),
                "n_registros_publicados": len(s_pub),
                "pct_publicados": round(100.0 * len(s_pub) / len(s_all), 1) if len(s_all) else 0.0,
                "mediana_base_completa": (
                    round(float(s_all["indice_recalculado"].median()), 2) if len(s_all) else None
                ),
                "mediana_publicados": (
                    round(float(s_pub["indice_recalculado"].median()), 2) if len(s_pub) else None
                ),
                "taxa_agregada_por_milhao": (
                    round(taxa_agreg, 2) if taxa_agreg is not None else None
                ),
            }
        )

    sem_idx_pos = df_sem_idx[df_sem_idx["clientes_total"] > 0]
    diagnostico_selecao: dict[str, object] = {
        "registros_sem_indice_total": len(df_sem_idx),
        "sem_indice_clientes_zero": int((df_sem_idx["clientes_total"] == 0).sum()),
        "sem_indice_clientes_positivos": len(sem_idx_pos),
        "sem_indice_abaixo_30_observadas": int((df_sem_idx["reclamacoes_procedentes"] < 30).sum()),
        "sem_indice_zero_observadas": int((df_sem_idx["reclamacoes_procedentes"] == 0).sum()),
        "sem_indice_zero_extrapoladas": int(
            (df_sem_idx["reclamacoes_procedentes_extrapoladas"] == 0).sum()
        ),
        "mediana_indice_recalculado_sem_indice": (
            round(float(sem_idx_pos["indice_recalculado"].median()), 2)
            if len(sem_idx_pos)
            else None
        ),
        "mediana_clientes_sem_indice": (
            round(float(sem_idx_pos["clientes_total"].median())) if len(sem_idx_pos) else 0
        ),
        "registros_analisadas_maior_respondidas": int(
            (df_full["reclamacoes_analisadas"] > df_full["reclamacoes_respondidas"]).sum()
        ),
        "faixas_porte": faixas_porte,
    }

    sensibilidade_base_completa: dict[str, object] = {
        "criterio_grupo": (
            "Top 15 ou Demais pela categoria mais frequente da instituição em todos os "
            "seus registros; em empate, a primeira em ordem alfabética. Mesmo critério "
            "no recorte publicado e na base com clientes informados."
        ),
        "n_registros_clientes_positivos": len(df_pos),
        "n_instituicoes_clientes_positivos": len(inst_all),
        "comparacao_top15_vs_demais": comp_sens,
        "spearman_log_clientes_vs_indice": {
            "rho": round(float(rho_sens), 4),
            "p_valor": float(p_sens),
            "n": len(inst_all),
        },
    }

    # 3. Modelos de contagem Binomial Negativa com erro agrupado por instituição
    df_100k = df_pos[df_pos["clientes_total"] >= 100_000]
    modelos_nb: dict[str, object] = {
        "nota_metodologica": (
            "Procedentes extrapoladas (EEP = p * N) é uma estimativa estatística "
            "derivada da amostra analisada pelo BCB, não uma contagem pura. Por isso, "
            "o modelo Binomial Negativa com erro padrão agrupado por instituição é "
            "estimado também sobre procedentes observadas e em recortes de porte."
        ),
        "base_completa_extrapoladas": ajustar_binomial_negativa(
            df_pos, "reclamacoes_procedentes_extrapoladas"
        ),
        "base_completa_observadas": ajustar_binomial_negativa(
            df_pos, "reclamacoes_procedentes"
        ),
        "base_100k_extrapoladas": ajustar_binomial_negativa(
            df_100k, "reclamacoes_procedentes_extrapoladas"
        ),
        "recorte_publicado_extrapoladas": ajustar_binomial_negativa(
            df_idx_pos, "reclamacoes_procedentes_extrapoladas"
        ),
        "recorte_publicado_observadas": ajustar_binomial_negativa(
            df_idx_pos, "reclamacoes_procedentes"
        ),
    }

    # 4. Gráfico de funil por porte (limites de controle em torno da taxa agregada global)
    taxa_global = float(
        df_pos["reclamacoes_procedentes_extrapoladas"].sum()
        / df_pos["clientes_total"].sum()
        * 1_000_000.0
    )
    curvas_funil = calcular_curvas_funil(taxa_global)

    pontos_funil: list[dict[str, object]] = []
    inst_all = inst_all.sort_values(
        ["indice_mediano", "instituicao_sk"], ascending=[False, True], kind="mergesort"
    )
    for row in inst_all.itertuples(index=False):
        n_cli = float(row.clientes_mediano)
        ind_med = float(row.indice_mediano)
        dp = float(np.sqrt(taxa_global * 1_000_000.0 / n_cli))
        lim998 = taxa_global + 3.09 * dp
        # Anonimizar micro-bases (<10 mil clientes) por instabilidade do denominador
        rotulo_inst = (
            row.instituicao_canonica
            if n_cli >= 10_000
            else "Instituição de micro-base (< 10 mil clientes)"
        )
        pontos_funil.append(
            {
                "instituicao_canonica": rotulo_inst,
                "categoria_grupo": row.categoria_grupo,
                "perfil_carteira": row.perfil_carteira,
                "tem_indice_publicado": bool(row.trimestres_publicados > 0),
                "trimestres_total": int(row.trimestres_total),
                "trimestres_publicados": int(row.trimestres_publicados),
                "clientes_mediano": round(n_cli),
                "indice_mediano": round(ind_med, 2),
                "extrapoladas_total": int(row.extrapoladas_total),
                "acima_limite_998": bool(ind_med > lim998),
            }
        )

    funil_porte: dict[str, object] = {
        "taxa_global_por_milhao": round(taxa_global, 2),
        "taxa_mediana_base_completa": round(float(inst_all["indice_mediano"].median()), 2),
        "curvas_limite": curvas_funil,
        "pontos_instituicoes": pontos_funil,
    }

    # Dispersão do recorte publicado (anonimizando micro-bases < 10 mil clientes)
    dispersao = (
        df_inst.dropna(subset=["razao_scr_mediana", "indice_mediano", "clientes_mediano"])[
            [
                "instituicao_canonica",
                "categoria_grupo",
                "perfil_carteira",
                "trimestres_com_indice",
                "indice_mediano",
                "razao_scr_mediana",
                "clientes_mediano",
            ]
        ]
        .assign(
            instituicao_canonica=lambda d: np.where(
                d["clientes_mediano"] >= 10_000,
                d["instituicao_canonica"],
                "Instituição de micro-base (< 10 mil clientes)",
            ),
            indice_mediano=lambda d: d["indice_mediano"].round(2),
            razao_scr_mediana=lambda d: d["razao_scr_mediana"].round(4),
            clientes_mediano=lambda d: d["clientes_mediano"].round(0).astype(int),
        )
        .to_dict(orient="records")
    )

    resumo: dict[str, object] = {
        "visao_geral": {
            "periodo_inicio": totais[6],
            "periodo_fim": totais[7],
            "total_trimestres": int(totais[1]),
            "total_registros_fato": int(totais[0]),
            "total_instituicoes": int(totais[2]),
            "registros_com_indice": int(totais[3]),
            "instituicoes_com_indice": len(df_inst),
            "total_respondidas": int(totais[4]),
            "total_extrapoladas": int(totais[5]),
            "taxa_global_por_milhao": round(taxa_global, 2),
        },
        "diagnostico_selecao_corte": diagnostico_selecao,
        "sensibilidade_base_completa": sensibilidade_base_completa,
        "modelos_contagem_nb": modelos_nb,
        "funil_porte": funil_porte,
        "testes_estatisticos": {
            "unidade_analise": "instituicao_unica_mediana_trimestral",
            "normalidade_shapiro": shapiro_res,
            "resumo_por_perfil": resumo_perfis,
            "kruskal_wallis_perfis": kruskal_res,
            "comparacoes_pareadas_perfis": comparacoes_pareadas,
            "comparacao_top15_vs_demais": comp_top15,
            "correlacoes_spearman": correlacoes,
        },
        "evolucao_perfis_trimestre": evolucao_perfis,
        "top15_pior_indice_ultimo_trimestre": top_ultimo,
        "top15_oficial_ultimo_trimestre": top15_oficial,
        "pareto_ultimo_trimestre": pareto_ultimo,
        "alertas_estruturais": alertas,
        "dispersao_instituicoes": dispersao,
    }

    if destino_json is not None:
        destino_json.parent.mkdir(parents=True, exist_ok=True)
        destino_json.write_text(
            json.dumps(_sanitizar_json(resumo), ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8",
        )

    return resumo
