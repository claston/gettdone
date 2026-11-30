import { describe, expect, it } from "vitest";
import {
  clients,
  createSeed,
  discrepancy,
  pendingReason,
  canConfirm,
  inferFile,
  prepareExport,
} from "./data";

describe("base fictícia comum às três alternativas", () => {
  it("preserva as quantidades e os casos de pesquisa solicitados", () => {
    const docs = createSeed();
    expect(clients).toHaveLength(8);
    expect(docs).toHaveLength(54);
    expect(docs.filter((d) => d.kind === "statement")).toHaveLength(24);
    expect(docs.filter((d) => d.kind === "receipt")).toHaveLength(18);
    expect(docs.filter((d) => d.kind === "invoice")).toHaveLength(12);
    expect(docs.filter((d) => !d.clientId)).toHaveLength(3);
    expect(docs.filter((d) => !d.month)).toHaveLength(4);
    expect(docs.filter((d) => discrepancy(d) !== 0)).toHaveLength(2);
    expect(docs.some((d) => d.reviewed)).toBe(true);
    expect(docs.some((d) => !d.reviewed)).toBe(true);
    expect(
      new Set(
        docs
          .filter((d) => d.clientId === "c1")
          .map((d) => d.account)
          .filter(Boolean),
      ).size,
    ).toBeGreaterThan(1);
  });
  it("não libera confirmação com identificação incompleta ou diferença de valor", () => {
    const docs = createSeed();
    expect(canConfirm(docs[0])).toBe(false);
    expect(pendingReason(docs[0])).toBe("Conferir diferença");
    const corrected = {
      ...docs[0],
      transactions: structuredClone(docs[0].originalTransactions),
    };
    expect(discrepancy(corrected)).toBe(0);
    expect(canConfirm(corrected)).toBe(true);
    expect(canConfirm({ ...corrected, month: "" })).toBe(false);
    expect(canConfirm({ ...corrected, clientId: "" })).toBe(false);
  });
  it("reconhece apenas informações presentes no nome do arquivo", () => {
    expect(inferFile("cafe-aurora_extrato_2026-11.pdf")).toMatchObject({
      clientId: "c1",
      kind: "statement",
      month: "2026-11",
    });
    expect(inferFile("scan_001.pdf")).toEqual({
      clientId: "",
      kind: "",
      month: "",
    });
  });
  it("explicita exclusões e separa formatos sem misturar contas em OFX", () => {
    const docs = createSeed();
    const chosen = [docs[0], ...docs.filter((d) => d.reviewed).slice(0, 8)];
    const prepared = prepareExport(chosen, "ofx");
    expect(prepared.excluded.some((d) => d.id === docs[0].id)).toBe(true);
    expect(
      prepared.included.every((d) => d.kind === "statement" && d.reviewed),
    ).toBe(true);
    expect(prepared.included.length + prepared.excluded.length).toBe(
      chosen.length,
    );
    expect(prepareExport(chosen, "zip").included).toHaveLength(
      chosen.length - 1,
    );
  });
});
