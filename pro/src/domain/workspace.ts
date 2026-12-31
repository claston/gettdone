import { visibleRowWarnings } from "./review-warnings";
import type { WorkspaceEvent } from "./workspace-events";

export type ConversionStatus =
  "PROCESSING" | "READY" | "NEEDS_REVIEW" | "REVIEWED" | "EXPORTED" | "FAILED";

export type ReviewStatus = "PENDING" | "IN_REVIEW" | "REVIEWED";
export type TransactionFieldState = "ORIGINAL" | "SUSPECTED" | "EDITED";
export type TransactionFilter = "ALL" | "SUSPECTED" | "EDITED";
export type SaveStatus = "IDLE" | "DIRTY" | "SAVING" | "SAVED" | "ERROR";
export type TransactionField =
  "date" | "description" | "documentNumber" | "credit" | "debit" | "balance";

export interface PdfDocument {
  url: string;
  pageCount: number;
  fileName?: string;
}

export interface Transaction {
  documentNumber?: string | null;
  statementAccount?: {
    bankBranch: string;
    accountNumber: string;
    bankCode?: string;
    currency?: string;
    card?: boolean;
    accountType?: string;
    blockId?: string;
    periodStart?: string;
    ofxReview?: {
      netChange?: number | null;
      printed?: boolean;
      closing?: number | null;
      calculated?: number;
      difference?: number;
      outsideStart?: boolean;
      outsideEnd?: boolean;
      hasBalances?: boolean;
    };
  };
  balanceCheck?: BalanceCheck;
  warningTypes?: readonly string[];
  id: string;
  date: string;
  description: string;
  credit: number | null;
  debit: number | null;
  balance: number | null;
  sourcePage?: number | null;
  sourceLine?: number | null;
  sourceSequence?: number | null;
  sourceSubsequence?: number;
  sourceRegions?: readonly SourceRegion[];
  reviewRegions?: readonly SourceRegion[];
  isDeleted?: boolean;
  fieldStates: Record<
    Exclude<TransactionField, "documentNumber">,
    TransactionFieldState
  > &
    Partial<Record<"documentNumber", TransactionFieldState>>;
}

/** Unit coordinates on the original visible page, including intrinsic rotation/crop. */
export interface SourceRegion {
  readonly page: number;
  readonly left: number;
  readonly top: number;
  readonly width: number;
  readonly height: number;
}

export interface Conversion {
  statementScope?: string;
  ofxBalanceUnconfirmed?: boolean;
  excludedRows?: number;
  originalReviewGuidance?: Conversion["reviewGuidance"];
  reviewGuidance?: {
    category: "financial_discrepancy" | "validation_incomplete" | "information";
    title: string;
    message: string;
  } | null;
  canonical?: boolean;
  expiresAt?: string;
  statementBalanceCheck?: BalanceCheck;
  ocrBalanceMatches?: boolean;
  reviewWarnings?: readonly string[];
  id: string;
  batchId: string;
  fileName: string;
  bankName: string;
  bankCode?: string;
  period: string;
  status: ConversionStatus;
  errorCode?: string | null;
  ocrMode?: "standard" | "pro";
  errorMessage?: string;
  reviewStatus: ReviewStatus;
  transactionCount: number;
  suspectedCount: number;
  editedCount: number;
  pdf: PdfDocument | null;
  downloadUrl?: string;
  noActivity?: boolean;
  partialStatement?: boolean;
  financialDocument?: FinancialDocument | null;
  documentType?: string;
  documentTypeHistory?: Array<{
    before: string;
    after: string;
    changed_at: string;
  }>;
  transactions: Transaction[];
}

export interface BalanceCheck {
  referenceBalance: number;
  creditsTotal: number;
  debitsTotal: number;
  expectedBalance: number;
  reportedBalance: number;
  difference: number;
  movementsCount: number;
  order: "ascending" | "descending";
  referenceDate?: string;
  referencePage?: number;
  referenceLine?: number;
  netYield?: number;
}

export interface FinancialDocument {
  document_type: string;
  origin: string | null;
  notice: string;
  observations?: Array<{
    observation_type: string;
    dates: Record<string, string>;
    amounts: Record<string, string>;
    attributes: Record<string, unknown>;
    source_refs: Array<{ page: number; line: number }>;
  }>;
  events: Array<{
    event_id: string;
    event_type: string;
    status: string;
    reference: string | null;
    description: string;
    dates: Record<string, string>;
    amount: string;
    cash_effect: string | null;
    counterparty?: string | null;
    amounts?: Record<string, string>;
    attributes?: Record<string, unknown>;
    source_refs: Array<{ page: number; line: number }>;
  }>;
  validations: Array<{ code: string; status: string }>;
  export: {
    available_formats: string[];
    requires_destination_account: boolean;
    reason?: string;
  };
}

export interface QuotaSummary {
  used: number;
  limit: number;
  unit: "FILES";
}

export interface Batch {
  id: string;
  name: string;
  clientName: string;
  period: string;
  createdAt: string;
  conversions: Conversion[];
  quota: QuotaSummary;
}

export interface ExportResult {
  fileName: string;
  conversionCount: number;
}

export interface WorkspaceRepository {
  changeDocumentType?(
    conversionId: string,
    documentType: string,
  ): Promise<void>;
  lockSnapshot?(conversionId: string): void;
  prepareConflict?(
    conversionId: string,
  ): Promise<{ baseline: Transaction[]; latest: Transaction[] }>;
  acceptConflict?(conversionId: string): void;
  recordEvent?(event: WorkspaceEvent): void;
  loadDocument?(
    conversionId: string,
    signal?: AbortSignal,
    options?: { reload?: boolean },
  ): Promise<Blob>;
  getCachedBatch?(batchId: string): Batch | undefined;
  getBatch(batchId: string, signal?: AbortSignal): Promise<Batch>;
  saveTransactions(
    conversionId: string,
    transactions: Transaction[],
  ): Promise<Transaction[] | void>;
  markReviewed(
    conversionId: string,
    preparationContextVersion?: number,
  ): Promise<void>;
  retryConversion(conversionId: string): Promise<void>;
  exportBatch(batchId: string): Promise<ExportResult>;
}

export type TransactionDraft = Pick<
  Transaction,
  "date" | "description" | "documentNumber" | "credit" | "debit"
>;

export function sortTransactionsByDate(
  transactions: Transaction[],
): Transaction[] {
  const key = (date: string) => date.split("/").reverse().join("-");
  return [...transactions].sort((a, b) =>
    key(a.date).localeCompare(key(b.date)),
  );
}

export function orderTransactionsForReview(
  transactions: Transaction[],
): Transaction[] {
  if (
    !transactions.length ||
    transactions.some((row) => row.sourceSequence == null)
  )
    return sortTransactionsByDate(transactions);
  return [...transactions].sort(
    (a, b) =>
      a.sourceSequence! - b.sourceSequence! ||
      (a.sourceSubsequence ?? 0) - (b.sourceSubsequence ?? 0),
  );
}

export function sortConversionsForReview(
  conversions: Conversion[],
): Conversion[] {
  const rank: Record<ConversionStatus, number> = {
    NEEDS_REVIEW: 0,
    READY: 1,
    PROCESSING: 2,
    FAILED: 3,
    REVIEWED: 4,
    EXPORTED: 5,
  };

  return [...conversions].sort((a, b) => rank[a.status] - rank[b.status]);
}

export function nextPendingConversion(
  conversions: Conversion[],
  activeId: string,
): Conversion | undefined {
  return sortConversionsForReview(conversions).find(
    (item) =>
      item.id !== activeId &&
      (item.status === "NEEDS_REVIEW" || item.status === "READY"),
  );
}

export function transactionHasState(
  transaction: Transaction,
  state: TransactionFieldState,
): boolean {
  if (state === "SUSPECTED" && transaction.isDeleted) return false;
  if (state === "EDITED" && transaction.isDeleted) return true;
  return Object.values(transaction.fieldStates).includes(state);
}

export function hasFieldNotice(row: Transaction): boolean {
  return transactionHasState(row, "SUSPECTED") &&
    (!row.warningTypes?.length || visibleRowWarnings(row.warningTypes).length > 0);
}

export function filterTransactions(
  transactions: Transaction[],
  filter: TransactionFilter,
): Transaction[] {
  if (filter === "ALL") return transactions;
  if (filter === "SUSPECTED") return transactions.filter(hasFieldNotice);
  return transactions.filter((transaction) =>
    transactionHasState(transaction, filter),
  );
}

function isValidDate(value: string): boolean {
  const match = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(value);
  if (!match) return false;
  const [, day, month, year] = match.map(Number);
  const date = new Date(year, month - 1, day);
  return (
    date.getFullYear() === year &&
    date.getMonth() === month - 1 &&
    date.getDate() === day
  );
}

export function parseBrazilianCurrency(value: string): number | null {
  if (!value.trim()) return null;
  const match = /^(-?)(\d+|\d{1,3}(?:\.\d{3})+)(?:,(\d{1,2})0*)?$/.exec(
    value.trim(),
  );
  if (!match) return Number.NaN;
  const units = match[2].replace(/\./g, "").replace(/^0+(?=\d)/, "");
  const expected = units + "." + (match[3] || "").padEnd(2, "0");
  const parsed = Number(expected);
  if (!Number.isFinite(parsed) || parsed.toFixed(2) !== expected)
    return Number.NaN;
  return match[1] ? -parsed : parsed;
}

export function validateTransactionField(
  field: TransactionField,
  value: string,
): string | null {
  if (field === "documentNumber") {
    return value.length <= 1024
      ? null
      : "O documento deve ter até 1024 caracteres.";
  }
  if (field === "date") {
    return isValidDate(value)
      ? null
      : "Informe uma data válida no formato DD/MM/AAAA.";
  }
  if (field === "description") {
    return value.trim().length >= 2 ? null : "Informe uma descrição.";
  }
  const parsed = parseBrazilianCurrency(value);
  return Number.isNaN(parsed) ? "Informe um valor monetário válido." : null;
}

export function formatCurrency(value: number | null): string {
  if (value === null) return "";
  return value.toLocaleString("pt-BR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function countSuspected(transactions: Transaction[]): number {
  return transactions.filter((item) => transactionHasState(item, "SUSPECTED"))
    .length;
}

export function countEdited(transactions: Transaction[]): number {
  return transactions.filter((item) => transactionHasState(item, "EDITED"))
    .length;
}
