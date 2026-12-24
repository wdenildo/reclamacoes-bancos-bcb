"""Checagens automatizadas de qualidade e integridade na camada gold DuckDB."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import duckdb

from reclamacoes_bcb.config import PERFIS_CARTEIRA_VALIDOS


@dataclass(frozen=True)
class ResultadoCheck:
    nome: str
    passou: bool
    detalhes: str


def executar_checks(duckdb_path: Path) -> list[ResultadoCheck]:
    """Executa 12 regras de qualidade sobre o modelo estrela em DuckDB."""
    if not duckdb_path.exists():
        raise FileNotFoundError(f"Banco DuckDB não encontrado: {duckdb_path}")

    con = duckdb.connect(duckdb_path.as_posix(), read_only=True)
    resultados: list[ResultadoCheck] = []
    try:
        qtd_periodos = con.execute("SELECT COUNT(*) FROM dim_periodo").fetchone()[0]
        resultados.append(
            ResultadoCheck(
                "dim_periodo_nao_vazia",
                qtd_periodos > 0,
                f"{qtd_periodos} períodos",
            )
        )

        dup_inst = con.execute(
            "SELECT COUNT(*) FROM ("
            "  SELECT instituicao_chave FROM dim_instituicao "
            "  GROUP BY instituicao_chave HAVING COUNT(*) > 1"
            ")"
        ).fetchone()[0]
        resultados.append(
            ResultadoCheck(
                "dim_instituicao_chave_unica",
                dup_inst == 0,
                f"{dup_inst} chaves duplicadas",
            )
        )

        dup_fato = con.execute(
            "SELECT COUNT(*) FROM ("
            "  SELECT periodo_sk, instituicao_sk FROM fato_reclamacao_trimestre "
            "  GROUP BY periodo_sk, instituicao_sk HAVING COUNT(*) > 1"
            ")"
        ).fetchone()[0]
        resultados.append(
            ResultadoCheck(
                "fato_grao_unico",
                dup_fato == 0,
                f"{dup_fato} duplicidades de grão (periodo_sk, instituicao_sk)",
            )
        )

        fk_periodo = con.execute(
            "SELECT COUNT(*) FROM fato_reclamacao_trimestre f "
            "LEFT JOIN dim_periodo p ON f.periodo_sk = p.periodo_sk "
            "WHERE p.periodo_sk IS NULL"
        ).fetchone()[0]
        resultados.append(
            ResultadoCheck(
                "sem_fk_orfa_periodo",
                fk_periodo == 0,
                f"{fk_periodo} FKs órfãs em periodo_sk",
            )
        )

        fk_inst = con.execute(
            "SELECT COUNT(*) FROM fato_reclamacao_trimestre f "
            "LEFT JOIN dim_instituicao i ON f.instituicao_sk = i.instituicao_sk "
            "WHERE i.instituicao_sk IS NULL"
        ).fetchone()[0]
        resultados.append(
            ResultadoCheck(
                "sem_fk_orfa_instituicao",
                fk_inst == 0,
                f"{fk_inst} FKs órfãs em instituicao_sk",
            )
        )

        nulos_chaves = con.execute(
            "SELECT COUNT(*) FROM fato_reclamacao_trimestre "
            "WHERE periodo_sk IS NULL OR instituicao_sk IS NULL OR perfil_carteira IS NULL"
        ).fetchone()[0]
        resultados.append(
            ResultadoCheck(
                "sem_chaves_nulas",
                nulos_chaves == 0,
                f"{nulos_chaves} linhas com chave ou perfil nulo",
            )
        )

        negativos = con.execute(
            "SELECT COUNT(*) FROM fato_reclamacao_trimestre "
            "WHERE COALESCE(reclamacoes_respondidas, 0) < 0 "
            "   OR COALESCE(reclamacoes_procedentes, 0) < 0 "
            "   OR COALESCE(reclamacoes_procedentes_extrapoladas, 0) < 0 "
            "   OR COALESCE(reclamacoes_analisadas, 0) < 0 "
            "   OR COALESCE(clientes_total, 0) < 0 "
            "   OR COALESCE(indice_oficial, 0) < 0"
        ).fetchone()[0]
        resultados.append(
            ResultadoCheck(
                "contagens_nao_negativas",
                negativos == 0,
                f"{negativos} linhas com valores negativos",
            )
        )

        proc_maior = con.execute(
            "SELECT COUNT(*) FROM fato_reclamacao_trimestre "
            "WHERE reclamacoes_procedentes IS NOT NULL "
            "  AND reclamacoes_analisadas IS NOT NULL "
            "  AND reclamacoes_procedentes > reclamacoes_analisadas"
        ).fetchone()[0]
        resultados.append(
            ResultadoCheck(
                "procedentes_ate_analisadas",
                proc_maior == 0,
                f"{proc_maior} violações de procedentes <= analisadas",
            )
        )

        tot_ana, analisadas_maior = con.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN reclamacoes_analisadas > reclamacoes_respondidas THEN 1 ELSE 0 END) "
            "FROM fato_reclamacao_trimestre "
            "WHERE reclamacoes_analisadas IS NOT NULL AND reclamacoes_respondidas IS NOT NULL"
        ).fetchone()
        pct_carry = (analisadas_maior / tot_ana) if tot_ana else 0.0
        resultados.append(
            ResultadoCheck(
                "carryover_analisadas_controlado",
                tot_ana > 0 and pct_carry <= 0.10,
                f"{analisadas_maior}/{tot_ana} ({pct_carry:.2%}) com analisadas > respondidas",
            )
        )

        tot_cli, ok_cli = con.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN clientes_total >= "
            "GREATEST(COALESCE(clientes_ccs, 0), COALESCE(clientes_scr, 0)) "
            "THEN 1 ELSE 0 END) "
            "FROM fato_reclamacao_trimestre "
            "WHERE clientes_total IS NOT NULL"
        ).fetchone()
        pct_cli = (ok_cli / tot_cli) if tot_cli else 0.0
        resultados.append(
            ResultadoCheck(
                "clientes_total_consistente",
                tot_cli > 0 and pct_cli >= 0.99,
                f"{ok_cli}/{tot_cli} ({pct_cli:.2%}) consistentes",
            )
        )

        tot_idx, ok_idx = con.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN ABS(indice_oficial - indice_recalculado) <= "
            "GREATEST(0.5, 1000000.0 / NULLIF(clientes_total, 0)) THEN 1 ELSE 0 END) "
            "FROM fato_reclamacao_trimestre "
            "WHERE tem_indice_oficial = TRUE AND indice_recalculado IS NOT NULL"
        ).fetchone()
        pct_idx = (ok_idx / tot_idx) if tot_idx else 0.0
        resultados.append(
            ResultadoCheck(
                "reconciliacao_indice_oficial",
                tot_idx > 0 and pct_idx >= 0.99,
                f"{ok_idx}/{tot_idx} ({pct_idx:.2%}) dentro da tolerância de 1 unidade extrapolada",
            )
        )

        perfis_encontrados = {
            row[0]
            for row in con.execute(
                "SELECT DISTINCT perfil_carteira FROM fato_reclamacao_trimestre"
            ).fetchall()
        }
        invalidos = perfis_encontrados - set(PERFIS_CARTEIRA_VALIDOS)
        resultados.append(
            ResultadoCheck(
                "perfis_carteira_validos",
                len(invalidos) == 0 and len(perfis_encontrados) > 0,
                f"encontrados={sorted(perfis_encontrados)}, invalidos={sorted(invalidos)}",
            )
        )
    finally:
        con.close()

    return resultados
