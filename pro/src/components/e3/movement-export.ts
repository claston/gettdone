import type { FinancialReport } from "./api";

// Text from uploaded statements must remain text when opened in a spreadsheet.
const spreadsheetText = (value: string) =>
  /^[=+\-@\t\r\n]/.test(value) ? "'" + value : value;
export function movementCsv(
  rows: FinancialReport["movements"],
  accounts: FinancialReport["accounts"],
) {
  return (
    "\uFEFF" +
    [
      ["Data", "Descrição", "Conta", "Valor", "Moeda", "Documento"],
      ...rows.map((r) => [
        r.date,
        spreadsheetText(r.description),
        spreadsheetText(
          accounts.find((a) => a.id === r.account_id)?.label ||
            "Conta a confirmar",
        ),
        r.amount,
        r.currency,
        spreadsheetText(r.source.filename),
      ]),
    ]
      .map((row) => row.map((v) => '"' + v.replace(/"/g, '""') + '"').join(";"))
      .join("\r\n")
  );
}
