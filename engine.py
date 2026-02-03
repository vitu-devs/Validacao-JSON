"""
Engine de validação: aplica regras e coleta resultados.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from loaders import get_valid_records, load_config, load_template_produtos
from rules import (
    _numero_base,
    rule_canc_03,
    rule_canc_cross,
    rule_canal_venda,
    rule_const_01,
    rule_const_02,
    rule_desc_01,
    rule_fecha_01,
    rule_fecha_02,
    rule_item_01,
    rule_money_01,
    rule_pag_01,
    rule_pag_02,
    rule_pag_card_01,
    rule_pag_qr_01,
    rule_prod_01,
    rule_qtd_01,
    rule_rec_01,
    rule_tipo_01,
    rule_total_01,
)


def run_validation(
    df_export: Any,
    template_path: str | None = None,
    etapa: int = 1,
    config: dict | None = None,
    aplicar_fecha_02: bool = True,
    aplicar_prod_01: bool = False,
    aplicar_card_01: bool = True,
) -> tuple[list[dict], dict]:
    """
    Executa validação sobre os registros.
    Retorna (lista de resultados por row_id, sumário).
    """
    if config is None:
        config = load_config()

    codigos_permitidos: set[str] = set()
    if template_path:
        codigos_permitidos = load_template_produtos(template_path, config)

    mapeamento_canal = {
        int(k): v for k, v in config.get("canal_venda", {}).get("mapeamento", {}).items()
    }
    strict_canal = config.get("canal_venda", {}).get("strict_mode", False)
    tipos_pago_validos = set(config.get("tipos_pago_validos", [9, 10, 11, 12, 13, 14, 15]))

    valid_records = get_valid_records(df_export)
    all_results: list[dict] = []
    records_by_base: dict[str, list[tuple[int, dict]]] = defaultdict(list)
    row_status: dict[int | None, str] = {rid: "PASS" for rid, _ in valid_records}

    for row_id, data in valid_records:
        numero = data.get("numero")
        if numero is not None:
            base = _numero_base(numero)
            records_by_base[base].append((row_id, data))

    # Regras por registro individual
    for row_id, data in valid_records:
        results = []
        numero = str(data.get("numero", ""))
        cancelacion = data.get("cancelacion", False)

        # Core (sempre)
        results.extend(rule_fecha_01(data))
        if aplicar_fecha_02:
            results.extend(rule_fecha_02(data))
        results.extend(rule_const_01(data))
        results.extend(rule_const_02(data))
        results.extend(rule_tipo_01(data))
        results.extend(rule_qtd_01(data))
        results.extend(rule_money_01(data))
        results.extend(rule_item_01(data))
        results.extend(rule_desc_01(data))
        results.extend(rule_rec_01(data))
        results.extend(rule_total_01(data))
        results.extend(rule_pag_01(data))
        results.extend(rule_pag_02(data, tipos_pago_validos))
        results.extend(rule_pag_qr_01(data))
        if aplicar_card_01:
            results.extend(rule_pag_card_01(data, exigir_cartao=True))
        results.extend(rule_canc_03(data))
        if mapeamento_canal:
            results.extend(rule_canal_venda(data, mapeamento_canal, strict_canal))
        if aplicar_prod_01 and codigos_permitidos:
            results.extend(rule_prod_01(data, codigos_permitidos))

        for r in results:
            r["row_id"] = row_id
            r["numero"] = numero
            r["cancelacion"] = cancelacion
            all_results.append(r)

    # Regras cross-record (cancelamento)
    canc_results = rule_canc_cross(records_by_base)
    for r in canc_results:
        r["row_id"] = None
        r["numero"] = None
        r["cancelacion"] = None
        all_results.append(r)

    # Parse errors (registros sem JSON válido)
    for _, row in df_export.iterrows():
        if row["parse_error"] is not None:
            rid = int(row["row_id"])
            row_status[rid] = "FAIL"
            all_results.append({
                "row_id": rid,
                "numero": None,
                "cancelacion": None,
                "rule_id": "PARSE",
                "path": "",
                "expected": "JSON válido",
                "actual": row["parse_error"],
                "message": f"Erro ao parsear JSON: {row['parse_error']}",
                "status": "FAIL",
            })

    # Calcular status por row_id (PASS/FAIL/WARN por registro)
    for r in all_results:
        rid = r.get("row_id")
        if rid not in row_status:
            row_status[rid] = "PASS"
        if r.get("status") == "FAIL":
            row_status[rid] = "FAIL"
        elif r.get("status") == "WARN" and row_status.get(rid) != "FAIL":
            row_status[rid] = "WARN"

    for r in all_results:
        rid = r.get("row_id")
        r["status"] = r.get("status", row_status.get(rid, "PASS"))

    # Sumário
    total_registros = len(df_export)
    total_parsed = len(valid_records)
    total_parse_errors = total_registros - total_parsed
    fails = [r for r in all_results if r.get("status") == "FAIL"]
    has_cross_fail = any(r.get("row_id") is None for r in fails)

    pass_count = sum(1 for s in row_status.values() if s == "PASS")
    fail_count = sum(1 for s in row_status.values() if s == "FAIL")
    warn_count = sum(1 for s in row_status.values() if s == "WARN")
    if has_cross_fail:
        fail_count += 1

    rule_counts: dict[str, int] = defaultdict(int)
    for r in fails:
        rule_counts[r.get("rule_id", "?")] += 1
    top_fail_rules = sorted(rule_counts.items(), key=lambda x: -x[1])[:10]

    summary = {
        "total_json_validados": total_parsed,
        "total_com_erro_parse": total_parse_errors,
        "total_registros": total_registros,
        "pass": pass_count,
        "fail": fail_count,
        "warn": warn_count,
        "total_falhas": len(fails),
        "total_warns": sum(1 for r in all_results if r.get("status") == "WARN"),
        "top_10_regras_falha": top_fail_rules,
    }

    return all_results, summary
