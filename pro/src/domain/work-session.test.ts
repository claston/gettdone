import { describe, expect, it } from "vitest";
import {
  clearWorkSessions,
  readWorkSession,
  saveWorkSession,
  workState,
} from "./work-session";
import type { DocumentItem } from "@/data/documents-service";

describe("sessão de trabalho", () => {
  it("preserva a ordem transversal e isola operadores", () => {
    const session = {
      version: 1 as const,
      items: [
        { jobId: "j2", batchId: "b2", clientId: "c2", filename: "b.pdf" },
        { jobId: "j1", batchId: "b1", clientId: null, filename: "a.pdf" },
      ],
      active: "j1",
      deferred: ["j2"],
      query: "month=unknown&q=teste",
      scroll: 400,
    };
    saveWorkSession("owner", session);
    expect(readWorkSession("other")).toBeNull();
    expect(readWorkSession("owner")).toEqual(session);
    clearWorkSessions();
    expect(readWorkSession("owner")).toBeNull();
  });
  it("não cria pendência de associação para apoio conferido", () => {
    expect(
      workState({
        status: "completed",
        is_bank: false,
        manual_association: false,
        verification: { status: "verified" },
      } as DocumentItem),
    ).toBe("reviewed");
  });
  it("não confunde revisão com elegibilidade financeira", () => {
    expect(
      workState({
        status: "completed",
        is_bank: true,
        bank_reviewed: true,
      } as DocumentItem),
    ).toBe("reviewed");
  });
});
