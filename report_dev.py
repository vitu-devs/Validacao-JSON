"""
Transforma saídas técnicas de validação em relatório claro e acionável para desenvolvedores.
Elimina redundâncias, agrupa erros semelhantes e usa linguagem direta.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any


# Mapeamento rule_id -> (descrição_erro, campo_padrão, como_corrigir)
_RULE_MAP: dict[str, tuple[str, str, str]] = {
    "STAT-01": (
        "Status de retorno inválido",
        "status_retorno (coluna I)",
        "A integração retornou erro. Verifique se o servidor respondeu 200 e corrija o payload enviado.",
    ),
    "PARSE": (
        "JSON inválido ou malformado",
        "Request (coluna S)",
        "Corrija a sintaxe do JSON. Verifique aspas, vírgulas e chaves. Use um validador JSON online.",
    ),
    "R-FECHA-01": (
        "Formato de data inválido",
        "fecha",
        "O campo fecha deve estar no formato YYYY-MM-DDTHH:MM:SS.000-0300 (com milissegundos .000 e timezone -0300).",
    ),
    "R-FECHA-02": (
        "Horário zerado não permitido",
        "fecha",
        "O horário não pode ser 00:00:00. Use o horário real da transação.",
    ),
    "R-CONST-01": (
        "Moeda inválida",
        "codigoMoneda",
        "Use codigoMoneda = \"986\" (Real) no root e em cada item de pagos.",
    ),
    "R-CONST-02": (
        "Cotização inválida",
        "cotizacion",
        "Use cotizacion = 1 no root e em cada item de pagos.",
    ),
    "R-TIPO-01": (
        "Estrutura de tipos inválida",
        "cancelacion / detalles / pagos",
        "cancelacion deve ser boolean; detalles e pagos devem ser arrays não vazios.",
    ),
    "R-QTD-01": (
        "Quantidade inválida",
        "detalles[].cantidad",
        "cantidad deve ser > 0 com até 3 casas decimais.",
    ),
    "R-MONEY-01": (
        "Valor monetário inválido",
        "total / importe / importeUnitario",
        "Campos monetários devem ser números válidos (não texto vazio ou inválido).",
    ),
    "R-ITEM-01": (
        "Cálculo do importe do item incorreto",
        "detalles[].importe",
        "importe = truncar(importeUnitario × cantidad + recargo - descuento) em 2 casas decimais.",
    ),
    "R-DESC-01": (
        "Desconto total incoerente",
        "descuentoTotal",
        "descuentoTotal deve ser >= soma dos descontos dos itens em detalles.",
    ),
    "R-REC-01": (
        "Recargo total incoerente",
        "recargoTotal",
        "recargoTotal deve ser >= soma dos recargos dos itens em detalles.",
    ),
    "R-TOTAL-01": (
        "Total da venda incorreto",
        "total",
        "total = truncar(soma(importe) - descuentoSubtotal + recargoSubtotal) em 2 casas decimais.",
    ),
    "R-PAG-01": (
        "Soma dos pagamentos não confere com total",
        "pagos[].importe",
        "A soma dos importe em pagos deve ser igual ao total da venda.",
    ),
    "R-PAG-02": (
        "Tipo de pagamento inválido",
        "pagos[].codigoTipoPago",
        "codigoTipoPago deve ser um dos: 9, 10, 11, 12, 13, 14, 15.",
    ),
    "R-PAG-QR-01": (
        "PIX sem código de provedor",
        "pagos[].codigoProveedorQR",
        "Para codigoTipoPago = 14 (PIX), use codigoProveedorQR = 1.",
    ),
    "R-PAG-CARD-01": (
        "Dados de cartão inválidos",
        "pagos[].bin / ultimosDigitosTarjeta / numeroAutorizacion",
        "bin deve ter 6 ou 8 dígitos; ultimosDigitosTarjeta 4 dígitos; numeroAutorizacion alfanumérico. codigoTarjeta deve ser null.",
    ),
    "R-CANC-03": (
        "Formato do número em cancelamento",
        "numero",
        "Cupom cancelado deve ter numero começando com \"-\"; cupom efetivo não deve ter \"-\".",
    ),
    "R-CANC-01": (
        "Cancelamento sem cupom efetivo",
        "numero",
        "Existe cupom cancelado sem o cupom efetivo correspondente. Inclua ambos os registros.",
    ),
    "R-CANC-02": (
        "Par cancelamento/efetivo divergente",
        "numero / campos do JSON",
        "O cupom cancelado deve ter os mesmos campos que o efetivo, exceto cancelacion e numero.",
    ),
    "R-CANC-04": (
        "Duplicidade de cupom",
        "numero",
        "Existe mais de um registro efetivo ou mais de um cancelado para o mesmo número. Deve haver exatamente um de cada.",
    ),
    "R-PROD-01": (
        "Código de barras não permitido",
        "detalles[].codigoBarras",
        "O codigoBarras deve estar na lista de produtos da etapa/template.",
    ),
    "R-CANAL-01": (
        "Descrição do canal de venda incorreta",
        "descripcionCanalVenta",
        "descripcionCanalVenta deve corresponder ao codigoCanalVenta conforme mapeamento (ex.: 1 = VENDA NA LOJA).",
    ),
    "CD-FMT-01": (
        "Data do fechamento inválida",
        "fechaVentas",
        "fechaVentas é obrigatório no formato YYYY-MM-DD.",
    ),
    "CD-FMT-02": (
        "Quantidades do fechamento inválidas",
        "cantidadMovimientos / cantidadCancelaciones",
        "Devem ser inteiros >= 0.",
    ),
    "CD-FMT-03": (
        "Valores monetários do fechamento inválidos",
        "montoVentaLiquida / montoCancelaciones",
        "Devem ser números válidos.",
    ),
    "CD-DIA-01": (
        "Fechamento sem vendas no dia",
        "grupo (loja+caixa+data)",
        "Não existem vendas para este grupo. O fechamento só pode existir se houver pelo menos uma venda no dia.",
    ),
    "CD-UNIQ-01": (
        "Quantidade de fechamentos incorreta",
        "grupo (loja+caixa+data)",
        "Deve existir exatamente 1 fechamento por grupo (loja+caixa+data). Nem zero, nem mais de um.",
    ),
    "CD-CALC-01": (
        "Monto de cancelamentos incorreto",
        "montoCancelaciones",
        "montoCancelaciones = soma dos totais das vendas canceladas (truncado em 2 decimais).",
    ),
    "CD-CALC-02": (
        "Quantidade de cancelamentos incorreta",
        "cantidadCancelaciones",
        "cantidadCancelaciones = número de vendas com cancelacion=true no dia.",
    ),
    "CD-CALC-03": (
        "Quantidade de movimentos incorreta",
        "cantidadMovimientos",
        "cantidadMovimientos = número de vendas efetivas (cancelacion=false) no dia.",
    ),
    "CD-CALC-04": (
        "Monto líquido incorreto",
        "montoVentaLiquida",
        "montoVentaLiquida = truncar(soma(efetivas) - soma(cancelados)) em 2 decimais.",
    ),
    "CD-CROSS-01": (
        "Vendas sem fechamento correspondente",
        "grupo (loja+caixa+data)",
        "Existem vendas neste grupo mas nenhum fechamento. Crie o fechamento para o dia.",
    ),
}


def _format_onde(row: dict) -> str:
    """
    Extrai identificador de localização do resultado.
    - Movimiento (venda): usa numero do JSON (identificador do cupom)
    - Fechamento: usa linha da planilha + loja/caixa/data
    """
    metodo = (row.get("metodo") or "").strip().lower()
    rule_id = row.get("rule_id", "") or ""
    is_fechamento = "agregarcierrediario" in metodo or rule_id.startswith("CD-")

    partes = []
    if is_fechamento:
        # Fechamento: identificar pela linha da planilha
        if row.get("row_id") is not None:
            partes.append(f"linha {row['row_id']}")
        loja = row.get("loja", "") or "-"
        caixa = row.get("caixa", "") or "-"
        data = row.get("data", "") or row.get("fechaVentas", "") or "-"
        if loja or caixa or data:
            partes.append(f"loja={loja} caixa={caixa} data={data}")
    else:
        # Movimiento (venda): identificar pelo numero do JSON
        if row.get("numero"):
            partes.append(f"nº {row['numero']}")
        elif row.get("row_id") is not None:
            partes.append(f"linha {row['row_id']}")
    if not partes:
        return "—"
    return ", ".join(partes)


def _normalize_path(path: str) -> str:
    """Normaliza path para agrupar detalles[0].x e detalles[1].x como detalles[].x"""
    if not path:
        return ""
    return re.sub(r"\[\d+\]", "[]", path)


def _group_key(r: dict) -> tuple:
    """Chave para agrupar erros semelhantes. Agrupa por tipo de erro (rule_id + path normalizado)."""
    rule_id = r.get("rule_id", "?")
    path = _normalize_path(r.get("path", "") or "")
    return (rule_id, path)


def results_to_developer_report(
    results: list[dict],
    summary: dict | None = None,
    tipo: str = "unified",
) -> str:
    """
    Transforma resultados técnicos em relatório claro e acionável para desenvolvedores.
    Agrupa erros repetidos, elimina jargão e fornece orientação de correção.
    """
    fails = [r for r in results if r.get("status") == "FAIL"]
    warns = [r for r in results if r.get("status") == "WARN"]

    lines: list[str] = []
    lines.append("=" * 60)
    lines.append("RELATÓRIO DE VALIDAÇÃO – Para correção do JSON")
    lines.append("=" * 60)
    if summary:
        lines.append("")
        total = summary.get("total_linhas") or summary.get("total_json_validados") or summary.get("total_fechamentos") or ""
        resumo = f"Resumo: {summary.get('pass', 0)} OK | {summary.get('fail', 0)} erros"
        if total != "":
            resumo += f" | {total} processados"
        lines.append(resumo)
        lines.append("")

    # 🔴 Erros críticos
    lines.append("")
    lines.append("🔴 ERROS CRÍTICOS (impedem processamento)")
    lines.append("-" * 50)

    if not fails:
        lines.append("Nenhum erro crítico.")
    else:
        grouped: dict[tuple, list[dict]] = defaultdict(list)
        for r in fails:
            grouped[_group_key(r)].append(r)

        for (rule_id, path_norm), items in grouped.items():
            first = items[0]
            info = _RULE_MAP.get(rule_id, (f"Erro {rule_id}", path_norm or "—", "Consulte a documentação."))
            erro_desc, campo_default, como_corrigir = info
            campo = path_norm or campo_default or "—"
            # Problema/esperado: exemplos representativos quando há variação
            actuales = [str(r.get("actual", "")) for r in items if r.get("actual")]
            problema = actuales[0][:80] if actuales else "(valor incorreto ou ausente)"
            if len(set(actuales)) > 1:
                problema += f" (e {len(set(actuales)) - 1} outros valores)"
            expecteds = [str(r.get("expected", "")) for r in items if r.get("expected")]
            esperado = expecteds[0][:80] if expecteds else "conforme especificação"

            def _sort_onde(s: str) -> tuple:
                if s.startswith("nº "):
                    try:
                        n = s.split(",")[0].replace("nº ", "").strip()
                        return (0, int(n) if n.lstrip("-").isdigit() else 0)
                    except (IndexError, ValueError):
                        return (0, s)
                if s.startswith("linha "):
                    try:
                        return (1, int(s.split()[1].split(",")[0]))
                    except (IndexError, ValueError):
                        return (1, s)
                return (2, s)

            # Lista TODOS os numeros/linhas com esse erro (agrupados)
            onde_list = sorted(set(_format_onde(r) for r in items), key=_sort_onde)
            if len(onde_list) <= 30:
                onde = "; ".join(onde_list)
            else:
                # Muitos: amostra + total
                amostra = "; ".join(onde_list[:15])
                onde = f"{amostra}; ... ({len(onde_list)} ocorrências)"

            lines.append("")
            lines.append(f"Erro: {erro_desc}")
            lines.append(f"Campo: {campo}")
            lines.append(f"Problema: {problema}")
            lines.append(f"Esperado: {esperado}")
            lines.append(f"Onde ocorre: {onde}")
            lines.append(f"Como corrigir: {como_corrigir}")
            lines.append("")

    # 🟡 Avisos
    if warns:
        lines.append("")
        lines.append("🟡 AVISOS (não bloqueantes)")
        lines.append("-" * 50)
        grouped_w: dict[tuple, list[dict]] = defaultdict(list)
        for r in warns:
            grouped_w[_group_key(r)].append(r)
        for (rule_id, path_norm), items in grouped_w.items():
            first = items[0]
            info = _RULE_MAP.get(rule_id, (f"Aviso {rule_id}", path_norm or "—", "Verificar."))
            erro_desc, campo_default, _ = info
            campo = path_norm or campo_default or "—"
            def _sort_onde(s: str) -> tuple:
                if s.startswith("nº "):
                    try:
                        n = s.split(",")[0].replace("nº ", "").strip()
                        return (0, int(n) if n.lstrip("-").isdigit() else 0)
                    except (IndexError, ValueError):
                        return (0, s)
                if s.startswith("linha "):
                    try:
                        return (1, int(s.split()[1].split(",")[0]))
                    except (IndexError, ValueError):
                        return (1, s)
                return (2, s)
            onde_list = sorted(set(_format_onde(r) for r in items), key=_sort_onde)
            if len(onde_list) <= 20:
                onde = "; ".join(onde_list)
            else:
                onde = "; ".join(onde_list[:10]) + f"; ... ({len(onde_list)} ocorrências)"
            lines.append("")
            lines.append(f"• {erro_desc} ({campo}) – {onde}")
        lines.append("")

    lines.append("=" * 60)
    return "\n".join(lines)
