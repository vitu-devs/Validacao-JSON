#!/usr/bin/env python3
"""
Validador de Integrações - CLI
Valida vendas e fechamento diário na mesma execução.
Uso:
  python validate.py --export <export.xlsx> --template <template.xlsx> --etapa 1 --out report.xlsx
"""
from __future__ import annotations

import argparse
from pathlib import Path

from engine_unified import run_unified_validation
from loaders import load_config, load_template_etapa_rules
from report import export_report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validador de integrações - valida vendas e fechamento diário"
    )
    parser.add_argument("--export", "-e", required=True, help="Planilha Excel (colunas D,E,F,G,S)")
    parser.add_argument("--template", "-t", default=None, help="Template ETAPA/BIN (opcional)")
    parser.add_argument("--etapa", type=int, default=1, choices=[1, 2, 3])
    parser.add_argument("--out", "-o", default="report.xlsx")
    parser.add_argument("--config", "-c", default=None)
    parser.add_argument("--no-fecha-02", action="store_true")
    parser.add_argument("--produtos", action="store_true")
    parser.add_argument("--no-card", action="store_true")

    args = parser.parse_args()
    export_path = Path(args.export)
    if not export_path.exists():
        print(f"Erro: arquivo não encontrado: {export_path}")
        return 1

    config = load_config(args.config) if args.config else load_config()
    etapa_rules = load_template_etapa_rules(args.template, args.etapa, config) if args.template else {}
    aplicar_fecha_02 = not args.no_fecha_02
    aplicar_prod_01 = args.produtos or bool(etapa_rules.get("R-PROD-01"))
    aplicar_card_01 = not args.no_card

    print(f"Carregando: {export_path}")
    print("Executando validação unificada (vendas + fechamento)...")

    results, summary = run_unified_validation(
        str(export_path),
        template_path=args.template,
        config=config,
        aplicar_fecha_02=aplicar_fecha_02,
        aplicar_prod_01=aplicar_prod_01,
        aplicar_card_01=aplicar_card_01,
    )

    print("\n=== Sumário ===")
    print(f"Total linhas: {summary.get('total_linhas', 0)}")
    print(f"Movimientos: {summary.get('total_movimientos', 0)}")
    print(f"Fechamentos: {summary.get('total_fechamentos', 0)}")
    print(f"PASS: {summary.get('pass', 0)}")
    print(f"FAIL: {summary.get('fail', 0)}")
    if summary.get("top_10_regras_falha"):
        print("\nTop regras que falharam:")
        for rid, cnt in summary["top_10_regras_falha"]:
            print(f"  {rid}: {cnt}")

    out_path = Path(args.out)
    export_report(results, summary, out_path)
    print(f"\nRelatório salvo em: {out_path.resolve()}")
    return 0


if __name__ == "__main__":
    exit(main())
