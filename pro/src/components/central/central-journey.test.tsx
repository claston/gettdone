import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConfirmImport } from "./confirm-import";
import { CentralImport } from "./central-import";
import type { ImportPreview } from "@/data/central-service";

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  submit: vi.fn(),
  confirm: vi.fn(),
  catalog: vi.fn(),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push, replace: vi.fn() }),
}));
vi.mock("@/data/central-service", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/data/central-service")>()),
  centralService: { confirm: mocks.confirm },
}));
vi.mock("@/data/organization-service", () => ({
  createOrganizationService: () => ({ catalog: mocks.catalog }),
}));
vi.mock("@/data/batch-upload-service", () => ({
  createBatchUploadService: () => ({ createAndSubmit: mocks.submit }),
}));

const preview: ImportPreview = {
  token: "version-bound-token",
  can_confirm: true,
  expires_at: "2099-01-01",
  documents: [
    {
      analysis_id: "analysis",
      job_id: "job",
      filename: "extrato.csv",
      client_id: "company",
      client_name: "Empresa",
      version: 7,
      context_version: 2,
      state: "prepared",
      currency: "BRL",
      reviewed: true,
      movements: [
        {
          id: "movement",
          account_id: "account",
          date: "2026-11-02",
          amount: "125.50",
          source: {},
        },
      ],
      excluded: [],
      warnings: [],
      blockers: [],
      net_amount: "125.50",
      movement_period: { start: "2026-11-02", end: "2026-11-02" },
      accounts: [{ id: "account", name: "Conta", account_number: "123" }],
    },
  ],
};
beforeEach(() => {
  vi.clearAllMocks();
  mocks.catalog.mockResolvedValue({
    clients: [{ id: "company", name: "Empresa" }],
    accounts: [],
    periods: [],
  });
});
describe("independent financial journey", () => {
  it("uploads directly for the selected company with explicit financial intent", async () => {
    mocks.submit.mockResolvedValue({ batchId: "batch-real" });
    render(<CentralImport clientId="company" />);
    const files = [
      new File(["data"], "outubro.csv"),
      new File(["data"], "novembro.ofx"),
    ];
    fireEvent.change(await screen.findByLabelText("Arquivos de extrato"), {
      target: { files },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enviar extratos" }));
    await waitFor(() =>
      expect(mocks.submit).toHaveBeenCalledWith(files, {
        clientId: "company",
        purpose: "financial_import",
      }),
    );
    expect(mocks.push).toHaveBeenCalledWith(
      "/central/company/importar?batch=batch-real",
    );
  });
  it("requires a click, confirms the displayed token, and returns to movements with the receipt", async () => {
    mocks.confirm.mockResolvedValue({
      operation_id: "receipt",
      accepted_count: 1,
      accepted_at: "2026-11-02",
      documents: preview.documents,
    });
    render(
      <ConfirmImport
        preview={preview}
        clientId="company"
        omitted={1}
        onBack={vi.fn()}
      />,
    );
    expect(mocks.confirm).not.toHaveBeenCalled();
    expect(
      screen.getByText(/arquivo deste envio ficará fora/),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar incorporação" }),
    );
    await waitFor(() =>
      expect(mocks.confirm).toHaveBeenCalledWith(
        "version-bound-token",
        expect.any(String),
      ),
    );
    expect(mocks.push).toHaveBeenCalledWith(
      "/central/company?receipt=receipt&month=2026-11",
    );
  });
  it("blocks confirmation when the preview has blockers or belongs to another company", () => {
    render(
      <ConfirmImport
        preview={{ ...preview, can_confirm: false }}
        clientId="other"
        omitted={0}
        onBack={vi.fn()}
      />,
    );
    expect(
      screen.getByRole("button", { name: "Confirmar incorporação" }),
    ).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("Corrija o destino");
  });
  it("retains the operation identity on an uncertain confirmation retry", async () => {
    mocks.confirm
      .mockRejectedValueOnce(new Error("Resposta indisponível"))
      .mockResolvedValueOnce({
        operation_id: "receipt",
        documents: preview.documents,
      });
    render(
      <ConfirmImport
        preview={preview}
        clientId="company"
        omitted={0}
        onBack={vi.fn()}
      />,
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar incorporação" }),
    );
    await screen.findByText("Resposta indisponível");
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar incorporação" }),
    );
    await waitFor(() => expect(mocks.confirm).toHaveBeenCalledTimes(2));
    expect(mocks.confirm.mock.calls[0]).toEqual(mocks.confirm.mock.calls[1]);
  });
});
