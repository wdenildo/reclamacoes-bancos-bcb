-- Camada Gold: modelo estrela (dim_periodo, dim_instituicao, fato_reclamacao_trimestre)

CREATE OR REPLACE TABLE dim_periodo AS
SELECT
    ROW_NUMBER() OVER (ORDER BY ano, trimestre) AS periodo_sk,
    ano,
    trimestre,
    periodo_codigo,
    ordem_cronologica
FROM (
    SELECT DISTINCT ano, trimestre, periodo_codigo, ordem_cronologica
    FROM stg_reclamacoes
)
ORDER BY ano, trimestre;

CREATE OR REPLACE TABLE dim_instituicao AS
WITH ultimo_cadastro AS (
    SELECT
        instituicao_chave,
        instituicao_canonica,
        cnpj_if,
        tipo_instituicao,
        ROW_NUMBER() OVER (
            PARTITION BY instituicao_chave
            ORDER BY ordem_cronologica DESC, COALESCE(clientes_total, 0) DESC
        ) AS rn
    FROM stg_reclamacoes
)
SELECT
    ROW_NUMBER() OVER (ORDER BY instituicao_chave) AS instituicao_sk,
    instituicao_chave,
    instituicao_canonica,
    NULLIF(cnpj_if, '') AS cnpj_if,
    tipo_instituicao
FROM ultimo_cadastro
WHERE rn = 1
ORDER BY instituicao_chave;

CREATE OR REPLACE TABLE fato_reclamacao_trimestre AS
SELECT
    p.periodo_sk,
    i.instituicao_sk,
    s.categoria_bcb,
    s.categoria_grupo,
    s.perfil_carteira,
    s.indice_oficial,
    s.indice_recalculado,
    s.tem_indice_oficial,
    s.reclamacoes_respondidas,
    s.reclamacoes_procedentes,
    s.reclamacoes_procedentes_extrapoladas,
    s.reclamacoes_analisadas,
    s.taxa_procedencia,
    s.clientes_total,
    s.clientes_ccs,
    s.clientes_scr,
    s.razao_scr_clientes,
    s.arquivo_origem
FROM stg_reclamacoes AS s
INNER JOIN dim_periodo AS p
    ON s.ano = p.ano AND s.trimestre = p.trimestre
INNER JOIN dim_instituicao AS i
    ON s.instituicao_chave = i.instituicao_chave;
