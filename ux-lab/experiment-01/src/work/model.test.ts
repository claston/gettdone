import { describe, expect, it } from "vitest";
import {
  initialWork,
  reviewDocument,
  sendDocuments,
  editDocument,
  financialState,
  pendingReason,
  updateFinancial,
  initialExamples,
  importExamples,
} from "./model";
import { allRows } from "../finance/model";

describe("Documentos → conferência → Financeiro", () => {
  it("receber, identificar e conferir não incorpora movimentos", () => {
    let s = initialWork();
    const before = allRows(financialState(s)).length;
    const doc = s.docs.find((d) => d.id === "aurora-ready")!;
    s = reviewDocument(s, doc.id);
    expect(allRows(financialState(s))).toHaveLength(before);
    s = sendDocuments(s, [doc.id]);
    expect(allRows(financialState(s))).toHaveLength(before + doc.rows.length);
    expect(sendDocuments(s, [doc.id]).deliveries).toEqual(s.deliveries);
  });
  it("preserva a revisão aceita até confirmar a atualização com motivo", () => {
    let s = initialWork();
    const doc = s.docs.find((d) => s.deliveries.some((x) => x.docId === d.id))!;
    const row = doc.rows[0];
    s = editDocument(s, doc.id, {
      rows: doc.rows.map((r) =>
        r.id === row.id ? { ...r, description: "Descrição conferida" } : r,
      ),
    });
    expect(
      allRows(financialState(s)).find((r) => r.id === row.id)?.description,
    ).toBe(row.description);
    expect(() => updateFinancial(s, doc.id, "")).toThrow();
    s = updateFinancial(s, doc.id, "Conferência do histórico no extrato");
    expect(
      allRows(financialState(s)).find((r) => r.id === row.id)?.description,
    ).toBe("Descrição conferida");
    expect(
      s.docs.find((d) => d.id === doc.id)?.rows[0].originalDescription,
    ).toBe(row.originalDescription);
    expect(s.history.at(-1)?.reason).toContain("histórico");
    expect(s.history.at(-1)?.before?.rows[0].description).toBe(row.description);
    expect(s.history.at(-1)?.after?.rows[0].description).toBe(
      "Descrição conferida",
    );
  });
  it("bloqueia identificação conflitante, revisão incompleta e seleção mista", () => {
    const s = initialWork();
    expect(() => sendDocuments(s, ["flora-difference"])).toThrow();
    expect(() => sendDocuments(s, ["aurora-ready", "receipt"])).toThrow();
    const changed = editDocument(s, "aurora-ready", {
      companyId: "forma",
      accountId: "forma-1",
    });
    expect(
      pendingReason(changed.docs.find((d) => d.id === "aurora-ready")!),
    ).toContain("origem");
  });
  it("mantém a diferença de saldo e impede confirmar como conferido", () => {
    const s = initialWork();
    expect(() => reviewDocument(s, "flora-difference")).toThrow(/diferença/);
    const d = s.docs.find((d) => d.id === "flora-difference")!;
    const fixed = editDocument(s, d.id, {
      rows: d.rows.map((r) => ({ ...r, amount: r.originalAmount })),
    });
    expect(
      reviewDocument(fixed, d.id).docs.find((x) => x.id === d.id)
        ?.reviewedVersion,
    ).toBe(2);
  });
  it("importar novamente os exemplos não duplica documentos nem envios", () => {
    const s = initialWork();
    const once = importExamples(
      s,
      initialExamples.map((d) => d.id),
    );
    const twice = importExamples(
      once,
      initialExamples.map((d) => d.id),
    );
    expect(twice.docs).toEqual(once.docs);
    expect(twice.deliveries).toEqual(s.deliveries);
  });
  it("guarda o original uma única vez ao registrar ajustes de um arquivo recebido", () => {
    const s = initialWork();
    const doc = s.docs.find((d) => d.id === "receipt")!;
    doc.originalData = "data:text/plain;base64,T3JpZ2luYWw=";
    const next = editDocument(s, doc.id, { note: "Conferido com o cliente" });
    expect(next.docs.find((d) => d.id === doc.id)?.originalData).toBe(
      doc.originalData,
    );
    expect(next.history.at(-1)?.before?.originalData).toBeUndefined();
    expect(next.history.at(-1)?.after?.originalData).toBeUndefined();
    expect(next.history.at(-1)?.after?.note).toBe("Conferido com o cliente");
  });
});
