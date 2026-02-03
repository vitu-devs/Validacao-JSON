"""
Exportação de relatório de validação (CSV, Excel, JSON).
"""
from __future__ import annotations

import io
import json as json_module
from pathlib import Path
from typing import Any

import pandas as pd


def export_report(
    results: list[dict],
    summary: dict,
    output_path: str | Path,
    format: str = "auto",
    tipo: str = "auto",
) -> None:
    """
    Exporta relatório no formato especificado.
    format: 'auto' (inferido pela extensão), 'csv', 'xlsx', 'json'
    tipo: 'auto' (detecta por metodo nos resultados) | 'unified' | 'vendas' | 'fechamento'
    """
    path = Path(output_path)
    if format == "auto":
        ext = path.suffix.lower()
        if ext == ".csv":
            format = "csv"
        elif ext in (".xlsx", ".xls"):
            format = "xlsx"
        elif ext == ".json":
            format = "json"
        else:
            format = "xlsx"
            path = path.with_suffix(".xlsx")

    if tipo == "auto":
        tipo = "unified" if results and "metodo" in (results[0] or {}) else "vendas"

    df = pd.DataFrame(results)
    cols_map = {
        "unified": ["numero", "metodo", "loja", "caixa", "data", "row_id", "rule_id", "path", "expected", "actual", "message"],
        "fechamento": ["numero", "row_id", "metodo", "loja", "caixa", "data", "rule_id", "path", "expected", "actual", "message"],
        "vendas": ["row_id", "numero", "cancelacion", "status", "rule_id", "path", "expected", "actual", "message"],
    }
    cols = cols_map.get(tipo, cols_map["vendas"])
    for c in cols:
        if c not in df.columns:
            df[c] = None
    df = df[[c for c in cols if c in df.columns]]

    if format == "csv":
        df.to_csv(path, index=False, encoding="utf-8-sig", sep=";")
        _write_summary_txt(summary, path.with_suffix(".txt"))
    elif format == "xlsx":
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name="Detalhes", index=False)
            _write_summary_sheet(writer, summary, tipo)
    elif format == "json":
        out = {
            "detalhes": results,
            "sumario": summary,
        }
        import json as j
        with open(path, "w", encoding="utf-8") as f:
            j.dump(out, f, ensure_ascii=False, indent=2)

    print(f"Relatório gerado: {path.resolve()}")


def results_to_text(results: list[dict], summary: dict, tipo: str = "vendas") -> str:
    """Formata resultados como texto para copiar. tipo: vendas | fechamento | unified."""
    lines = ["=== SUMÁRIO ==="]
    if tipo == "unified":
        lines.append(f"Total linhas: {summary.get('total_linhas', 0)} | Movimientos: {summary.get('total_movimientos', 0)} | Fechamentos: {summary.get('total_fechamentos', 0)}")
    else:
        total_key = "total_fechamentos" if tipo == "fechamento" else "total_json_validados"
        lines.append(f"Total validados: {summary.get(total_key, summary.get('total_json_validados', 0))}")
    lines.append(f"PASS: {summary.get('pass', 0)} | FAIL: {summary.get('fail', 0)} | WARN: {summary.get('warn', 0)}")
    lines.append("")
    if summary.get("top_10_regras_falha"):
        lines.append("Top regras que falharam:")
        for rid, cnt in summary["top_10_regras_falha"]:
            lines.append(f"  {rid}: {cnt}")
    lines.append("")
    lines.append("=== DETALHES ===")
    for r in results:
        if tipo == "unified":
            numero = r.get('numero', '-')
            metodo = r.get('metodo', '-')
            loja = r.get('loja', '-')
            caixa = r.get('caixa', '-')
            data = r.get('data', '-')
            lines.append(f"numero={numero} | metodo={metodo} | loja={loja} | caixa={caixa} | data={data}")
        else:
            ident = r.get('numero') or r.get('row_id') or '-'
            lines.append(f"[{r.get('status', '?')}] {r.get('rule_id', '')} | numero={ident} | {r.get('path', '')}")
        lines.append(f"{r.get('rule_id', '')}: {r.get('message', '')}")
        if r.get('expected') or r.get('actual'):
            lines.append(f"  Esperado: {r.get('expected')} | Atual: {r.get('actual')}")
        lines.append("")
    return "\n".join(lines)


def export_to_bytes(
    results: list[dict], summary: dict, fmt: str = "xlsx", tipo: str = "vendas"
) -> tuple[bytes, str]:
    """Exporta para bytes. Retorna (bytes, nome_sugerido). tipo: vendas | fechamento | unified."""
    df = pd.DataFrame(results)
    cols_unified = ["numero", "metodo", "loja", "caixa", "data", "row_id", "rule_id", "path", "expected", "actual", "message"]
    cols_fech = ["row_id", "metodo", "loja", "caixa", "data", "rule_id", "path", "expected", "actual", "message"]
    cols_vendas = ["numero", "row_id", "cancelacion", "status", "rule_id", "path", "expected", "actual", "message"]
    if tipo == "unified":
        cols = cols_unified
    elif tipo == "fechamento":
        cols = cols_fech
    else:
        cols = cols_vendas
    for c in cols:
        if c not in df.columns:
            df[c] = None
    df = df[[c for c in cols if c in df.columns]]

    if fmt == "csv":
        buf = io.StringIO()
        df.to_csv(buf, index=False, encoding="utf-8-sig", sep=";")
        buf.seek(0)
        name = "validacao_unificada.csv" if tipo == "unified" else ("fechamento.csv" if tipo == "fechamento" else "validacao.csv")
        return buf.getvalue().encode("utf-8-sig"), name
    elif fmt == "xlsx":
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name="Detalhes", index=False)
            _write_summary_sheet(writer, summary, tipo)
        buf.seek(0)
        name = "validacao_unificada.xlsx" if tipo == "unified" else ("fechamento.xlsx" if tipo == "fechamento" else "validacao.xlsx")
        return buf.getvalue(), name
    elif fmt == "json":
        out = {"detalhes": results, "sumario": summary}
        name = "validacao_unificada.json" if tipo == "unified" else ("fechamento.json" if tipo == "fechamento" else "validacao.json")
        return json_module.dumps(out, ensure_ascii=False, indent=2).encode("utf-8"), name
    raise ValueError(f"Formato não suportado: {fmt}")


def _write_summary_sheet(writer: Any, summary: dict, tipo: str = "vendas") -> None:
    if tipo == "unified":
        rows = [
            ["Total linhas", summary.get("total_linhas", 0)],
            ["Movimientos", summary.get("total_movimientos", 0)],
            ["Fechamentos", summary.get("total_fechamentos", 0)],
            ["PASS", summary.get("pass", 0)],
            ["FAIL", summary.get("fail", 0)],
            ["Total falhas", summary.get("total_falhas", 0)],
        ]
    elif tipo == "fechamento":
        rows = [
            ["Total fechamentos", summary.get("total_fechamentos", 0)],
            ["PASS", summary.get("pass", 0)],
            ["FAIL", summary.get("fail", 0)],
            ["Total falhas", summary.get("total_falhas", 0)],
        ]
    else:
        rows = [
            ["Total JSONs validados", summary.get("total_json_validados", 0)],
            ["Total com erro de parse", summary.get("total_com_erro_parse", 0)],
            ["PASS", summary.get("pass", 0)],
            ["FAIL", summary.get("fail", 0)],
            ["WARN", summary.get("warn", 0)],
            ["Total falhas", summary.get("total_falhas", 0)],
        ]
    rows.extend([
        ["", ""],
        ["Top 10 regras que mais falharam", ""],
    ])
    for rule_id, count in summary.get("top_10_regras_falha", []):
        rows.append([rule_id, count])
    df_sum = pd.DataFrame(rows, columns=["Métrica", "Valor"])
    df_sum.to_excel(writer, sheet_name="Sumário", index=False)


def _write_summary_txt(summary: dict, path: Path) -> None:
    lines = [
        "=== SUMÁRIO ===",
        f"Total JSONs validados: {summary.get('total_json_validados', 0)}",
        f"Total com erro de parse: {summary.get('total_com_erro_parse', 0)}",
        f"PASS: {summary.get('pass', 0)}",
        f"FAIL: {summary.get('fail', 0)}",
        f"WARN: {summary.get('warn', 0)}",
        "",
        "Top 10 regras que mais falharam:",
    ]
    for rule_id, count in summary.get("top_10_regras_falha", []):
        lines.append(f"  {rule_id}: {count}")
    path.write_text("\n".join(lines), encoding="utf-8")
