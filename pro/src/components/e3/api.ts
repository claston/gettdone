import { createProApiClient } from "@/data/pro-api-client";
import type { PreparedDocument } from "@/data/central-service";
import type { FinancialMonth } from "@/data/financial-center-service";
const api = createProApiClient({
  apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
});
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
    if (response.status === 409)
      throw new Error(
        "Os dados mudaram. Atualize a consulta antes de confirmar novamente.",
      );
    if (response.status === 403)
      throw new Error(
        "Seu acesso não permite esta operação. Confira sua sessão e seu plano.",
      );
    if (response.status === 404)
      throw new Error(
        "Este documento não está mais disponível para sua conta. Atualize a consulta.",
      );
    throw new Error("Não foi possível concluir a operação. Tente novamente.");
  }
  return response.json() as Promise<T>;
}
export type WorkItem = {
  job_id: string;
  batch_id: string;
  filename: string;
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
export type Document = PreparedDocument & {
  batch_id: string;
  opening_balance: string | null;
  closing_balance: string | null;
  history: Array<{
    operation_id: string;
    version: number;
    channel: string;
    metadata_change: { reason?: string };
    created_at?: string;
    changes?: Array<{
      before_value: {
        row?: { description?: string; amount?: string; date?: string };
      } | null;
      after_value: {
        row?: { description?: string; amount?: string; date?: string };
      };
    }>;
  }>;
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
