import { expect, it, vi } from "vitest";
import { editDocument, initialWork } from "./model";

it("preserva o PDF original depois de reclassificar e reabrir o documento", async () => {
  const state = initialWork();
  const doc = state.docs.find((d) => d.id === "receipt")!;
  const original = (await import("./files")).originalData(doc);
  const edited = editDocument(state, doc.id, {
    kind: "invoice",
    fields: { ...doc.fields, party: "Participante conferido", amount: 10000 },
  });
  // A new module instance reproduces a browser reload, without the PDF cache.
  vi.resetModules();
  const reopened = (await import("./files")).originalData(
    edited.docs.find((d) => d.id === doc.id)!,
  );
  expect(reopened).toBe(original);
});
