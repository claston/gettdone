import { describe, expect, it } from "vitest";
import {
  initialIntegrated,
  receiveExamples,
  incorporate,
  reviewPreparation,
  editPreparedRow,
  importProblem,
  archiveFiles,
  addAccount,
  allRows,
  position,
  coverage,
  originalRows,
  sourceTemplates,
  examples,
  updateMovement,
  selectRows,
  groupRows,
} from "./model";
import { initialFinance, rowsFor as e1Rows } from "../finance/model";

describe("E.2 — conversão, documentos e incorporação financeira", () => {
  it("converte os exemplos sem importar nem alterar E.1", () => {
    const initial = initialIntegrated();
    const converted = receiveExamples(
      initial,
      examples.map((f) => f.id),
      "converter",
    );
    expect(allRows(initial)).toHaveLength(1277);
    expect(allRows(converted)).toEqual(allRows(initial));
    expect(converted.conversionIds).toHaveLength(8);
    expect(Object.keys(converted.preparations)).toHaveLength(5);
    expect(e1Rows(initialFinance(), initialFinance().context)).toHaveLength(
      444,
    );
  });
  it("importa o complemento e atualiza movimentos, saldos, cobertura e arquivo consultável", () => {
    const s = receiveExamples(
      initialIntegrated(),
      ["forma-complemento"],
      "converter",
    );
    const result = incorporate(s, ["forma-complemento"]);
    expect(result.added).toEqual(["forma-complemento"]);
    expect(result.movementCount).toBe(18);
    const ctx = {
      companyId: "forma",
      accountIds: [],
      from: "2026-08-01",
      to: "2026-08-31",
    };
    expect(coverage(result.state, ctx).complete).toBe(true);
    const p = position(result.state, ctx);
    expect(p.opening! + p.totals.net).toBe(p.closing);
    expect(result.state.documentIds).toContain("forma-complemento");
  });
  it("exige corrigir a divergência e confirmar a revisão antes de importar", () => {
    let s = receiveExamples(
      initialIntegrated(),
      ["flora-correcao"],
      "converter",
    );
    const prep = s.preparations["flora-correcao"];
    const original = originalRows.find((r) => r.sourceId === prep.sourceId)!;
    expect(importProblem(s, "flora-correcao")).toMatch(/diferença/i);
    expect(incorporate(s, ["flora-correcao"]).movementCount).toBe(0);
    s = editPreparedRow(s, "flora-correcao", original.id, {
      amount: original.amount,
    });
    expect(importProblem(s, "flora-correcao")).toMatch(/revisão/i);
    s = reviewPreparation(s, "flora-correcao");
    const result = incorporate(s, ["flora-correcao"]);
    expect(result.movementCount).toBe(37);
    expect(result.state.history.some((h) => h.movementId === original.id)).toBe(
      true,
    );
    expect(originalRows.find((r) => r.id === original.id)).toEqual(original);
  });
  it("conta não identificada impede importação, mas não a conversão independente", () => {
    let s = receiveExamples(initialIntegrated(), ["aurora-conta"], "converter");
    expect(importProblem(s, "aurora-conta")).toMatch(/conta/i);
    expect(s.preparations["aurora-conta"].sourceId).toBeTruthy();
    const added = addAccount(s, "aurora", "Banco Lago", "9077-2");
    s = added.state;
    s.preparations["aurora-conta"].accountId = added.accountId;
    const result = incorporate(s, ["aurora-conta"]);
    expect(result.added).toHaveLength(1);
    expect(result.state.accounts).toHaveLength(7);
    expect(
      allRows(result.state).filter((r) => r.accountId === added.accountId),
    ).toHaveLength(8);
    const rows = allRows(result.state).filter(
      (r) => r.accountId === added.accountId,
    );
    expect(
      selectRows(rows, { query: "Banco Lago" }, result.state),
    ).toHaveLength(8);
    expect(groupRows(rows, "account", result.state)[0].label).toContain(
      "Banco Lago",
    );
  });
  it("sinaliza uma conta de destino incompatível com os saldos de períodos adjacentes", () => {
    const s = receiveExamples(
      initialIntegrated(),
      ["aurora-maio"],
      "converter",
    );
    s.preparations["aurora-maio"].accountId = "aurora-2";
    expect(importProblem(s, "aurora-maio")).toMatch(/continuidade/i);
    expect(incorporate(s, ["aurora-maio"]).movementCount).toBe(0);
  });
  it("reimportação mantém movimentos e correções já confirmados", () => {
    let s = receiveExamples(
      initialIntegrated(),
      ["aurora-repetido"],
      "converter",
    );
    const id = "aurora-1-2026-11-7";
    s = updateMovement(s, id, { counterparty: "Papelaria revisada" });
    const before = allRows(s);
    const result = incorporate(s, ["aurora-repetido"]);
    expect(result.duplicates).toEqual(["aurora-repetido"]);
    expect(allRows(result.state)).toEqual(before);
    expect(result.state.edits[id]?.counterparty).toBe("Papelaria revisada");
  });
  it("notas, comprovantes e documentos genéricos são organizados sem criar movimentos", () => {
    let s = receiveExamples(
      initialIntegrated(),
      ["nota-flora", "comprovante-forma", "contrato-forma"],
      "converter",
    );
    s = archiveFiles(s, s.conversionIds);
    expect(s.documentIds).toEqual(
      expect.arrayContaining([
        "nota-flora",
        "comprovante-forma",
        "contrato-forma",
      ]),
    );
    expect(Object.keys(s.preparations)).toHaveLength(0);
    expect(allRows(s)).toHaveLength(1277);
    expect(incorporate(s, s.conversionIds).movementCount).toBe(0);
  });
  it("todos os originais sintéticos conservam saldos matematicamente consistentes", () => {
    for (const source of sourceTemplates) {
      const rows = originalRows.filter((r) => r.sourceId === source.id);
      expect(
        source.opening + rows.reduce((n, r) => n + r.originalAmount, 0),
      ).toBe(source.closing);
    }
  });
});
