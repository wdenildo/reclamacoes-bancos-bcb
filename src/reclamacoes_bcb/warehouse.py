"""Construção do banco DuckDB (modelo estrela + views analíticas) a partir da silver."""

from __future__ import annotations

from pathlib import Path

import duckdb


def _diretorio_sql_padrao() -> Path:
    return Path(__file__).resolve().parents[2] / "sql"


def construir_gold(
    silver_parquet: Path,
    destino_duckdb: Path,
    dir_sql: Path | None = None,
) -> Path:
    """Executa os scripts SQL da camada gold em DuckDB."""
    if not silver_parquet.exists():
        raise FileNotFoundError(f"Arquivo silver não encontrado: {silver_parquet}")

    pasta_sql = dir_sql if dir_sql is not None else _diretorio_sql_padrao()
    sql_estrela = (pasta_sql / "01_modelo_estrela.sql").read_text(encoding="utf-8")
    sql_views = (pasta_sql / "02_analises_sql.sql").read_text(encoding="utf-8")

    destino_duckdb.parent.mkdir(parents=True, exist_ok=True)
    if destino_duckdb.exists():
        destino_duckdb.unlink()

    con = duckdb.connect(destino_duckdb.as_posix())
    try:
        con.execute(
            f"CREATE OR REPLACE VIEW stg_reclamacoes AS "
            f"SELECT * FROM read_parquet('{silver_parquet.as_posix()}')"
        )
        con.execute(sql_estrela)
        con.execute(sql_views)
    finally:
        con.close()

    return destino_duckdb
