import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { E3App } from "./app";

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
  upload: vi.fn(),
  preview: vi.fn(),
  confirm: vi.fn(),
  push: vi.fn(),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push }),
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("@/components/pro-session-gate", () => ({
  useProSession: () => ({ user: { name: "Teste" }, logout: vi.fn() }),
}));
vi.mock("@/data/organization-service", () => ({
  createOrganizationService: () => ({
    catalog: async () => ({ clients: [], accounts: [], periods: [] }),
  }),
}));
vi.mock("@/data/batch-upload-service", () => ({
  createBatchUploadService: () => ({ createAndSubmit: mocks.upload }),
}));
vi.mock("@/data/central-service", () => ({
  centralService: { preview: mocks.preview, confirm: mocks.confirm },
  importBlockers: {},
}));
vi.mock("./api", async (original) => ({
  ...(await original<typeof import("./api")>()),
  request: mocks.request,
}));

beforeEach(() => {
  vi.clearAllMocks();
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
  mocks.request.mockResolvedValue({
    items: [
      {
        job_id: "j",
        analysis_id: "a",
        filename: "Extrato.csv",
        client_name: null,
        work_status: "identity",
        status: "completed",
      },
    ],
    total: 1,
    counts: { pending: 1, identity: 1, all: 1 },
    next_offset: null,
  });
});

it("keeps the queue behind an import dialog and shows submission failures inside it", async () => {
  mocks.upload.mockRejectedValue(new Error("Falha ao receber o arquivo."));
  render(<E3App />);
  await screen.findByRole("button", { name: "Extrato.csv" });
  fireEvent.click(screen.getByRole("button", { name: "Importar documentos" }));
  const dialog = screen.getByRole("dialog", { name: "Importar documentos" });
  expect(screen.getByLabelText("Fila de documentos")).toBeInTheDocument();
  fireEvent.change(within(dialog).getByLabelText("Arquivos para importar"), {
    target: { files: [new File(["csv"], "extrato.csv", { type: "text/csv" })] },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Importar" }));
  expect(await within(dialog).findByRole("alert")).toHaveTextContent(
    "Falha ao receber o arquivo.",
  );
  expect(mocks.upload).toHaveBeenCalledWith(expect.any(Array), {
    purpose: "financial_import",
  });
  fireEvent(dialog, new Event("cancel", { bubbles: true, cancelable: true }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByLabelText("Fila de documentos")).toBeInTheDocument();
});

it("does not dismiss an import while it is submitting and returns to the pending queue afterwards", async () => {
  let complete!: () => void;
  mocks.upload.mockImplementation(
    () =>
      new Promise<void>((resolve) => {
        complete = resolve;
      }),
  );
  render(<E3App />);
  fireEvent.click(screen.getByRole("button", { name: "Importar documentos" }));
  const dialog = screen.getByRole("dialog", { name: "Importar documentos" });
  fireEvent.change(within(dialog).getByLabelText("Arquivos para importar"), {
    target: { files: [new File(["csv"], "extrato.csv")] },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Importar" }));
  fireEvent(dialog, new Event("cancel", { bubbles: true, cancelable: true }));
  expect(dialog).toBeInTheDocument();
  expect(
    within(dialog).getByRole("button", { name: "Fechar janela" }),
  ).toBeDisabled();
  complete();
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
  expect(mocks.push).toHaveBeenCalledWith(
    expect.stringContaining("tab=pending"),
  );
});

it("offers a real next action and only sends reviewed documents after modal confirmation", async () => {
  mocks.request.mockResolvedValue({
    items: [
      {
        job_id: "j",
        analysis_id: "a",
        filename: "Extrato.csv",
        work_status: "identity",
        status: "completed",
      },
      {
        job_id: "k",
        analysis_id: "b",
        filename: "Conferido.csv",
        work_status: "reviewed",
        status: "completed",
      },
    ],
    total: 2,
    counts: {},
    next_offset: null,
  });
  mocks.preview.mockResolvedValue({
    token: "preview",
    can_confirm: true,
    documents: [
      {
        analysis_id: "b",
        filename: "Conferido.csv",
        movements: [{}],
        movement_period: { start: "2026-10-01", end: "2026-10-01" },
        blockers: [],
      },
    ],
  });
  render(<E3App />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Continuar trabalho" }),
  );
  expect(mocks.push).toHaveBeenCalledWith(expect.stringContaining("review=a"));
  expect(
    screen.queryByLabelText("Selecionar Extrato.csv"),
  ).not.toBeInTheDocument();
  fireEvent.click(
    screen.getByRole("button", {
      name: "Identificar cliente e conta — Extrato.csv",
    }),
  );
  expect(mocks.push).toHaveBeenLastCalledWith(
    expect.stringContaining("review=a"),
  );
  expect(
    screen.getByText(
      "Selecione documentos conferidos para enviá-los à Central Financeira.",
    ),
  ).toBeVisible();
  fireEvent.click(screen.getByLabelText("Selecionar Conferido.csv"));
  fireEvent.click(screen.getByRole("button", { name: /Enviar para…/ }));
  const dialog = await screen.findByRole("dialog", {
    name: "Enviar para a Central Financeira",
  });
  expect(within(dialog).getByText("Conferido.csv")).toBeVisible();
  expect(mocks.confirm).not.toHaveBeenCalled();
  fireEvent(dialog, new Event("cancel", { bubbles: true, cancelable: true }));
  expect(mocks.confirm).not.toHaveBeenCalled();
});
