import { validSourceRegions } from "@/domain/source-regions";
import { isFiscalInvoiceFailure } from "@/domain/conversion-failure";
import {
  documentReviewWarnings,
  reviewFields,
  requiresDocumentReview,
} from "@/domain/review-warnings";
import { workspaceEvents } from "@/domain/workspace-events";
import type {
  Batch,
  BalanceCheck,
  Conversion,
  ConversionStatus,
  ExportResult,
  FinancialDocument,
  Transaction,
  WorkspaceRepository,
} from "@/domain/workspace";
import {
  orderTransactionsForReview,
  countEdited,
  countSuspected,
} from "@/domain/workspace";
import { createProApiClient } from "./pro-api-client";
import { proSessionCacheVersion } from "./pro-session-cache";

interface HttpWorkspaceRepositoryOptions {
  apiUrl: string;
  fetcher?: typeof fetch;
  clientId?: string;
}

interface ApiTransaction {
  edited_fields?: string[];
  document_number?: string | null;
  statement_account?: {
    ofx_native?: boolean;
    ofx_kind?: string;
    account_type?: string;
    block_id?: string;
    bank_code?: string;
    fid?: string;
    currency?: string;
    period_start?: string;
    closing_balance?: number | null;
    account_review?: {
      net_change?: number | null;
      outside_start?: boolean;
      outside_end?: boolean;
      calculated_closing_balance?: number;
      difference?: number;
    };
    ofx_review?: {
      net_change?: number | null;
      outside_start?: boolean;
      outside_end?: boolean;
    };
    ledger_asof?: string;
    available_balance?: unknown;
    bank_branch?: unknown;
    account_number?: unknown;
  } | null;
  balance_check?: unknown;
  transaction_id?: string | null;
  source_sequence?: number | null;
  source_subsequence?: number;
  source_page?: number | null;
  source_line?: number | null;
  source_regions?: unknown;
  review_regions?: unknown;
  date?: string;
  description?: string;
  amount?: number;
  running_balance?: number | null;
  warning_types?: string[];
  is_deleted?: boolean;
}

const publicFailureCodes = new Set([
  "InvalidFileContentError",
  "MonetaryPrecisionError",
  "ConflictingPostingError",
  "PdfFinancialValidationError",
  "OcrFinancialAmbiguityError",
  "UnsupportedDocumentContentError",
  "CrossPageTransactionSplitError",
  "fiscal_invoice",
  "ConversionProAccessError",
  "ConversionProQuotaError",
  "invalid_pdf_content",
  "insufficient_text",
  "pages_limit_exceeded",
  "quota_exceeded",
  "password_protected_pdf",
  "file_too_large",
  "unsupported_document_type",
  "unsupported_type",
  "cross_page_transaction_split",
  "ocr_service_unavailable",
]);

function publicFailureMessage(job: ApiJob): string | undefined {
  if (!publicFailureCodes.has(job.error_code ?? "")) return undefined;
  if (job.error_message?.startsWith("PDF text was extracted"))
    return "O texto foi lido, mas não foi possível associar datas e valores aos lançamentos. Confira o PDF original.";
  return job.error_message?.trim().slice(0, 500) || undefined;
}

export interface ApiAnalysis {
  closing_balance?: number | null;
  document_parts?: {
    terminal_comparison?: string;
    scope_notice?: string;
    reason?: string;
    document_type?: string;
    role?: string;
    included_in_statement?: boolean;
    period?: { start_date: string; end_date: string };
  }[];
  document_type?: string;
  document_type_history?: Conversion["documentTypeHistory"];
  review_guidance?: Conversion["reviewGuidance"];
  authority?: string;
  version?: number;
  movement_ids?: Record<string, string>;
  movement_versions?: Record<string, number>;
  statement_balance_check?: unknown;
  financial_document?: FinancialDocument | null;
  file_type?: string;
  bank_name?: string | null;
  bank_code?: string | null;
  transactions_total?: number;
  updated_at?: string | null;
  pdf_processing_metrics?: {
    page_count?: number;
    statement_no_activity?: number;
    ocr_unresolved_rows?: number;
    partial_statement?: number;
    ocr_balance_arithmetic_matches?: number;
    balance_bounds_unavailable?: number;
    balance_validation_status?: string;
    financial_controls_validated?: number;
    printed_opening_balance?: number | null;
    printed_closing_balance?: number | null;
    printed_net_yield?: number | null;
    first_failed_control_date?: string | null;
    first_failed_control_page?: number | null;
  } | null;
  preview_transactions?: ApiTransaction[];
  reviewed_at?: string | null;
}

/** Shared presentation mapping; document products do not need a batch workspace. */
export function mapDocumentReview(
  analysis: ApiAnalysis,
  source: {
    job_id: string;
    batch_id: string;
    filename: string;
    analysis_id: string;
  },
): Conversion {
  return mapConversion({
    apiUrl: "",
    batchId: source.batch_id,
    contexts: new Map(),
    job: {
      ...source,
      status: "completed",
      reviewed_at: analysis.reviewed_at,
      result: { analysis },
    },
  });
}

interface ApiJob {
  source_batch_id?: string;
  expires_at?: string;
  job_id: string;
  filename: string;
  status: string;
  error_code?: string | null;
  error_message?: string | null;
  ocr_mode?: string;
  analysis_id?: string | null;
  reviewed_at?: string | null;
  result?: {
    processing_id?: string;
    quota_limit?: number;
    quota_remaining?: number;
    reviewed_at?: string | null;
    analysis?: ApiAnalysis;
  } | null;
}

interface ApiBatch {
  client_name?: string;
  next_cursor?: string | null;
  batch_id: string;
  status: string;
  created_at?: string | null;
  jobs: ApiJob[];
}

interface ConversionContext {
  dirty?: boolean;
  pendingReview?: string;
  version?: number;
  movementIds?: Record<string, string>;
  movementVersions?: Record<string, number>;
  conflicted?: boolean;
  recovery?: ConversionContext;
  expiresAt?: string;
  batchId: string;
  analysisId: string | null;
  updatedAt: string | null;
  rowIds: Map<string, string>;
  rowCount: number;
  persistedTransactions: Transaction[];
  savedTransactions?: Transaction[];
  pendingSave?: PendingSave;
}

interface PendingSave {
  body: string;
  operationId: string;
  transactions: Transaction[];
  serverOrder: Array<string | null>;
}

class ApiRequestError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

const originalFieldStates = (): Transaction["fieldStates"] => ({
  date: "ORIGINAL",
  description: "ORIGINAL",
  documentNumber: "ORIGINAL",
  credit: "ORIGINAL",
  debit: "ORIGINAL",
  balance: "ORIGINAL",
});

export function createHttpWorkspaceRepository(
  options: HttpWorkspaceRepositoryOptions,
): WorkspaceRepository {
  const apiUrl = options.apiUrl.replace(/\/+$/, "");
  const fetcher = options.fetcher ?? fetch;
  const apiClient = createProApiClient({ apiUrl, fetcher });
  const contexts = new Map<string, ConversionContext>();
  const documents = new Map<string, Blob>();
  const batches = new Map<string, Batch>();
  const validators = new Map<string, string>();
  let cacheVersion = proSessionCacheVersion();

  const synchronizeSession = () => {
    if (cacheVersion === proSessionCacheVersion()) return;
    contexts.clear();
    documents.clear();
    batches.clear();
    validators.clear();
    cacheVersion = proSessionCacheVersion();
  };
  const updateCachedConversion = (
    id: string,
    update: (conversion: Conversion) => Conversion,
  ) => {
    for (const [batchId, batch] of batches)
      batches.set(batchId, {
        ...batch,
        conversions: batch.conversions.map((item) =>
          item.id === id ? update(item) : item,
        ),
      });
  };
  const cacheDocument = (id: string, blob: Blob) => {
    if (blob.size > 64 * 1024 * 1024) return;
    documents.delete(id);
    documents.set(id, blob);
    while (
      documents.size > 12 ||
      [...documents.values()].reduce((total, item) => total + item.size, 0) >
        64 * 1024 * 1024
    )
      documents.delete(documents.keys().next().value!);
  };

  const request = async (
    path: string,
    init: RequestInit = {},
    allowNotModified = false,
  ) => {
    const response = await apiClient.request(path, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
    });
    if (!response.ok && !(allowNotModified && response.status === 304)) {
      let message = `Falha na API (${response.status}).`;
      try {
        const payload = (await response.json()) as { detail?: unknown };
        if (typeof payload.detail === "string") message = payload.detail;
      } catch {
        // Keep the safe status-based message when the response is not JSON.
      }
      if (response.status === 409 && path.startsWith("/api/pro/convert-edits/"))
        message =
          "Este documento foi alterado em outra sessão. Suas edições continuam na tela; confira a outra sessão antes de recarregar.";
      throw new ApiRequestError(message, response.status);
    }
    return response;
  };

  const finishSave = async (context: ConversionContext) => {
    const pending = context.pendingSave!;
    const path = `/api/pro/convert-edits/${encodeURIComponent(context.analysisId!)}`;
    let response: Response;
    try {
      response = await request(path, { method: "POST", body: pending.body });
    } catch (error) {
      if (error instanceof ApiRequestError && error.status < 500) {
        if (error.status === 409 && context.version) context.conflicted = true;
        context.pendingSave = undefined;
        throw error;
      }
      // A lost response does not tell us whether the write committed. Keep the
      // identical operation until confirmed, even if the user keeps editing.
      try {
        response = await request(`${path}/operations/${pending.operationId}`);
      } catch {
        throw error;
      }
    }
    const result = (await response.json()) as {
      statement_balance_check?: unknown;
      version?: number;
      movement_ids?: Record<string, string>;
      movement_versions?: Record<string, number>;
      operation_id?: string | null;
      updated_at?: string | null;
      preview_transactions?: ApiTransaction[];
    };
    if (result.operation_id && result.operation_id !== pending.operationId)
      throw new Error(
        "A confirmação da gravação não corresponde à alteração enviada.",
      );
    const { transactions, serverOrder } = pending;
    const originalById = new Map(
      context.persistedTransactions.map((row) => [row.id, row]),
    );
    const documentRows = transactions.filter(
      (row) =>
        (row.documentNumber ?? null) !==
        (originalById.get(row.id)?.documentNumber ?? null),
    );
    if (
      documentRows.some((row) => {
        const server =
          result.preview_transactions?.[serverOrder.indexOf(row.id)];
        return (
          !server ||
          !Object.hasOwn(server, "document_number") ||
          (server.document_number ?? null) !== (row.documentNumber ?? null)
        );
      })
    )
      throw new Error(
        "Não foi possível confirmar o documento. Sua edição continua pendente; tente salvar novamente.",
      );
    const manualRows = transactions.filter(
      (row) =>
        (row.reviewRegions?.length ?? 0) > 0 ||
        JSON.stringify(row.reviewRegions ?? []) !==
          JSON.stringify(originalById.get(row.id)?.reviewRegions ?? []),
    );
    if (
      manualRows.some((row) => {
        const server =
          result.preview_transactions?.[serverOrder.indexOf(row.id)];
        return (
          !Array.isArray(server?.review_regions) ||
          JSON.stringify(validSourceRegions(server.review_regions)) !==
            JSON.stringify(row.reviewRegions ?? [])
        );
      })
    )
      throw new Error(
        "Não foi possível confirmar as marcações. Verifique se a API está atualizada e tente salvar novamente.",
      );
    const currentIds = new Set(transactions.map((row) => row.id));
    context.updatedAt = result.updated_at ?? context.updatedAt;
    if (context.version) {
      if (!result.version || !result.movement_ids || !result.movement_versions)
        throw new Error("Não foi possível confirmar a versão salva.");
      context.version = result.version;
      context.movementIds = result.movement_ids;
      context.movementVersions = result.movement_versions;
    }
    if (result.preview_transactions?.length === serverOrder.length) {
      const rows = result.preview_transactions;
      context.rowIds = new Map(
        serverOrder.flatMap((id, index) =>
          id && currentIds.has(id) ? [[id, `row_${index + 1}`] as const] : [],
        ),
      );
      context.rowCount = rows.length;
      context.savedTransactions = transactions.map((transaction) => ({
        ...transaction,
        documentNumber:
          rows[serverOrder.indexOf(transaction.id)].document_number ??
          transaction.documentNumber ??
          null,
        statementAccount:
          mapStatementAccount(rows[serverOrder.indexOf(transaction.id)]) ??
          transaction.statementAccount,
        isDeleted: Boolean(
          rows[serverOrder.indexOf(transaction.id)].is_deleted,
        ),
        sourceSequence:
          rows[serverOrder.indexOf(transaction.id)].source_sequence ?? null,
        sourceSubsequence:
          rows[serverOrder.indexOf(transaction.id)].source_subsequence ?? 0,
        balance: optionalBalance(
          rows[serverOrder.indexOf(transaction.id)].running_balance,
        ),
        balanceCheck: mapBalanceCheck(
          rows[serverOrder.indexOf(transaction.id)].balance_check,
        ),
        warningTypes: transactionWarnings(
          rows[serverOrder.indexOf(transaction.id)],
          transaction.warningTypes,
        ),
      }));
    } else {
      context.savedTransactions = transactions;
    }
    context.persistedTransactions = context.savedTransactions;
    context.pendingSave = undefined;
    context.dirty = false;
    updateCachedConversion(
      [...contexts].find(([, value]) => value === context)?.[0] ?? "",
      (item) => {
        const statementBalanceCheck =
          "statement_balance_check" in result
            ? mapBalanceCheck(result.statement_balance_check)
            : item.statementBalanceCheck;
        const reviewGuidance =
          item.statementBalanceCheck &&
          !statementBalanceCheck &&
          item.reviewGuidance?.category === "financial_discrepancy"
            ? undefined
            : item.reviewGuidance;
        const reviewed = {
          ...item,
          statementBalanceCheck,
          originalReviewGuidance: item.originalReviewGuidance ?? item.reviewGuidance,
          reviewGuidance,
          transactions: context.savedTransactions!,
        };
        return {
          ...reviewed,
          downloadUrl:
            context.version && item.downloadUrl
              ? item.downloadUrl.replace(
                  /&expected_version=\d+/,
                  `&expected_version=${context.version}`,
                )
              : item.downloadUrl,
          transactionCount: context.savedTransactions!.filter(
            (row) => !row.isDeleted,
          ).length,
          suspectedCount: countSuspected(context.savedTransactions!),
          editedCount: countEdited(context.savedTransactions!),
          reviewStatus: "IN_REVIEW",
          status:
            countSuspected(context.savedTransactions!) ||
            requiresDocumentReview(reviewed)
              ? "NEEDS_REVIEW"
              : "READY",
        };
      },
    );
  };

  const getBatch = async (
    batchId: string,
    signal?: AbortSignal,
  ): Promise<Batch> => {
    if (signal?.aborted) throw new DOMException("Aborted", "AbortError");
    synchronizeSession();
    const version = cacheVersion;
    const readPath = options.clientId
      ? `/api/pro/receipts/clients/${encodeURIComponent(options.clientId)}/workspace`
      : `/api/pro/conversion-batches/${encodeURIComponent(batchId)}`;
    const cachedBatch = batches.get(batchId);
    const validator = cachedBatch ? validators.get(batchId) : undefined;
    const response = await request(
      readPath,
      {
        signal,
        cache: "no-store",
        headers: validator ? { "If-None-Match": validator } : {},
      },
      Boolean(validator),
    );
    if (signal?.aborted || version !== proSessionCacheVersion())
      throw new DOMException("Session changed", "AbortError");
    if (response.status === 304) return batches.get(batchId) ?? cachedBatch!;
    const payload = (await response.json()) as ApiBatch;
    while (options.clientId && payload.next_cursor != null) {
      const next = await request(
        `${readPath}?cursor=${encodeURIComponent(payload.next_cursor)}`,
        {
          signal,
        },
      );
      const page = (await next.json()) as ApiBatch;
      payload.jobs.push(...page.jobs);
      payload.next_cursor = page.next_cursor;
    }
    if (signal?.aborted || version !== proSessionCacheVersion())
      throw new DOMException("Session changed", "AbortError");
    const conversions = payload.jobs
      .filter(
        (job) => !job.expires_at || Date.parse(job.expires_at) > Date.now(),
      )
      .map((job) =>
        mapConversion({
          apiUrl,
          batchId: job.source_batch_id ?? payload.batch_id,
          job,
          contexts,
        }),
      );
    const limits = payload.jobs
      .map((job) => job.result?.quota_limit)
      .filter((value): value is number => typeof value === "number");
    const remaining = payload.jobs
      .map((job) => job.result?.quota_remaining)
      .filter((value): value is number => typeof value === "number");
    const limit = limits.at(0) ?? Math.max(conversions.length, 1);
    const quotaRemaining = remaining.length
      ? Math.min(...remaining)
      : Math.max(0, limit - conversions.length);
    const period = resolveBatchPeriod(conversions);
    const batch: Batch = {
      id: payload.batch_id,
      name: options.clientId ? "Extratos do cliente" : `Lote ${period}`,
      clientName: payload.client_name ?? "Workspace OFX Simples PRO",
      period,
      createdAt: payload.created_at ?? new Date().toISOString(),
      quota: {
        used: Math.max(0, limit - quotaRemaining),
        limit,
        unit: "FILES",
      },
      conversions,
    };
    batches.delete(batchId);
    batches.set(batchId, batch);
    const etag = response.headers.get("ETag");
    // A protected draft can retain an older editing version. Do not validate
    // that snapshot as current: reverting the draft must still adopt remote rows.
    const adopted = payload.jobs.every(
      (job) =>
        !job.result?.analysis?.version ||
        contexts.get(job.job_id)?.version === job.result.analysis.version,
    );
    if (etag && adopted) validators.set(batchId, etag);
    else validators.delete(batchId);
    while (batches.size > 3) {
      const oldest = batches.keys().next().value!;
      batches.delete(oldest);
      validators.delete(oldest);
    }
    return batch;
  };

  return {
    getBatch,
    getCachedBatch(batchId) {
      synchronizeSession();
      const batch = batches.get(batchId);
      if (!batch) return undefined;
      const conversions = batch.conversions.filter(
        (row) => !row.expiresAt || Date.parse(row.expiresAt) > Date.now(),
      );
      return conversions.length === batch.conversions.length
        ? batch
        : { ...batch, conversions };
    },
    recordEvent(event) {
      if (!workspaceEvents.includes(event)) return;
      void request("/telemetry/events", {
        method: "POST",
        body: JSON.stringify({ event_type: event, page_path: "/review" }),
      }).catch(() => {});
    },

    async loadDocument(conversionId, signal, options) {
      synchronizeSession();
      if (signal?.aborted) throw new DOMException("Aborted", "AbortError");
      const context = requireContext(contexts, conversionId);
      if (options?.reload) documents.delete(conversionId);
      const cached = documents.get(conversionId);
      if (cached) {
        documents.delete(conversionId);
        documents.set(conversionId, cached);
        return cached;
      }
      const version = cacheVersion;
      const response = await request(
        `/api/pro/conversion-batches/${encodeURIComponent(context.batchId)}/jobs/${encodeURIComponent(conversionId)}/document`,
        { signal, headers: { Accept: "application/pdf" } },
      );
      const blob = await response.blob();
      if (signal?.aborted || version !== proSessionCacheVersion())
        throw new DOMException("Aborted", "AbortError");
      cacheDocument(conversionId, blob);
      return blob;
    },

    lockSnapshot(conversionId: string) {
      requireContext(contexts, conversionId).dirty = true;
    },

    async prepareConflict(conversionId: string) {
      const context = requireContext(contexts, conversionId);
      if (!context.version)
        throw new Error("Reabra o documento para recuperar a revisão legada.");
      // Keep the old CAS token and draft active until the user accepts comparison.
      // The client workspace is paginated; the saved source batch addresses
      // this document directly regardless of its position in that workspace.
      const path = `/api/pro/conversion-batches/${encodeURIComponent(context.batchId)}`;
      const response = await request(path);
      const payload = (await response.json()) as ApiBatch;
      const job = payload.jobs.find((item) => item.job_id === conversionId);
      if (!job)
        throw new Error("O documento expirou ou não está mais disponível.");
      const fresh = new Map<string, ConversionContext>();
      mapConversion({ apiUrl, batchId: context.batchId, job, contexts: fresh });
      context.recovery = fresh.get(conversionId)!;
      return {
        baseline: structuredClone(context.persistedTransactions),
        latest: structuredClone(context.recovery.persistedTransactions),
      };
    },

    acceptConflict(conversionId: string) {
      const context = requireContext(contexts, conversionId);
      if (!context.recovery)
        throw new Error("Compare a revisão antes de continuar.");
      contexts.set(conversionId, context.recovery);
    },

    async saveTransactions(conversionId: string, transactions: Transaction[]) {
      const context = requireContext(contexts, conversionId);
      if (context.version)
        transactions = transactions.filter(
          (row) => context.rowIds.has(row.id) || !row.isDeleted,
        );
      if (context.conflicted)
        throw new Error(
          "Compare a revisão atual antes de reaplicar seu rascunho.",
        );
      if (!context.analysisId)
        throw new Error("A conversão ainda não possui resultado editável.");
      if (context.pendingSave) await finishSave(context);
      const currentIds = new Set(
        transactions.map((transaction) => transaction.id),
      );
      // Existing row IDs are positional: apply all updates/deletes before inserts.
      const originalById = new Map(
        context.persistedTransactions.map((row) => [row.id, row]),
      );
      const fields = [
        "date",
        "description",
        "documentNumber",
        "credit",
        "debit",
      ] as const;
      const edits: Array<Record<string, unknown>> = transactions
        .filter((row) => {
          if (!context.rowIds.has(row.id)) return false;
          const original = originalById.get(row.id);
          return (
            !original ||
            fields.some((field) => row[field] !== original[field]) ||
            JSON.stringify(row.reviewRegions ?? []) !==
              JSON.stringify(original.reviewRegions ?? []) ||
            Boolean(row.isDeleted) !== Boolean(original.isDeleted)
          );
        })
        .map((transaction) => {
          const rowId = context.rowIds.get(transaction.id);
          const original = originalById.get(transaction.id);
          const regionsChanged =
            JSON.stringify(transaction.reviewRegions ?? []) !==
            JSON.stringify(original?.reviewRegions ?? []);
          const annotationsOnly =
            regionsChanged &&
            original &&
            !transaction.isDeleted &&
            !original.isDeleted &&
            fields.every((field) => transaction[field] === original[field]);
          return {
            action: annotationsOnly
              ? "annotate"
              : transaction.isDeleted
                ? "delete"
                : originalById.get(transaction.id)?.isDeleted
                  ? "restore"
                  : "update",
            ...(context.version
              ? { movement_id: context.movementIds?.[transaction.id] }
              : {
                  row_id:
                    transaction.sourceSequence != null ? transaction.id : rowId,
                }),
            date: toIsoDate(transaction.date),
            description: transaction.description,
            ...(transaction.documentNumber !== original?.documentNumber
              ? { document_number: transaction.documentNumber ?? null }
              : {}),
            credit: transaction.credit,
            debit: transaction.debit,
            ...(regionsChanged
              ? { review_regions: transaction.reviewRegions ?? [] }
              : {}),
          };
        });
      for (const [localId, rowId] of context.rowIds) {
        if (!currentIds.has(localId))
          edits.push({
            action: "delete",
            ...(context.version
              ? { movement_id: context.movementIds?.[localId] }
              : {
                  row_id:
                    originalById.get(localId)?.sourceSequence != null
                      ? localId
                      : rowId,
                }),
          });
      }
      const serverOrder: Array<string | null> = Array(context.rowCount).fill(
        null,
      );
      for (const [localId, rowId] of context.rowIds) {
        serverOrder[Number(rowId.replace("row_", "")) - 1] = localId;
      }
      const currentById = new Map(transactions.map((row) => [row.id, row]));
      const dateKey = (date: string) => toIsoDate(date);
      transactions.forEach((transaction) => {
        if (context.rowIds.has(transaction.id)) return;
        const nextIndex = serverOrder.findIndex((id) => {
          const row = id ? currentById.get(id) : undefined;
          return row && dateKey(row.date) > dateKey(transaction.date);
        });
        const position = nextIndex < 0 ? serverOrder.length : nextIndex;
        edits.push({
          action: "insert",
          ...(context.version || transaction.sourceSequence != null
            ? { transaction_id: transaction.id }
            : {}),
          insert_position: position,
          date: toIsoDate(transaction.date),
          description: transaction.description,
          ...(transaction.documentNumber != null
            ? { document_number: transaction.documentNumber }
            : {}),
          credit: transaction.credit,
          debit: transaction.debit,
          ...(transaction.reviewRegions?.length
            ? { review_regions: transaction.reviewRegions }
            : {}),
        });
        serverOrder.splice(position, 0, transaction.id);
        if (transaction.isDeleted)
          edits.push({ action: "delete", row_id: `row_${position + 1}` });
      });
      if (!edits.length) {
        context.dirty = false;
        const savedById = new Map(
          context.persistedTransactions.map((row) => [row.id, row]),
        );
        return transactions.map((row) => ({
          ...row,
          balance: (savedById.get(row.id) ?? row).balance,
        }));
      }
      const operationId = crypto.randomUUID();
      context.pendingSave = {
        operationId,
        transactions: structuredClone(transactions),
        serverOrder,
        body: JSON.stringify({
          operation_id: operationId,
          edits,
          expected_updated_at: context.updatedAt,
          ...(context.version
            ? {
                expected_version: context.version,
                expected_movement_versions: Object.fromEntries(
                  Object.entries(context.movementIds ?? {}).map(
                    ([alias, id]) => [id, context.movementVersions?.[alias]],
                  ),
                ),
              }
            : {}),
          batch_id: context.batchId,
          job_id: conversionId,
        }),
      };
      await finishSave(context);
      return context.savedTransactions!;
    },

    async changeDocumentType(conversionId: string, documentType: string) {
      const context = requireContext(contexts, conversionId);
      if (context.dirty || context.pendingSave)
        throw new Error(
          "Salve as edições antes de alterar o tipo do documento.",
        );
      const response = await request(
        `/api/pro/convert-edits/${encodeURIComponent(context.analysisId!)}`,
        {
          method: "POST",
          body: JSON.stringify({
            edits: [],
            document_type: documentType,
            operation_id: crypto.randomUUID(),
            expected_updated_at: context.updatedAt,
            expected_version: context.version,
            batch_id: context.batchId,
            job_id: conversionId,
          }),
        },
      );
      const saved = await response.json();
      if (
        saved.document_type !== documentType ||
        !saved.document_type_history?.length
      )
        throw new Error(
          "Não foi possível confirmar a alteração. Atualize o documento antes de tentar novamente.",
        );
      contexts.delete(conversionId);
      batches.delete(context.batchId);
      validators.clear();
    },

    async markReviewed(
      conversionId: string,
      preparationContextVersion?: number,
    ) {
      const context = requireContext(contexts, conversionId);
      if (context.version && !context.pendingReview)
        context.pendingReview = JSON.stringify({
          operation_id: crypto.randomUUID(),
          expected_version: context.version,
        });
      const response = await request(
        `/api/pro/conversion-batches/${encodeURIComponent(context.batchId)}/jobs/${encodeURIComponent(conversionId)}/review`,
        {
          method: "POST",
          body: JSON.stringify({
            ...JSON.parse(context.pendingReview ?? "{}"),
            ...(preparationContextVersion === undefined
              ? {}
              : {
                  preparation_context_version: preparationContextVersion,
                  expected_updated_at: context.updatedAt,
                }),
          }),
        },
      );
      if (context.version) {
        const saved = await response.json();
        context.version = saved.version;
        context.updatedAt = saved.updated_at;
        context.movementVersions = saved.movement_versions;
        context.pendingReview = undefined;
      }
      updateCachedConversion(conversionId, (item) => ({
        ...item,
        downloadUrl:
          context.version && item.downloadUrl
            ? item.downloadUrl.replace(
                /&expected_version=\d+/,
                `&expected_version=${context.version}`,
              )
            : item.downloadUrl,
        status: "REVIEWED",
        reviewStatus: "REVIEWED",
      }));
    },

    async retryConversion(conversionId: string) {
      const context = requireContext(contexts, conversionId);
      await request(
        `/api/pro/conversion-batches/${encodeURIComponent(context.batchId)}/jobs/${encodeURIComponent(conversionId)}/retry`,
        { method: "POST", body: "{}" },
      );
      documents.delete(conversionId);
      batches.delete(context.batchId);
    },

    async exportBatch(batchId: string): Promise<ExportResult> {
      const versions = Object.fromEntries(
        [...contexts.values()]
          .filter(
            (context) =>
              context.version &&
              (options.clientId || context.batchId === batchId),
          )
          .map((context) => [context.analysisId, context.version]),
      );
      const query = Object.keys(versions).length
        ? `?expected_versions=${encodeURIComponent(JSON.stringify(versions))}`
        : "";
      const response = await request(
        (options.clientId
          ? `/api/pro/receipts/clients/${encodeURIComponent(options.clientId)}/export`
          : `/api/pro/conversion-batches/${encodeURIComponent(batchId)}/export`) +
          query,
        {
          headers: { Accept: "application/zip" },
        },
      );
      const blob = await response.blob();
      const fileName = resolveDownloadName(
        response.headers.get("content-disposition"),
        batchId,
      );
      if (
        typeof document !== "undefined" &&
        typeof URL.createObjectURL === "function"
      ) {
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = fileName;
        anchor.click();
        URL.revokeObjectURL(url);
      }
      return {
        fileName,
        conversionCount: Number(
          response.headers.get("x-conversion-count") ?? 0,
        ),
      };
    },
  };
}

function mapConversion({
  apiUrl,
  batchId,
  job,
  contexts,
}: {
  apiUrl: string;
  batchId: string;
  job: ApiJob;
  contexts: Map<string, ConversionContext>;
}): Conversion {
  const analysis = job.result?.analysis;
  const fileType = (
    analysis?.file_type ??
    job.filename.split(".").pop() ??
    ""
  ).toLowerCase();
  const remoteTransactions = (analysis?.preview_transactions ?? []).map(
    mapTransaction,
  );
  const analysisId = job.analysis_id ?? job.result?.processing_id ?? null;
  let context = contexts.get(job.job_id);
  // A loaded document is an editing snapshot. Polling other jobs must not
  // advance its optimistic-lock version or replace positional row mappings.
  const keepContext =
    context?.analysisId === analysisId &&
    (context.rowCount > 0 || remoteTransactions.length === 0) &&
    (!context.version ||
      context.dirty ||
      context.pendingSave ||
      context.pendingReview ||
      context.conflicted ||
      (analysis?.version ?? 0) <= context.version);
  if (!keepContext) {
    context = {
      version:
        analysis?.authority === "postgres_v1" ? analysis.version : undefined,
      movementIds: analysis?.movement_ids,
      movementVersions: analysis?.movement_versions,
      expiresAt: job.expires_at,
      batchId,
      analysisId,
      updatedAt: analysis?.updated_at ?? null,
      rowIds: new Map(
        (analysis?.preview_transactions ?? []).map((row, index) => [
          row.transaction_id ?? `row_${index + 1}`,
          `row_${index + 1}`,
        ]),
      ),
      rowCount: analysis?.preview_transactions?.length ?? 0,
      persistedTransactions: remoteTransactions,
    };
    contexts.set(job.job_id, context);
  }
  if (context) context.expiresAt = job.expires_at;
  const transactions = orderTransactionsForReview(
    context?.savedTransactions ??
      context?.persistedTransactions ??
      remoteTransactions,
  );
  const suspectedCount = transactions.filter(
    (transaction) =>
      !transaction.isDeleted &&
      Object.values(transaction.fieldStates).includes("SUSPECTED"),
  ).length;
  const parts = analysis?.document_parts ?? [];
  const extra = parts.filter(
    (part) => part.document_type === "additional_entries" && part.included_in_statement === false,
  );
  const labels: Record<string, string> = {
    recent: "Últimos Lançamentos",
    future: "Lançamentos Futuros",
    scheduled: "Agendamentos",
  };
  const title = extra.length === 1 && labels[extra[0].role ?? ""];
  const included = parts.filter((part) => part.included_in_statement);
  const period = extra.length && included.length === 1 ? included[0].period : undefined;
  const range = period?.start_date && period.end_date
    ? `${toBrazilianDate(period.start_date)} a ${toBrazilianDate(period.end_date)}`
    : undefined;
  const laterEntries = extra.some((part) => part.reason === "post_period_entries");
  const statementScope = laterEntries
    ? extra.map((part) => part.reason === "post_period_entries"
      ? part.scope_notice || "Os lançamentos posteriores ao período solicitado ficaram fora dos arquivos."
      : "Outra seção adicional ficou fora dos arquivos. Confira o PDF.").join(" ")
    : extra.length === 1 && extra[0].reason === "undated_grid_excluded"
    ? "Os arquivos incluem somente a primeira tabela. A outra contém um lançamento sem data confirmada. Confira possíveis repetições no PDF."
    : extra.length
    ? (range ? `Período convertido de ${range}.` : "A conversão inclui os períodos indicados no extrato.") +
      (title ? ` Os lançamentos da seção “${title}” ficaram fora dos arquivos.`
        : " Os lançamentos das seções adicionais ficaram fora dos arquivos.")
    : undefined;
  const partialStatement =
    analysis?.pdf_processing_metrics?.partial_statement === 1 ||
    (analysis?.preview_transactions ?? []).some((row) =>
      row.warning_types?.includes("partial_statement"),
    );
  const reviewWarnings = [
    ...new Set(
      (analysis?.preview_transactions ?? []).flatMap(
        (row) => row.warning_types ?? [],
      ).concat(laterEntries ? ["post_period_entries"] : []),
    ),
  ];
  const statementBalanceCheck = mapBalanceCheck(
    analysis?.statement_balance_check,
  );
  const status = mapStatus(
    job,
    suspectedCount,
    partialStatement ||
      Boolean(
        analysis?.review_guidance &&
        analysis.review_guidance.category !== "information",
      ) ||
      Boolean(statementBalanceCheck) ||
      transactions.some((row) => row.statementAccount?.ofxReview) ||
      reviewWarnings.some((code) => documentReviewWarnings.has(code)),
  );
  return {
    canonical: analysis?.authority === "postgres_v1",
    id: job.job_id,
    expiresAt: job.expires_at,
    batchId,
    fileName: job.filename,
    bankName:
      analysis?.document_type === "bank_receipt"
        ? "Comprovante"
        : analysis?.document_type === "fiscal_invoice"
          ? "Nota fiscal"
          : analysis?.bank_name?.trim() || "Instituição não identificada",
    bankCode: analysis?.bank_code?.trim() || undefined,
    period: range ?? resolveTransactionPeriod(transactions),
    statementScope,
    status,
    errorCode: job.error_code,
    ocrMode: job.ocr_mode === "pro" ? "pro" : "standard",
    errorMessage: publicFailureMessage(job),
    reviewStatus: status === "REVIEWED" ? "REVIEWED" : "PENDING",
    transactionCount: transactions.filter((row) => !row.isDeleted).length,
    suspectedCount,
    editedCount: countEdited(transactions),
    pdf:
      fileType !== "pdf" ||
      job.status === "expired" ||
      (job.status === "failed" &&
        !isFiscalInvoiceFailure(job.error_code, job.error_message))
        ? null
        : {
            url: `${apiUrl}/api/pro/conversion-batches/${encodeURIComponent(batchId)}/jobs/${encodeURIComponent(job.job_id)}/document`,
            pageCount: analysis?.pdf_processing_metrics?.page_count ?? 1,
            fileName: job.filename,
          },
    downloadUrl: analysisId
      ? `${apiUrl}/convert-report/${encodeURIComponent(analysisId)}?format=${analysis?.financial_document ? "xlsx" : "ofx"}${context?.version ? `&expected_version=${context.version}` : ""}`
      : undefined,
    financialDocument: analysis?.financial_document,
    documentType: analysis?.document_type,
    documentTypeHistory: analysis?.document_type_history,
    noActivity: analysis?.pdf_processing_metrics?.statement_no_activity === 1,
    excludedRows: Number.isSafeInteger(analysis?.pdf_processing_metrics?.ocr_unresolved_rows) &&
      Number(analysis?.pdf_processing_metrics?.ocr_unresolved_rows) > 0
        ? analysis?.pdf_processing_metrics?.ocr_unresolved_rows
        : undefined,
    partialStatement,
    reviewWarnings,
    reviewGuidance: analysis?.review_guidance,
    ofxBalanceUnconfirmed:
      !!analysis &&
      !!analysisId &&
      !analysis.financial_document &&
      !["accounts_payable_report", "bank_receipt", "fiscal_invoice"].includes(
        analysis.document_type ?? "",
      ) &&
      optionalBalance(analysis.closing_balance) === null &&
      !analysis.preview_transactions?.some((row) => row.statement_account),
    statementBalanceCheck,
    ocrBalanceMatches:
      analysis?.pdf_processing_metrics?.ocr_balance_arithmetic_matches === 1,
    transactions,
  };
}

function optionalBalance(value: unknown): number | null {
  if (typeof value !== "number" && (typeof value !== "string" || !value.trim()))
    return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function transactionWarnings(
  row: ApiTransaction,
  fallback: readonly string[] = [],
) {
  const codes = row.warning_types ?? fallback;
  // The notice applies to the statement, including deleted rows.
  return row.statement_account?.ofx_review ||
    row.statement_account?.account_review
    ? codes.filter((code) => code !== "statement_account_edited")
    : codes;
}

function mapTransaction(row: ApiTransaction, index: number): Transaction {
  const amount = Number(row.amount ?? 0);
  const fieldStates = originalFieldStates();
  const warningTypes = transactionWarnings(row);
  for (const field of reviewFields(warningTypes, amount))
    fieldStates[field] = "SUSPECTED";
  for (const field of row.edited_fields ?? []) {
    const fields =
      field === "amount"
        ? ["credit", "debit"]
        : [field === "document_number" ? "documentNumber" : field];
    for (const name of fields) {
      if (
        ["date", "description", "documentNumber", "credit", "debit"].includes(
          name,
        )
      ) {
        const key = name as keyof Transaction["fieldStates"];
        if (fieldStates[key] !== "SUSPECTED") fieldStates[key] = "EDITED";
      }
    }
  }
  return {
    statementAccount: mapStatementAccount(row),
    id: row.transaction_id ?? `row_${index + 1}`,
    date: toBrazilianDate(String(row.date ?? "")),
    description: String(row.description ?? ""),
    documentNumber: row.document_number ?? null,
    credit: amount > 0 ? amount : null,
    debit: amount < 0 ? Math.abs(amount) : null,
    balance: optionalBalance(row.running_balance),
    sourcePage: row.source_page ?? null,
    sourceLine: row.source_line ?? null,
    sourceRegions: validSourceRegions(row.source_regions),
    reviewRegions: validSourceRegions(row.review_regions),
    sourceSequence: row.source_sequence ?? null,
    sourceSubsequence: row.source_subsequence ?? 0,
    isDeleted: Boolean(row.is_deleted),
    fieldStates,
    warningTypes,
    balanceCheck: mapBalanceCheck(row.balance_check),
  };
}

function mapStatementAccount(
  row: ApiTransaction,
): Transaction["statementAccount"] {
  const scope = row.statement_account;
  if (scope?.ofx_native || scope?.account_review) {
    const review = scope.ofx_review ?? scope.account_review;
    return {
      bankBranch: String(scope.bank_branch || ""),
      accountNumber: String(scope.account_number || ""),
      bankCode: scope.bank_code || scope.fid,
      currency: scope.currency,
      card: scope.ofx_kind === "CCACCTFROM",
      accountType: scope.account_type,
      blockId: scope.block_id,
      periodStart: scope.period_start?.split("-").reverse().join("/"),
      ofxReview: review && {
        netChange: review.net_change,
        outsideStart: review.outside_start,
        outsideEnd: review.outside_end,
        printed: Boolean(scope.account_review),
        closing: scope.closing_balance,
        calculated: scope.account_review?.calculated_closing_balance,
        difference: scope.account_review?.difference,
        hasBalances: Boolean(scope.ledger_asof || scope.available_balance),
      },
    };
  }
  return scope &&
    typeof scope.bank_branch === "string" &&
    typeof scope.account_number === "string"
    ? { bankBranch: scope.bank_branch, accountNumber: scope.account_number }
    : undefined;
}

function mapBalanceCheck(value: unknown): BalanceCheck | undefined {
  if (!value || typeof value !== "object") return;
  const check = value as Record<string, unknown>;
  if (
    ![
      "reference_balance",
      "credits_total",
      "debits_total",
      "expected_balance",
      "reported_balance",
      "difference",
      "movements_count",
    ].every(
      (key) => typeof check[key] === "number" && Number.isFinite(check[key]),
    ) ||
    !["ascending", "descending"].includes(String(check.order))
  )
    return;
  return {
    referenceBalance: check.reference_balance as number,
    creditsTotal: check.credits_total as number,
    debitsTotal: check.debits_total as number,
    expectedBalance: check.expected_balance as number,
    reportedBalance: check.reported_balance as number,
    difference: check.difference as number,
    movementsCount: check.movements_count as number,
    order: check.order as BalanceCheck["order"],
    referenceDate:
      typeof check.reference_date === "string"
        ? toBrazilianDate(check.reference_date)
        : undefined,
    referencePage:
      typeof check.reference_page === "number"
        ? check.reference_page
        : undefined,
    referenceLine:
      typeof check.reference_line === "number"
        ? check.reference_line
        : undefined,
    ...(typeof check.net_yield === "number" && Number.isFinite(check.net_yield)
      ? { netYield: check.net_yield }
      : {}),
  };
}

function mapStatus(
  job: ApiJob,
  suspectedCount: number,
  hasDocumentWarning: boolean,
): ConversionStatus {
  if (job.status === "failed" || job.status === "expired") return "FAILED";
  if (job.status !== "completed") return "PROCESSING";
  if (job.reviewed_at || job.result?.reviewed_at) return "REVIEWED";
  return suspectedCount > 0 || hasDocumentWarning ? "NEEDS_REVIEW" : "READY";
}

function requireContext(
  contexts: Map<string, ConversionContext>,
  conversionId: string,
): ConversionContext {
  const context = contexts.get(conversionId);
  if (!context) throw new Error("Conversão não encontrada no lote carregado.");
  if (context.expiresAt && Date.parse(context.expiresAt) <= Date.now())
    throw new Error("Este extrato expirou e não está mais disponível.");
  return context;
}

function toBrazilianDate(value: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : value;
}

function toIsoDate(value: string): string {
  const match = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(value);
  return match ? `${match[3]}-${match[2]}-${match[1]}` : value;
}

function resolveTransactionPeriod(transactions: Transaction[]): string {
  if (!transactions.length) return "Período indisponível";
  const dates = transactions
    .map((row) => row.date)
    .sort((a, b) => toIsoDate(a).localeCompare(toIsoDate(b)));
  return `${dates[0]}–${dates.at(-1)}`;
}

function resolveBatchPeriod(conversions: Conversion[]): string {
  const ready = conversions.find(
    (conversion) => conversion.transactions.length > 0,
  );
  return ready?.period ?? "em processamento";
}

function resolveDownloadName(header: string | null, batchId: string): string {
  const match = /filename="([^"]+)"/i.exec(header ?? "");
  return match?.[1] ?? `lote-${batchId}.zip`;
}
