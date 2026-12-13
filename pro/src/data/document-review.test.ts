import { describe, expect, it } from "vitest";
import {
  reviewConversion,
  reviewEdits,
  type ReviewDocument,
} from "./document-review";

const doc = {
  analysis_id: "a",
  job_id: "j",
  batch_id: "internal",
  filename: "extrato.pdf",
  analysis: {
    authority: "postgres_v1",
    version: 3,
    movement_ids: { original: "uuid-original" },
    preview_transactions: [
      {
        transaction_id: "original",
        date: "2026-04-01",
        description: "PIX",
        amount: -10,
        source_page: 2,
        source_regions: [
          { page: 2, left: 0.1, top: 0.2, width: 0.3, height: 0.04 },
        ],
        warning_types: ["unreadable_date"],
        document_number: "00001",
      },
    ],
  },
} as unknown as ReviewDocument;
describe("document review commands", () => {
  it("preserves zero-valued extracted entries when only their description changes", () => {
    const zero = {
      ...doc,
      analysis: {
        ...doc.analysis,
        preview_transactions: [
          { ...doc.analysis.preview_transactions![0], amount: 0 },
        ],
      },
    };
    const row = reviewConversion(zero).transactions[0];
    expect(
      reviewEdits(zero, [{ ...row, description: "Informação do extrato" }])[0],
    ).toMatchObject({ credit: null, debit: null });
  });
  it("keeps original provenance and changes a document number by stable movement identity", () => {
    const conversion = reviewConversion(doc);
    expect(conversion.transactions[0].sourceRegions).toHaveLength(1);
    expect(reviewEdits(doc, conversion.transactions)).toEqual([]);
    const edits = reviewEdits(doc, [
      { ...conversion.transactions[0], documentNumber: "" },
    ]);
    expect(edits).toEqual([
      expect.objectContaining({
        movement_id: "uuid-original",
        action: "update",
        document_number: "",
        debit: 10,
      }),
    ]);
    expect(edits[0]).not.toHaveProperty("source_regions");
  });
  it("persists a manual association without changing financial values", () => {
    const row = reviewConversion(doc).transactions[0];
    const regions = [
      { page: 2, left: 0.2, top: 0.2, width: 0.3, height: 0.04 },
    ];
    expect(reviewEdits(doc, [{ ...row, reviewRegions: regions }])).toEqual([
      {
        movement_id: "uuid-original",
        action: "annotate",
        review_regions: regions,
      },
    ]);
  });
  it("retains an explicit insertion anchor and undoes a saved inclusion with an audited deletion", () => {
    const row = reviewConversion(doc).transactions[0];
    const manual = {
      ...row,
      id: "manual",
      anchorId: "original",
      sourceRegions: [],
      sourcePage: null,
    };
    expect(reviewEdits(doc, [row, manual])).toEqual([
      expect.objectContaining({
        action: "insert",
        transaction_id: "manual",
        anchor_transaction_id: "original",
      }),
    ]);
    const saved = {
      ...doc,
      analysis: {
        ...doc.analysis,
        movement_ids: { original: "uuid-original", manual: "uuid-manual" },
        preview_transactions: [
          ...doc.analysis.preview_transactions!,
          {
            transaction_id: "manual",
            date: "2026-04-01",
            description: "Manual",
            amount: 10,
          },
        ],
      },
    };
    expect(reviewEdits(saved, [row])).toEqual([
      { movement_id: "uuid-manual", action: "delete" },
    ]);
  });
});
