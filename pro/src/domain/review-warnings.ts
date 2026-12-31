export const ofxReimportNotice =
  "Já importou este período? Atualizamos a identificação dos lançamentos no OFX. Importar o mesmo período novamente pode gerar duplicidades no seu sistema contábil. Confira a conta e as datas antes de importar.";

export const documentReviewWarnings = new Set([
  "manual_review_recommended",
  "partial_statement",
  "undated_grid_excluded",
  "document_period_unavailable",
  "statement_blocks_not_contiguous",
  "printed_summary_balance_mismatch",
  "financial_validation_failed",
  "ocr_control_confidence_unconfirmed",
  "ocr_controls_unavailable",
  "ocr_structure_review_required",
]);

export function fieldReviewWarnings(warnings: readonly string[]): string[] {
  return warnings.filter((code) => !documentReviewWarnings.has(code));
}

export function requiresDocumentReview(conversion: Conversion): boolean {
  return Boolean(
    conversion.partialStatement ||
    conversion.transactions.some((row) => row.statementAccount?.ofxReview) ||
    (conversion.reviewGuidance &&
      conversion.reviewGuidance.category !== "information") ||
    conversion.statementBalanceCheck ||
    conversion.reviewWarnings?.some((code) => documentReviewWarnings.has(code)),
  );
}

const ocrFieldLabels = {
  ocr_date_confidence_unconfirmed: "a data",
  ocr_amount_confidence_unconfirmed: "o valor",
  ocr_description_confidence_unconfirmed: "o histórico",
  ocr_reference_confidence_unconfirmed: "o número do documento",
};
export const ocrFieldWarnings = new Set(Object.keys(ocrFieldLabels));
const fieldList = new Intl.ListFormat("pt-BR");

export function reviewWarningText(warnings: readonly string[]): string {
  const labels = Object.entries(ocrFieldLabels)
    .filter(([code]) => warnings.includes(code))
    .map(([, label]) => label);
  if (!labels.length) return otherReviewWarningText(warnings);
  const remaining = fieldReviewWarnings(warnings).filter(
    (code) => !ocrFieldWarnings.has(code),
  );
  const fields = fieldList.format(labels);
  const note = `A leitura é incerta. Confira ${fields} no PDF.`;
  return remaining.length
    ? `${otherReviewWarningText(remaining)} ${note}`
    : note;
}

function otherReviewWarningText(warnings: readonly string[]): string {
  if (warnings.includes("balance_consistency_failed"))
    return "Saldo não confere. Confira o valor deste lançamento e os saldos de referência no PDF.";
  if (warnings.some((code) => inferredAmounts.has(code)))
    return "Na leitura original, estimamos o valor ou o sinal pela diferença entre os saldos. Confira o valor e se é uma entrada ou saída no PDF.";
  if (warnings.some((code) => inferredBalances.has(code)))
    return "Estimamos o saldo a partir dos lançamentos. Confira o saldo e o sinal no PDF.";
  if (
    warnings.includes("shared_operation_reference") &&
    warnings.every((code) =>
      ["shared_operation_reference", "manual_review_recommended"].includes(
        code,
      ),
    )
  )
    return "Há movimentos com a mesma referência de operação. Isso não comprova duplicidade; os lançamentos foram preservados como aparecem no PDF. Não exclua movimentos apenas pela referência.";
  return "Confira a data, a descrição e o valor deste lançamento com o PDF antes de marcar como revisado.";
}

const inferredAmounts = new Set([
  "amount_inferred_from_balances",
  "amount_sign_from_printed_balances",
  "native_amount_recovered_from_balances",
  "ocr_amount_recovered_from_balances",
]);

const inferredBalances = new Set([
  "ocr_balance_recovered_from_context",
  "ocr_balance_sign_validated_from_ledger",
  "balance_indicator_from_independent_controls",
]);

export function reviewFields(
  warnings: readonly string[],
  amount: number,
): TransactionField[] {
  const fields = new Set<TransactionField>();
  for (const code of fieldReviewWarnings(warnings)) {
    if (code === "balance_consistency_failed" || inferredBalances.has(code))
      fields.add("balance");
    else if (code === "ocr_date_confidence_unconfirmed") fields.add("date");
    else if (code === "ocr_description_confidence_unconfirmed")
      fields.add("description");
    else if (code === "ocr_reference_confidence_unconfirmed")
      fields.add("documentNumber");
    else if (
      code === "ocr_amount_confidence_unconfirmed" ||
      inferredAmounts.has(code)
    )
      fields.add(amount >= 0 ? "credit" : "debit");
    else {
      fields.add("description");
      fields.add(amount >= 0 ? "credit" : "debit");
    }
  }
  return [...fields];
}

import type { Conversion, Transaction, TransactionField } from "./workspace";

export function accountLabel(
  scope: NonNullable<Transaction["statementAccount"]>,
) {
  return [
    scope.bankCode && `Banco ${scope.bankCode}`,
    scope.bankBranch && `Agência ${scope.bankBranch}`,
    scope.accountNumber &&
      `${scope.card ? "Cartão" : "Conta"} ${scope.accountNumber}`,
    scope.accountType === "SAVINGS" && "Poupança",
    scope.accountType === "CHECKING" && "Conta corrente",
    scope.currency,
    scope.periodStart,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function ofxReviewNotices(rows: readonly Transaction[]) {
  const seen = new Set<string>();
  const notices: { id: string; text: string; discrepancy: boolean }[] = [];
  for (const row of rows) {
    const scope = row.statementAccount;
    const review = scope?.ofxReview;
    if (!scope?.blockId || !review || seen.has(scope.blockId)) continue;
    seen.add(scope.blockId);
    const messages = [accountLabel(scope) || "Extrato"];
    if (
      review.difference &&
      review.calculated != null &&
      review.closing != null
    ) {
      const money = new Intl.NumberFormat("pt-BR", {
        style: "currency",
        currency: "BRL",
      });
      messages.push(
        `O saldo calculado é ${money.format(review.calculated)} e o impresso é ${money.format(review.closing)}. A diferença é de ${money.format(Math.abs(review.difference))}.`,
      );
    } else if (review.netChange) {
      const direction = review.netChange > 0 ? "aumentou" : "diminuiu";
      const amount = Math.abs(review.netChange).toLocaleString("pt-BR", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
      const units = scope.currency ? scope.currency + " " : "";
      messages.push(
        `O líquido dos lançamentos ${direction} ${units}${amount} em relação ao original.`,
      );
    }
    if (review.printed) {
      if (review.outsideStart)
        messages.push("Há lançamento antes do início do período do extrato.");
      if (review.outsideEnd)
        messages.push("Há lançamento depois do fim do período do extrato.");
    } else if (review.outsideStart || review.outsideEnd)
      messages.push(
        "Há uma data fora do período original. O OFX ficará sem o limite de período afetado.",
      );
    if (messages.length === 1) messages.push("Os lançamentos foram alterados.");
    if (review.hasBalances) messages.push("Os saldos são do extrato original.");
    messages.push("Confira os lançamentos antes de exportar.");
    notices.push({
      id: scope.blockId,
      text: messages.join(" "),
      discrepancy: Boolean(
        review.difference ||
        review.netChange ||
        review.outsideStart ||
        review.outsideEnd,
      ),
    });
  }
  return notices;
}
