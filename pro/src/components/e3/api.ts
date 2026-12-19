import { createProApiClient, readApiError } from "@/data/pro-api-client";
import type { PreparedDocument } from "@/data/central-service";
import type { FinancialMonth } from "@/data/financial-center-service";
const api = createProApiClient({
  apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
});
export class RequestError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}
export async function request<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const response = await api.request(path, {
    signal,
    cache: "no-store",
    ...(body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }),
  });
  if (!response.ok) {
    if (
      response.status === 400 &&
      path.startsWith("/api/pro/financial-center/")
    )
      throw new Error(
        "Confira as datas e os filtros da consulta. O período deve ter até 12 meses.",
      );
    if (
      response.status === 409 &&
      path.startsWith("/api/pro/document-work/jobs/")
    )
      throw new RequestError(
        await readApiError(
          response,
          "O documento mudou. Atualize a consulta e confira antes de excluir.",
        ),
        409,
      );
    if (response.status === 409)
      throw new RequestError(
        "Os dados mudaram. Compare a versão salva com suas alterações antes de continuar.",
        409,
      );
    if (response.status === 403)
      throw new RequestError(
        "Seu acesso não permite esta operação. Confira sua sessão e seu plano.",
        403,
      );
    if (response.status === 404)
      throw new RequestError(
        "Este documento não está mais disponível para sua conta. Atualize a consulta.",
        404,
      );
    throw new RequestError(
      "Não foi possível concluir a operação. Confira os dados e tente novamente.",
      response.status,
    );
  }
  return response.json() as Promise<T>;
}
export type DocumentDeletionTarget = {
  job_id: string;
  filename: string;
  version?: number | null;
  created_at?: string;
  delete_blocker?: "sent" | "linked" | "processing" | null;
};

export type WorkItem = DocumentDeletionTarget & {
  can_send?: boolean;
  balance_status?: "review_required" | "unverified" | null;
  failure_reason?: "page_quota" | "conversion_quota" | "file_page_limit" | null;
  batch_id: string;
  status: string;
  analysis_id: string | null;
  client_id: string | null;
  client_name: string | null;
  work_status: string;
  expires_at: string;
};
export type WorkPage = {
  items: WorkItem[];
  counts: Record<string, number>;
  total: number;
  next_offset: number | null;
};
export type Document = PreparedDocument &
  Pick<DocumentDeletionTarget, "delete_blocker"> & {
    batch_id: string;
    opening_balance: number | string | null;
    closing_balance: number | string | null;
    imported_at?: string;
    history: Array<{
      operation_id: string;
      version: number;
      channel: string;
      actor_name?: string;
      metadata_change: {
        reason?: string;
        command?: string;
        before?: { document_type?: string };
        after?: { document_type?: string };
      };
      created_at?: string;
      changes?: Array<{
        before_value: {
          row?: HistoryRow;
          account_id?: string;
        } | null;
        after_value: {
          row?: HistoryRow;
          account_id?: string;
        };
      }>;
    }>;
  };
export type HistoryRow = {
  description?: string;
  amount?: string;
  date?: string;
  document_number?: string;
  is_deleted?: boolean;
  review_regions?: unknown[];
};
export type BalancePoint = {
  amount: string;
  date: string;
  kind: "reported" | "last_reported" | "calculated";
  source: {
    analysis_id: string;
    batch_id: string;
    job_id: string;
    filename: string;
    page: number | null;
  };
};
export type BalanceSummary = {
  month: string | null;
  start: string;
  end: string;
  currency: string;
  opening: BalancePoint | null;
  closing: BalancePoint | null;
  yield: string | null;
  undated_yield?: boolean;
  movement_closing: string | null;
  difference: string | null;
};
export type FinancialReport = FinancialMonth & {
  period: { start: string; end: string };
  total: number;
  reports: Array<{
    month: string;
    account_id: string | null;
    currency: string;
    count: number;
    inflows: string;
    outflows: string;
    net: string;
    opening_balance: string | null;
    closing_balance: string | null;
  }>;
  balance_summaries?: BalanceSummary[];
  balance_account_count?: number;
  statements: Array<{
    analysis_id: string;
    job_id: string;
    batch_id: string;
    filename: string;
    account_id: string | null;
    currency: string;
    start: string;
    end: string;
    count: number;
  }>;
};
export const statusNames: Record<string, string> = {
  identity: "Identificar cliente e conta",
  pending: "Conferir dados",
  reviewed: "Conferido",
  sent: "Enviado ao Financeiro",
  processing: "Em processamento",
  unsupported: "Sem movimentos preparados",
};

export async function download(path: string, name: string) {
  const response = await api.request(path, { cache: "no-store" });
  if (response.status === 400 && path.startsWith("/convert-report/"))
    throw new Error(
      await readApiError(
        response,
        "Confira o documento e o formato escolhido.",
      ),
    );
  if (!response.ok)
    throw new Error(
      response.status === 409
        ? "O documento mudou. Atualize a consulta antes de exportar."
        : "Não foi possível exportar este formato. Confira o documento e tente novamente.",
    );
  saveBlob(await response.blob(), name);
}

export function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
