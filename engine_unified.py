"""
Engine unificado: valida vendas e fechamento na mesma execução.
Fluxo: parse_excel -> validate_method -> validate_movimiento -> validate_cierre -> validate_cross_day
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, ROUND_DOWN

from loaders import METODO_CIERRE, METODO_MOVIMIENTO, load_config, load_template_produtos, parse_excel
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
    rule_stat_01,
    rule_tipo_01,
    rule_total_01,
)
from rules_fechamento import (
    rule_cd_calc,
    rule_cd_dia_01,
    rule_cd_fmt_01,
    rule_cd_fmt_02,
    rule_cd_fmt_03,
    rule_cd_uniq_01,
)


def _trunc2(val) -> Decimal:
    d = Decimal(str(val))
    return d.quantize(Decimal("0.01"), rounding=ROUND_DOWN)


def _to_decimal(val):
    try:
        return Decimal(str(val))
    except Exception:
        return None


def _enrich(r: dict, row: dict) -> dict:
    """Adiciona row_id, metodo, loja, caixa, data e numero (numero do JSON para movimiento, row_id para cierre)."""
    r["row_id"] = row.get("row_id")
    r["metodo"] = row.get("metodo")
    r["loja"] = row.get("loja", "")
    r["caixa"] = row.get("caixa", "")
    r["data"] = row.get("data", "")
    if row.get("metodo_norm") == METODO_MOVIMIENTO:
        r["numero"] = (row.get("json_parsed") or {}).get("numero") or row.get("row_id")
    else:
        r["numero"] = row.get("row_id")
    return r


def run_unified_validation(
    excel_path: str,
    template_path: str | None = None,
    config: dict | None = None,
    aplicar_fecha_02: bool = True,
    aplicar_prod_01: bool = False,
    aplicar_card_01: bool = True,
) -> tuple[list[dict], dict]:
    """
    Execução unificada: valida vendas e fechamento no mesmo processamento.
    Retorna (lista de resultados, sumário).
    """
    if config is None:
        config = load_config()

    codigos_permitidos = load_template_produtos(template_path, config) if template_path else set()
    mapeamento_canal = {int(k): v for k, v in config.get("canal_venda", {}).get("mapeamento", {}).items()}
    strict_canal = config.get("canal_venda", {}).get("strict_mode", False)
    tipos_pago_validos = set(config.get("tipos_pago_validos", [9, 10, 11, 12, 13, 14, 15]))

    # PASSO 1 - Leitura única
    rows = parse_excel(excel_path, config)
    movimientos = [r for r in rows if r.get("metodo_norm") == METODO_MOVIMIENTO]
    fechamentos = [r for r in rows if r.get("metodo_norm") == METODO_CIERRE]
    outros = [r for r in rows if r.get("metodo_norm") is None]

    all_results: list[dict] = []

    # Linhas com método inválido (não movimento nem fechamento) são ignoradas na validação
    linhas_validar = movimientos + fechamentos

    # STAT-01 apenas para movimento e fechamento
    for row in linhas_validar:
        row_id = row.get("row_id")
        for r in rule_stat_01(row.get("status_retorno", ""), row_id):
            _enrich(r, row)
            if r.get("numero") is None:
                r["numero"] = row_id
            all_results.append(r)

    # PASSO 3 - validate_movimiento (apenas agregarMovimiento)
    records_by_base = defaultdict(list)
    for row in movimientos:
        data = row.get("json_parsed")
        if data and row.get("parse_error") is None:
            numero = data.get("numero")
            if numero is not None:
                base = _numero_base(numero)
                records_by_base[base].append((row["row_id"], data))

    for row in movimientos:
        if row.get("parse_error"):
            all_results.append(_enrich({
                "rule_id": "PARSE", "path": "", "expected": "JSON válido",
                "actual": row["parse_error"], "message": f"Erro ao parsear: {row['parse_error']}",
                "status": "FAIL",
            }, row))
            continue
        data = row.get("json_parsed")
        if not data:
            continue
        # Regras de venda
        for r in rule_fecha_01(data) + rule_const_01(data) + rule_const_02(data) + rule_tipo_01(data):
            _enrich(r, row)
            all_results.append(r)
        if aplicar_fecha_02:
            for r in rule_fecha_02(data):
                _enrich(r, row)
                all_results.append(r)
        for r in rule_qtd_01(data) + rule_money_01(data) + rule_item_01(data) + rule_desc_01(data) + rule_rec_01(data) + rule_total_01(data) + rule_pag_01(data) + rule_pag_02(data, tipos_pago_validos) + rule_pag_qr_01(data):
            _enrich(r, row)
            all_results.append(r)
        if aplicar_card_01:
            for r in rule_pag_card_01(data, exigir_cartao=True):
                _enrich(r, row)
                all_results.append(r)
        for r in rule_canc_03(data):
            _enrich(r, row)
            all_results.append(r)
        if mapeamento_canal:
            for r in rule_canal_venda(data, mapeamento_canal, strict_canal):
                _enrich(r, row)
                all_results.append(r)
        if aplicar_prod_01 and codigos_permitidos:
            for r in rule_prod_01(data, codigos_permitidos):
                _enrich(r, row)
                all_results.append(r)

    # Regras cross-record de cancelamento (vendas)
    canc_results = rule_canc_cross(records_by_base)
    for r in canc_results:
        r["row_id"] = None
        r["metodo"] = METODO_MOVIMIENTO
        r["numero"] = r.get("numero")
        r["loja"] = ""
        r["caixa"] = ""
        r["data"] = ""
        all_results.append(r)

    # PASSO 4 - validate_cierre (apenas agregarCierreDiario)
    fech_por_grupo = defaultdict(list)
    for f in fechamentos:
        key = (f.get("loja", ""), f.get("caixa", ""), f.get("data", ""))
        fech_por_grupo[key].append(f)

    mov_por_grupo = defaultdict(list)
    for m in movimientos:
        if m.get("data"):
            key = (m.get("loja", ""), m.get("caixa", ""), m.get("data", ""))
            mov_por_grupo[key].append(m)

    grupos_com_movs = set(mov_por_grupo.keys())

    for row in fechamentos:
        if row.get("parse_error"):
            all_results.append(_enrich({
                "rule_id": "PARSE", "path": "", "expected": "JSON válido",
                "actual": row["parse_error"], "message": f"Erro ao parsear: {row['parse_error']}",
                "status": "FAIL",
            }, row))
            continue
        loja, caixa, fecha = row.get("loja", ""), row.get("caixa", ""), row.get("data", "")
        data = row.get("json_parsed") or {}
        for r in rule_cd_fmt_01(data, loja, caixa, fecha) + rule_cd_fmt_02(data, loja, caixa) + rule_cd_fmt_03(data, loja, caixa):
            _enrich(r, row)
            all_results.append(r)
        for r in rule_cd_dia_01(loja, caixa, fecha, mov_por_grupo):
            _enrich(r, row)
            all_results.append(r)

    for r in rule_cd_uniq_01(dict(fech_por_grupo), grupos_com_movs):
        r["metodo"] = METODO_CIERRE
        r["data"] = r.get("fechaVentas", "")
        r["numero"] = r.get("row_id")
        all_results.append(r)

    # CD-CALC por fechamento
    for row in fechamentos:
        loja, caixa, fecha = row.get("loja", ""), row.get("caixa", ""), row.get("data", "")
        key = (loja, caixa, fecha)
        movs = mov_por_grupo.get(key, [])
        valid_movs = [m for m in movs if m.get("parse_error") is None and m.get("json_parsed")]
        sum_false = sum_true = Decimal("0")
        cnt_false = cnt_true = 0
        for m in valid_movs:
            j = m.get("json_parsed") or {}
            total = _to_decimal(j.get("total") or 0) or Decimal("0")
            if j.get("cancelacion", False):
                sum_true += total
                cnt_true += 1
            else:
                sum_false += total
                cnt_false += 1
        sum_false, sum_true = _trunc2(sum_false), _trunc2(sum_true)
        for r in rule_cd_calc(row, sum_false, sum_true, cnt_false, cnt_true, loja, caixa, fecha):
            _enrich(r, row)
            all_results.append(r)

    # PASSO 5 - validate_cross_day: vendas sem fechamento
    grupos_com_fech = set(fech_por_grupo.keys())
    for key in grupos_com_movs:
        if key not in grupos_com_fech:
            loja, caixa, fecha = key
            all_results.append({
                "rule_id": "CD-CROSS-01", "path": "grupo", "expected": "1 fechamento",
                "actual": "0", "message": f"existem vendas sem fechamento (loja={loja}, caixa={caixa}, data={fecha})",
                "status": "FAIL",
                "row_id": None, "metodo": METODO_CIERRE, "numero": None, "loja": loja, "caixa": caixa, "data": fecha,
            })

    # Deduplicar CD-UNIQ-01 (evitar duplicatas)
    seen_uniq = set()
    final_results = []
    for r in all_results:
        if r.get("rule_id") == "CD-UNIQ-01":
            k = (r.get("loja"), r.get("caixa"), r.get("data"), r.get("message", "")[:50])
            if k in seen_uniq:
                continue
            seen_uniq.add(k)
        final_results.append(r)

    # Sumário
    fails = [r for r in final_results if r.get("status") == "FAIL"]
    rule_counts = defaultdict(int)
    for r in fails:
        rule_counts[r.get("rule_id", "?")] += 1

    summary = {
        "total_linhas": len(rows),
        "total_movimientos": len(movimientos),
        "total_fechamentos": len(fechamentos),
        "total_outros": len(outros),
        "pass": len(linhas_validar) - len(set((r.get("row_id"), r.get("metodo")) for r in fails if r.get("row_id") is not None)),
        "fail": len(fails),
        "total_falhas": len(fails),
        "top_10_regras_falha": sorted(rule_counts.items(), key=lambda x: -x[1])[:10],
    }

    return final_results, summary
