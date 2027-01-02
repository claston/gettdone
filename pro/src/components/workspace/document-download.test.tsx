import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { DocumentDownload } from "./document-download";
import { download } from "../e3/api";
import type { FinancialDocument } from "@/domain/workspace";
import { mapDocumentReview } from "@/data/http-workspace-repository";

vi.mock("../e3/api", () => ({ download: vi.fn() }));
const conversion = {
  fileName: "extrato.pdf",
  downloadUrl: "/convert-report/analysis?format=ofx&expected_version=7",
};
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(download).mockResolvedValue(undefined);
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
    configurable: true,
    value() {
      this.setAttribute("open", "");
    },
  });
  Object.defineProperty(HTMLDialogElement.prototype, "close", {
    configurable: true,
    value() {
      this.removeAttribute("open");
    },
  });
});

it.each([
  ["OFX", "ofx"],
  ["CSV", "csv"],
  ["Excel", "xlsx"],
])(
  "downloads %s only after selection and preserves the reviewed version",
  async (label, format) => {
    render(<DocumentDownload conversion={conversion} disabled={false} />);
    fireEvent.click(
      screen.getByRole("button", { name: "Baixar" }),
    );
    expect(download).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "OFX" })).toHaveAccessibleDescription(/duplicidades/);
    expect(screen.getByRole("button", { name: "CSV" })).not.toHaveAccessibleDescription(/duplicidades/);
    fireEvent.click(screen.getByRole("button", { name: label }));
    expect(download).toHaveBeenCalledWith(
      `/convert-report/analysis?format=${format}&expected_version=7`,
      `extrato.${format}`,
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  },
);

it("shows the declared period and excluded sections before download", () => {
  const mapped = mapDocumentReview(
    {
      file_type: "pdf",
      closing_balance: 20,
      document_parts: [
        { included_in_statement: true, period: { start_date: "2030-12-24", end_date: "2031-01-08" } },
        { included_in_statement: false, document_type: "additional_entries", role: "recent" },
      ],
    },
    { analysis_id: "a", batch_id: "b", job_id: "j", filename: "teste.pdf" },
  );
  render(<DocumentDownload conversion={mapped} disabled={false} />);
  fireEvent.click(screen.getByRole("button", { name: "Baixar" }));
  expect(screen.getByRole("note")).toHaveTextContent(
    /24\/12\/2030 a 08\/01\/2031.*Últimos Lançamentos.*fora/,
  );
  expect(screen.getByRole("button", { name: "OFX" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "CSV" })).toHaveAccessibleDescription(/Últimos Lançamentos/);
});

it("identifica somente a parcela posterior em cada opção de download", () => {
  const notice = "1 lançamento posterior a 09/03/2032 ficou fora dos arquivos.";
  const mapped = mapDocumentReview(
    {
      file_type: "pdf",
      pdf_processing_metrics: { partial_statement: 1 },
      document_parts: [
        { included_in_statement: true },
        { included_in_statement: false, document_type: "additional_entries", role: "recent",
          reason: "post_period_entries", scope_notice: notice },
      ],
    },
    { analysis_id: "a", batch_id: "b", job_id: "j", filename: "teste.pdf" },
  );
  expect(mapped.reviewWarnings).toContain("post_period_entries");
  render(<DocumentDownload conversion={mapped} disabled={false} />);
  fireEvent.click(screen.getByRole("button", { name: "Baixar" }));
  expect(screen.getByText(notice)).toHaveAttribute("role", "note");
  for (const name of ["OFX", "CSV", "Excel"]) {
    expect(screen.getByRole("button", { name })).toHaveAccessibleDescription(/1 lançamento posterior/);
  }
});

it("offers only supported formats for financial reports", () => {
  const financialDocument = {
    export: { available_formats: ["csv", "xlsx"] },
  } as FinancialDocument;
  render(
    <DocumentDownload
      conversion={{ ...conversion, financialDocument }}
      disabled={false}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Baixar" }));
  expect(
    screen.queryByRole("button", { name: "OFX" }),
  ).not.toBeInTheDocument();
  expect(screen.queryByText(/duplicidades/)).not.toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "CSV" }),
  ).toBeEnabled();
});

it("omits the reimport notice for an empty statement", () => {
  render(
    <DocumentDownload conversion={{ ...conversion, noActivity: true }} disabled={false} />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Baixar" }));
  expect(screen.getByRole("button", { name: "OFX" })).toBeEnabled();
  expect(screen.queryByText(/duplicidades/)).not.toBeInTheDocument();
});

it("keeps the dialog available for retry when download fails", async () => {
  vi.mocked(download).mockRejectedValueOnce(
    new Error("O documento mudou. Atualize a consulta antes de exportar."),
  );
  render(<DocumentDownload conversion={conversion} disabled={false} />);
  fireEvent.click(screen.getByRole("button", { name: "Baixar" }));
  fireEvent.click(screen.getByRole("button", { name: "Excel" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "O documento mudou",
  );
  fireEvent.click(screen.getByRole("button", { name: "Excel" }));
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
});

it.each([
  ["different", null, true],
  ["equal", null, true],
  ["matches_same_day_cash", null, true],
  ["unknown", null, true],
  ["different", 0, false],
  [undefined, null, true],
  [undefined, 0, false],
] as const)(
  "avisa antes do OFX para controle %s e saldo %s",
  (comparison, closing, warned) => {
    const mapped = mapDocumentReview(
      {
        file_type: "pdf",
        document_parts: comparison ? [{ terminal_comparison: comparison }] : [],
        closing_balance: closing,
        pdf_processing_metrics: { balance_bounds_unavailable: comparison ? 1 : 0 },
      },
      { analysis_id: "a", batch_id: "b", job_id: "j", filename: "teste.pdf" },
    );
    render(<DocumentDownload conversion={mapped} disabled={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Baixar" }));
    const ofx = screen.getByRole("button", { name: "OFX" });
    expect(download).not.toHaveBeenCalled();
    if (warned) {
      expect(ofx).toHaveAccessibleDescription(
        /saldo final.*sistemas contábeis.*OFX.*Excel.*CSV/,
      );
    } else {
      expect(screen.queryByText(/sistemas contábeis/)).not.toBeInTheDocument();
    }
    expect(screen.getByRole("button", { name: "CSV" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Excel" })).toBeEnabled();
    fireEvent.click(ofx);
    expect(download).toHaveBeenCalledOnce();
  },
);

it("prevents downloading unsaved edits", () => {
  render(<DocumentDownload conversion={conversion} disabled />);
  expect(
    screen.getByRole("button", { name: "Baixar" }),
  ).toBeDisabled();
});

it("keeps OFX requiring a destination account in the report's account flow", () => {
  const financialDocument = {
    export: {
      available_formats: ["ofx", "csv", "xlsx"],
      requires_destination_account: true,
    },
  } as FinancialDocument;
  render(
    <DocumentDownload
      conversion={{ ...conversion, financialDocument }}
      disabled={false}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Baixar" }));
  expect(
    screen.queryByRole("button", { name: "OFX" }),
  ).not.toBeInTheDocument();
  expect(screen.getByText(/informe a conta de destino/)).toBeVisible();
});

it("distingue o saldo calculado do impresso no PDF multiconta antes de baixar", () => {
  const source = {
    bank_branch: "0017",
    account_number: "12345-6",
    block_id: "A",
    closing_balance: 130,
    account_review: {
      net_change: 10,
      calculated_closing_balance: 140,
      difference: -10,
    },
  };
  const mapped = mapDocumentReview(
    {
      file_type: "pdf",
      preview_transactions: [
        { statement_account: source },
        { statement_account: source },
      ],
    },
    { analysis_id: "a", batch_id: "b", job_id: "j", filename: "teste.pdf" },
  );
  expect(mapped.status).toBe("NEEDS_REVIEW");
  render(<DocumentDownload conversion={mapped} disabled={false} />);
  fireEvent.click(screen.getByRole("button", { name: "Baixar" }));
  expect(screen.getByText(/Conta 12345-6.*140,00.*130,00/)).toHaveTextContent(
    /10,00.*Confira/,
  );
  expect(download).not.toHaveBeenCalled();
});

it("exibe a diferença uma vez por extrato antes do download, inclusive após exclusão", () => {
  const source = {
    ofx_native: true,
    block_id: "A",
    account_number: "0001",
    currency: "EUR",
    ledger_asof: "20261130",
    ofx_review: { net_change: 9.9, outside_end: true },
  };
  const mapped = mapDocumentReview(
    {
      file_type: "ofx",
      preview_transactions: [
        { is_deleted: true, statement_account: source },
        { is_deleted: true, statement_account: source },
      ],
    },
    { analysis_id: "a", batch_id: "b", job_id: "j", filename: "teste.ofx" },
  );
  expect(mapped.status).toBe("NEEDS_REVIEW");
  render(<DocumentDownload conversion={mapped} disabled={false} />);
  fireEvent.click(screen.getByRole("button", { name: "Baixar" }));
  expect(screen.getByText(/Conta 0001.*aumentou.*EUR.*9,90/)).toHaveTextContent(
    /fora do período.*Confira/,
  );
  expect(download).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "OFX" })).toBeEnabled();
});

it("mantém resultado parcial e diferença acessíveis em cada formato", () => {
  render(<DocumentDownload disabled={false} conversion={{
    ...conversion, partialStatement:true,
    reviewGuidance: {
      category: "financial_discrepancy",
      title: "Confira os saldos",
      message: "Há diferença. Ficaram de fora 2 lançamentos futuros. Confira também a agência antes de importar o OFX.",
    },
  }} />);
  fireEvent.click(screen.getByRole("button", { name: "Baixar" }));
  for (const name of ["OFX","CSV","Excel"]) {
    const button=screen.getByRole("button", {name});
    expect(button).toBeEnabled();
    expect(button).toHaveAccessibleDescription(/totais podem estar incompletos.*divergência/);
    expect(button).toHaveAccessibleDescription(/Ficaram de fora 2 lançamentos futuros.*Confira também a agência/);
  }
});

it.each(["balance_consistency_failed", "position_interval_mismatch"])(
  "preserva a divergência de linha %s sem resumo na análise antiga",
  (warning) => {
    const mapped = mapDocumentReview(
      {
        file_type: "pdf",
        preview_transactions: [
          { warning_types: [warning, "ocr_description_confidence_unconfirmed"] },
        ],
      },
      { analysis_id: "a", batch_id: "b", job_id: "j", filename: "teste.pdf" },
    );
    render(<DocumentDownload conversion={mapped} disabled={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Baixar" }));
    for (const name of ["OFX", "CSV", "Excel"]) {
      const button = screen.getByRole("button", { name });
      expect(button).toBeEnabled();
      expect(button).toHaveAccessibleDescription(/divergência.*lançamentos sinalizados.*mantenha os dados/);
    }
    expect(screen.getByRole("button", { name: "OFX" }))
      .toHaveAccessibleDescription(/duplicidades/);
    expect(download).not.toHaveBeenCalled();
  },
);
