import { describe, expect, it } from "vitest";
import {
  initialCentral,
  importExamples,
  decideRelation,
  updateMovement,
  undoCorrection,
  remainingInvoice,
  tasks,
  updateRelation,
  resolveDuplicate,
  undoRelationCorrection,
  addRelation,
} from "./model";

describe("Experimento D: evidência, incerteza e decisões reversíveis", () => {
  it("mantém pagamento, comprovante e nota como informações diferentes", () => {
    const s = initialCentral();
    expect(s.movements.find((m) => m.id === "m-supplier")?.amount).toBe(
      -125000,
    );
    expect(s.documents.find((d) => d.id === "f-supplier")?.amount).toBe(125000);
    expect(
      s.relations.filter((r) => r.movementId === "m-supplier"),
    ).toHaveLength(2);
    expect(
      s.relations
        .filter((r) => r.movementId === "m-supplier")
        .every((r) => r.status === "suggested"),
    ).toBe(true);
  });
  it("explica a taxa sem criar uma saída bancária de R$ 30", () => {
    const s = initialCentral();
    const report = s.documents.find((d) => d.id === "r-sales")!;
    expect(report.amount - report.fee!).toBe(97000);
    expect(s.movements.find((m) => m.id === "m-sales")?.amount).toBe(97000);
    expect(s.movements.some((m) => m.id === "m-sales-fee")).toBe(false);
  });
  it("mostra 300 não relacionados, preserva parcelas e não duplica o valor do comprovante", () => {
    let s = initialCentral();
    expect(remainingInvoice(s, "f-partial")).toBe(30000);
    expect(remainingInvoice(s, "f-installments")).toBe(0);
    s = decideRelation(s, "rel-supplier-invoice", "confirmed");
    s = decideRelation(s, "rel-supplier-receipt", "confirmed");
    expect(remainingInvoice(s, "f-supplier")).toBe(0);
  });
  it("não duplica movimentos ao receber o mesmo extrato e não confirma sugestões na importação", () => {
    const original = initialCentral();
    const duplicate = importExamples(original, ["duplicate-statement"]);
    expect(duplicate.state.movements).toHaveLength(original.movements.length);
    expect(duplicate.result.duplicates).toHaveLength(1);
    const imported = importExamples(original, [
      "late-invoice",
      "bank-ofx",
      "sales-csv",
      "costs-xlsx",
    ]);
    expect(imported.state.documents.some((d) => d.id === "f-late")).toBe(true);
    expect(
      imported.state.relations.find((r) => r.id === "rel-late")?.status,
    ).toBe("suggested");
    const repeated = importExamples(imported.state, [
      "late-invoice",
      "bank-ofx",
      "sales-csv",
      "costs-xlsx",
    ]);
    expect(repeated.state.movements).toHaveLength(
      imported.state.movements.length,
    );
    expect(repeated.result.duplicates).toHaveLength(4);
  });
  it("registra confirmar, rejeitar e desfazer sem apagar histórico", () => {
    let s = decideRelation(
      initialCentral(),
      "rel-supplier-invoice",
      "confirmed",
    );
    expect(s.history.at(-1)?.title).toContain("confirmada");
    s = decideRelation(s, "rel-supplier-invoice", "suggested");
    expect(remainingInvoice(s, "f-supplier")).toBe(125000);
    s = decideRelation(s, "rel-supplier-invoice", "rejected");
    expect(s.history).toHaveLength(3);
    expect(
      s.relations.find((r) => r.id === "rel-supplier-invoice")?.status,
    ).toBe("rejected");
  });
  it("corrige e desfaz o valor extraído preservando a origem", () => {
    const original = initialCentral();
    const source = original.sources.find((s) => s.id === "source-forma")!;
    const corrected = updateMovement(
      original,
      "m-correction",
      { amount: -87000 },
      "Valor conferido no original",
    );
    expect(corrected.sources.find((s) => s.id === source.id)).toEqual(source);
    expect(tasks(corrected).some((t) => t.id === "value-m-correction")).toBe(
      false,
    );
    const restored = undoCorrection(corrected, "m-correction");
    expect(
      restored.movements.find((m) => m.id === "m-correction")?.amount,
    ).toBe(-78000);
    expect(restored.history.at(-1)?.title).toContain("desfeita");
  });
  it("não classifica transferências como receita ou despesa", () => {
    const s = initialCentral();
    expect(s.movements.find((m) => m.id === "m-transfer-out")?.nature).toBe(
      "unknown",
    );
    const confirmed = decideRelation(s, "rel-transfer", "confirmed");
    expect(
      confirmed.movements.find((m) => m.id === "m-transfer-out")?.nature,
    ).toBe("transfer");
    expect(
      confirmed.movements.find((m) => m.id === "m-transfer-in")?.amount,
    ).toBe(250000);
    const undone = decideRelation(confirmed, "rel-transfer", "suggested");
    expect(
      undone.movements.find((m) => m.id === "m-transfer-out")?.nature,
    ).toBe("unknown");
  });
  it("impede usar o mesmo pagamento integral para duas notas diferentes", () => {
    const confirmed = decideRelation(
      initialCentral(),
      "rel-equal-a",
      "confirmed",
    );
    expect(() => decideRelation(confirmed, "rel-equal-b", "confirmed")).toThrow(
      /disponível/,
    );
    expect(() =>
      updateRelation(confirmed, "rel-equal-b", "f-equal-b", 999999),
    ).toThrow(/disponível/);
  });
  it("mantém o original de uma cópia suspeita e permite restaurá-la", () => {
    const s = initialCentral();
    const marked = resolveDuplicate(s, "receipt-copy", "copy");
    expect(marked.sources).toEqual(s.sources);
    expect(
      marked.documents.find((d) => d.id === "receipt-copy")?.duplicate,
    ).toBe("copy");
    expect(
      resolveDuplicate(marked, "receipt-copy", "suspected").documents.find(
        (d) => d.id === "receipt-copy",
      )?.duplicate,
    ).toBe("suspected");
  });
  it("exige desfazer relações confirmadas antes de excluir uma cópia da seleção", () => {
    const confirmed = addRelation(
      initialCentral(),
      "m-supplier",
      "receipt-copy",
      0,
    );
    expect(() => resolveDuplicate(confirmed, "receipt-copy", "copy")).toThrow(
      /Desfaça as relações confirmadas/,
    );
    const relation = confirmed.relations.find(
      (r) => r.documentId === "receipt-copy",
    )!;
    const undone = decideRelation(confirmed, relation.id, "suggested");
    expect(
      resolveDuplicate(undone, "receipt-copy", "copy").documents.find(
        (d) => d.id === "receipt-copy",
      )?.duplicate,
    ).toBe("copy");
  });
  it("restaura a parcela e o documento anteriores ao desfazer a correção de uma relação", () => {
    const original = initialCentral();
    const corrected = updateRelation(
      original,
      "rel-supplier-invoice",
      "f-supplier",
      100000,
    );
    expect(remainingInvoice(corrected, "f-supplier")).toBe(25000);
    const restored = undoRelationCorrection(corrected, "rel-supplier-invoice");
    expect(
      restored.relations.find((r) => r.id === "rel-supplier-invoice"),
    ).toEqual(original.relations.find((r) => r.id === "rel-supplier-invoice"));
    expect(restored.history).toHaveLength(2);
  });
});
