"""Testes do modelo estrela DuckDB, views analíticas e checagens de qualidade."""

from __future__ import annotations

from pathlib import Path

import duckdb

from reclamacoes_bcb.checks import executar_checks
from reclamacoes_bcb.clean import consolidar_silver
from reclamacoes_bcb.warehouse import construir_gold

CABECALHO = (
    "Ano;Trimestre;Categoria;Tipo;CNPJ IF;Instituição financeira;Índice;"
    "Quantidade total de reclamações respondidas;Quantidade de reclamações procedentes;"
    "Quantidade de reclamações procedentes extrapoladas;Quantidade total de reclamações analisadas;"
    "Quantidade total de clientes – CCS e SCR;"
    "Quantidade de clientes – CCS;Quantidade de clientes – SCR;"
)


def _gerar_csvs_sinteticos(dir_raw: Path) -> None:
    dir_raw.mkdir(parents=True, exist_ok=True)
    periodos = [(2024, 3), (2024, 4), (2025, 1), (2025, 2)]
    for idx_p, (ano, tri) in enumerate(periodos):
        linhas = [CABECALHO]
        # Instituição A: crédito intensivo, índice crescente
        ext_a = 500 + idx_p * 100
        cli_a = 2_000_000
        idx_a = f"{(ext_a / cli_a * 1_000_000):.2f}".replace(".", ",")
        linhas.append(
            f"{ano};{tri}º;Demais Bancos;Conglomerado; ;BANCO A CREDITO;{idx_a};"
            f"1000;200;{ext_a};400;{cli_a};1200000;1500000;"
        )
        # Instituição B: contas/pagamentos, índice baixo e estável
        ext_b = 100
        cli_b = 10_000_000
        idx_b = f"{(ext_b / cli_b * 1_000_000):.2f}".replace(".", ",")
        linhas.append(
            f"{ano};{tri}º;Top 15 - Bancos;Conglomerado; ;IP B PAGAMENTOS;{idx_b};"
            f"400;40;{ext_b};200;{cli_b};9900000;100000;"
        )
        # Instituição C: carteira mista
        ext_c = 240
        cli_c = 3_000_000
        idx_c = f"{(ext_c / cli_c * 1_000_000):.2f}".replace(".", ",")
        linhas.append(
            f"{ano};{tri}º;Demais Bancos;Conglomerado; ;BANCO C MISTO;{idx_c};"
            f"600;90;{ext_c};300;{cli_c};2800000;900000;"
        )
        (dir_raw / f"ranking_{ano}_t{tri}.csv").write_bytes(
            "\n".join(linhas).encode("cp1252")
        )


def test_modelo_views_e_checks_passam(tmp_path: Path) -> None:
    dir_raw = tmp_path / "raw"
    silver = tmp_path / "silver" / "clean.parquet"
    gold = tmp_path / "gold" / "reclamacoes.duckdb"
    _gerar_csvs_sinteticos(dir_raw)

    consolidar_silver(dir_raw, silver)
    construir_gold(silver, gold)

    resultados = executar_checks(gold)
    assert len(resultados) == 12
    assert all(r.passou for r in resultados), [r for r in resultados if not r.passou]

    con = duckdb.connect(gold.as_posix(), read_only=True)
    try:
        # Window function LAG (delta_qoq) e média móvel 4T para BANCO A CREDITO
        delta = con.execute(
            "SELECT delta_qoq, media_movel_4t FROM vw_ranking_historico "
            "WHERE instituicao_canonica = 'BANCO A CREDITO' AND periodo_codigo = '2025-T2'"
        ).fetchone()
        assert delta[0] == 50.0
        assert delta[1] == (250.0 + 300.0 + 350.0 + 400.0) / 4.0

        # Pareto no último trimestre deve somar 1.0 na última linha
        max_acum = con.execute(
            "SELECT MAX(pct_reclamacoes_acum) FROM vw_pareto_reclamacoes "
            "WHERE periodo_codigo = '2025-T2'"
        ).fetchone()[0]
        assert round(max_acum, 6) == 1.0

        # Piora estrutural deve marcar BANCO A CREDITO (+150 pontos em 4 trimestres)
        alerta = con.execute(
            "SELECT alerta_estrutural FROM vw_piora_estrutural "
            "WHERE instituicao_canonica = 'BANCO A CREDITO'"
        ).fetchone()[0]
        assert alerta is True
    finally:
        con.close()


def test_checks_detecta_violacao_procedentes(tmp_path: Path) -> None:
    dir_raw = tmp_path / "raw"
    silver = tmp_path / "silver" / "clean.parquet"
    gold = tmp_path / "gold" / "reclamacoes.duckdb"
    _gerar_csvs_sinteticos(dir_raw)
    consolidar_silver(dir_raw, silver)
    construir_gold(silver, gold)

    con = duckdb.connect(gold.as_posix())
    try:
        con.execute(
            "UPDATE fato_reclamacao_trimestre "
            "SET reclamacoes_procedentes = reclamacoes_analisadas + 50"
        )
    finally:
        con.close()

    resultados = {r.nome: r.passou for r in executar_checks(gold)}
    assert resultados["procedentes_ate_analisadas"] is False
