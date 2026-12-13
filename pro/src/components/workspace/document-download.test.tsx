import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { DocumentDownload } from "./document-download";
import { download } from "../e3/api";
import type { FinancialDocument } from "@/domain/workspace";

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
  expect(
    screen.getByRole("button", { name: "CSV" }),
  ).toBeEnabled();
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
