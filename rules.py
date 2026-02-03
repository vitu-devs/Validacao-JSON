"""
Regras de validação para JSONs de vendas.
Cada função retorna lista de dicts com: rule_id, path, expected, actual, message, status (FAIL/WARN).
"""
from __future__ import annotations

import re
from decimal import Decimal, ROUND_DOWN
from typing import Any

# Tolerância zero após truncamento
ZERO = Decimal("0")


def _trunc2(val: Decimal | float | int | str) -> Decimal:
    """Trunca para 2 casas decimais."""
    d = Decimal(str(val))
    quantize = Decimal("0.01")
    return d.quantize(quantize, rounding=ROUND_DOWN)


def _to_decimal(val: Any) -> Decimal | None:
    try:
        return Decimal(str(val))
    except Exception:
        return None


# --- MTD-01: Método obrigatório e válido ---
_METODOS_VALIDOS = {"agregarMovimiento", "agregarCierreDiario"}


def rule_mtd_01(metodo: str) -> list[dict]:
    """Coluna F (Método) obrigatória. Valores válidos: agregarMovimiento, agregarCierreDiario."""
    result = []
    m = (metodo or "").strip()
    if not m or m == "(vazio)":
        result.append(_fail("MTD-01", "metodo", "agregarMovimiento ou agregarCierreDiario", m or "(vazio)", "método obrigatório"))
    elif m.lower() not in ("agregarmovimiento", "agregarcierrediario"):
        result.append(_fail("MTD-01", "metodo", "agregarMovimiento ou agregarCierreDiario", m, f"método inválido '{m}' (esperado agregarMovimiento ou agregarCierreDiario)"))
    return result


def _fail(rule_id: str, path: str, expected: Any, actual: Any, message: str) -> dict:
    return {
        "rule_id": rule_id,
        "path": path,
        "expected": expected,
        "actual": actual,
        "message": message,
        "status": "FAIL",
    }


def _warn(rule_id: str, path: str, expected: Any, actual: Any, message: str) -> dict:
    return {
        "rule_id": rule_id,
        "path": path,
        "expected": expected,
        "actual": actual,
        "message": message,
        "status": "WARN",
    }


# --- STAT-01: Status coluna I deve ser 200 ---
def rule_stat_01(status_retorno: str, row_id: int) -> list[dict]:
    """Coluna I (status retorno) deve ser 200."""
    result = []
    val = (status_retorno if status_retorno is not None else "").strip()
    esperado = "200"
    if val != esperado:
        result.append(_fail(
            "STAT-01", "I", esperado, val or "(vazio)",
            f"Status inválido. Esperado=200, encontrado={val or '(vazio)'} (linha={row_id})",
        ))
    return result


# --- R-FECHA-01: formato ISO 8601 YYYY-MM-DDTHH:MM:SS.000-0300 ---
_FECHA_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.000-0300$"
)


def rule_fecha_01(data: dict) -> list[dict]:
    result = []
    fecha = data.get("fecha")
    if fecha is None:
        result.append(_fail("R-FECHA-01", "fecha", "YYYY-MM-DDTHH:MM:SS.000-0300", None, "Campo fecha ausente"))
        return result
    s = str(fecha)
    if not _FECHA_PATTERN.match(s):
        result.append(_fail("R-FECHA-01", "fecha", "YYYY-MM-DDTHH:MM:SS.000-0300", s, "Formato inválido (milissegundos .000, timezone -0300)"))
    return result


# --- R-FECHA-02: fecha não pode ser 00:00:00 (opcional por etapa) ---
def rule_fecha_02(data: dict) -> list[dict]:
    result = []
    fecha = data.get("fecha")
    if fecha is None:
        return result
    s = str(fecha)
    if "T00:00:00" in s:
        result.append(_fail("R-FECHA-02", "fecha", "horário diferente de 00:00:00", s, "fecha com horário 00:00:00 (não permitido neste cenário)"))
    return result


# --- R-CONST-01: codigoMoneda == "986" ---
def rule_const_01(data: dict) -> list[dict]:
    result = []
    cm = data.get("codigoMoneda")
    if str(cm) != "986":
        result.append(_fail("R-CONST-01", "codigoMoneda", "986", cm, "codigoMoneda deve ser 986"))
    for i, p in enumerate(data.get("pagos") or []):
        pm = p.get("codigoMoneda")
        if str(pm) != "986":
            result.append(_fail("R-CONST-01", f"pagos[{i}].codigoMoneda", "986", pm, "codigoMoneda em pagamento deve ser 986"))
    return result


# --- R-CONST-02: cotizacion == 1 ---
def rule_const_02(data: dict) -> list[dict]:
    result = []
    cot = data.get("cotizacion")
    if cot is not None:
        c = _to_decimal(cot)
        if c is None or c != 1 and c != Decimal("1"):
            result.append(_fail("R-CONST-02", "cotizacion", 1, cot, "cotizacion deve ser 1"))
    for i, p in enumerate(data.get("pagos") or []):
        pc = p.get("cotizacion")
        if pc is not None:
            c = _to_decimal(pc)
            if c is None or (c != 1 and c != Decimal("1")):
                result.append(_fail("R-CONST-02", f"pagos[{i}].cotizacion", 1, pc, "cotizacion em pagamento deve ser 1"))
    return result


# --- R-TIPO-01: tipos básicos ---
def rule_tipo_01(data: dict) -> list[dict]:
    result = []
    if not isinstance(data.get("cancelacion"), bool):
        result.append(_fail("R-TIPO-01", "cancelacion", "boolean", type(data.get("cancelacion")).__name__, "cancelacion deve ser boolean"))
    detalles = data.get("detalles")
    if not isinstance(detalles, list) or len(detalles) == 0:
        result.append(_fail("R-TIPO-01", "detalles", "array não vazio", type(detalles).__name__ if detalles is not None else None, "detalles deve ser array não vazio"))
    pagos = data.get("pagos")
    if not isinstance(pagos, list) or len(pagos) == 0:
        result.append(_fail("R-TIPO-01", "pagos", "array não vazio", type(pagos).__name__ if pagos is not None else None, "pagos deve ser array não vazio"))
    return result


# --- R-QTD-01: cantidad válida ---
def rule_qtd_01(data: dict) -> list[dict]:
    result = []
    for i, d in enumerate(data.get("detalles") or []):
        cant = d.get("cantidad")
        dec = _to_decimal(cant)
        if dec is None or dec <= 0:
            result.append(_fail("R-QTD-01", f"detalles[{i}].cantidad", "> 0 (até 3 casas decimais)", cant, "cantidad inválida"))
        elif abs(dec - dec.quantize(Decimal("0.001"), rounding=ROUND_DOWN)) > Decimal("0.0001"):
            result.append(_fail("R-QTD-01", f"detalles[{i}].cantidad", "até 3 casas decimais", cant, "cantidad com mais de 3 casas decimais"))
    return result


# --- R-MONEY-01: campos monetários válidos ---
def rule_money_01(data: dict) -> list[dict]:
    result = []
    money_paths = [
        ("total", data.get("total")),
        ("descuentoTotal", data.get("descuentoTotal")),
        ("recargoTotal", data.get("recargoTotal")),
    ]
    for path, val in money_paths:
        if val is not None and _to_decimal(val) is None:
            result.append(_fail("R-MONEY-01", path, "número válido", val, f"Campo monetário inválido: {path}"))
    for i, d in enumerate(data.get("detalles") or []):
        for p in ["importe", "importeUnitario", "descuento", "recargo"]:
            v = d.get(p)
            if v is not None and _to_decimal(v) is None:
                result.append(_fail("R-MONEY-01", f"detalles[{i}].{p}", "número válido", v, f"Campo monetário inválido"))
        imp = d.get("impuesto")
        if imp is not None and _to_decimal(imp) is None:
            result.append(_fail("R-MONEY-01", f"detalles[{i}].impuesto", "número válido", imp, "Campo monetário inválido"))
    for i, p in enumerate(data.get("pagos") or []):
        v = p.get("importe")
        if v is not None and _to_decimal(v) is None:
            result.append(_fail("R-MONEY-01", f"pagos[{i}].importe", "número válido", v, "Campo monetário inválido"))
    return result


# --- R-ITEM-01: importe = trunc2(unit*cant + rec - desc) ---
def rule_item_01(data: dict) -> list[dict]:
    result = []
    for i, d in enumerate(data.get("detalles") or []):
        unit = _to_decimal(d.get("importeUnitario") or 0)
        cant = _to_decimal(d.get("cantidad") or 0)
        rec = _to_decimal(d.get("recargo") or 0)
        desc = _to_decimal(d.get("descuento") or 0)
        esperado = _trunc2(unit * cant + rec - desc)
        actual = _to_decimal(d.get("importe"))
        if actual is None:
            result.append(_fail("R-ITEM-01", f"detalles[{i}].importe", str(esperado), d.get("importe"), "importe ausente ou inválido (unit*cant+rec-desc trunc2)"))
        elif actual != esperado:
            result.append(_fail("R-ITEM-01", f"detalles[{i}].importe", str(esperado), str(actual), "unit*cant+rec-desc trunc2"))
    return result


# --- R-DESC-01: descuentoTotal >= sum(detalles[].descuento) ---
def rule_desc_01(data: dict) -> list[dict]:
    result = []
    detalles = data.get("detalles") or []
    sum_desc = sum(_to_decimal(d.get("descuento") or 0) or ZERO for d in detalles)
    desc_total = _to_decimal(data.get("descuentoTotal") or 0) or ZERO
    if desc_total < sum_desc:
        result.append(_fail("R-DESC-01", "descuentoTotal", f">= {sum_desc}", str(desc_total), "descuentoTotal deve ser >= soma dos descontos dos itens"))
    return result


# --- R-REC-01: recargoTotal >= sum(detalles[].recargo) ---
def rule_rec_01(data: dict) -> list[dict]:
    result = []
    detalles = data.get("detalles") or []
    sum_rec = sum(_to_decimal(d.get("recargo") or 0) or ZERO for d in detalles)
    rec_total = _to_decimal(data.get("recargoTotal") or 0) or ZERO
    if rec_total < sum_rec:
        result.append(_fail("R-REC-01", "recargoTotal", f">= {sum_rec}", str(rec_total), "recargoTotal deve ser >= soma dos recargos dos itens"))
    return result


# --- R-TOTAL-01: total = trunc2(sum(importe) - descuentoSubtotal + recargoSubtotal) ---
def rule_total_01(data: dict) -> list[dict]:
    result = []
    detalles = data.get("detalles") or []
    sum_importe = sum(_to_decimal(d.get("importe") or 0) or ZERO for d in detalles)
    sum_desc = sum(_to_decimal(d.get("descuento") or 0) or ZERO for d in detalles)
    sum_rec = sum(_to_decimal(d.get("recargo") or 0) or ZERO for d in detalles)
    desc_total = _to_decimal(data.get("descuentoTotal") or 0) or ZERO
    rec_total = _to_decimal(data.get("recargoTotal") or 0) or ZERO
    desc_subtotal = desc_total - sum_desc
    rec_subtotal = rec_total - sum_rec
    total_esperado = _trunc2(sum_importe - desc_subtotal + rec_subtotal)
    total_actual = _to_decimal(data.get("total"))
    if total_actual is None:
        result.append(_fail("R-TOTAL-01", "total", str(total_esperado), data.get("total"), "total ausente ou inválido (detalhes ± subtotal)"))
    elif total_actual != total_esperado:
        result.append(_fail("R-TOTAL-01", "total", str(total_esperado), str(total_actual), "detalhes ± subtotal"))
    return result


# --- R-PAG-01: sum(pagos.importe) == total ---
def rule_pag_01(data: dict) -> list[dict]:
    result = []
    total = _to_decimal(data.get("total"))
    if total is None:
        return result
    pagos = data.get("pagos") or []
    sum_pagos = sum(_to_decimal(p.get("importe") or 0) or ZERO for p in pagos)
    sum_pagos_t = _trunc2(sum_pagos)
    total_t = _trunc2(total)
    if sum_pagos_t != total_t:
        result.append(_fail("R-PAG-01", "pagos", str(total_t), str(sum_pagos_t), "Soma dos pagamentos deve ser igual ao total"))
    return result


# --- R-PAG-02: codigoTipoPago válido ---
def rule_pag_02(data: dict, validos: set[int] | None = None) -> list[dict]:
    if validos is None:
        validos = {9, 10, 11, 12, 13, 14, 15}
    result = []
    for i, p in enumerate(data.get("pagos") or []):
        ct = p.get("codigoTipoPago")
        try:
            v = int(ct)
            if v not in validos:
                result.append(_fail("R-PAG-02", f"pagos[{i}].codigoTipoPago", str(validos), v, "codigoTipoPago inválido"))
        except (TypeError, ValueError):
            result.append(_fail("R-PAG-02", f"pagos[{i}].codigoTipoPago", "número em {9,10,11,12,13,14,15}", ct, "codigoTipoPago inválido"))
    return result


# --- R-PAG-QR-01: QR/PIX ---
def rule_pag_qr_01(data: dict) -> list[dict]:
    result = []
    for i, p in enumerate(data.get("pagos") or []):
        if p.get("codigoTipoPago") == 14:
            prov = p.get("codigoProveedorQR")
            if prov is None:
                result.append(_fail("R-PAG-QR-01", f"pagos[{i}].codigoProveedorQR", 1, prov, "codigoProveedorQR obrigatório para PIX (14)"))
            elif int(prov) != 1:
                result.append(_fail("R-PAG-QR-01", f"pagos[{i}].codigoProveedorQR", 1, prov, "codigoProveedorQR deve ser 1 para PIX"))
    return result


# --- R-PAG-CARD-01: cartão (bin, ultimosDigitosTarjeta, numeroAutorizacion) ---
def rule_pag_card_01(data: dict, exigir_cartao: bool = True) -> list[dict]:
    """Quando exigir_cartao=True e tipo é cartão, exige bin, ultimosDigitosTarjeta, numeroAutorizacion."""
    TIPOS_CARTAO = {10, 13, 15}
    result = []
    for i, p in enumerate(data.get("pagos") or []):
        ct = p.get("codigoTipoPago")
        try:
            if int(ct) in TIPOS_CARTAO and exigir_cartao:
                bin_val = p.get("bin")
                if bin_val is not None and str(bin_val).strip():
                    s = str(bin_val).strip()
                    if len(s) not in (6, 8) or not s.isdigit():
                        result.append(_fail("R-PAG-CARD-01", f"pagos[{i}].bin", "6 ou 8 dígitos", bin_val, "bin deve ter 6 ou 8 dígitos"))
                ud = p.get("ultimosDigitosTarjeta")
                if ud is not None and str(ud).strip():
                    s = str(ud).strip()
                    if len(s) != 4 or not s.isdigit():
                        result.append(_fail("R-PAG-CARD-01", f"pagos[{i}].ultimosDigitosTarjeta", "4 dígitos", ud, "ultimosDigitosTarjeta deve ter 4 dígitos"))
                num_aut = p.get("numeroAutorizacion")
                if num_aut is not None and str(num_aut).strip() and not str(num_aut).replace(" ", "").isalnum():
                    result.append(_fail("R-PAG-CARD-01", f"pagos[{i}].numeroAutorizacion", "alfanumérico", num_aut, "numeroAutorizacion inválido"))
                cod_tarj = p.get("codigoTarjeta")
                if cod_tarj is not None and cod_tarj != "null" and cod_tarj != "":
                    result.append(_fail("R-PAG-CARD-01", f"pagos[{i}].codigoTarjeta", "null", cod_tarj, "codigoTarjeta deve ser null conforme doc"))
        except (TypeError, ValueError):
            pass
    return result


# --- R-CANC-03: formato do numero ---
def rule_canc_03(data: dict) -> list[dict]:
    result = []
    cancelacion = data.get("cancelacion", False)
    numero = data.get("numero")
    if numero is None:
        return result
    s = str(numero).strip()
    if cancelacion:
        if not s.startswith("-"):
            result.append(_fail("R-CANC-03", "numero", "começar com -", s, "Cupom cancelado deve ter numero com -"))
    else:
        if s.startswith("-"):
            result.append(_fail("R-CANC-03", "numero", "não começar com -", s, "Cupom efetivo não deve ter numero com -"))
    return result


# --- R-CANC-01, R-CANC-02, R-CANC-04: validação cross-record ---
def _numero_base(numero: str) -> str:
    s = str(numero or "").strip()
    return s.lstrip("-")


def rule_canc_cross(records_by_base: dict[str, list[tuple[int, dict]]]) -> list[dict]:
    """Aplica R-CANC-01, R-CANC-02, R-CANC-04 nos grupos por numero_base."""
    result = []
    for base, items in records_by_base.items():
        efectivos = [(r, d) for r, d in items if not d.get("cancelacion", False)]
        cancelados = [(r, d) for r, d in items if d.get("cancelacion", False)]
        if len(efectivos) > 1:
            result.append(_fail("R-CANC-04", "numero", "único efetivo", len(efectivos), f"Duplicidade: mais de um cupom efetivo para numero_base={base}"))
        if len(cancelados) > 1:
            result.append(_fail("R-CANC-04", "numero", "único cancelado", len(cancelados), f"Duplicidade: mais de um cupom cancelado para numero_base={base}"))
        if cancelados and not efectivos:
            result.append(_fail("R-CANC-01", "numero", "cupom efetivo correspondente", None, f"cupom cancelado sem correspondente efetivo numero_base={base}"))
        if efectivos and cancelados:
            ef_row, ef_data = efectivos[0]
            can_row, can_data = cancelados[0]
            # R-CANC-02: campos devem ser iguais exceto cancelacion e numero
            campos_iguais = ["fecha", "total", "recargoTotal", "descuentoTotal", "codigoMoneda", "cotizacion", "codigoCanalVenta", "descripcionCanalVenta"]
            for c in campos_iguais:
                v1 = ef_data.get(c)
                v2 = can_data.get(c)
                if str(v1) != str(v2):
                    result.append(_fail("R-CANC-02", c, str(v1), str(v2), f"Efetivo e cancelado divergem em {c} (numero_base={base})"))
            # detalles e pagos
            det_ef = ef_data.get("detalles") or []
            det_can = can_data.get("detalles") or []
            if len(det_ef) != len(det_can):
                result.append(_fail("R-CANC-02", "detalles", len(det_ef), len(det_can), f"Quantidade de itens diverge (numero_base={base})"))
            else:
                for j, (de, dc) in enumerate(zip(det_ef, det_can)):
                    for k in ["codigoArticulo", "codigoBarras", "cantidad", "importe", "importeUnitario", "descuento", "recargo"]:
                        if str(de.get(k)) != str(dc.get(k)):
                            result.append(_fail("R-CANC-02", f"detalles[{j}].{k}", de.get(k), dc.get(k), f"Item diverge entre efetivo e cancelado (numero_base={base})"))
            pag_ef = ef_data.get("pagos") or []
            pag_can = can_data.get("pagos") or []
            if len(pag_ef) != len(pag_can):
                result.append(_fail("R-CANC-02", "pagos", len(pag_ef), len(pag_can), f"Quantidade de pagos diverge (numero_base={base})"))
            else:
                for j, (pe, pc) in enumerate(zip(pag_ef, pag_can)):
                    for k in ["codigoTipoPago", "importe", "codigoMoneda", "cotizacion"]:
                        if str(pe.get(k)) != str(pc.get(k)):
                            result.append(_fail("R-CANC-02", f"pagos[{j}].{k}", pe.get(k), pc.get(k), f"Pagamento diverge entre efetivo e cancelado (numero_base={base})"))
    return result


# --- R-PROD-01: codigoBarras na lista permitida ---
def rule_prod_01(data: dict, codigos_permitidos: set[str]) -> list[dict]:
    if not codigos_permitidos:
        return []
    result = []
    for i, d in enumerate(data.get("detalles") or []):
        cb = d.get("codigoBarras")
        if cb is not None and str(cb).strip() and str(cb).strip() not in codigos_permitidos:
            result.append(_fail("R-PROD-01", f"detalles[{i}].codigoBarras", "na lista permitida", cb, f"codigoBarras não está na lista de produtos da etapa"))
    return result


# --- Canal de venda ---
def rule_canal_venda(data: dict, mapeamento: dict[int, str], strict: bool = False) -> list[dict]:
    result = []
    cod = data.get("codigoCanalVenta")
    desc = data.get("descripcionCanalVenta")
    if cod is None:
        return result
    try:
        c = int(cod)
        esperado = mapeamento.get(c)
        if esperado is None:
            return result
        if desc is None or str(desc).strip() == "":
            result.append(_fail("R-CANAL-01", "descripcionCanalVenta", esperado, None, "descripcionCanalVenta ausente"))
        elif strict:
            if str(desc).strip() != esperado:
                result.append(_fail("R-CANAL-01", "descripcionCanalVenta", esperado, desc, "descripcionCanalVenta deve coincidir exatamente"))
        else:
            if not str(desc).strip().startswith(esperado):
                result.append(_fail("R-CANAL-01", "descripcionCanalVenta", f"começar com {esperado}", desc, "descripcionCanalVenta deve começar com mapeamento"))
    except (TypeError, ValueError):
        pass
    return result
