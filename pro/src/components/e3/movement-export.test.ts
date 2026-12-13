import { expect, it } from "vitest";
import { movementCsv } from "./movement-export";
import type { FinancialReport } from "./api";
it("preserves signed monetary values and neutralizes spreadsheet formulas in uploaded text", () => {
  const row = {
    date: "2026-10-02",
    description: '=HYPERLINK("x")',
    account_id: "a",
    amount: "-25.25",
    currency: "BRL",
    source: { filename: "+SUM(1).csv" },
  } as FinancialReport["movements"][number];
  const csv = movementCsv([row], [{ id: "a", label: "@bank" }]);
  expect(csv).toContain('"\'=HYPERLINK(""x"")"');
  expect(csv).toContain('"\'@bank"');
  expect(csv).toContain('"-25.25"');
  expect(csv).toContain('"\'+SUM(1).csv"');
});
