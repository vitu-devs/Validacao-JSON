"""
Engine de validação de Fechamento Diário.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, ROUND_DOWN

from loaders import load_config, load_fechamento_excel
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


def run_fechamento_validation(
    fechamentos: list[dict],
    movimientos: list[dict],
    config: dict | None = None,
) -> tuple[list[dict], dict]:
    """
    Executa validação de fechamento diário.
    Retorna (lista de resultados, sumário).
    """
    # Indexar por grupo (loja, caixa, data)
    def grupo_key(m):
        return (m.get("loja", ""), m.get("caixa", ""), m.get("fechaVentas") or m.get("data_comercial", ""))

    fech_por_grupo: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for f in fechamentos:
        key = (f.get("loja", ""), f.get("caixa", ""), f.get("fechaVentas") or "")
        fech_por_grupo[key].append(f)

    mov_por_grupo: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for m in movimientos:
        data_c = m.get("data_comercial")
        if data_c:
            key = (m.get("loja", ""), m.get("caixa", ""), data_c)
            mov_por_grupo[key].append(m)

    grupos_com_movs = set(mov_por_grupo.keys())

    all_results: list[dict] = []

    # 1. Regras de formato por fechamento (CD-FMT-*)
    for fech in fechamentos:
        loja = fech.get("loja", "")
        caixa = fech.get("caixa", "")
        fecha = fech.get("fechaVentas", "")
        data = fech.get("json_parsed") or {}
        row_id = fech.get("row_id")

        for r in rule_cd_fmt_01(data, loja, caixa, fecha):
            r["row_id"] = row_id
            r["loja"] = loja
            r["caixa"] = caixa
            r["fechaVentas"] = fecha
            r["numero"] = f"{loja}-{caixa}-{fecha}"
            all_results.append(r)
        for r in rule_cd_fmt_02(data, loja, caixa):
            r["row_id"] = row_id
            r["loja"] = loja
            r["caixa"] = caixa
            r["fechaVentas"] = fecha
            r["numero"] = f"{loja}-{caixa}-{fecha}"
            all_results.append(r)
        for r in rule_cd_fmt_03(data, loja, caixa):
            r["row_id"] = row_id
            r["loja"] = loja
            r["caixa"] = caixa
            r["fechaVentas"] = fecha
            r["numero"] = f"{loja}-{caixa}-{fecha}"
            all_results.append(r)

    # 2. CD-DIA-01: deve existir movimento no dia
    for fech in fechamentos:
        loja = fech.get("loja", "")
        caixa = fech.get("caixa", "")
        fecha = fech.get("fechaVentas", "")
        row_id = fech.get("row_id")
        for r in rule_cd_dia_01(loja, caixa, fecha, mov_por_grupo):
            r["row_id"] = row_id
            r["loja"] = loja
            r["caixa"] = caixa
            r["fechaVentas"] = fecha
            r["numero"] = f"{loja}-{caixa}-{fecha}"
            all_results.append(r)

    # 3. CD-UNIQ-01
    for r in rule_cd_uniq_01(dict(fech_por_grupo), grupos_com_movs):
        r["row_id"] = None
        r["numero"] = f"{r.get('loja','')}-{r.get('caixa','')}-{r.get('fechaVentas','')}"
        all_results.append(r)

    # 4. CD-CALC-*: cálculos por fechamento
    for fech in fechamentos:
        loja = fech.get("loja", "")
        caixa = fech.get("caixa", "")
        fecha = fech.get("fechaVentas", "")
        key = (loja, caixa, fecha)
        movs = mov_por_grupo.get(key, [])
        valid_movs = [m for m in movs if m.get("parse_error") is None and m.get("json_parsed")]

        sum_false = Decimal("0")
        sum_true = Decimal("0")
        cnt_false = 0
        cnt_true = 0
        for m in valid_movs:
            j = m.get("json_parsed") or {}
            total = _to_decimal(j.get("total") or 0) or Decimal("0")
            cancel = j.get("cancelacion", False)
            if cancel:
                sum_true += total
                cnt_true += 1
            else:
                sum_false += total
                cnt_false += 1

        sum_false = _trunc2(sum_false)
        sum_true = _trunc2(sum_true)

        for r in rule_cd_calc(fech, sum_false, sum_true, cnt_false, cnt_true, loja, caixa, fecha):
            r["row_id"] = fech.get("row_id")
            r["loja"] = loja
            r["caixa"] = caixa
            r["fechaVentas"] = fecha
            r["numero"] = f"{loja}-{caixa}-{fecha}"
            all_results.append(r)

    # Parse errors
    for fech in fechamentos:
        if fech.get("parse_error"):
            all_results.append({
                "row_id": fech.get("row_id"),
                "loja": fech.get("loja"),
                "caixa": fech.get("caixa"),
                "fechaVentas": fech.get("fechaVentas"),
                "numero": f"{fech.get('loja')}-{fech.get('caixa')}-{fech.get('fechaVentas')}",
                "rule_id": "PARSE",
                "path": "",
                "expected": "JSON válido",
                "actual": fech.get("parse_error"),
                "message": f"Erro ao parsear JSON: {fech['parse_error']}",
                "status": "FAIL",
            })

    # Sumário
    total = len(fechamentos)
    fails = [r for r in all_results if r.get("status") == "FAIL"]
    pass_count = total - len(set(((r.get("loja"), r.get("caixa"), r.get("fechaVentas")) for r in fails if r.get("numero"))))
    rule_counts = defaultdict(int)
    for r in fails:
        rule_counts[r.get("rule_id", "?")] += 1
    top_fail = sorted(rule_counts.items(), key=lambda x: -x[1])[:10]

    summary = {
        "total_fechamentos": total,
        "pass": max(0, total - len([r for r in fails if r.get("numero")])),
        "fail": len(set(r.get("numero") for r in fails if r.get("numero"))) + (1 if any(r.get("row_id") is None for r in fails) else 0),
        "total_falhas": len(fails),
        "top_10_regras_falha": top_fail,
    }

    return all_results, summary
