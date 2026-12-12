import { describe, it, expect } from "vitest";
import {
  accounts,
  companies,
  seed,
  initialFinance,
  months,
  rowsFor,
  totals,
  position,
  coverage,
  selectRows,
  groupRows,
  importStatements,
  updateMovement,
  undoEdit,
  contextFor,
  statements,
  rawMovements,
} from "./model";

describe("E.1 — consistência dos dados e dos recortes financeiros", () => {
  it("gera três empresas, seis meses e mais de mil movimentos coerentes com os extratos", () => {
    expect(companies).toHaveLength(3);
    expect(months).toHaveLength(6);
    expect(rawMovements.length).toBeGreaterThan(1000);
    for (const source of statements) {
      const rows = rawMovements.filter((r) => r.sourceId === source.id);
      expect(source.opening + totals(rows).net).toBe(source.closing);
      expect(rows.at(-1)?.balance).toBe(source.closing);
    }
    expect(accounts).toHaveLength(6);
  });
  it("saldo inicial mais variação explica o saldo final em cada período completo", () => {
    const s = initialFinance();
    for (const month of months) {
      const ctx = contextFor("aurora", month);
      const p = position(s, ctx);
      expect(p.complete).toBe(true);
      expect(p.opening! + totals(rowsFor(s, ctx)).net).toBe(p.closing);
      expect(p.calculated).toBe(p.closing);
    }
  });
  it("separa transferências, mantém seus dois lados e não modifica o saldo ao filtrar categorias", () => {
    const s = initialFinance();
    const rows = rowsFor(s, contextFor("aurora", "2026-11"));
    const t = totals(rows);
    expect(t.transferIn).toBe(t.transferOut);
    expect(t.net).toBe(t.externalIn - t.externalOut);
    const single = totals(rows.filter((r) => r.accountId === "aurora-1"));
    expect(single.transferOut).toBeGreaterThan(0);
    expect(single.net).toBe(
      single.externalIn -
        single.externalOut +
        single.transferIn -
        single.transferOut,
    );
  });
  it("não trata cobertura parcial ou conta ausente como saldo zero", () => {
    const s = initialFinance();
    const partial = contextFor("forma", "2026-08");
    expect(coverage(s, partial).complete).toBe(false);
    expect(position(s, partial).closing).toBeNull();
    expect(position(s, partial).calculated).toBeNull();
    const missing = contextFor("flora", "2026-11");
    expect(position(s, missing).closing).toBeNull();
    expect(
      coverage(s, missing).gaps.some(
        (g) => g.from === "2026-11-01" && g.to === "2026-11-30",
      ),
    ).toBe(true);
  });
  it("importar os complementos restaura cobertura e repetir não duplica movimentos", () => {
    const s = initialFinance();
    const added = importStatements(s, seed.missing);
    expect(added.added).toHaveLength(2);
    expect(position(added.state, contextFor("forma", "2026-08")).complete).toBe(
      true,
    );
    expect(position(added.state, contextFor("flora", "2026-11")).complete).toBe(
      true,
    );
    const repeated = importStatements(added.state, seed.missing);
    expect(repeated.added).toHaveLength(0);
    expect(repeated.duplicates).toHaveLength(2);
    expect(repeated.state.imported).toEqual(added.state.imported);
  });
  it("busca e filtros combinam descrição, data, contraparte, conta e valor; grupos recompõem o total", () => {
    const s = initialFinance();
    const rows = rowsFor(s, contextFor("aurora", "2026-11"));
    const sample = rows.find(
      (r) => r.counterparty === "Papelaria Ponto & Linha",
    )!;
    for (const query of [
      "papelaria",
      "1250,00",
      sample.date.split("-").reverse().join("/"),
    ])
      expect(
        selectRows(rows, { ...s.table, query }).some((r) => r.id === sample.id),
      ).toBe(true);
    const selected = selectRows(rows, {
      ...s.table,
      direction: "out",
      category: sample.category,
    });
    expect(
      selected.every((r) => r.amount < 0 && r.category === sample.category),
    ).toBe(true);
    const groups = groupRows(rows, "category");
    expect(groups.reduce((n, g) => n + g.totals.net, 0)).toBe(totals(rows).net);
    expect(groups.reduce((n, g) => n + g.rows.length, 0)).toBe(rows.length);
  });
  it("uma correção mantém o valor bancário original, atualiza totais e pode ser desfeita", () => {
    const s = initialFinance();
    const ctx = contextFor("aurora", "2026-11");
    const row = rowsFor(s, ctx).find(
      (r) => r.counterparty === "Papelaria Ponto & Linha",
    )!;
    const changed = updateMovement(s, row.id, {
      amount: -120000,
      counterparty: "Papelaria Ponto & Linha Ltda.",
    });
    expect(position(changed, ctx).closing).toBe(position(s, ctx).closing);
    expect(position(changed, ctx).difference).toBe(5000);
    expect(
      rowsFor(changed, ctx).find((r) => r.id === row.id)?.originalAmount,
    ).toBe(-125000);
    expect(undoEdit(changed, row.id).edits[row.id]).toEqual(s.edits[row.id]);
  });
  it("rejeita valores inválidos e preserva transferências conhecidas", () => {
    const s = initialFinance();
    const row = rowsFor(s, contextFor("aurora", "2026-11"))[0];
    expect(() => updateMovement(s, row.id, { amount: NaN })).toThrow();
    expect(() => updateMovement(s, row.id, { amount: 0 })).toThrow();
    const transfer = rawMovements.find((r) => r.transfer)!;
    expect(() => updateMovement(s, transfer.id, { amount: 1 })).toThrow(
      /transferência/i,
    );
  });
});
