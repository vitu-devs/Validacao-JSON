"""
Loaders para extração de dados das planilhas de export e template.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pandas as pd
import yaml


METODO_MOVIMIENTO = "agregarMovimiento"
METODO_CIERRE = "agregarCierreDiario"
METODOS_VALIDOS = {METODO_MOVIMIENTO, METODO_CIERRE}


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Carrega configuração YAML. Usa config.yaml no diretório do script se não especificado."""
    if config_path is None:
        config_path = Path(__file__).parent / "config.yaml"
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _col_letter_to_index(col: str) -> int:
    """Converte letra de coluna Excel (A, B, ..., S) para índice 0-based."""
    result = 0
    for char in col.upper():
        result = result * 26 + (ord(char) - ord("A") + 1)
    return result - 1


def parse_excel(excel_path: str | Path, config: dict | None = None) -> list[dict]:
    """
    PASSO 1 - Leitura única do Excel.
    Lê TODAS as linhas e retorna lista de registros com:
    row_id, loja, caixa, metodo, data, json_raw, json_parsed, parse_error, tipo
    tipo = "agregarMovimiento" | "agregarCierreDiario" | None (se método inválido)
    """
    if config is None:
        config = load_config()
    cfg = config.get("fechamento", {})
    export_cfg = config.get("export", {})
    idx_loja = _col_letter_to_index(cfg.get("codigo_loja", "D"))
    idx_caixa = _col_letter_to_index(cfg.get("codigo_caixa", "E"))
    idx_metodo = _col_letter_to_index(cfg.get("metodo", "F"))
    idx_data = _col_letter_to_index(cfg.get("data_comercial", "G"))
    idx_request = _col_letter_to_index(cfg.get("request", export_cfg.get("json_column", "S")))
    idx_status = _col_letter_to_index(cfg.get("status_retorno", "I"))
    idx_versao_pdv = _col_letter_to_index(cfg.get("versao_pdv", "N"))
    idx_versao_backend = _col_letter_to_index(cfg.get("versao_backend", "O"))

    df = pd.read_excel(excel_path, header=None)
    rows_out = []

    def safe_str(v):
        return str(v).strip() if pd.notna(v) and v != "" else ""

    def parse_date(v):
        if pd.isna(v):
            return None
        if hasattr(v, "strftime"):
            return v.strftime("%Y-%m-%d")
        s = safe_str(v)
        if not s:
            return None
        m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
        return m.group(1) if m else (s[:10] if len(s) >= 10 else None)

    def parse_json(val):
        if pd.isna(val) or val == "":
            return None, "JSON vazio ou ausente"
        try:
            s = str(val).strip()
            obj = json.loads(s)
            if isinstance(obj, dict) and "Request" in obj:
                obj = obj["Request"]
            return obj, None
        except json.JSONDecodeError as e:
            return None, str(e)

    for i, row in df.iterrows():
        row_id = i + 1
        metodo_raw = safe_str(row.iloc[idx_metodo] if idx_metodo < len(row) else "")
        metodo_norm = metodo_raw
        if metodo_raw.lower() == "agregarmovimiento":
            metodo_norm = METODO_MOVIMIENTO
        elif metodo_raw.lower() == "agregarcierrediario":
            metodo_norm = METODO_CIERRE
        else:
            metodo_norm = None

        loja = safe_str(row.iloc[idx_loja] if idx_loja < len(row) else "")
        caixa = safe_str(row.iloc[idx_caixa] if idx_caixa < len(row) else "")
        raw = row.iloc[idx_request] if idx_request < len(row) else None
        parsed, err = parse_json(raw)

        data = ""
        if metodo_norm == METODO_MOVIMIENTO:
            data_c = row.iloc[idx_data] if idx_data < len(row) else None
            data = parse_date(data_c) or ""
        elif metodo_norm == METODO_CIERRE and parsed and isinstance(parsed, dict):
            fv = parsed.get("fechaVentas")
            data = parse_date(fv) if fv is not None else ""

        status_retorno = row.iloc[idx_status] if idx_status < len(row) else None
        versao_pdv = row.iloc[idx_versao_pdv] if idx_versao_pdv < len(row) else None
        versao_backend = row.iloc[idx_versao_backend] if idx_versao_backend < len(row) else None
        if status_retorno is not None and pd.notna(status_retorno):
            status_retorno = str(status_retorno).strip()
        else:
            status_retorno = ""
        versao_pdv = safe_str(versao_pdv)
        versao_backend = safe_str(versao_backend)

        rows_out.append({
            "row_id": row_id,
            "loja": loja,
            "caixa": caixa,
            "metodo": metodo_raw or "(vazio)",
            "metodo_norm": metodo_norm,
            "data": data,
            "status_retorno": status_retorno,
            "versao_pdv": versao_pdv,
            "versao_backend": versao_backend,
            "json_raw": raw,
            "json_parsed": parsed,
            "parse_error": err,
        })
    return rows_out


def load_export_json(export_path: str | Path, config: dict | None = None) -> pd.DataFrame:
    """
    Carrega planilha de export (formato antigo) e extrai JSONs da coluna S.
    Usado para fluxo JSON direto e compatibilidade.
    """
    rows = parse_excel(export_path, config)
    movs = [r for r in rows if r.get("metodo_norm") == METODO_MOVIMIENTO]
    df = pd.DataFrame(movs) if movs else pd.DataFrame(rows)
    if not df.empty and "row_id" not in df.columns:
        df["row_id"] = range(1, len(df) + 1)
    df = df.rename(columns={"json_parsed": "json_parsed", "parse_error": "parse_error"})
    df = df[["row_id", "json_raw", "json_parsed", "parse_error"]].copy() if "json_parsed" in df.columns else df
    return df


def load_template_produtos(
    template_path: str | Path, config: dict | None = None
) -> set[str]:
    """Carrega lista de códigos de barras válidos da aba 'produtos a cadastras'."""
    if config is None:
        config = load_config()
    sheet = config.get("template", {}).get("produtos_sheet", "produtos a cadastras")
    col = config.get("template", {}).get("codigo_barras_column", "A")
    col_idx = _col_letter_to_index(col)
    try:
        df = pd.read_excel(template_path, sheet_name=sheet, header=None)
    except ValueError:
        return set()
    if df.empty:
        return set()
    codes = set()
    for _, row in df.iterrows():
        if col_idx < len(row):
            val = row.iloc[col_idx]
            if pd.notna(val) and str(val).strip():
                codes.add(str(val).strip())
    return codes


def load_template_etapa_rules(
    template_path: str | Path, etapa: int, config: dict | None = None
) -> dict[str, Any]:
    """Carrega regras da aba da etapa."""
    if config is None:
        config = load_config()
    etapas = config.get("template", {}).get("etapas", ["ETAPA 1", "ETAPA 2", "ETAPA 3"])
    if etapa < 1 or etapa > len(etapas):
        return {}
    sheet_name = etapas[etapa - 1]
    try:
        df = pd.read_excel(template_path, sheet_name=sheet_name, header=0)
    except ValueError:
        return {}
    rules_config = {}
    if not df.empty and "rule_id" in df.columns:
        for _, row in df.iterrows():
            rid = row.get("rule_id")
            if pd.notna(rid):
                rules_config[str(rid).strip()] = row.to_dict()
    return rules_config


def json_string_to_dataframe(json_input: str) -> pd.DataFrame:
    """Converte string JSON em DataFrame. Aceita um único JSON ou múltiplos (um por linha)."""
    text = json_input.strip()
    if not text:
        return pd.DataFrame([{"row_id": 1, "json_raw": "", "json_parsed": None, "parse_error": "JSON vazio"}])
    try:
        obj = json.loads(text)
        return pd.DataFrame([{"row_id": 1, "json_raw": text, "json_parsed": obj, "parse_error": None}])
    except json.JSONDecodeError:
        pass
    rows = []
    for idx, line in enumerate([ln.strip() for ln in text.split("\n") if ln.strip()], start=1):
        try:
            obj = json.loads(line)
            rows.append({"row_id": idx, "json_raw": line, "json_parsed": obj, "parse_error": None})
        except json.JSONDecodeError as e:
            rows.append({"row_id": idx, "json_raw": line, "json_parsed": None, "parse_error": str(e)})
    return pd.DataFrame(rows) if rows else pd.DataFrame([{"row_id": 1, "json_raw": text, "json_parsed": None, "parse_error": "JSON inválido"}])


def get_valid_records(df: pd.DataFrame) -> list[tuple[int, dict]]:
    """Retorna lista de (row_id, json_dict) para registros com JSON parseado com sucesso."""
    result = []
    for _, row in df.iterrows():
        if row.get("parse_error") is None and row.get("json_parsed") is not None:
            result.append((int(row["row_id"]), row["json_parsed"]))
    return result


def load_fechamento_excel(
    excel_path: str | Path, config: dict | None = None
) -> tuple[list[dict], list[dict]]:
    """
    Compatibilidade: retorna (fechamentos, movimientos) a partir de parse_excel.
    """
    rows = parse_excel(excel_path, config)
    fechamentos = [r for r in rows if r.get("metodo_norm") == METODO_CIERRE]
    movimientos = [r for r in rows if r.get("metodo_norm") == METODO_MOVIMIENTO]
    for f in fechamentos:
        f["fechaVentas"] = f.get("data", "")
        f["data_comercial"] = f.get("data", "")
    for m in movimientos:
        m["data_comercial"] = m.get("data", "")
        m["fechaVentas"] = m.get("data", "")
    return fechamentos, movimientos
