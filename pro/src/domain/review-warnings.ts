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

// Presentation order only. Free ships independently, with parity tests for field guidance.
const fieldGuidance = new Map([
  [
    "balance_consistency_failed",
    "Saldo não confere. Confira o valor deste lançamento e os saldos de referência no PDF. Não ajuste um valor só para fechar a diferença.",
  ],
  [
    "position_interval_mismatch",
    "A variação dos saldos não confere com os lançamentos deste intervalo. Compare os valores e os saldos das linhas marcadas no PDF. Não ajuste um valor só para fechar a diferença.",
  ],
  [
    "ocr_direction_from_printed_shape",
    "A leitura do sinal usou o formato dos caracteres. Confira se é entrada ou saída no PDF. Se estiver correto, mantenha o sinal.",
  ],
  [
    "ocr_position_from_printed_shape",
    "A leitura do saldo usou o formato dos caracteres. Compare o saldo com o PDF. Se estiver correto, mantenha o valor.",
  ],
  [
    "ocr_decimal_separator_recovered",
    "A leitura automática recuperou o separador decimal. Compare os centavos com o PDF. Se estiverem corretos, mantenha o valor.",
  ],
  [
    "ocr_merged_direction_separated",
    "A leitura automática separou o sinal do lançamento e o saldo. Compare ambos com o PDF. Se estiverem corretos, mantenha os dados.",
  ],
  [
    "amount_sign_from_explicit_pix_label",
    "Confira a indicação de entrada ou saída e o sinal do saldo, quando houver, no extrato. Mantenha os dados corretos.",
  ],
  [
    "printed_totals_differ_from_extracted_movements",
    "Os totais impressos de créditos e débitos diferem da soma dos movimentos extraídos. Os lançamentos foram preservados; confira o período e os totais no documento original.",
  ],
  [
    "native_amount_overlap",
    "Há texto sobre o valor no PDF. Compare o valor, os centavos e o histórico com o original antes de exportar.",
  ],
  [
    "posting_outside_period",
    "A data impressa está fora do período indicado. Compare a data deste lançamento com o período do extrato antes de exportar.",
  ],
  [
    "daily_position_date_unconfirmed",
    "Não foi possível confirmar a data do saldo diário. Compare a data e a posição da conta no PDF.",
  ],
  [
    "amount_sign_from_explicit_payment_label",
    "A indicação de débito não foi lida. O lançamento foi tratado como saída pelo histórico de pagamento e pela conferência do saldo impresso. Confira a indicação no PDF antes de exportar.",
  ],
  [
    "date_year_from_statement_period",
    "O ano cortado na coluna de data foi completado com o único ano compatível com o período impresso e os dígitos visíveis. Confira a data no documento original.",
  ],
  [
    "native_amount_recovered_from_balances",
    "Os centavos cortados no PDF foram recuperados pela diferença entre dois saldos impressos, preservando todos os dígitos visíveis. Confira o valor no documento original.",
  ],
  [
    "scheduled_transactions_excluded",
    "Os movimentos agendados foram separados dos lançamentos já efetivados e não entraram no arquivo exportado.",
  ],
  [
    "pending_deposits_excluded",
    "Os depósitos identificados como bloqueados ou pendentes não entraram como dinheiro disponível na conta. Confira a liberação no banco.",
  ],
  [
    "ocr_duplicate_sign_normalized",
    "A leitura repetiu o sinal de um valor. O sinal duplicado foi normalizado e conferido pelos dois saldos impressos da operação.",
  ],
  [
    "ocr_sign_stroke_overlap_confirmed",
    "A leitura recuperou um caractere junto ao sinal do valor, confirmado pelo saldo impresso da linha. Confira o valor e o sinal no PDF original antes de exportar.",
  ],
  [
    "ocr_trailing_mark_confirmed",
    "A leitura encontrou uma marca após o valor. O número e o sinal foram preservados e conferidos pelo saldo da linha. Confira o lançamento no PDF original.",
  ],
  [
    "amount_inferred_from_balances",
    "Na leitura original, estimamos o valor pela diferença entre os saldos. Confira o valor e o sinal no PDF antes de exportar.",
  ],
  [
    "amount_sign_from_printed_balances",
    "Na leitura original, estimamos o sinal pela diferença entre os saldos impressos. Confira no PDF se é uma entrada ou saída.",
  ],
  [
    "opening_balance_ambiguous",
    "Não foi possível confirmar o saldo inicial. Confira o saldo e o período no PDF antes de exportar.",
  ],
  [
    "combined_cash_investment_balance_not_comparable",
    "Os controles incluem conta corrente e aplicações automáticas. Eles não validam isoladamente o saldo da conta corrente; eventuais diferenças podem incluir rendimentos.",
  ],
  [
    "shared_operation_reference",
    "Há movimentos com a mesma referência de operação. Isso não comprova duplicidade. Os lançamentos foram preservados como aparecem no PDF. Não exclua movimentos apenas pela referência.",
  ],
  [
    "ocr_date_year_completed",
    "A leitura cortou o último dígito de um ano. A data foi completada com o único ano informado nas demais datas do extrato. Confira a data no documento original.",
  ],
  [
    "invoice_due_date_used_for_undated_fee",
    "Esta anuidade não tem data impressa. Foi usada a data de vencimento da fatura. Confira ou ajuste a data antes de exportar.",
  ],
  [
    "partial_statement_unpaired_credit",
    "A tarifa associada ao primeiro crédito está fora deste trecho. O valor bruto foi preservado; a conferência dos saldos começa no próximo par completo de tarifa e crédito.",
  ],
  [
    "ocr_numeric_separator_normalized",
    "A leitura trocou ou omitiu um separador numérico. A escrita foi normalizada e conferida pelos saldos das linhas vizinhas, sem alterar os dígitos.",
  ],
  [
    "ocr_direction_normalized",
    "A leitura trocou um caractere na coluna Entrada/Saída. O tipo foi normalizado pela coluna e conferido pelos saldos.",
  ],
  [
    "ocr_amount_recovered_from_balances",
    "O valor ilegível da tarifa foi recuperado pela conferência dos saldos e movimentos vizinhos. Confira no documento original antes de exportar.",
  ],
  [
    "ocr_amount_recovered_from_summary",
    "O valor foi recuperado pela conferência independente do resumo mensal e do saldo diário. Confira no documento original antes de exportar.",
  ],
  [
    "ocr_balance_recovered_from_context",
    "Um dígito ilegível do saldo foi recuperado pela conferência dos saldos e movimentos vizinhos. Confira no documento original antes de exportar.",
  ],
  [
    "accounts_payable_pending",
    "Conta em aberto: valor total com data de vencimento, ainda sem pagamento confirmado.",
  ],
  [
    "accounts_payable_partial",
    "Conta parcialmente paga: valor total com data de vencimento; o valor em aberto está no histórico.",
  ],
  [
    "ocr_balance_sign_validated_from_ledger",
    "Estimamos o sinal do saldo a partir dos lançamentos. Confira o sinal no PDF.",
  ],
  [
    "balance_indicator_from_independent_controls",
    "Estimamos o sinal do saldo a partir dos lançamentos. Confira o sinal no PDF.",
  ],
  [
    "ocr_date_confidence_unconfirmed",
    "Confira a data no PDF. A leitura automática pode ter confundido números. Compare o dia, o mês e o ano. Se estiver correta, mantenha a data.",
  ],
  [
    "ocr_amount_confidence_unconfirmed",
    "Confira o valor no PDF. A leitura automática pode ter confundido dígitos ou o sinal. Compare os centavos e veja se é entrada ou saída. Se estiver correto, mantenha o valor.",
  ],
  [
    "ocr_description_confidence_unconfirmed",
    "Confira o histórico no PDF. A leitura automática pode ter confundido letras ou números da descrição. Se estiver correto, mantenha o histórico como está.",
  ],
  [
    "ocr_reference_confidence_unconfirmed",
    "Confira o número do documento no PDF. A leitura automática pode ter confundido caracteres da referência. Se estiver correto, mantenha o número como está.",
  ],
]);

export function reviewWarningText(warnings: readonly string[]): string {
  const pending = new Set(fieldReviewWarnings(warnings));
  const messages = new Set<string>();
  for (const [code, message] of fieldGuidance) {
    if (pending.delete(code)) messages.add(message);
  }
  if (pending.size || !messages.size)
    messages.add(
      "Confira a data, a descrição e o valor deste lançamento com o PDF antes de marcar como revisado.",
    );
  return [...messages].join(" ");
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

// Some readers carry a document notice on the first transaction. Preserve
// reviewFields and the status contract, but do not attribute it to that row.
export const statementNotices = new Set([
  "scheduled_transactions_excluded",
  "pending_deposits_excluded",
  "opening_balance_ambiguous",
  "printed_totals_differ_from_extracted_movements",
  "combined_cash_investment_balance_not_comparable",
]);

export function visibleRowWarnings(codes: readonly string[]) {
  return fieldReviewWarnings(codes).filter(
    (code) => !statementNotices.has(code),
  );
}

const historyWarning = "ocr_description_confidence_unconfirmed";
const textWarnings = new Set([historyWarning, "ocr_reference_confidence_unconfirmed"]);

export function onlyTextUncertain(codes: readonly string[]) {
  return codes.length > 0 && codes.every((code) => textWarnings.has(code));
}

export function onlyHistoryUncertain(row: Transaction) {
  if (row.isDeleted || row.fieldStates.description !== "SUSPECTED") return false;
  const warnings = visibleRowWarnings(row.warningTypes ?? []);
  return warnings.length > 0 && warnings.every((code) => code === historyWarning);
}

// Replace only the exact generic hint. A suffix can carry account guidance.
export function genericTextGuidance(guidance: Conversion["reviewGuidance"]) {
  return guidance?.category === "validation_incomplete" &&
    guidance.title === "Confira os textos marcados" &&
    guidance.message === "A leitura de alguns históricos ou números de documento ficou incerta. Compare os campos marcados com o extrato antes de exportar.";
}

export function historyReview(conversion: Pick<Conversion,
  "transactions" | "reviewWarnings" | "reviewGuidance" | "originalReviewGuidance" |
  "statementBalanceCheck" | "excludedRows" | "partialStatement"
>) {
  const active = conversion.transactions.filter((row) => !row.isDeleted);
  const count = active.filter(onlyHistoryUncertain).length;
  const onlyText = active.some((row) => onlyTextUncertain(row.warningTypes ?? [])) &&
    !conversion.excludedRows && !conversion.partialStatement &&
    !conversion.statementBalanceCheck && !conversion.originalReviewGuidance &&
    (!conversion.reviewGuidance || genericTextGuidance(conversion.reviewGuidance)) &&
    !conversion.reviewWarnings?.some((code) => !textWarnings.has(code)) &&
    active.every((row) => !row.statementAccount?.ofxReview &&
      !row.warningTypes?.some((code) => !textWarnings.has(code)) &&
      !row.balanceCheck &&
      Object.entries(row.fieldStates).every(([field, state]) =>
        state !== "SUSPECTED" || field === "description" || field === "documentNumber"));
  const onlyHistory = count > 0 && onlyText &&
    !conversion.reviewWarnings?.some((code) => code !== historyWarning) &&
    active.every((row) => !row.warningTypes?.length || onlyHistoryUncertain(row));
  return { count, total: active.length, onlyText, onlyHistory };
}

// These labels describe the existing evidence. They never mark an item reviewed.
const reviewLabels = new Map([
  ["ocr_decimal_separator_recovered", "Centavos a conferir"],
  ["ocr_merged_direction_separated", "Sinal e saldo a conferir"],
  ["amount_sign_from_explicit_pix_label", "Entrada ou saída a conferir"],
  ["ocr_direction_from_printed_shape", "Sinal a conferir"],
  ["ocr_position_from_printed_shape", "Saldo a conferir"],
  ["balance_consistency_failed", "Saldo não confere"],
  ["position_interval_mismatch", "Saldos do intervalo não conferem"],
  ["posting_outside_period", "Data fora do período"],
  ["daily_position_date_unconfirmed", "Data do saldo diário a conferir"],
  ["native_amount_overlap", "Texto sobre o valor no PDF"],
  ["amount_sign_from_explicit_payment_label", "Saída pelo histórico de pagamento · confira o sinal"],
  ["date_year_from_statement_period", "Ano completado pelo período"],
  ["native_amount_recovered_from_balances", "Centavos recuperados pelos saldos"],
  ["ocr_duplicate_sign_normalized", "Sinal repetido na leitura e corrigido"],
  ["ocr_sign_stroke_overlap_confirmed", "Caractere junto ao sinal · confira o valor"],
  ["ocr_trailing_mark_confirmed", "Marca após o valor · confira o sinal"],
  ["amount_inferred_from_balances", "Valor estimado pelos saldos"],
  ["amount_sign_from_printed_balances", "Sinal estimado pelos saldos"],
  ["shared_operation_reference", "Referência repetida não comprova duplicidade"],
  ["ocr_date_year_completed", "Ano completado pelas demais datas"],
  ["invoice_due_date_used_for_undated_fee", "Vencimento usado como data da anuidade"],
  ["partial_statement_unpaired_credit", "Tarifa fora do trecho · crédito bruto preservado"],
  ["ocr_numeric_separator_normalized", "Separador numérico corrigido na leitura"],
  ["ocr_direction_normalized", "Entrada ou saída corrigida na leitura"],
  ["ocr_amount_recovered_from_balances", "Valor da tarifa recuperado pelos saldos"],
  ["ocr_amount_recovered_from_summary", "Valor recuperado pelo resumo e pelo saldo diário"],
  ["ocr_balance_recovered_from_context", "Saldo recuperado pelos movimentos e saldos vizinhos"],
  ["accounts_payable_pending", "Conta em aberto · pagamento não confirmado"],
  ["accounts_payable_partial", "Conta parcialmente paga · valor em aberto no histórico"],
  ["ocr_balance_sign_validated_from_ledger", "Sinal do saldo estimado pelos lançamentos"],
  ["balance_indicator_from_independent_controls", "Sinal do saldo estimado pelos lançamentos"],
  ["ocr_date_confidence_unconfirmed", "Data a conferir"],
  ["ocr_amount_confidence_unconfirmed", "Valor e sinal a conferir"],
  ["ocr_description_confidence_unconfirmed", "Histórico a conferir"],
  ["ocr_reference_confidence_unconfirmed", "Documento a conferir"],
]);

export function reviewLabel(code: string) {
  return reviewLabels.get(code) ?? "Lançamento a conferir";
}

export function hasBalanceMismatch(codes: readonly string[]) {
  return codes.includes("balance_consistency_failed") ||
    codes.includes("position_interval_mismatch");
}

export function fieldMarker(codes: readonly string[]) {
  if (hasBalanceMismatch(codes)) return "≠";
  if (codes.length && codes.every((code) => [
    "shared_operation_reference", "ocr_duplicate_sign_normalized",
    "ocr_direction_normalized", "ocr_numeric_separator_normalized",
  ].includes(code))) return "i";
  return "?";
}

// Refine the visible target without changing suspected counts or review status.
export function warningTargets(
  row: Transaction,
  field: TransactionField,
): string[] {
  const amount = row.credit != null ? "credit" : "debit";
  return visibleRowWarnings(row.warningTypes ?? []).filter((code) => {
    switch (code) {
      case "amount_sign_from_explicit_pix_label":
        return false;
      case "ocr_merged_direction_separated":
        return field === amount || field === "balance";
      case "ocr_decimal_separator_recovered":
        return field === amount;
      case "shared_operation_reference":
        return field === "documentNumber";
      case "position_interval_mismatch":
      case "ocr_position_from_printed_shape":
        return field === "balance";
      case "daily_position_date_unconfirmed":
        return field === "balance" || field === "date";
      case "posting_outside_period":
      case "ocr_date_year_completed":
      case "date_year_from_statement_period":
      case "invoice_due_date_used_for_undated_fee":
        return field === "date";
      case "native_amount_overlap":
        return field === amount || field === "description";
      case "ocr_amount_recovered_from_summary":
      case "ocr_direction_from_printed_shape":
      case "ocr_numeric_separator_normalized":
      case "ocr_duplicate_sign_normalized":
      case "ocr_direction_normalized":
      case "ocr_sign_stroke_overlap_confirmed":
      case "ocr_trailing_mark_confirmed":
      case "amount_sign_from_explicit_payment_label":
        return field === amount;
      default:
        return fieldGuidance.has(code) && reviewFields([code], row.credit ?? -(row.debit ?? 0)).includes(
          field,
        );
    }
  });
}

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
