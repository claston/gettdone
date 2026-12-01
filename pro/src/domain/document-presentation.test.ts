import { describe, expect, it, vi } from "vitest";
import type { DocumentItem, DocumentsService } from "@/data/documents-service";
import {
  documentKind,
  documentState,
  searchDocuments,
} from "./document-presentation";

const file = {
  filename: "Extrato.pdf",
  category: "statements",
  is_bank: true,
  status: "completed",
  bank_reviewed: false,
} as DocumentItem;

describe("document presentation without financial adoption inference", () => {
  it("keeps conversion and review distinct without claiming adoption", () => {
    expect(documentState(file)).toEqual([
      "Extrato convertido",
      "Revisão pendente",
    ]);
    expect(documentState({ ...file, bank_reviewed: true })).toEqual([
      "Extrato convertido",
      "Revisão concluída",
    ]);
    expect(documentState({ ...file, status: "unavailable" })).toEqual([
      "Documento indisponível",
    ]);
    expect(documentState({ ...file, is_expired: true })).toEqual([
      "Documento indisponível",
    ]);
    expect(
      documentState({
        ...file,
        is_bank: false,
        category: "unclassified",
        document_type: "unknown",
      }),
    ).toEqual(["Documento não identificado"]);
    expect(
      documentState({
        ...file,
        is_bank: false,
        category: "unclassified",
        document_type: "unknown",
        verification: { status: "attention", version: 1 },
      } as DocumentItem),
    ).toEqual(["Documento não identificado", "Precisa de atenção"]);
    const support = {
      ...file,
      is_bank: false,
      category: "unclassified",
      document_type: "support_document",
    } as DocumentItem;
    expect(documentState(support)).toEqual(["Documento disponível"]);
    expect(documentKind(support)).toBe("Documento de apoio");
    expect(
      documentState({
        ...file,
        bank_reviewed: true,
        verification: { status: "attention", version: 1 },
      } as DocumentItem),
    ).toEqual([
      "Extrato convertido",
      "Revisão concluída",
      "Precisa de atenção",
    ]);
  });
  it("searches later and sparse API pages, preserving the filter and signal", async () => {
    const list = vi
      .fn()
      .mockResolvedValueOnce({ items: [], next_cursor: "a" })
      .mockResolvedValueOnce({ items: [file], next_cursor: "b" })
      .mockResolvedValueOnce({
        items: [{ ...file, job_id: "last", filename: "Nota café.pdf" }],
        next_cursor: null,
      });
    const signal = new AbortController().signal;
    const result = await searchDocuments(
      { list },
      "category=all&client_id=c",
      "cafe",
      signal,
    );
    expect(result.map((item) => item.job_id)).toEqual(["last"]);
    expect(list).toHaveBeenLastCalledWith(
      "category=all&client_id=c&cursor=b",
      signal,
    );
  });
  it("never presents an incomplete search as complete after an API failure", async () => {
    const service: DocumentsService = {
      list: vi
        .fn()
        .mockResolvedValueOnce({ items: [file], next_cursor: "a" })
        .mockRejectedValueOnce(new Error("offline")),
    };
    await expect(
      searchDocuments(
        service,
        "category=all",
        "extrato",
        new AbortController().signal,
      ),
    ).rejects.toThrow("offline");
  });
});
