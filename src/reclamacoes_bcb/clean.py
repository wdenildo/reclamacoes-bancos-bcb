"""Limpeza, padronização e enriquecimento dos CSVs do Ranking de Reclamações do BCB."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from reclamacoes_bcb.config import ALIASES_INSTITUICAO


def _normalizar_ascii(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def _ler_texto_cp1252(caminho: Path) -> str:
    bruto = caminho.read_bytes()
    for enc in ("cp1252", "latin-1", "utf-8-sig"):
        try:
            return bruto.decode(enc)
        except UnicodeDecodeError:
            continue
    return bruto.decode("latin-1", errors="replace")


def _parse_int(valor: str | None) -> int | None:
    if valor is None:
        return None
    limpo = re.sub(r"[^0-9\-]", "", valor.strip())
    if not limpo or limpo == "-":
        return None
    return int(limpo)


def _parse_float_br(valor: str | None) -> float | None:
    if valor is None:
        return None
    limpo = valor.strip().replace(".", "").replace(",", ".")
    if not limpo:
        return None
    try:
        return float(limpo)
    except ValueError:
        return None


def normalizar_instituicao(nome: str) -> tuple[str, str]:
    """Retorna (instituicao_canonica, instituicao_chave)."""
    limpo = re.sub(r"\s+", " ", nome).strip()
    chave_bruta = _normalizar_ascii(limpo).upper()
    canonico = ALIASES_INSTITUICAO.get(chave_bruta, limpo)
    chave = _normalizar_ascii(canonico).upper()
    return canonico, chave


def classificar_perfil_carteira(razao_scr: float | None) -> str:
    """Classifica o perfil da carteira pela razão oficial clientes_scr / clientes_total."""
    if razao_scr is None or np.isnan(razao_scr):
        return "nao_informado"
    if razao_scr >= 0.50:
        return "credito_intensivo"
    if razao_scr >= 0.15:
        return "carteira_mista"
    return "contas_pagamentos"


def _mapear_colunas(cabecalho: list[str]) -> dict[str, int]:
    mapa: dict[str, int] = {}
    for idx, col in enumerate(cabecalho):
        norm = _normalizar_ascii(col)
        if not norm:
            continue
        if norm == "ano":
            mapa["ano"] = idx
        elif norm == "trimestre":
            mapa["trimestre"] = idx
        elif norm == "categoria":
            mapa["categoria"] = idx
        elif norm == "tipo":
            mapa["tipo"] = idx
        elif "cnpj" in norm:
            mapa["cnpj_if"] = idx
        elif "instituicao" in norm:
            mapa["instituicao"] = idx
        elif norm == "indice":
            mapa["indice"] = idx
        elif "respondidas" in norm:
            mapa["respondidas"] = idx
        elif "extrapoladas" in norm:
            mapa["extrapoladas"] = idx
        elif "procedentes" in norm:
            mapa["procedentes"] = idx
        elif "analisadas" in norm:
            mapa["analisadas"] = idx
        elif "ccs e scr" in norm:
            mapa["clientes_total"] = idx
        elif norm.endswith("ccs"):
            mapa["clientes_ccs"] = idx
        elif norm.endswith("scr"):
            mapa["clientes_scr"] = idx

    obrigatorias = {
        "ano",
        "trimestre",
        "categoria",
        "tipo",
        "instituicao",
        "indice",
        "respondidas",
        "procedentes",
        "extrapoladas",
        "analisadas",
        "clientes_total",
        "clientes_ccs",
        "clientes_scr",
    }
    faltantes = obrigatorias - set(mapa)
    if faltantes:
        raise ValueError(
            f"Esquema incompatível com a nova metodologia do BCB. Faltam: {sorted(faltantes)}"
        )
    return mapa


def ler_csv_trimestre(caminho: Path) -> pd.DataFrame:
    """Lê e padroniza um arquivo CSV trimestral do Ranking de Reclamações do BCB."""
    texto = _ler_texto_cp1252(caminho)
    leitor = csv.reader(io.StringIO(texto), delimiter=";")
    try:
        cabecalho = next(leitor)
    except StopIteration as exc:
        raise ValueError(f"Arquivo vazio: {caminho}") from exc

    mapa = _mapear_colunas(cabecalho)
    linhas: list[dict[str, object]] = []

    for row in leitor:
        if not row or all(not c.strip() for c in row):
            continue

        def pegar(chave: str, linha: list[str] = row) -> str:
            pos = mapa.get(chave)
            if pos is None or pos >= len(linha):
                return ""
            return linha[pos].strip()

        ano = _parse_int(pegar("ano"))
        trimestre = _parse_int(pegar("trimestre"))
        instituicao_raw = pegar("instituicao")
        if ano is None or trimestre is None or not instituicao_raw:
            continue

        canonica, chave_inst = normalizar_instituicao(instituicao_raw)
        categoria = re.sub(r"\s+", " ", pegar("categoria")).strip()
        categoria_grupo = "Top 15" if categoria.lower().startswith("top 15") else "Demais"
        tipo = re.sub(r"\s+", " ", pegar("tipo")).strip() or "Nao informado"
        cnpj_if = re.sub(r"[^0-9]", "", pegar("cnpj_if"))

        indice_oficial = _parse_float_br(pegar("indice"))
        respondidas = _parse_int(pegar("respondidas"))
        procedentes = _parse_int(pegar("procedentes"))
        extrapoladas = _parse_int(pegar("extrapoladas"))
        analisadas = _parse_int(pegar("analisadas"))
        clientes_total = _parse_int(pegar("clientes_total"))
        clientes_ccs = _parse_int(pegar("clientes_ccs"))
        clientes_scr = _parse_int(pegar("clientes_scr"))

        razao_scr: float | None = None
        if clientes_total and clientes_total > 0 and clientes_scr is not None:
            razao_scr = min(1.0, max(0.0, clientes_scr / clientes_total))

        indice_recalculado: float | None = None
        if clientes_total and clientes_total > 0 and extrapoladas is not None:
            indice_recalculado = (extrapoladas / clientes_total) * 1_000_000.0

        taxa_procedencia: float | None = None
        if analisadas and analisadas > 0 and procedentes is not None:
            taxa_procedencia = procedentes / analisadas

        linhas.append(
            {
                "ano": ano,
                "trimestre": trimestre,
                "periodo_codigo": f"{ano}-T{trimestre}",
                "ordem_cronologica": ano * 10 + trimestre,
                "categoria_bcb": categoria,
                "categoria_grupo": categoria_grupo,
                "tipo_instituicao": tipo,
                "cnpj_if": cnpj_if,
                "instituicao_canonica": canonica,
                "instituicao_chave": chave_inst,
                "indice_oficial": indice_oficial,
                "indice_recalculado": indice_recalculado,
                "tem_indice_oficial": indice_oficial is not None,
                "reclamacoes_respondidas": respondidas,
                "reclamacoes_procedentes": procedentes,
                "reclamacoes_procedentes_extrapoladas": extrapoladas,
                "reclamacoes_analisadas": analisadas,
                "taxa_procedencia": taxa_procedencia,
                "clientes_total": clientes_total,
                "clientes_ccs": clientes_ccs,
                "clientes_scr": clientes_scr,
                "razao_scr_clientes": razao_scr,
                "perfil_carteira": classificar_perfil_carteira(razao_scr),
                "arquivo_origem": caminho.name,
            }
        )

    df = pd.DataFrame(linhas)
    if df.empty:
        raise ValueError(f"Nenhuma linha válida encontrada em {caminho}")

    # Remove duplicidade do mesmo grão no arquivo (mantendo maior base de clientes)
    df = (
        df.sort_values(
            by=["ordem_cronologica", "instituicao_chave", "clientes_total"],
            ascending=[True, True, False],
            na_position="last",
        )
        .drop_duplicates(subset=["ano", "trimestre", "instituicao_chave"], keep="first")
        .reset_index(drop=True)
    )
    return df


def consolidar_silver(dir_raw: Path, destino_parquet: Path) -> pd.DataFrame:
    """Consolida todos os CSVs trimestrais da camada raw em um Parquet limpo via DuckDB."""
    arquivos = sorted(dir_raw.glob("ranking_*_t*.csv"))
    if not arquivos:
        raise FileNotFoundError(f"Nenhum CSV trimestral encontrado em {dir_raw}")

    partes = [ler_csv_trimestre(arq) for arq in arquivos]
    df = pd.concat(partes, ignore_index=True)
    df = (
        df.sort_values(
            by=["ordem_cronologica", "instituicao_chave", "clientes_total"],
            ascending=[True, True, False],
            na_position="last",
        )
        .drop_duplicates(subset=["ano", "trimestre", "instituicao_chave"], keep="first")
        .reset_index(drop=True)
    )

    destino_parquet.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    try:
        con.register("df_silver", df)
        con.execute(
            f"COPY df_silver TO '{destino_parquet.as_posix()}' (FORMAT PARQUET)"
        )
    finally:
        con.close()
    return df
