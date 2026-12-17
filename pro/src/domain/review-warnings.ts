export const documentReviewWarnings = new Set([
  "manual_review_recommended",
  "partial_statement",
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
    (conversion.reviewGuidance &&
      conversion.reviewGuidance.category !== "information") ||
    conversion.statementBalanceCheck ||
    conversion.reviewWarnings?.some((code) => documentReviewWarnings.has(code)),
  );
}

export function reviewWarningText(warnings: readonly string[]): string {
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
  const fields = fieldReviewWarnings(warnings);
  if (fields.length && fields.every((code) => ocrFieldWarnings.has(code))) {
    const date = fields.includes("ocr_date_confidence_unconfirmed");
    const amount = fields.includes("ocr_amount_confidence_unconfirmed");
    return `Confiança da leitura abaixo do limite. Confira ${date && amount ? "a data e o valor" : date ? "a data" : "o valor"} no PDF.`;
  }
  return "Confira a data, a descrição e o valor deste lançamento com o PDF antes de marcar como revisado.";
}

export const ocrFieldWarnings = new Set([
  "ocr_date_confidence_unconfirmed",
  "ocr_amount_confidence_unconfirmed",
]);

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
    else if (code === "ocr_amount_confidence_unconfirmed" || inferredAmounts.has(code))
      fields.add(amount >= 0 ? "credit" : "debit");
    else {
      fields.add("description");
      fields.add(amount >= 0 ? "credit" : "debit");
    }
  }
  return [...fields];
}

import type { Conversion, TransactionField } from "./workspace";
