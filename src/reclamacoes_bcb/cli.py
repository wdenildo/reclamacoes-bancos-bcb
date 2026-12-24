"""Interface de linha de comando do pipeline reclamacoes_bcb."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from reclamacoes_bcb.checks import executar_checks
from reclamacoes_bcb.clean import consolidar_silver
from reclamacoes_bcb.ingest import baixar_trimestres
from reclamacoes_bcb.stats import analisar_estatisticas
from reclamacoes_bcb.warehouse import construir_gold


def _caminhos(raiz: Path) -> dict[str, Path]:
    return {
        "raw": raiz / "data" / "raw",
        "silver": raiz / "data" / "silver" / "reclamacoes_clean.parquet",
        "gold": raiz / "data" / "gold" / "reclamacoes_bcb.duckdb",
        "resumo": raiz / "data" / "gold" / "resumo_analitico.json",
        "site_data": raiz / "site" / "dados.json",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="reclamacoes_bcb",
        description="Pipeline SQL e análise estatística do Ranking de Reclamações do BCB.",
    )
    parser.add_argument(
        "comando",
        choices=["ingest", "model", "checks", "stats", "all"],
        help="Etapa do pipeline a executar.",
    )
    parser.add_argument(
        "--raiz",
        type=Path,
        default=Path.cwd(),
        help="Diretório raiz do projeto.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Usa os CSVs já presentes em data/raw sem acessar a internet.",
    )
    args = parser.parse_args(argv)
    paths = _caminhos(args.raiz.resolve())

    if args.comando in ("ingest", "all"):
        manifesto = baixar_trimestres(paths["raw"], offline=args.offline)
        print(f"Ingestão concluída: {len(manifesto['arquivos'])} trimestres.")

    if args.comando in ("model", "all"):
        df = consolidar_silver(paths["raw"], paths["silver"])
        construir_gold(paths["silver"], paths["gold"])
        print(f"Modelo estrela gerado em {paths['gold']} ({len(df)} linhas na silver).")

    if args.comando in ("checks", "all"):
        resultados = executar_checks(paths["gold"])
        falhas = [r for r in resultados if not r.passou]
        for r in resultados:
            marca = "OK" if r.passou else "FALHOU"
            print(f"[{marca}] {r.nome}: {r.detalhes}")
        if falhas:
            print(f"{len(falhas)} checagem(ns) falharam.", file=sys.stderr)
            return 1

    if args.comando in ("stats", "all"):
        resumo = analisar_estatisticas(paths["gold"], paths["resumo"])
        paths["site_data"].parent.mkdir(parents=True, exist_ok=True)
        paths["site_data"].write_text(
            paths["resumo"].read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        vg = resumo["visao_geral"]
        print(
            f"Análise concluída: {vg['instituicoes_com_indice']} instituições com índice "
            f"({vg['periodo_inicio']} a {vg['periodo_fim']})."
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
