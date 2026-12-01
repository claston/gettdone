import type { DocumentItem } from "@/data/documents-service";

export type WorkItem = {
  jobId: string;
  batchId: string;
  clientId: string | null;
  filename: string;
};
export interface WorkSession {
  version: 1;
  items: WorkItem[];
  active: string;
  deferred: string[];
  query: string;
  scroll: number;
  pages?: Record<string, number>;
}
export const workSessionPrefix = "ofx-work-session:";

export function workState(
  item: DocumentItem,
): "attention" | "processing" | "review" | "reviewed" {
  if (
    item.is_expired ||
    ["expired", "unavailable", "failed"].includes(item.status) ||
    ["attention", "unprocessable"].includes(item.verification?.status ?? "")
  )
    return "attention";
  if (item.status !== "completed") return "processing";
  return (
    item.is_bank ? item.bank_reviewed : item.verification?.status === "verified"
  )
    ? "reviewed"
    : "review";
}

export function readWorkSession(owner: string): WorkSession | null {
  try {
    const value = JSON.parse(
      sessionStorage.getItem(workSessionPrefix + owner) ?? "null",
    );
    if (
      !value ||
      value.version !== 1 ||
      !Array.isArray(value.items) ||
      !value.items.length ||
      value.items.length > 100 ||
      !value.items.every(
        (item: WorkItem) =>
          typeof item.jobId === "string" &&
          typeof item.batchId === "string" &&
          typeof item.filename === "string" &&
          (item.clientId === null || typeof item.clientId === "string"),
      ) ||
      !Array.isArray(value.deferred) ||
      !value.items.some((item: WorkItem) => item.jobId === value.active) ||
      new Set(value.items.map((item: WorkItem) => item.jobId)).size !==
        value.items.length ||
      !value.deferred.every((id: unknown) =>
        value.items.some((item: WorkItem) => item.jobId === id),
      ) ||
      typeof value.query !== "string" ||
      !Number.isFinite(value.scroll) ||
      value.scroll < 0 ||
      (value.pages != null &&
        (typeof value.pages !== "object" ||
          !Object.values(value.pages).every(
            (page) => Number.isInteger(page) && Number(page) > 0,
          )))
    )
      return null;
    return value;
  } catch {
    return null;
  }
}

export function saveWorkSession(owner: string, session: WorkSession) {
  try {
    sessionStorage.setItem(workSessionPrefix + owner, JSON.stringify(session));
  } catch {
    /* Navigation still works without storage. */
  }
}

export function clearWorkSessions() {
  try {
    Object.keys(sessionStorage)
      .filter((key) => key.startsWith(workSessionPrefix))
      .forEach((key) => sessionStorage.removeItem(key));
  } catch {
    /* Storage may be unavailable. */
  }
}
