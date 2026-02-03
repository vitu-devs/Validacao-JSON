"""
Regras de validação para Fechamento Diário.
"""
from __future__ import annotations

import re
from decimal import Decimal, ROUND_DOWN
from typing import Any


def _trunc2(val: Decimal | float | int | str) -> Decimal:
    """Trunca para 2 casas decimais."""
    d = Decimal(str(val))
    return d.quantize(Decimal("0.01"), rounding=ROUND_DOWN)


def _to_decimal(val: Any) -> Decimal | None:
    try:
        return Decimal(str(val))
    except Exception:
        return None


def _fail(rule_id: str, path: str, expected: Any, actual: Any, message: str) -> dict:
    return {"rule_id": rule_id, "path": path, "expected": expected, "actual": actual, "message": message, "status": "FAIL"}


# CD-FMT-01: fechaVentas obrigatório YYYY-MM-DD
_FECHA_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def rule_cd_fmt_01(data: dict, loja: str, caixa: str, fecha: str) -> list[dict]:
    result = []
    val = data.get("fechaVentas") if isinstance(data, dict) else None
    if val is None or str(val).strip() == "":
        result.append(_fail("CD-FMT-01", "fechaVentas", "YYYY-MM-DD", val, f"fechaVentas obrigatório (loja={loja}, caixa={caixa})"))
    elif not _FECHA_PATTERN.match(str(val).strip()):
        result.append(_fail("CD-FMT-01", "fechaVentas", "YYYY-MM-DD", val, f"Formato inválido (loja={loja}, caixa={caixa})"))
    return result


# CD-FMT-02: cantidadMovimientos e cantidadCancelaciones obrigatórios, inteiros >= 0
def rule_cd_fmt_02(data: dict, loja: str, caixa: str) -> list[dict]:
    result = []
    if not isinstance(data, dict):
        return result
    for field in ["cantidadMovimientos", "cantidadCancelaciones"]:
        val = data.get(field)
        if val is None:
            result.append(_fail("CD-FMT-02", field, "int >= 0", None, f"Campo obrigatório ausente (loja={loja}, caixa={caixa})"))
        else:
            try:
                n = int(val)
                if n < 0:
                    result.append(_fail("CD-FMT-02", field, ">= 0", val, f"Valor deve ser inteiro >= 0"))
            except (TypeError, ValueError):
                result.append(_fail("CD-FMT-02", field, "int >= 0", val, f"Valor deve ser inteiro"))
    return result


# CD-FMT-03: montoVentaLiquida e montoCancelaciones obrigatórios, numéricos
def rule_cd_fmt_03(data: dict, loja: str, caixa: str) -> list[dict]:
    result = []
    if not isinstance(data, dict):
        return result
    for field in ["montoVentaLiquida", "montoCancelaciones"]:
        val = data.get(field)
        if val is None:
            result.append(_fail("CD-FMT-03", field, "número", None, f"Campo obrigatório ausente (loja={loja}, caixa={caixa})"))
        elif _to_decimal(val) is None:
            result.append(_fail("CD-FMT-03", field, "número", val, f"Valor deve ser numérico"))
    return result


# CD-DIA-01: deve existir pelo menos 1 movimento no dia para o grupo
def rule_cd_dia_01(
    loja: str, caixa: str, fecha: str,
    movimientos_por_grupo: dict[tuple[str, str, str], list[dict]]
) -> list[dict]:
    result = []
    key = (loja, caixa, fecha)
    movs = movimientos_por_grupo.get(key, [])
    valid_movs = [m for m in movs if m.get("parse_error") is None and m.get("json_parsed")]
    if not valid_movs:
        result.append(_fail(
            "CD-DIA-01", "grupo",
            "pelo menos 1 movimento",
            0,
            f"não existem movimentos para fechamento (loja={loja}, caixa={caixa}, data={fecha})",
        ))
    return result


# CD-UNIQ-01: exatamente 1 fechamento por grupo
def rule_cd_uniq_01(
    fechamentos_por_grupo: dict[tuple[str, str, str], list[dict]],
    grupos_com_movimientos: set[tuple[str, str, str]],
) -> list[dict]:
    result = []
    seen_grupos_sem_fech = set()
    for key, fech_list in fechamentos_por_grupo.items():
        loja, caixa, fecha = key
        if len(fech_list) == 0 and key in grupos_com_movimientos:
            r = _fail(
                "CD-UNIQ-01", "grupo", "1 fechamento", 0,
                f"0 fechamentos para grupo que tem vendas (loja={loja}, caixa={caixa}, data={fecha})",
            )
            r["loja"], r["caixa"], r["fechaVentas"] = loja, caixa, fecha
            result.append(r)
        elif len(fech_list) > 1:
            r = _fail(
                "CD-UNIQ-01", "grupo", "1 fechamento", len(fech_list),
                f"{len(fech_list)} fechamentos para mesmo grupo (loja={loja}, caixa={caixa}, data={fecha})",
            )
            r["loja"], r["caixa"], r["fechaVentas"] = loja, caixa, fecha
            result.append(r)
    for key in grupos_com_movimientos:
        if key not in fechamentos_por_grupo or len(fechamentos_por_grupo[key]) == 0:
            if key in seen_grupos_sem_fech:
                continue
            seen_grupos_sem_fech.add(key)
            loja, caixa, fecha = key
            r = _fail(
                "CD-UNIQ-01", "grupo", "1 fechamento", 0,
                f"0 fechamentos para grupo que tem vendas (loja={loja}, caixa={caixa}, data={fecha})",
            )
            r["loja"], r["caixa"], r["fechaVentas"] = loja, caixa, fecha
            result.append(r)
    return result


# CD-CALC-01 a 04: cálculos
def rule_cd_calc(
    fech: dict,
    sum_false: Decimal,
    sum_true: Decimal,
    cnt_false: int,
    cnt_true: int,
    loja: str,
    caixa: str,
    fecha: str,
) -> list[dict]:
    result = []
    data = fech.get("json_parsed") or {}
    if not isinstance(data, dict):
        return result

    monto_cancel = _to_decimal(data.get("montoCancelaciones"))
    qtd_cancel = data.get("cantidadCancelaciones")
    qtd_mov = data.get("cantidadMovimientos")
    monto_liq = _to_decimal(data.get("montoVentaLiquida"))

    expected_cancel = _trunc2(sum_true)
    if monto_cancel is not None and monto_cancel != expected_cancel:
        result.append(_fail(
            "CD-CALC-01", "montoCancelaciones",
            str(expected_cancel), str(monto_cancel),
            f"montoCancelaciones deve ser trunc2(soma cancelados) (loja={loja}, caixa={caixa}, data={fecha})",
        ))

    try:
        if qtd_cancel is not None and int(qtd_cancel) != cnt_true:
            result.append(_fail(
                "CD-CALC-02", "cantidadCancelaciones",
                cnt_true, qtd_cancel,
                f"cantidadCancelaciones deve ser contagem de cancelados (loja={loja}, caixa={caixa}, data={fecha})",
            ))
    except (TypeError, ValueError):
        pass

    try:
        if qtd_mov is not None and int(qtd_mov) != cnt_false:
            result.append(_fail(
                "CD-CALC-03", "cantidadMovimientos",
                cnt_false, qtd_mov,
                f"cantidadMovimientos deve ser contagem de vendas efetivas (loja={loja}, caixa={caixa}, data={fecha})",
            ))
    except (TypeError, ValueError):
        pass

    expected_liq = _trunc2(sum_false - sum_true)
    if monto_liq is not None and monto_liq != expected_liq:
        result.append(_fail(
            "CD-CALC-04", "montoVentaLiquida",
            str(expected_liq), str(monto_liq),
            f"montoVentaLiquida deve ser trunc2(efetivas - cancelados) (loja={loja}, caixa={caixa}, data={fecha})",
        ))

    return result
