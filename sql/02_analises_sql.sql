-- Views analíticas (SQL puro em DuckDB com CTEs e window functions)

CREATE OR REPLACE VIEW vw_ranking_historico AS
WITH base AS (
    SELECT
        p.periodo_codigo,
        p.ano,
        p.trimestre,
        p.ordem_cronologica,
        i.instituicao_sk,
        i.instituicao_canonica,
        f.categoria_grupo,
        f.perfil_carteira,
        f.indice_oficial,
        f.reclamacoes_procedentes_extrapoladas,
        f.reclamacoes_respondidas,
        f.taxa_procedencia,
        f.clientes_total,
        f.razao_scr_clientes
    FROM fato_reclamacao_trimestre AS f
    INNER JOIN dim_periodo AS p ON f.periodo_sk = p.periodo_sk
    INNER JOIN dim_instituicao AS i ON f.instituicao_sk = i.instituicao_sk
    WHERE f.tem_indice_oficial = TRUE
)
SELECT
    *,
    RANK() OVER (
        PARTITION BY periodo_codigo
        ORDER BY indice_oficial DESC
    ) AS posicao_pior_indice,
    PERCENT_RANK() OVER (
        PARTITION BY periodo_codigo
        ORDER BY indice_oficial ASC
    ) AS percentil_indice,
    LAG(indice_oficial, 1) OVER (
        PARTITION BY instituicao_sk
        ORDER BY ordem_cronologica
    ) AS indice_trimestre_anterior,
    indice_oficial - LAG(indice_oficial, 1) OVER (
        PARTITION BY instituicao_sk
        ORDER BY ordem_cronologica
    ) AS delta_qoq,
    indice_oficial - LAG(indice_oficial, 4) OVER (
        PARTITION BY instituicao_sk
        ORDER BY ordem_cronologica
    ) AS delta_yoy,
    AVG(indice_oficial) OVER (
        PARTITION BY instituicao_sk
        ORDER BY ordem_cronologica
        ROWS BETWEEN 3 PRECEDING AND CURRENT ROW
    ) AS media_movel_4t
FROM base;

CREATE OR REPLACE VIEW vw_pareto_reclamacoes AS
WITH base AS (
    SELECT
        p.periodo_codigo,
        p.ordem_cronologica,
        i.instituicao_canonica,
        f.categoria_grupo,
        f.perfil_carteira,
        COALESCE(f.reclamacoes_procedentes_extrapoladas, 0) AS extrapoladas,
        COALESCE(f.clientes_total, 0) AS clientes_total
    FROM fato_reclamacao_trimestre AS f
    INNER JOIN dim_periodo AS p ON f.periodo_sk = p.periodo_sk
    INNER JOIN dim_instituicao AS i ON f.instituicao_sk = i.instituicao_sk
    WHERE COALESCE(f.reclamacoes_procedentes_extrapoladas, 0) > 0
),
ordenado AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY periodo_codigo
            ORDER BY extrapoladas DESC, instituicao_canonica ASC
        ) AS ordem_volume,
        COUNT(*) OVER (PARTITION BY periodo_codigo) AS total_instituicoes_com_reclamacao,
        SUM(extrapoladas) OVER (PARTITION BY periodo_codigo) AS total_extrapoladas_trimestre,
        SUM(extrapoladas) OVER (
            PARTITION BY periodo_codigo
            ORDER BY extrapoladas DESC, instituicao_canonica ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS extrapoladas_acumuladas
    FROM base
)
SELECT
    periodo_codigo,
    ordem_cronologica,
    instituicao_canonica,
    categoria_grupo,
    perfil_carteira,
    extrapoladas,
    clientes_total,
    ordem_volume,
    total_instituicoes_com_reclamacao,
    CAST(ordem_volume AS DOUBLE) / total_instituicoes_com_reclamacao AS pct_instituicoes_acum,
    CAST(extrapoladas AS DOUBLE) / NULLIF(total_extrapoladas_trimestre, 0) AS pct_reclamacoes,
    CAST(extrapoladas_acumuladas AS DOUBLE) / NULLIF(total_extrapoladas_trimestre, 0) AS pct_reclamacoes_acum
FROM ordenado;

CREATE OR REPLACE VIEW vw_perfil_carteira_trimestre AS
SELECT
    p.periodo_codigo,
    p.ordem_cronologica,
    f.perfil_carteira,
    COUNT(*) AS qtd_instituicoes,
    MEDIAN(f.indice_oficial) AS indice_mediano,
    QUANTILE_CONT(f.indice_oficial, 0.25) AS indice_p25,
    QUANTILE_CONT(f.indice_oficial, 0.75) AS indice_p75,
    QUANTILE_CONT(f.indice_oficial, 0.90) AS indice_p90,
    SUM(COALESCE(f.reclamacoes_procedentes_extrapoladas, 0)) * 1000000.0
        / NULLIF(SUM(COALESCE(f.clientes_total, 0)), 0) AS indice_ponderado_clientes,
    CAST(SUM(COALESCE(f.reclamacoes_procedentes, 0)) AS DOUBLE)
        / NULLIF(SUM(COALESCE(f.reclamacoes_analisadas, 0)), 0) AS taxa_procedencia_agregada,
    SUM(COALESCE(f.clientes_total, 0)) AS total_clientes,
    SUM(COALESCE(f.reclamacoes_procedentes_extrapoladas, 0)) AS total_extrapoladas
FROM fato_reclamacao_trimestre AS f
INNER JOIN dim_periodo AS p ON f.periodo_sk = p.periodo_sk
WHERE f.tem_indice_oficial = TRUE
GROUP BY p.periodo_codigo, p.ordem_cronologica, f.perfil_carteira
ORDER BY p.ordem_cronologica, f.perfil_carteira;

CREATE OR REPLACE VIEW vw_top15_vs_demais AS
SELECT
    p.periodo_codigo,
    p.ordem_cronologica,
    f.categoria_grupo,
    COUNT(*) AS qtd_instituicoes,
    MEDIAN(f.indice_oficial) AS indice_mediano,
    QUANTILE_CONT(f.indice_oficial, 0.25) AS indice_p25,
    QUANTILE_CONT(f.indice_oficial, 0.75) AS indice_p75,
    SUM(COALESCE(f.reclamacoes_procedentes_extrapoladas, 0)) * 1000000.0
        / NULLIF(SUM(COALESCE(f.clientes_total, 0)), 0) AS indice_ponderado_clientes,
    CAST(SUM(COALESCE(f.reclamacoes_procedentes, 0)) AS DOUBLE)
        / NULLIF(SUM(COALESCE(f.reclamacoes_analisadas, 0)), 0) AS taxa_procedencia_agregada,
    SUM(COALESCE(f.clientes_total, 0)) AS total_clientes
FROM fato_reclamacao_trimestre AS f
INNER JOIN dim_periodo AS p ON f.periodo_sk = p.periodo_sk
WHERE f.tem_indice_oficial = TRUE
GROUP BY p.periodo_codigo, p.ordem_cronologica, f.categoria_grupo
ORDER BY p.ordem_cronologica, f.categoria_grupo;

CREATE OR REPLACE VIEW vw_piora_estrutural AS
WITH p75_trimestre AS (
    SELECT
        periodo_codigo,
        QUANTILE_CONT(indice_oficial, 0.75) AS limiar_p75
    FROM vw_ranking_historico
    GROUP BY periodo_codigo
),
enriquecido AS (
    SELECT
        r.instituicao_sk,
        r.instituicao_canonica,
        r.categoria_grupo,
        r.perfil_carteira,
        r.periodo_codigo,
        r.ordem_cronologica,
        r.indice_oficial,
        r.clientes_total,
        CASE WHEN r.indice_oficial >= t.limiar_p75 THEN 1 ELSE 0 END AS acima_p75,
        FIRST_VALUE(r.indice_oficial) OVER (
            PARTITION BY r.instituicao_sk ORDER BY r.ordem_cronologica ASC
        ) AS primeiro_indice,
        LAST_VALUE(r.indice_oficial) OVER (
            PARTITION BY r.instituicao_sk ORDER BY r.ordem_cronologica ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS ultimo_indice,
        LAST_VALUE(r.periodo_codigo) OVER (
            PARTITION BY r.instituicao_sk ORDER BY r.ordem_cronologica ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS ultimo_periodo
    FROM vw_ranking_historico AS r
    INNER JOIN p75_trimestre AS t ON r.periodo_codigo = t.periodo_codigo
)
,
-- Valor mais frequente por instituição; em empate, o primeiro em ordem alfabética.
-- Desempate fixo: ANY_VALUE devolvia um valor qualquer e mudava entre execuções.
contagem_categoria AS (
    SELECT instituicao_sk, categoria_grupo, COUNT(*) AS n
    FROM enriquecido
    GROUP BY instituicao_sk, categoria_grupo
),
categoria_inst AS (
    SELECT instituicao_sk, categoria_grupo
    FROM (
        SELECT
            instituicao_sk,
            categoria_grupo,
            ROW_NUMBER() OVER (
                PARTITION BY instituicao_sk ORDER BY n DESC, categoria_grupo ASC
            ) AS posicao
        FROM contagem_categoria
    )
    WHERE posicao = 1
),
contagem_perfil AS (
    SELECT instituicao_sk, perfil_carteira, COUNT(*) AS n
    FROM enriquecido
    GROUP BY instituicao_sk, perfil_carteira
),
perfil_inst AS (
    SELECT instituicao_sk, perfil_carteira
    FROM (
        SELECT
            instituicao_sk,
            perfil_carteira,
            ROW_NUMBER() OVER (
                PARTITION BY instituicao_sk ORDER BY n DESC, perfil_carteira ASC
            ) AS posicao
        FROM contagem_perfil
    )
    WHERE posicao = 1
)
SELECT
    e.instituicao_sk,
    e.instituicao_canonica,
    c.categoria_grupo,
    pf.perfil_carteira,
    COUNT(*) AS trimestres_com_indice,
    MEDIAN(indice_oficial) AS indice_mediano_historico,
    MIN(primeiro_indice) AS primeiro_indice,
    MIN(ultimo_indice) AS ultimo_indice,
    MIN(ultimo_indice) - MIN(primeiro_indice) AS delta_primeiro_ultimo,
    MIN(ultimo_periodo) AS ultimo_periodo,
    SUM(acima_p75) AS trimestres_acima_p75,
    CAST(SUM(acima_p75) AS DOUBLE) / COUNT(*) AS proporcao_acima_p75,
    (SUM(acima_p75) >= 4 OR (MIN(ultimo_indice) - MIN(primeiro_indice) >= 30.0)) AS alerta_estrutural
FROM enriquecido AS e
INNER JOIN categoria_inst AS c ON e.instituicao_sk = c.instituicao_sk
INNER JOIN perfil_inst AS pf ON e.instituicao_sk = pf.instituicao_sk
GROUP BY e.instituicao_sk, e.instituicao_canonica, c.categoria_grupo, pf.perfil_carteira
HAVING COUNT(*) >= 4
ORDER BY indice_mediano_historico DESC, e.instituicao_sk ASC;
