"""Exports preserve report semantics, original fields, and validation evidence."""
import csv
import json
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook

from app.application.errors import InvalidFileContentError
from app.application.financial_event_projection import event_date
from app.application.models import NormalizedTransaction
from app.application.ofx_text import write_ofx_file
from app.application.ofx_writer import build_ofx_statement
from app.application.spreadsheet_safety import force_text_cells, safe_csv_value, workbook_text_supported

LABELS = {
    "amounts.redemptions": "Resgates informados", "amounts.paid_income": "Rendimentos pagos",
    "amounts.provisioned_income": "Rendimentos provisionados",
    "amounts.opening_provisioned_income": "Rendimentos provisionados anteriores",
    "amounts.value": "Valor informado", "amounts.compensated_loss": "Prejuízo compensado",
    "amounts.reported_payment": "Repasse informado", "attributes.payment_code": "Código do pagamento",
    "attributes.balance_quantity": "Saldo de cotas", "attributes.fund_name": "Fundo",
    "attributes.fund_tax_id": "CNPJ do fundo", "attributes.product": "Produto",
    "attributes.source_account_number": "Conta de origem", "attributes.block": "Bloco do documento",
    "attributes.asset_code": "Código do ativo", "attributes.unit_price": "Preço unitário",
    "attributes.purchase_price": "Preço unitário de compra", "attributes.issuer": "Emissor",
    "attributes.liquidity": "Liquidez", "attributes.grace_days": "Carência (dias)",
    "attributes.rate": "Taxa / indexador", "attributes.printed_value": "Valor impresso",
    "dates.opening_as_of": "Data da posição anterior", "position_count": "Quantidade de posições de CDB",
    "amounts.period_inflows": "Entradas no período", "amounts.period_outflows": "Saídas no período",
    "amounts.available_net": "Líquido disponível",
    "amounts.provision_tax": "Provisão de IR/IOF", "attributes.participation_percent": "Participação (%)",
    "amounts.day_income": "Rendimento do dia", "amounts.month_income": "Rendimento do mês",
    "amounts.previous_month_income": "Rendimento do mês anterior",
    "amounts.three_month_income": "Rendimento dos últimos três meses",
    "amounts.six_month_income": "Rendimento dos últimos seis meses",
    "amounts.year_income": "Rendimento dos últimos doze meses", "attributes.contract": "Contrato",
    "attributes.customer_reference": "Seu número", "attributes.direction": "Direção informada",
    "attributes.installment": "Parcela", "attributes.card_brand": "Bandeira",
    "attributes.card_type": "Tipo de cartão", "attributes.terminal": "Terminal",
    "attributes.card_indicator": "Modalidade crédito/débito", "attributes.payment_order": "Ordem de pagamento",
    "attributes.transaction_id": "Identificador da transação",
    "reported_establishments": "Estabelecimentos informados",
    "statement_month": "Mês de referência", "attributes.statement_month": "Mês de referência",
    "attributes.credit_month": "Mês do crédito", "attributes.asset": "Ativo", "attributes.unit": "Unidade",
    "attributes.reference": "Número da aplicação", "attributes.redemption_reference": "Número do resgate",
    "attributes.index": "Indexador", "attributes.printed_principal_complement": "Complemento impresso do valor aplicado",
    "amounts.accumulated_income": "Rendimento bruto acumulado", "amounts.gross_redemptions": "Resgates brutos",
    "opening_balance": "Saldo anterior", "closing_balance": "Saldo final",
    "amounts.opening": "Saldo anterior", "amounts.closing": "Saldo final",
    "amounts.fee": "Taxa", "attributes.printed_status": "Situação impressa",
    "attributes.acquirer": "Adquirente", "attributes.establishment": "Estabelecimento", "attributes.nsu": "NSU",
    "dates.transaction": "Data da transação",
    "dates.settlement": "Data de liquidação", "amounts.movement": "Valor da movimentação",
    "amounts.balance": "Saldo impresso", "amounts.projected": "Valor projetado",
    "amounts.signed_value": "Valor com sinal", "attributes.subaccount": "Conta do relatório",
    "attributes.printed_account": "Conta impressa", "attributes.time": "Horário",
    "amounts.available": "Disponível", "amounts.receivables": "A receber", "amounts.blocked": "Bloqueado",
    "event_id": "ID do evento", "event_type": "Tipo de evento", "status": "Situação", "reference": "Referência",
    "counterparty": "Contraparte", "amount": "Valor", "amount_basis": "Base do valor", "currency": "Moeda",
    "cash_effect": "Efeito financeiro", "description": "Descrição", "source_refs": "Origem (página e linha)",
    "dates.payment": "Data do pagamento", "dates.due": "Vencimento", "dates.application": "Data da aplicação",
    "dates.movement": "Data do movimento", "amounts.outstanding": "Saldo em aberto",
    "amounts.settled": "Valor pago / recebido informado", "amounts.discount": "Desconto",
    "amounts.interest": "Juros", "amounts.fine": "Multa", "attributes.reported_status": "Situação informada",
    "attributes.source_fields": "Campos originais", "attributes.category": "Categoria / centro de custo",
    "attributes.tax_id": "CPF/CNPJ da contraparte",
    "dates.redemption": "Data do resgate", "dates.maturity": "Vencimento do investimento", "dates.issue": "Emissão",
    "amounts.original": "Valor original", "amounts.collected": "Valor cobrado", "amounts.adjustment": "Oscilação",
    "amounts.principal": "Principal", "amounts.gross": "Valor bruto", "amounts.net": "Valor líquido",
    "amounts.income": "Renda total", "amounts.iof": "IOF", "amounts.irrf": "IRRF",
    "amounts.period_income": "Renda bruta no período", "amounts.document": "Valor do documento",
    "attributes.access_key": "Chave de acesso", "attributes.protocol": "Protocolo", "attributes.model": "Modelo fiscal",
    "attributes.fiscal_direction": "Entrada/saída fiscal", "attributes.status_code": "Código da situação",
    "attributes.rate_percent": "Taxa (%)", "attributes.source_values": "Valores na ordem da origem", "attributes.car": "Car",
    "observation_type": "Tipo de posição", "field": "Campo", "value": "Conteúdo", "code": "Validação",
    "actual": "Extraído", "expected": "Impresso / esperado",
    "owner_name": "Titular", "owner_tax_id": "CPF/CNPJ do titular", "period_start": "Início do período",
    "period_end": "Fim do período", "source_bank_branch": "Agência de origem", "source_account_number": "Conta de origem",
    "product_account": "Conta do produto",
    "product": "Produto",
    "amounts.opening_net": "Saldo líquido anterior", "attributes.quantity": "Quantidade de cotas",
    "attributes.unit_quote": "Cotação da cota", "fund_name": "Fundo", "fund_tax_id": "CNPJ do fundo",
    "issue_date": "Data de emissão", "tolerance": "Limite de arredondamento de cotas", "source_bank_code": "Banco de origem",
    "amounts.opening_gross": "Saldo bruto anterior", "amounts.applications": "Aplicações no período",
    "amounts.gross_income": "Rendimentos brutos", "amounts.net_redemptions": "Resgates líquidos",
    "amounts.withheld_irrf": "Imposto de renda retido", "amounts.withheld_iof": "IOF retido",
    "amounts.net_income": "Rendimento líquido", "amounts.closing_gross": "Saldo bruto final",
    "amounts.expected_irrf": "Imposto de renda previsto", "amounts.expected_iof": "IOF previsto",
    "amounts.closing_net": "Saldo líquido final", "dates.period_start": "Início do período",
    "dates.period_end": "Fim do período", "dates.as_of": "Data da posição", "attributes.label": "Campo impresso",
}


def assert_financial_export(document: dict, file_format: str, *, bank_code=None, bank_branch=None, account_number=None):
    policy = document["export"]
    if file_format not in policy["available_formats"]:
        raise InvalidFileContentError(f"Formato {file_format.upper()} indisponível. {policy['reason']}")
    if file_format == "ofx" and policy["requires_destination_account"]:
        cleaned = [str(value or "").strip().replace("-", "").replace(".", "")
                   for value in (bank_code, bank_branch, account_number)]
        if not all(value.isascii() and value.isdigit() for value in cleaned) or len(cleaned[0]) != 3:
            raise InvalidFileContentError("Informe banco, agência e conta de destino para exportar os recebimentos em OFX.")


def _flatten(event):
    row = {key: value for key, value in event.items() if key not in {"dates", "amounts", "attributes"}}
    for section in ("dates", "amounts", "attributes"):
        row.update({f"{section}.{key}": value for key, value in event.get(section, {}).items()})
    row.update({f"source.{key}": value for key, value in event.get("attributes", {}).get("source_fields", {}).items()})
    return {key: json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value for key, value in row.items()}


def _sheet(workbook, title, rows, *, default_headers=(), labels=None):
    sheet = workbook.create_sheet(title)
    headers = list(dict.fromkeys(key for row in rows for key in row)) or list(default_headers)
    sheet.append([(labels or LABELS).get(key, key) for key in headers])
    for row in rows:
        sheet.append([row.get(key) for key in headers])
        # Identifiers, including leading zeros and formula-like descriptions, are text.
        for key, cell in zip(headers, sheet[sheet.max_row], strict=True):
            if cell.value is not None and (key in {"amount", "cash_effect"} or key.startswith("amounts.")):
                cell.value = float(Decimal(cell.value))
                cell.number_format = "#,##0.00"
            if isinstance(cell.value, str):
                cell.data_type = "s"
    force_text_cells(sheet)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        sheet.column_dimensions[column[0].column_letter].width = min(70, max(14, max(len(str(cell.value or "")) for cell in column) + 2))
    return sheet


def write_financial_workbook(path: Path, document: dict):
    workbook = Workbook()
    workbook.remove(workbook.active)
    _sheet(workbook, "Eventos", [_flatten(event) for event in document["events"]], default_headers=("event_type", "amount", "cash_effect"))
    original_rows = [{"ID do título": event["event_id"], **event["attributes"]["source_fields"]}
                     for event in document["events"] if event.get("attributes", {}).get("source_fields")]
    if original_rows:
        _sheet(workbook, "Campos originais", original_rows)
    details = [{"event_id": event.get("event_id"), "field": key, "value": value}
               for event in document["events"] for key, value in _flatten(event).items()]
    details = [dict(item, field=LABELS.get(item["field"], item["field"])) for item in details]
    _sheet(workbook, "Detalhes", details, default_headers=("event_id", "field", "value"))
    position_labels = {**LABELS, "attributes.quantity": "Quantidade do ativo"} if document['metadata'].get('product') == 'CDB' else LABELS
    _sheet(workbook, "Posições", [_flatten(item) for item in document["observations"]],
           default_headers=("observation_type",), labels=position_labels)
    _sheet(workbook, "Validações", [dict(item, source_refs=json.dumps(item["source_refs"])) for item in document["validations"]])
    document_fields = {
        "Tipo": document["document_type"], "Origem": document["origin"], "Observação": document["notice"],
        "Formatos disponíveis": ", ".join(document["export"]["available_formats"]),
        "Extração": document.get("extraction_method"), "Versão": document["schema_version"],
        "Documento SHA-256": document.get("source_document_sha256"),
        "Edição": "Os campos de origem são preservados. A edição de relatórios especializados ainda não está disponível.",
    }
    document_fields.update({key: value for key, value in document.get("metadata", {}).items()})
    _sheet(workbook, "Documento", [{"Campo": key, "Valor": value} for key, value in document_fields.items()])
    workbook.save(path)


def write_financial_artifacts(output_dir: Path, document: dict, *, bank_code=None, bank_branch=None, account_number=None,
                              generated_at=None, workbook_rows=None):
    rows = [dict(record_type="event", **_flatten(event)) for event in document["events"]]
    rows.extend(dict(record_type="observation", **_flatten(item)) for item in document["observations"])
    headers = list(dict.fromkeys(key for row in rows for key in row)) or ["event_type", "amount", "cash_effect"]
    with (output_dir / "converted.csv").open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=headers)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: safe_csv_value(value)
                             if key not in {"amount", "cash_effect"} and not key.startswith("amounts.") else value
                             for key, value in row.items()})
    if workbook_rows is None or workbook_text_supported(workbook_rows):
        write_financial_workbook(output_dir / "converted.xlsx", document)
    else:
        (output_dir / "converted.xlsx").unlink(missing_ok=True)
    if "ofx" not in document["export"]["available_formats"] or not all((bank_code, bank_branch, account_number)):
        (output_dir / "converted.ofx").unlink(missing_ok=True)
        return
    assert_financial_export(document, "ofx", bank_code=bank_code, bank_branch=bank_branch, account_number=account_number)
    rows = [NormalizedTransaction(date=event_date(event), description=event["description"],
            amount=float(Decimal(event["cash_effect"])), type="inflow" if Decimal(event["cash_effect"]) >= 0 else "outflow")
            for event in document["events"] if event["cash_effect"] is not None]
    return write_ofx_file(output_dir, build_ofx_statement, rows, generated_at=generated_at, bank_id=bank_code,
                          bank_branch=bank_branch, account_number=account_number, currency="BRL")
