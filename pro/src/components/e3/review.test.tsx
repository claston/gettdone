import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Review } from "./review";
const request = vi.hoisted(() => vi.fn());
const identify = vi.hoisted(() => vi.fn().mockResolvedValue({}));
vi.mock("./api", () => ({ request }));
vi.mock("./original", () => ({
  Original: () => <div>Original preservado</div>,
}));
vi.mock("@/data/central-service", () => ({
  centralService: {
    identify,
    original: vi.fn().mockResolvedValue(new Blob(["original"])),
  },
  importBlockers: {},
}));
const doc = {
  analysis_id: "a",
  job_id: "j",
  batch_id: "b",
  filename: "source.csv",
  state: "accepted",
  version: 4,
  client_id: "c",
  accounts: [],
  blockers: ["already_accepted"],
  warnings: [],
  history: [],
  opening_balance: null,
  closing_balance: null,
  movements: [
    {
      id: "m",
      date: "2026-10-02",
      amount: "125.50",
      description: "Original",
      account_id: "acc",
      source: {},
    },
  ],
};
describe("E3 financial correction", () => {
  beforeEach(() => {
    identify.mockClear();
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
    request.mockReset();
    request.mockImplementation((_path, body) =>
      Promise.resolve(body ? {} : structuredClone(doc)),
    );
    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
  });
  it("keeps accounts with the same agency and number in different banks separate", async () => {
    request.mockResolvedValue({
      ...structuredClone(doc),
      state: "prepared",
      reviewed: false,
      movements: ["001", "341"].map((bank) => ({
        ...doc.movements[0],
        id: bank,
        account_id: null,
        source: {
          statement_account: {
            bank_code: bank,
            bank_branch: "1234",
            account_number: "9876",
          },
        },
      })),
    });
    render(
      <Review
        id="a"
        catalog={{
          clients: [{ id: "c", name: "Cliente", tax_id: null, trade_name: "" }],
          accounts: ["001", "341"].map((bank) => ({
            id: bank,
            client_id: "c",
            name: bank,
            bank_code: bank,
            branch: "1234",
            account_number: "9876",
          })),
          periods: [],
        }}
        close={() => {}}
        sent={() => {}}
        onCatalog={() => {}}
      />,
    );
    fireEvent.change(
      await screen.findByLabelText("Banco 001 · Agência 1234 · Conta 9876"),
      { target: { value: "001" } },
    );
    fireEvent.change(
      screen.getByLabelText("Banco 341 · Agência 1234 · Conta 9876"),
      { target: { value: "341" } },
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Salvar identificação" }),
    );
    await waitFor(() =>
      expect(identify).toHaveBeenCalledWith(
        "a",
        expect.objectContaining({ accounts: { "001": "001", "341": "341" } }),
      ),
    );
  });
  it("does not confirm the previous destination while a different client is selected", async () => {
    request.mockResolvedValue({
      ...structuredClone(doc),
      state: "prepared",
      blockers: [],
    });
    render(
      <Review
        id="a"
        catalog={{
          clients: [
            { id: "c", name: "Cliente", trade_name: "", tax_id: null },
            {
              id: "other",
              name: "Outro cliente",
              trade_name: "",
              tax_id: null,
            },
          ],
          accounts: [
            {
              id: "other-account",
              client_id: "other",
              name: "Conta",
              bank_code: "001",
              branch: "1",
              account_number: "123",
            },
          ],
          periods: [],
        }}
        close={() => {}}
        sent={() => {}}
        onCatalog={() => {}}
      />,
    );
    fireEvent.change(await screen.findByLabelText("Cliente"), {
      target: { value: "other" },
    });
    expect(
      screen.getByRole("button", { name: "Confirmar e próximo" }),
    ).toBeDisabled();
    expect(screen.getByLabelText("Descrição 1")).toBeDisabled();
    fireEvent.change(
      screen.getByLabelText("Conta não identificada no arquivo"),
      {
        target: { value: "other-account" },
      },
    );
    expect(
      screen.getByRole("button", { name: "Salvar identificação" }),
    ).toBeEnabled();
    expect(
      screen.getByRole("button", { name: "Confirmar e próximo" }),
    ).toBeDisabled();
    expect(request.mock.calls.filter((c) => c[1])).toHaveLength(0);
  });
  it("keeps editing locked until the committed version has loaded", async () => {
    let finish: ((value: typeof doc) => void) | undefined;
    let reads = 0;
    request.mockImplementation((_path, body) =>
      body
        ? Promise.resolve({})
        : ++reads === 1
          ? Promise.resolve(structuredClone(doc))
          : new Promise((resolve) => {
              finish = resolve;
            }),
    );
    render(
      <Review
        id="a"
        catalog={{ clients: [], accounts: [], periods: [] }}
        close={() => {}}
        sent={() => {}}
        onCatalog={() => {}}
      />,
    );
    fireEvent.change(await screen.findByLabelText("Descrição 1"), {
      target: { value: "Corrigido" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar correção no Financeiro" }),
    );
    fireEvent.change(screen.getByLabelText("Motivo da correção"), {
      target: { value: "Motivo" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar atualização" }),
    );
    await waitFor(() => expect(finish).toBeDefined());
    expect(screen.getByLabelText("Descrição 1")).toBeDisabled();
    finish!({
      ...doc,
      version: 5,
      movements: [{ ...doc.movements[0], description: "Corrigido" }],
    });
    await waitFor(() =>
      expect(screen.getByLabelText("Descrição 1")).toBeEnabled(),
    );
    expect(screen.getByLabelText("Descrição 1")).toHaveValue("Corrigido");
  });
  it("advances the queue only after confirming and reading the committed document", async () => {
    const complete = vi.fn().mockResolvedValue(undefined);
    let finish: ((value: unknown) => void) | undefined;
    let reads = 0;
    request.mockImplementation((_path, body) =>
      body
        ? Promise.resolve({})
        : ++reads === 1
          ? Promise.resolve({
              ...structuredClone(doc),
              state: "prepared",
              reviewed: false,
              blockers: [],
            })
          : new Promise((resolve) => {
              finish = resolve;
            }),
    );
    render(
      <Review
        id="a"
        catalog={{ clients: [], accounts: [], periods: [] }}
        close={() => {}}
        sent={() => {}}
        onCatalog={() => {}}
        complete={complete}
      />,
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Confirmar e próximo" }),
    );
    await waitFor(() => expect(finish).toBeDefined());
    expect(complete).not.toHaveBeenCalled();
    expect(
      screen.getByRole("button", { name: "Confirmar e próximo" }),
    ).toBeDisabled();
    finish!({
      ...doc,
      state: "prepared",
      reviewed: true,
      version: 5,
      blockers: [],
    });
    await waitFor(() => expect(complete).toHaveBeenCalledOnce());
    expect(request).toHaveBeenCalledWith(
      "/api/pro/document-work/a",
      expect.objectContaining({
        expected_version: 4,
        reviewed: true,
        editing_context: "preparation",
      }),
    );
  });
  it("only writes after explicit confirmation with a reason", async () => {
    render(
      <Review
        id="a"
        catalog={{
          clients: [{ id: "c", name: "Cliente", trade_name: "", tax_id: null }],
          accounts: [],
          periods: [],
        }}
        close={() => {}}
        sent={() => {}}
        onCatalog={() => {}}
      />,
    );
    const input = await screen.findByLabelText("Descrição 1");
    fireEvent.change(input, { target: { value: "Corrigido" } });
    expect(request.mock.calls.filter((c) => c[1])).toHaveLength(0);
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar correção no Financeiro" }),
    );
    expect(
      screen.getByRole("button", { name: "Confirmar atualização" }),
    ).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Motivo da correção"), {
      target: { value: "Conferido no original" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar atualização" }),
    );
    await waitFor(() =>
      expect(request).toHaveBeenCalledWith(
        "/api/pro/document-work/a",
        expect.objectContaining({
          expected_version: 4,
          editing_context: "financial",
          reason: "Conferido no original",
          edits: [
            expect.objectContaining({
              movement_id: "m",
              description: "Corrigido",
            }),
          ],
        }),
      ),
    );
  });
  it("keeps the draft and exposes a version conflict without claiming success", async () => {
    request.mockImplementation((_path, body) =>
      body
        ? Promise.reject(new Error("Os dados mudaram. Atualize a consulta."))
        : Promise.resolve(structuredClone(doc)),
    );
    render(
      <Review
        id="a"
        catalog={{ clients: [], accounts: [], periods: [] }}
        close={() => {}}
        sent={() => {}}
        onCatalog={() => {}}
      />,
    );
    fireEvent.change(await screen.findByLabelText("Descrição 1"), {
      target: { value: "Meu rascunho" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar correção no Financeiro" }),
    );
    fireEvent.change(screen.getByLabelText("Motivo da correção"), {
      target: { value: "Motivo" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar atualização" }),
    );
    expect(
      await screen.findByText("Os dados mudaram. Atualize a consulta."),
    ).toBeVisible();
    expect(screen.getByLabelText("Descrição 1")).toHaveValue("Meu rascunho");
  });
});
