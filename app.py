"""
Interface visual para validação unificada de vendas e fechamento.
Execute: streamlit run app.py
"""
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from engine import run_validation
from engine_unified import run_unified_validation
from loaders import json_string_to_dataframe, load_config, load_template_etapa_rules
from report import export_to_bytes, results_to_text
from report_dev import results_to_developer_report


st.set_page_config(
    page_title="Validador de Integrações",
    page_icon="📋",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .stApp { max-width: 1400px; margin: 0 auto; }
    h1 { color: #1e3a5f; border-bottom: 2px solid #2d5a87; padding-bottom: 0.5rem; }
</style>
""", unsafe_allow_html=True)


def get_options():
    """Opções na sidebar."""
    with st.sidebar:
        st.header("⚙️ Opções de validação")
        etapa = st.selectbox("Etapa (vendas)", [1, 2, 3], index=0, help="Conjunto de regras da etapa")
        aplicar_fecha_02 = not st.checkbox("Permitir horário 00:00:00", value=False, help="R-FECHA-02")
        aplicar_prod_01 = st.checkbox("Validar códigos de barras", value=False, help="R-PROD-01 (requer template)")
        aplicar_card_01 = not st.checkbox("Desabilitar validação de cartão", value=False, help="R-PAG-CARD-01")
        return etapa, aplicar_fecha_02, aplicar_prod_01, aplicar_card_01


def render_results(results: list, summary: dict, tipo: str = "unified"):
    """Renderiza resultados. tipo: unified | vendas."""
    if tipo == "unified":
        st.metric("Total linhas", summary.get("total_linhas", 0))
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Movimientos", summary.get("total_movimientos", 0))
        with col2:
            st.metric("Fechamentos", summary.get("total_fechamentos", 0))
        with col3:
            st.metric("PASS", summary.get("pass", 0))
        with col4:
            st.metric("FAIL", summary.get("fail", 0))
        cols_display = ["numero", "metodo", "loja", "caixa", "data", "rule_id", "message", "expected", "actual"]
    else:
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Validados", summary.get("total_json_validados", 0))
        with col2:
            st.metric("PASS", summary.get("pass", 0))
        with col3:
            st.metric("FAIL", summary.get("fail", 0))
        cols_display = ["numero", "status", "rule_id", "path", "expected", "actual", "message"]

    if summary.get("top_10_regras_falha"):
        with st.expander("Top regras que falharam"):
            for rid, cnt in summary["top_10_regras_falha"]:
                st.write(f"**{rid}**: {cnt} ocorrências")

    st.subheader("Detalhes das validações")
    if results:
        df_res = pd.DataFrame(results)
        df_res = df_res[[c for c in cols_display if c in df_res.columns]]
        st.dataframe(df_res, use_container_width=True, hide_index=True)

        st.subheader("📋 Relatório para desenvolvedores")
        dev_report = results_to_developer_report(results, summary, tipo)
        st.text_area(
            "Relatório acionável – copie para issue/ticket (Ctrl+C)",
            value=dev_report,
            height=300,
            help="Formato claro e direto para quem vai corrigir o JSON. Agrupa erros repetidos.",
        )
        with st.expander("Ver relatório técnico detalhado"):
            text_for_copy = results_to_text(results, summary, tipo)
            st.text_area("Texto técnico (Ctrl+C)", value=text_for_copy, height=200, key="tech_report")

        st.subheader("💾 Salvar relatório")
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.download_button(
                "📋 Relatório para dev (.txt)",
                data=dev_report.encode("utf-8"),
                file_name="relatorio_correcao.txt",
                mime="text/plain",
                help="Relatório acionável para copiar em issue/ticket",
            )
        with c2:
            data_xlsx, name_xlsx = export_to_bytes(results, summary, "xlsx", tipo)
            st.download_button("Baixar Excel", data=data_xlsx, file_name=name_xlsx, mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        with c3:
            data_csv, name_csv = export_to_bytes(results, summary, "csv", tipo)
            st.download_button("Baixar CSV", data=data_csv, file_name=name_csv, mime="text/csv")
        with c4:
            data_json, name_json = export_to_bytes(results, summary, "json", tipo)
            st.download_button("Baixar JSON", data=data_json, file_name=name_json, mime="application/json")
    else:
        st.success("Nenhum erro encontrado. Todas as validações passaram.")


def main():
    st.title("📋 Validador de Integrações")
    st.markdown("Valida **vendas** e **fechamento diário** no mesmo processamento. Colunas: Método (F), Loja (D), Caixa (E), Data comercial (G), Request (S).")

    etapa, aplicar_fecha_02, aplicar_prod_01, aplicar_card_01 = get_options()

    tab_excel, tab_json = st.tabs(["📁 Validar planilha (unificado)", "📝 Validar JSON de venda"])

    with tab_excel:
        st.subheader("Planilha de integrações")
        st.caption("O validador detecta automaticamente agregarMovimiento e agregarCierreDiario na coluna F.")
        col_export, col_template = st.columns(2)
        with col_export:
            file_export = st.file_uploader(
                "Planilha Excel",
                type=["xlsx", "xls"],
                help="Excel com colunas D, E, F, G, S",
            )
        with col_template:
            file_template = st.file_uploader(
                "Template (opcional, para R-PROD-01)",
                type=["xlsx", "xls"],
                help="Para validar códigos de barras",
            )

        if st.button("Validar", type="primary", key="btn_unified"):
            if not file_export:
                st.warning("Selecione a planilha.")
            else:
                with st.spinner("Processando (vendas + fechamento)..."):
                    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
                        tmp.write(file_export.getvalue())
                        tmp_path = tmp.name
                    tmp_tpl = None
                    if file_template:
                        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
                            tmp.write(file_template.getvalue())
                            tmp_tpl = tmp.name
                    try:
                        config = load_config()
                        etapa_rules = load_template_etapa_rules(tmp_tpl, etapa, config) if tmp_tpl else {}
                        aplicar_prod = aplicar_prod_01 or bool(etapa_rules.get("R-PROD-01"))
                        results, summary = run_unified_validation(
                            tmp_path,
                            template_path=tmp_tpl,
                            config=config,
                            aplicar_fecha_02=aplicar_fecha_02,
                            aplicar_prod_01=aplicar_prod,
                            aplicar_card_01=aplicar_card_01,
                        )
                        st.info(f"Processadas {summary.get('total_linhas', 0)} linhas | {summary.get('total_movimientos', 0)} movimientos | {summary.get('total_fechamentos', 0)} fechamentos")
                        render_results(results, summary, tipo="unified")
                    except Exception as e:
                        st.error(str(e))
                    finally:
                        Path(tmp_path).unlink(missing_ok=True)
                        if tmp_tpl:
                            Path(tmp_tpl).unlink(missing_ok=True)

    with tab_json:
        st.subheader("JSON de venda (teste rápido)")
        st.caption("Valida apenas regras de venda. Para validação completa use a planilha.")
        json_input = st.text_area(
            "JSON",
            height=280,
            placeholder='{"fecha": "2024-01-15T14:30:00.000-0300", "numero": "21444", ...}',
        )
        file_tpl_json = st.file_uploader("Template (opcional)", type=["xlsx", "xls"], key="tpl_json")

        if st.button("Validar JSON", type="primary", key="btn_json"):
            if not json_input.strip():
                st.warning("Digite ou cole um JSON.")
            else:
                with st.spinner("Validando..."):
                    from loaders import get_valid_records
                    df = json_string_to_dataframe(json_input)
                    template_path = None
                    if file_tpl_json:
                        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
                            tmp.write(file_tpl_json.getvalue())
                            template_path = Path(tmp.name)
                    try:
                        config = load_config()
                        etapa_rules = load_template_etapa_rules(template_path, etapa, config) if template_path else {}
                        aplicar_prod = aplicar_prod_01 or bool(etapa_rules.get("R-PROD-01"))
                        from engine import run_validation
                        results, summary = run_validation(
                            df, template_path=str(template_path) if template_path else None,
                            etapa=etapa, config=config,
                            aplicar_fecha_02=aplicar_fecha_02,
                            aplicar_prod_01=aplicar_prod,
                            aplicar_card_01=aplicar_card_01,
                        )
                        render_results(results, summary, tipo="vendas")
                    except Exception as e:
                        st.error(str(e))
                    finally:
                        if template_path and Path(template_path).exists():
                            Path(template_path).unlink(missing_ok=True)

    st.sidebar.markdown("---")
    if st.sidebar.button("📖 Guia rápido – rule_id"):
        show_rule_id_guide()
    st.sidebar.caption("Validador de Integrações v2.0")


@st.dialog("Guia rápido – rule_id", width="large")
def show_rule_id_guide():
    st.markdown(_RULE_ID_GUIDE)
    if st.button("Fechar"):
        st.rerun()


_RULE_ID_GUIDE = """
### Método (coluna F)
Linhas com método diferente de agregarMovimiento ou agregarCierreDiario são **ignoradas** na validação (não geram erro).

### Status (coluna I) – movimento e fechamento
| rule_id | O que é | Quando retorna |
|---------|---------|----------------|
| **STAT-01** | Status retorno (coluna I) | Valor diferente de 200 (ex.: 500, 404) |

### Parse
| rule_id | O que é | Quando retorna |
|---------|---------|----------------|
| **PARSE** | JSON inválido | Erro ao interpretar o JSON da coluna S |

### Vendas (agregarMovimiento)
| rule_id | O que é | Quando retorna |
|---------|---------|----------------|
| **R-FECHA-01** | Formato da data | fecha não está em YYYY-MM-DDTHH:MM:SS.000-0300 |
| **R-FECHA-02** | Horário zerado | fecha com 00:00:00 (pode desativar nas opções) |
| **R-CONST-01** | Moeda | codigoMoneda ≠ 986 no root ou em pagos |
| **R-CONST-02** | Cotização | cotizacion ≠ 1 no root ou em pagos |
| **R-TIPO-01** | Tipos básicos | cancelacion não é boolean ou detalles/pagos vazios |
| **R-QTD-01** | Quantidade | cantidad ≤ 0 ou mais de 3 casas decimais |
| **R-MONEY-01** | Valor monetário | Campo numérico inválido (total, importe, etc.) |
| **R-ITEM-01** | Cálculo do item | importe ≠ trunc2(unitário×cant+recargo-desconto) |
| **R-DESC-01** | Desconto total | descuentoTotal &lt; soma dos descontos dos itens |
| **R-REC-01** | Recargo total | recargoTotal &lt; soma dos recargos dos itens |
| **R-TOTAL-01** | Total da venda | total ≠ trunc2(soma detalhes − descSubtotal + recSubtotal) |
| **R-PAG-01** | Soma dos pagamentos | Soma dos pagos ≠ total |
| **R-PAG-02** | Tipo de pagamento | codigoTipoPago fora de {9,10,11,12,13,14,15} |
| **R-PAG-QR-01** | PIX | codigoTipoPago=14 e codigoProveedorQR ≠ 1 |
| **R-PAG-CARD-01** | Cartão | bin/ultimosDigitosTarjeta/numeroAutorizacion/codigoTarjeta inválidos |
| **R-CANC-03** | Número no cancelamento | cancelado sem "-" no numero ou efetivo com "-" |
| **R-CANC-01** | Cancelamento órfão | Existe cancelado sem cupom efetivo correspondente |
| **R-CANC-02** | Par cancelamento | Efetivo e cancelado divergem (campos, itens ou pagos) |
| **R-CANC-04** | Duplicidade | Mais de um efetivo ou mais de um cancelado para o mesmo numero |
| **R-PROD-01** | Código de barras | codigoBarras não está na lista do template (opcional) |
| **R-CANAL-01** | Canal de venda | descripcionCanalVenta não bate com o mapeamento (loja/e-commerce) |

### Fechamento (agregarCierreDiario)
| rule_id | O que é | Quando retorna |
|---------|---------|----------------|
| **CD-FMT-01** | Data do fechamento | fechaVentas ausente ou não YYYY-MM-DD |
| **CD-FMT-02** | Quantidades | cantidadMovimientos/cantidadCancelaciones ausentes ou não inteiros ≥ 0 |
| **CD-FMT-03** | Valores monetários | montoVentaLiquida/montoCancelaciones ausentes ou não numéricos |
| **CD-DIA-01** | Movimentos do dia | Não existe nenhuma venda (agregarMovimiento) para o mesmo loja+caixa+data |
| **CD-UNIQ-01** | Unicidade | 0 fechamentos para grupo com vendas, ou mais de 1 fechamento para o mesmo grupo |
| **CD-CALC-01** | Monto cancelamentos | montoCancelaciones ≠ trunc2(soma dos totais cancelados) |
| **CD-CALC-02** | Qtd cancelamentos | cantidadCancelaciones ≠ quantidade de vendas canceladas |
| **CD-CALC-03** | Qtd movimentos | cantidadMovimientos ≠ quantidade de vendas efetivas |
| **CD-CALC-04** | Monto líquido | montoVentaLiquida ≠ trunc2(efetivas − cancelados) |

### Validação cruzada
| rule_id | O que é | Quando retorna |
|---------|---------|----------------|
| **CD-CROSS-01** | Vendas sem fechamento | Existem vendas (loja+caixa+data) sem fechamento correspondente |
"""


if __name__ == "__main__":
    main()
