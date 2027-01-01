import { expect, it } from "vitest";
import {
  reviewWarningText,
  reviewFields,
  fieldReviewWarnings,
  documentReviewWarnings,
} from "./review-warnings";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { runInNewContext } from "node:vm";

it.each(["amount_inferred_from_balances", "amount_sign_from_printed_balances"])(
  "localiza a estimativa por saldo no campo financeiro (%s)",
  (code) => {
    expect(reviewFields([code], -100)).toEqual(["debit"]);
    expect(reviewFields([code], 100)).toEqual(["credit"]);
    expect(reviewWarningText([code])).toContain("diferença entre os saldos");
    expect(reviewWarningText([code])).toContain("PDF");
  },
);

it("Free renderiza 42 linhas sem alertas repetidos e conserva uma divergência localizada", () => {
  const source = readFileSync(
    resolve(process.cwd(), "../frontend/ofx-convert.js"),
    "utf8",
  );
  const rows = Array.from({ length: 42 }, (_, i) => ({
    rowId: `row_${i}`,
    description: `Movimento ${i}`,
    amount: 10,
    warning_types: ["manual_review_recommended"],
  }));
  const page = document.implementation.createHTMLDocument();
  page.body.innerHTML =
    '<h2 id="review-title">Revisão</h2><h2 id="download-title">Baixar</h2>';
  const reviewRows = document.createElement("tbody");
  const render = runInNewContext(
    `${source.slice(
      source.indexOf("  function renderRows()"),
      source.indexOf("  function restoreViewFromState("),
    )}; renderRows;`,
    {
      state: { previewRows: rows },
      document: page,
      batchLabel: () => "2 de 3 · extrato.pdf",
      reviewRows,
      addRowBtn: null,
      syncRowEditor: () => {},
      financialDocument: () => null,
      isOpeningBalanceRow: () => false,
      buildDisplayedRunningBalances: () => rows.map(() => null),
      isRowChanged: () => false,
      getCreditAmount: () => 10,
      getDebitAmount: () => null,
      formatCurrency: String,
      formatDate: String,
      escapeAttr: String,
      isDraftRowId: () => false,
    },
  );
  render();
  expect(reviewRows.querySelectorAll("tr")).toHaveLength(42);
  expect(reviewRows.querySelectorAll(".row-has-warning")).toHaveLength(0);
  rows[8].warning_types.push(
    "balance_consistency_failed",
    "ocr_description_confidence_unconfirmed",
  );
  render();
  expect(page.getElementById("review-title")?.textContent).toBe(
    "Revisão · 2 de 3 · extrato.pdf",
  );
  expect(page.getElementById("download-title")?.textContent).toBe(
    "Baixar · 2 de 3 · extrato.pdf",
  );
  expect(reviewRows.querySelectorAll(".row-has-warning")).toHaveLength(1);
  expect(reviewRows.querySelector(".row-has-warning")).toHaveTextContent(
    "Movimento 8",
  );
  expect(
    reviewRows.querySelector('[data-label="Histórico"] .row-warning-badge'),
  ).toHaveAccessibleName("Histórico a conferir");
  expect(
    reviewRows.querySelector('[data-label="Saldo"] .row-warning-badge'),
  ).toHaveAccessibleName("Saldo não confere");
  const summary = reviewRows.querySelector(".row-warning-detail summary");
  expect(summary).toHaveTextContent("Saldo não confere");
  expect(summary).toHaveTextContent("Histórico a conferir");
  expect(reviewRows.querySelector(".row-warning-detail")).toHaveTextContent(
    "Confira o histórico no PDF",
  );
  rows[8].warning_types = ["future_code"];
  render();
  expect(reviewRows.querySelector(".row-warning-badge")).toBeNull();
  expect(reviewRows.querySelector(".row-warning-detail")).toHaveTextContent(
    "Compare esta linha com o original",
  );
  rows[8].warning_types = [
    "ocr_direction_from_printed_shape",
    "ocr_position_from_printed_shape",
    "ocr_decimal_separator_recovered",
  ];
  render();
  expect(reviewRows.querySelectorAll(".row-warning-badge")).toHaveLength(2);
  expect(reviewRows.querySelector('[data-label="Crédito"] button')).toHaveAccessibleName(
    "Sinal a conferir · Centavos a conferir",
  );
  expect(reviewRows.querySelector('[data-label="Saldo"] button')).toHaveAccessibleName(
    "Saldo a conferir",
  );
});

it("mantém a recomendação genérica no documento sem suspeitar de campos", () => {
  expect(reviewFields(["manual_review_recommended"], 10)).toEqual([]);
  expect(
    reviewFields(
      ["manual_review_recommended", "ocr_amount_confidence_unconfirmed"],
      -10,
    ),
  ).toEqual(["debit"]);
  expect(
    reviewFields(
      ["manual_review_recommended", "balance_consistency_failed"],
      10,
    ),
  ).toEqual(["balance"]);
});

it("Free e PRO distinguem avisos do documento de alertas concretos da mesma forma", () => {
  const source = readFileSync(
    resolve(process.cwd(), "../frontend/ofx-convert.js"),
    "utf8",
  );
  const start = source.indexOf("  function fieldReviewWarnings(");
  expect(start).toBeGreaterThan(-1);
  const end = source.indexOf("  function mapWarningTypeLabel(", start);
  const free = runInNewContext(
    `${source.slice(start, end)}; fieldReviewWarnings;`,
  ) as (codes: string[]) => string[];
  for (const code of [
    ...documentReviewWarnings,
    "manual_review_recommended",
    "balance_consistency_failed",
    "ocr_date_confidence_unconfirmed",
    "ocr_amount_confidence_unconfirmed",
    "ocr_description_confidence_unconfirmed",
    "ocr_reference_confidence_unconfirmed",
    "ambiguous_amount",
    "unknown_warning",
  ]) {
    const warnings = ["manual_review_recommended", code];
    expect(Array.from(free(warnings))).toEqual(fieldReviewWarnings(warnings));
  }
});

it("explica referência compartilhada sem sugerir que o valor está errado", () => {
  const message = reviewWarningText([
    "manual_review_recommended",
    "shared_operation_reference",
  ]);
  expect(message).toContain("não comprova duplicidade");
  expect(message).toContain("preservados");
});

it.each([
  [
    "ocr_description_confidence_unconfirmed",
    "description",
    "Histórico",
    "o histórico",
  ],
  [
    "ocr_reference_confidence_unconfirmed",
    "documentNumber",
    "Documento",
    "o número do documento",
  ],
])(
  "Free e PRO apontam somente o campo de leitura incerta (%s)",
  (code, field, label, target) => {
    const source = readFileSync(
      resolve(process.cwd(), "../frontend/ofx-convert.js"),
      "utf8",
    );
    const free = runInNewContext(
      `${source.slice(
        source.indexOf("  function mapWarningTypeLabel("),
        source.indexOf("  function restoreViewFromState("),
      )}; [mapWarningTypeLabel, mapWarningTypeExplanation];`,
    ) as ((value: string) => string)[];
    const warnings = ["manual_review_recommended", code];
    expect(free[0](code)).toBe(`${label} a conferir`);
    for (const message of [free[1](code), reviewWarningText(warnings)]) {
      expect(message).toContain(`Confira ${target} no PDF`);
      expect(message).not.toMatch(/valor|crédito|débito|data/i);
    }
    for (const amount of [-5, 5])
      expect(reviewFields(warnings, amount)).toEqual([field]);
  },
);

it("preserva a prioridade do saldo e identifica também a dúvida no histórico", () => {
  const codes = [
    "ocr_description_confidence_unconfirmed",
    "balance_consistency_failed",
  ];
  expect(reviewFields(codes, -5)).toEqual(["description", "balance"]);
  expect(reviewWarningText(codes)).toMatch(
    /^Saldo não confere.*Confira o histórico no PDF/,
  );
});

it("prioriza divergência real mesmo com referência compartilhada", () => {
  expect(
    reviewWarningText([
      "shared_operation_reference",
      "balance_consistency_failed",
    ]),
  ).toContain("Saldo não confere");
});

it.each([
  ["ocr_description_confidence_unconfirmed", "letras ou números"],
  ["ocr_reference_confidence_unconfirmed", "referência"],
  ["ocr_date_confidence_unconfirmed", "dia, o mês e o ano"],
  ["ocr_amount_confidence_unconfirmed", "centavos"],
  ["ocr_decimal_separator_recovered", "centavos"],
  ["ocr_merged_direction_separated", "sinal do lançamento e o saldo"],
  ["amount_sign_from_explicit_pix_label", "entrada ou saída"],
  ["position_interval_mismatch", "intervalo"],
  ["daily_position_date_unconfirmed", "saldo diário"],
  ["native_amount_overlap", "sobre o valor"],
])(
  "mantém instrução e alcance equivalentes no Free e PRO (%s)",
  (code, detail) => {
    const source = readFileSync(
      resolve(process.cwd(), "../frontend/ofx-convert.js"),
      "utf8",
    );
    const explain = runInNewContext(
      source.slice(
        source.indexOf("  function mapWarningTypeExplanation("),
        source.indexOf("  function restoreViewFromState("),
      ) + "; mapWarningTypeExplanation;",
    );
    const message = reviewWarningText([code]);
    expect(message).toContain(detail);
    expect(explain(code)).toBe(message);
    if (code.startsWith("ocr_")) {
      expect(message).toContain("leitura automática");
      expect(message).toContain("Se estiver");
    }
  },
);

it("não perde inferências concorrentes nem repete o mesmo aviso", () => {
  const text = reviewWarningText([
    "ocr_description_confidence_unconfirmed",
    "amount_sign_from_printed_balances",
    "balance_consistency_failed",
    "ocr_description_confidence_unconfirmed",
  ]);
  expect(text).toMatch(
    /^Saldo não confere.*diferença entre os saldos.*histórico/,
  );
  expect(text.match(/Confira o histórico/g)).toHaveLength(1);
});
