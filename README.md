# Validador de JSON de Vendas

Validador em Python para analisar JSONs de vendas exportados (coluna S da planilha `export_tickets_audit_companyId=`) e verificar conformidade com regras de formato, consistência e cálculos financeiros.

## Requisitos

- Python 3.10+
- pandas, openpyxl, pyyaml, streamlit

## Instalação

```bash
pip install -r requirements.txt
```

## Interface visual (recomendado)

```bash
streamlit run app.py
```

Abre no navegador uma interface onde você pode:
- **Validar planilha**: enviar o arquivo Excel de export e template (opcional)
- **Validar JSON direto**: colar um ou mais JSONs para validação imediata
- **Copiar resultados**: o texto formatado fica em uma área que você pode copiar (Ctrl+C)
- **Salvar relatório**: baixar em Excel, CSV ou JSON

## Uso via CLI

```bash
python validate.py --export <export.xlsx> --template <template.xlsx> --etapa 1 --out report.xlsx
```

### Parâmetros

| Parâmetro | Descrição |
|-----------|-----------|
| `--export`, `-e` | (obrigatório) Planilha de export |
| `--template`, `-t` | Planilha ETAPA_TEMPLATE_ ou BIN_TEMPLATE_ |
| `--etapa` | Etapa 1, 2 ou 3 (default: 1) |
| `--out`, `-o` | Arquivo de saída (default: report.xlsx) |
| `--config`, `-c` | Arquivo YAML de configuração |
| `--no-fecha-02` | Desabilita regra de horário 00:00:00 |
| `--produtos` | Valida codigoBarras contra lista do template |
| `--no-card` | Desabilita validação de cartão |

## Estrutura do Projeto

```
loaders.py   - Leitura de planilhas e JSONs
rules.py     - Funções de validação
engine.py    - Runner que aplica regras
report.py    - Exportação de relatório
validate.py  - CLI
config.yaml  - Configuração (colunas, mapeamentos)
```

## Regras Implementadas

- **R-FECHA-01/02**: Formato e horário da data
- **R-CONST-01/02**: codigoMoneda 986, cotizacion 1
- **R-TIPO-01**: Tipos (boolean, arrays não vazios)
- **R-QTD-01**: Quantidade > 0, até 3 casas decimais
- **R-MONEY-01**: Campos monetários válidos
- **R-ITEM-01**: importe = trunc2(unit×cant + rec - desc)
- **R-DESC-01**, **R-REC-01**: Totais de desconto/recargo
- **R-TOTAL-01**: total = trunc2(sum(detalhes) ± subtotal)
- **R-PAG-01/02**: Soma de pagamentos, tipos válidos
- **R-PAG-QR-01**: PIX (codigoProveedorQR = 1)
- **R-PAG-CARD-01**: Cartão (bin, ultimosDigitosTarjeta)
- **R-CANC-01 a 04**: Cancelamento (pareamento, consistência)
- **R-PROD-01**: Códigos de barras (opcional)
- **R-CANAL-01**: Mapeamento canal de venda

## Formato do Relatório

Colunas: `row_id`, `numero`, `cancelacion`, `status`, `rule_id`, `path`, `expected`, `actual`, `message`

Sumário: totais PASS/FAIL/WARN, top 10 regras que falharam.
