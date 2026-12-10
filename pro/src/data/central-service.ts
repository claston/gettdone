import { createProApiClient, readApiError } from "./pro-api-client";
import type {
  DocumentAccountDraft,
  DocumentClientDraft,
} from "./organization-service";
const api = createProApiClient({
  apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
});
export type PreparedDocument = {
  analysis_id: string;
  job_id: string;
  filename: string;
  client_id: string | null;
  client_name: string | null;
  version: number;
  context_version: number;
  state: string;
  currency: string;
  reviewed: boolean;
  movements: Array<{
    id: string;
    account_id: string | null;
    date: string;
    amount: string;
    description?: string;
    source: {
      statement_account?: {
        bank_code?: string;
        bank_branch?: string;
        cooperative?: string;
        account_number?: string;
      };
      source_page?: number;
    };
  }>;
  excluded: unknown[];
  warnings: string[];
  blockers: string[];
  net_amount: string;
  movement_period: { start: string | null; end: string | null };
  accounts: Array<{
    id: string;
    name: string;
    bank_code?: string;
    branch?: string;
    account_number: string;
  }>;
};
export type ImportPreview = {
  token: string;
  documents: PreparedDocument[];
  can_confirm: boolean;
  expires_at: string;
};
export type ImportReceipt = {
  operation_id: string;
  accepted_count: number;
  accepted_at: string;
  documents: PreparedDocument[];
};
export type DocumentDestination = {
  client_id: string | null;
  accounts: Record<string, string>;
  expected_version: number;
  expected_context_version: number;
  operation_id: string;
  new_client?: DocumentClientDraft;
  new_accounts?: Record<string, DocumentAccountDraft>;
};
async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await api.request(
    `/api/pro/financial-incorporations/${path}`,
    body === undefined
      ? { cache: "no-store" }
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  if (!response.ok)
    throw Object.assign(
      new Error(
        await readApiError(
          response,
          "Não foi possível concluir. Tente novamente.",
        ),
      ),
      { status: response.status },
    );
  return response.json() as Promise<T>;
}
export const centralService = {
  preview: (ids: string[]) =>
    request<ImportPreview>("preview", { analysis_ids: ids }),
  identify: (id: string, body: DocumentDestination) =>
    request<{ version: number; context_version: number }>(
      `${encodeURIComponent(id)}/destination`,
      body,
    ),
  confirm: (token: string, operation: string) =>
    request<ImportReceipt>("confirm", { token, operation_id: operation }),
  receipt: (id: string) =>
    request<ImportReceipt>(`receipts/${encodeURIComponent(id)}`),
  async original(batch: string, job: string): Promise<Blob> {
    const response = await api.request(
      `/api/pro/conversion-batches/${encodeURIComponent(batch)}/jobs/${encodeURIComponent(job)}/document?download=true`,
      { cache: "no-store" },
    );
    if (!response.ok)
      throw new Error(
        "O arquivo original não está disponível. Atualize a página para conferir seu acesso.",
      );
    return response.blob();
  },
};
export const importBlockers: Record<string, string> = {
  review_required: "Conclua a conferência desta versão.",
  destination_required: "Identifique a empresa e as contas de destino.",
  already_accepted: "Este extrato já foi incorporado.",
  ambiguous_overlap:
    "Há extratos com períodos sobrepostos na mesma conta. Confira os arquivos e selecione apenas os que deseja incorporar, sem repetir períodos já incorporados.",
  no_movements: "Este arquivo não contém movimentações para incorporar.",
  extraction_ambiguity:
    "Há dados de extração que precisam ser esclarecidos antes da incorporação.",
};
