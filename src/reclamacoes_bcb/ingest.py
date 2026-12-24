"""Ingestão dos arquivos trimestrais oficiais do Ranking de Reclamações do BCB."""

from __future__ import annotations

import hashlib
import json
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from reclamacoes_bcb.config import PERIODOS_SERIE_HOMOGENEA, URL_BASE_BCB


def montar_url_trimestre(ano: int, trimestre: int) -> str:
    params = urllib.parse.urlencode(
        {
            "ano": str(ano),
            "periodicidade": "TRIMESTRAL",
            "periodo": str(trimestre),
            "tipo": "Bancos e financeiras",
        }
    )
    return f"{URL_BASE_BCB}?{params}"


def nome_arquivo_trimestre(ano: int, trimestre: int) -> str:
    return f"ranking_{ano}_t{trimestre}.csv"


def _sha256_bytes(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()


def baixar_trimestres(
    dir_raw: Path,
    periodos: tuple[tuple[int, int], ...] = PERIODOS_SERIE_HOMOGENEA,
    offline: bool = False,
    timeout: int = 30,
) -> dict[str, object]:
    """Baixa os CSVs oficiais do BCB ou valida os arquivos locais em modo offline."""
    dir_raw.mkdir(parents=True, exist_ok=True)
    registros: list[dict[str, object]] = []

    for ano, trimestre in periodos:
        destino = dir_raw / nome_arquivo_trimestre(ano, trimestre)
        url = montar_url_trimestre(ano, trimestre)

        if offline:
            if not destino.exists():
                raise FileNotFoundError(
                    f"Arquivo ausente em modo offline: {destino}"
                )
            conteudo = destino.read_bytes()
        else:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "reclamacoes-bcb-pipeline/0.1"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"HTTP {resp.status} ao baixar {url}")
                conteudo = resp.read()
            destino.write_bytes(conteudo)

        linhas = max(0, len(conteudo.splitlines()) - 1)
        registros.append(
            {
                "ano": ano,
                "trimestre": trimestre,
                "arquivo": destino.name,
                "url": url,
                "bytes": len(conteudo),
                "linhas_dados": linhas,
                "sha256": _sha256_bytes(conteudo),
                "coletado_em_utc": datetime.now(UTC).isoformat(),
            }
        )

    manifesto: dict[str, object] = {
        "fonte": "Banco Central do Brasil - Ranking de Reclamações",
        "periodicidade": "TRIMESTRAL",
        "tipo": "Bancos e financeiras",
        "arquivos": registros,
    }
    (dir_raw / "manifest.json").write_text(
        json.dumps(manifesto, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifesto
