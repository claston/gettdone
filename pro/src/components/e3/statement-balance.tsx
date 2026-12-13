import type { ReviewDocument, ReviewRow } from "@/data/document-review";
import { decimalCents, financialMoney } from "@/data/financial-center-service";
import type { Conversion } from "@/domain/workspace";

function cents(value: number | string | null | undefined): bigint | null {
  const amount = String(value ?? "");
  return /^-?\d+(\.\d{1,2})?$/.test(amount) ? decimalCents(amount) : null;
}

function calculateBalance(rows: ReviewRow[], opening: bigint): bigint | null {
  let balance = opening;
  for (const row of rows) {
    if (row.isDeleted) continue;
    const credit = cents(row.credit ?? 0);
    const debit = cents(row.debit ?? 0);
    if (credit === null || debit === null) return null;
    balance += credit - debit;
  }
  return balance;
}

export function StatementBalance({
  doc,
  rows,
  conversion,
  onShowPage,
}: {
  doc: ReviewDocument;
  rows: ReviewRow[];
  conversion: Conversion;
  onShowPage(page: number): void;
}) {
  const metrics = doc.analysis.pdf_processing_metrics;
  const check = conversion.statementBalanceCheck;
  const canCompare =
    !conversion.partialStatement &&
    !metrics?.balance_bounds_unavailable &&
    !conversion.reviewWarnings?.includes("statement_blocks_not_contiguous");
  const opening = cents(
    metrics?.printed_opening_balance ??
      check?.referenceBalance ??
      doc.opening_balance,
  );
  const reported = canCompare
    ? cents(metrics?.printed_closing_balance ?? check?.reportedBalance)
    : null;
  const netYield = cents(metrics?.printed_net_yield ?? check?.netYield);
  const calculated =
    canCompare && opening !== null
      ? calculateBalance(rows, opening + (netYield ?? 0n))
      : null;
  const difference =
    reported !== null && calculated !== null ? reported - calculated : null;
  const differs = difference !== null && difference !== 0n;
  const controlWarning =
    metrics?.balance_validation_status === "review_required" ||
    conversion.reviewWarnings?.some((code) =>
      [
        "financial_validation_failed",
        "balance_consistency_failed",
        "printed_summary_balance_mismatch",
      ].includes(code),
    );
  const currency = doc.currency || "BRL";
  const money = (value: bigint | null) =>
    value === null ? "Valor indisponível" : financialMoney(value, currency);
  const firstPage = metrics?.first_failed_control_page;
  const firstDate = metrics?.first_failed_control_date;

  return (
    <section
      aria-label="Conferência de saldo"
      className={`w-balance${differs || controlWarning ? " warning" : ""}`}
    >
      <div>
        <small>Saldo inicial</small>
        <strong>{money(opening)}</strong>
      </div>
      <div>
        <small>Saldo final informado no PDF</small>
        <strong>{money(reported)}</strong>
      </div>
      <div>
        <small>Saldo final calculado</small>
        <strong>{money(calculated)}</strong>
      </div>
      {netYield !== null && netYield !== 0n && (
        <p>
          Rendimento líquido do resumo {money(netYield)} incluído no saldo
          calculado.
        </p>
      )}
      {differs ? (
        <p role="alert">
          Diferença de {money(difference < 0n ? -difference : difference)} entre
          o saldo calculado e o informado no PDF. Confira os lançamentos e os
          totais no original.
        </p>
      ) : controlWarning ? (
        <p role="alert">
          Os totais ou saldos do extrato precisam de conferência. Consulte o PDF
          original.
        </p>
      ) : difference === 0n ? (
        <p>Saldo final confere com o PDF.</p>
      ) : (
        <p>
          Saldo final ainda não conferido. Confira o saldo informado no PDF
          original.
        </p>
      )}
      {firstPage && firstDate && (differs || controlWarning) && (
        <p>
          Primeira divergência em {firstDate.split("-").reverse().join("/")},
          pág. {firstPage}.{" "}
          <button
            className="text-button"
            type="button"
            onClick={() => onShowPage(firstPage)}
          >
            Ver primeira divergência no PDF
          </button>
        </p>
      )}
    </section>
  );
}
