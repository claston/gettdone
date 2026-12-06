import {
  mapDocumentReview,
  type ApiAnalysis,
} from "./http-workspace-repository";
import type { Transaction } from "@/domain/workspace";
import type { Document } from "@/components/e3/api";

export type ReviewDocument = Document & { analysis: ApiAnalysis };
export type ReviewRow = Transaction & { anchorId?: string };
export function reviewConversion(doc: ReviewDocument) {
  return mapDocumentReview(doc.analysis, doc);
}

const fields = [
  "date",
  "description",
  "documentNumber",
  "credit",
  "debit",
] as const;
export function reviewEdits(doc: ReviewDocument, rows: ReviewRow[]) {
  const baseline = reviewConversion(doc).transactions;
  const byId = new Map(baseline.map((row) => [row.id, row]));
  const current = new Map(rows.map((row) => [row.id, row]));
  const edits: Record<string, unknown>[] = [];
  for (const row of rows) {
    const before = byId.get(row.id);
    const identity = { movement_id: doc.analysis.movement_ids?.[row.id] };
    const regionsChanged =
      JSON.stringify(row.reviewRegions ?? []) !==
      JSON.stringify(before?.reviewRegions ?? []);
    if (row.isDeleted) {
      if (before && !before.isDeleted)
        edits.push({ ...identity, action: "delete" });
      continue;
    }
    const financial =
      !before ||
      before.isDeleted ||
      fields.some((field) => (row[field] ?? null) !== (before[field] ?? null));
    if (financial) {
      edits.push({
        ...identity,
        action: !before ? "insert" : before.isDeleted ? "restore" : "update",
        ...(!before
          ? { transaction_id: row.id, anchor_transaction_id: row.anchorId }
          : {}),
        ...(before?.isDeleted && row.anchorId
          ? { anchor_transaction_id: row.anchorId }
          : {}),
        date: row.date.split("/").reverse().join("-"),
        description: row.description,
        credit: row.credit,
        debit: row.debit,
        document_number: row.documentNumber ?? "",
        ...(regionsChanged ? { review_regions: row.reviewRegions ?? [] } : {}),
      });
    } else if (regionsChanged) {
      edits.push({
        ...identity,
        action: "annotate",
        review_regions: row.reviewRegions ?? [],
      });
    }
  }
  for (const row of baseline) {
    if (!row.isDeleted && !current.has(row.id))
      edits.push({
        movement_id: doc.analysis.movement_ids?.[row.id],
        action: "delete",
      });
  }
  // An anchor can be removed in the same save. Resolve the inclusion while
  // that original reference is still active, then apply its audited deletion.
  return edits.sort(
    (a, b) => Number(b.action === "insert") - Number(a.action === "insert"),
  );
}
