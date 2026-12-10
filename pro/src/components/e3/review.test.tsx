import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Review } from "./review";
import type { PdfReviewControls } from "@/components/workspace/pdf-interactions";
import type { PdfReadingPosition } from "@/components/workspace/source-location";
const request = vi.hoisted(() => vi.fn());
const identify = vi.hoisted(() => vi.fn().mockResolvedValue({}));
const original = vi.hoisted(() => vi.fn());
const submitImport = vi.hoisted(() => vi.fn());
vi.mock("./api", () => ({ request }));
vi.mock("@/data/batch-upload-service", () => ({
  createBatchUploadService: () => ({ createAndSubmit: submitImport }),
}));
vi.mock("./original", () => ({
  Original: ({
    review,
    onReadingPosition,
    page,
    selectText,
  }: {
    review?: PdfReviewControls;
    page?: number;
    selectText?: boolean;
    onReadingPosition?(position: PdfReadingPosition): void;
  }) => (
    <div>
      Original preservado
      <output aria-label="Página do original">{page}</output>
      <output aria-label="Seleção de texto">
        {String(Boolean(selectText))}
      </output>
      <button onClick={() => review?.onSelect("stable", 1)}>
        Selecionar no original
      </button>
      <button onClick={() => review?.onSelect("stable", 2)}>
        Selecionar continuação na segunda página
      </button>
      <button onClick={() => onReadingPosition?.({ page: 1, fraction: 0.82 })}>
        Continuar leitura do original
      </button>
    </div>
  ),
}));
vi.mock("@/data/central-service", () => ({
  centralService: {
    identify,
    original,
  },
  importBlockers: {},
}));
const doc = {
  analysis_id: "a",
  job_id: "j",
  batch_id: "b",
  filename: "source.csv",
  imported_at: "2026-12-06T15:40:00Z",
  state: "accepted",
  version: 4,
  client_id: "c",
  accounts: [],
  blockers: ["already_accepted"],
  warnings: [],
  history: [],
  opening_balance: null,
  closing_balance: null,
  analysis: {
    authority: "postgres_v1",
    version: 4,
    movement_ids: { stable: "m" },
    movement_versions: { stable: 1 },
    file_type: "csv",
    preview_transactions: [
      {
        transaction_id: "stable",
        date: "2026-10-02",
        amount: 125.5,
        description: "Original",
      },
    ],
  },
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
    original
      .mockReset()
      .mockResolvedValue(new Blob(["original"], { type: "text/csv" }));
    submitImport.mockReset();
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
  it.each([0, 1, null])(
    "distinguishes checked, divergent and unverified closing balances (%s)",
    async (gap) => {
      request.mockResolvedValue({
        ...doc,
        opening_balance: 100,
        closing_balance: gap === null ? 225.5 : 228.5 + gap,
        analysis: {
          ...doc.analysis,
          file_type: "pdf",
          pdf_processing_metrics:
            gap === null
              ? { balance_validation_status: "not_evaluated" }
              : {
                  printed_opening_balance: 100,
                  printed_closing_balance: 228.5 + gap,
                  printed_net_yield: 3,
                  financial_controls_validated: gap === 0 ? 1 : 0,
                  first_failed_control_date: gap ? "2026-10-02" : undefined,
                  first_failed_control_page: gap ? 2 : undefined,
                },
        },
      });
      render(
        <Review
          id="a"
          catalog={{ clients: [], accounts: [], periods: [] }}
          close={vi.fn()}
          sent={vi.fn()}
          onCatalog={vi.fn()}
        />,
      );
      const section = await screen.findByRole("region", {
        name: "Conferência de saldo",
      });
      expect(within(section).getByText("Saldo final calculado")).toBeVisible();
      if (gap === null) {
        expect(section).toHaveTextContent("Saldo final ainda não conferido");
        expect(section).not.toHaveTextContent("Diferença de");
      } else if (gap === 0) {
        expect(section).toHaveTextContent("Saldo final confere com o PDF");
        expect(section).toHaveTextContent(
          "Rendimento líquido do resumo R$ 3,00",
        );
      } else {
        expect(within(section).getByRole("alert")).toHaveTextContent(
          "Diferença de R$ 1,00",
        );
        fireEvent.click(
          within(section).getByRole("button", {
            name: "Ver primeira divergência no PDF",
          }),
        );
        expect(screen.getByLabelText("Página do original")).toHaveTextContent(
          "2",
        );
      }
    },
  );
  it("shows the import identity in the header and opens privacy settings from its options", async () => {
    const openPrivacy = vi.fn();
    const privacyTrigger = document.createElement("button");
    privacyTrigger.id = "privacy-preferences-link";
    privacyTrigger.addEventListener("click", openPrivacy);
    document.body.appendChild(privacyTrigger);
    try {
      const { container } = render(
        <Review
          id="a"
          catalog={{ clients: [], accounts: [], periods: [] }}
          close={vi.fn()}
          sent={vi.fn()}
          onCatalog={vi.fn()}
        />,
      );
      const options = await screen.findByLabelText("Opções para source.csv");
      const header = container.querySelector("header")!;
      const footer = container.querySelector("footer")!;
      expect(header.querySelector("time")).toHaveAttribute(
        "datetime",
        doc.imported_at,
      );
      expect(header).toHaveTextContent("ID da importação j");
      expect(footer).not.toHaveTextContent("Privacidade");
      fireEvent.click(options);
      const privacy = within(header).getByRole("button", {
        name: "Privacidade",
      });
      await waitFor(() => expect(privacy).toBeEnabled());
      fireEvent.click(privacy);
      expect(openPrivacy).toHaveBeenCalledOnce();
      expect(options.parentElement).not.toHaveAttribute("open");
    } finally {
      privacyTrigger.remove();
    }
  });
  it("reimports the retained original into a new batch and uses the same operation on retry", async () => {
    const onReimported = vi.fn();
    submitImport
      .mockRejectedValueOnce(new Error("Resposta interrompida"))
      .mockResolvedValueOnce({ batchId: "new-batch" });
    render(
      <Review
        id="a"
        catalog={{ clients: [], accounts: [], periods: [] }}
        close={vi.fn()}
        sent={vi.fn()}
        onCatalog={vi.fn()}
        onReimported={onReimported}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Reimportar" }));
    const dialog = screen.getByRole("dialog", { name: "Reimportar documento" });
    const confirm = within(dialog).getByRole("button", {
      name: "Reimportar documento",
    });
    expect(original).not.toHaveBeenCalled();
    fireEvent.click(confirm);
    await within(dialog).findByRole("alert");
    expect(onReimported).not.toHaveBeenCalled();
    fireEvent.click(confirm);
    await waitFor(() => expect(onReimported).toHaveBeenCalledWith("new-batch"));
    expect(original).toHaveBeenCalledWith("b", "j");
    const [[files, first], [, second]] = submitImport.mock.calls;
    expect(files).toEqual([expect.any(File)]);
    expect(files[0]).toMatchObject({
      name: "source.csv",
      type: "text/csv",
      size: 8,
    });
    expect(first).toEqual({
      purpose: "financial_import",
      operationId: expect.any(String),
    });
    expect(second).toEqual(first);
    expect(request.mock.calls.every(([, body]) => body === undefined)).toBe(
      true,
    );
  });

  it("keeps the current correction in place when reimport is requested with unsaved changes", async () => {
    render(
      <Review
        id="a"
        catalog={{ clients: [], accounts: [], periods: [] }}
        close={vi.fn()}
        sent={vi.fn()}
        onCatalog={vi.fn()}
        onReimported={vi.fn()}
      />,
    );
    const description = await screen.findByLabelText("Descrição de Original");
    fireEvent.change(description, { target: { value: "Minha correção" } });
    fireEvent.click(screen.getByRole("button", { name: "Reimportar" }));
    expect(
      screen.getByRole("dialog", { name: "Reimportar documento" }),
    ).toHaveTextContent("Salve as alterações");
    expect(
      screen.queryByRole("button", { name: "Reimportar documento" }),
    ).toBeNull();
    expect(original).not.toHaveBeenCalled();
    expect(description).toHaveValue("Minha correção");
  });
  it.each([
    [0, -125.5],
    ["0.00", "-125.50"],
  ])(
    "opens a PDF with statement balances %s and %s",
    async (opening, closing) => {
      request.mockResolvedValue({
        ...structuredClone(doc),
        filename: "source.pdf",
        opening_balance: opening,
        closing_balance: closing,
        analysis: {
          ...doc.analysis,
          file_type: "pdf",
          pdf_processing_metrics: { printed_closing_balance: Number(closing) },
        },
      });
      render(
        <Review
          id="a"
          catalog={{ clients: [], accounts: [], periods: [] }}
          close={vi.fn()}
          sent={vi.fn()}
          onCatalog={vi.fn()}
        />,
      );
      const balances = await screen.findByRole("region", {
        name: "Conferência de saldo",
      });
      expect(balances).toHaveTextContent("R$ 0,00");
      expect(balances).toHaveTextContent("− R$ 125,50");
      expect(
        screen.getByRole("table", { name: "Lançamentos extraídos" }),
      ).toBeVisible();
    },
  );
  it("resumes following the original after a PDF selection without changing transactions", async () => {
    request.mockResolvedValue({
      ...structuredClone(doc),
      filename: "source.pdf",
      analysis: {
        ...doc.analysis,
        file_type: "pdf",
        preview_transactions: [
          {
            ...doc.analysis.preview_transactions[0],
            source_page: 1,
            source_regions: [
              { page: 1, left: 0.1, top: 0.1, width: 0.5, height: 0.04 },
              { page: 2, left: 0.1, top: 0.1, width: 0.5, height: 0.04 },
            ],
          },
          {
            ...doc.analysis.preview_transactions[0],
            transaction_id: "later",
            description: "Mais abaixo",
            source_page: 1,
            source_regions: [
              { page: 1, left: 0.1, top: 0.8, width: 0.5, height: 0.04 },
            ],
          },
        ],
      },
    });
    render(
      <Review
        id="a"
        catalog={{ clients: [], accounts: [], periods: [] }}
        close={() => {}}
        sent={() => {}}
        onCatalog={() => {}}
      />,
    );
    await screen.findByLabelText("Descrição de Original");
    fireEvent.click(
      screen.getByRole("button", { name: "Continuar leitura do original" }),
    );
    await waitFor(() =>
      expect(
        screen.getByLabelText("Descrição de Mais abaixo").closest("tr"),
      ).toHaveAttribute("aria-current", "true"),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Selecionar no original" }),
    );
    expect(
      screen.getByLabelText("Descrição de Original").closest("tr"),
    ).toHaveAttribute("aria-current", "true");
    fireEvent.click(
      screen.getByRole("button", { name: "Continuar leitura do original" }),
    );
    await waitFor(() =>
      expect(
        screen.getByLabelText("Descrição de Mais abaixo").closest("tr"),
      ).toHaveAttribute("aria-current", "true"),
    );
    fireEvent.click(
      screen.getByRole("button", {
        name: "Selecionar continuação na segunda página",
      }),
    );
    expect(screen.getByLabelText("Página do original")).toHaveTextContent("2");
    expect(
      screen.getByLabelText("Descrição de Original").closest("tr"),
    ).toHaveAttribute("aria-current", "true");
    expect(request.mock.calls.filter(([, body]) => body)).toHaveLength(0);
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
  it.each([
    [
      "033",
      "1961",
      "Conta de origem",
      "Banco 033 · Agência 1961 · Conta 00123-4",
    ],
    [
      "756",
      "",
      "Conta de origem · Cooperativa 0001",
      "Banco 756 · Conta 00123-4",
    ],
  ])(
    "shows the saved account for bank %s when the rows have no account fields",
    async (bank_code, branch, name, label) => {
      const account = {
        id: "acc",
        client_id: "c",
        name,
        bank_code,
        branch,
        account_number: "00123-4",
      };
      request.mockResolvedValue({
        ...doc,
        state: "prepared",
        blockers: [],
        client_name: "Cliente cadastrado",
        accounts: [account],
      });
      render(
        <Review
          id="a"
          catalog={{ clients: [], accounts: [], periods: [] }}
          close={vi.fn()}
          sent={vi.fn()}
          onCatalog={vi.fn()}
        />,
      );
      const field = await screen.findByRole("combobox", {
        name: `Conta cadastrada · ${label}`,
      });
      expect(field).toHaveValue("acc");
      expect(screen.getByRole("combobox", { name: "Cliente" })).toHaveValue(
        "c",
      );
      expect(
        within(field).getByRole("option", { name: `${name} · 00123-4` }),
      ).toBeVisible();
      expect(
        screen.queryByRole("combobox", {
          name: "Conta a vincular",
        }),
      ).not.toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Cadastrar outra conta" }),
      ).toBeEnabled();
      expect(identify).not.toHaveBeenCalled();
    },
  );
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
      screen.getByRole("button", { name: "Concluir conferência e avançar" }),
    ).toBeDisabled();
    expect(screen.getByLabelText("Descrição de Original")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Conta a vincular"), {
      target: { value: "other-account" },
    });
    expect(
      screen.getByRole("button", { name: "Salvar identificação" }),
    ).toBeEnabled();
    expect(
      screen.getByRole("button", { name: "Concluir conferência e avançar" }),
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
    fireEvent.change(await screen.findByLabelText("Descrição de Original"), {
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
    expect(screen.getByLabelText("Descrição de Corrigido")).toBeDisabled();
    finish!({
      ...doc,
      version: 5,
      movements: [{ ...doc.movements[0], description: "Corrigido" }],
      analysis: {
        ...doc.analysis,
        version: 5,
        preview_transactions: [
          { ...doc.analysis.preview_transactions[0], description: "Corrigido" },
        ],
      },
    });
    await waitFor(() =>
      expect(screen.getByLabelText("Descrição de Corrigido")).toBeEnabled(),
    );
    expect(screen.getByLabelText("Descrição de Corrigido")).toHaveValue(
      "Corrigido",
    );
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
      await screen.findByRole("button", {
        name: "Concluir conferência e avançar",
      }),
    );
    await waitFor(() => expect(finish).toBeDefined());
    expect(complete).not.toHaveBeenCalled();
    expect(
      screen.getByRole("button", { name: "Concluir conferência e avançar" }),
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
    const input = await screen.findByLabelText("Descrição de Original");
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
        ? Promise.reject(
            Object.assign(new Error("Os dados mudaram. Atualize a consulta."), {
              status: 409,
            }),
          )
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
    fireEvent.change(await screen.findByLabelText("Descrição de Original"), {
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
    expect(screen.getByLabelText("Descrição de Meu rascunho")).toHaveValue(
      "Meu rascunho",
    );
  });
  it("autosaves preparation without incorporating it and uses the latest version for review", async () => {
    let current = {
      ...structuredClone(doc),
      state: "prepared",
      reviewed: false,
      blockers: [],
    };
    request.mockImplementation((_path, body) => {
      if (body) {
        current = {
          ...current,
          version: current.version + 1,
          reviewed: !!body.reviewed,
          analysis: {
            ...current.analysis,
            version: current.version + 1,
            preview_transactions: current.analysis.preview_transactions.map(
              (row) => ({ ...row, ...body.edits[0] }),
            ),
          },
        };
        return Promise.resolve({});
      }
      return Promise.resolve(structuredClone(current));
    });
    render(
      <Review
        id="a"
        catalog={{ clients: [], accounts: [], periods: [] }}
        close={() => {}}
        sent={() => {}}
        onCatalog={() => {}}
      />,
    );
    fireEvent.change(await screen.findByLabelText("Descrição de Original"), {
      target: { value: "Preparado" },
    });
    await waitFor(
      () =>
        expect(request).toHaveBeenCalledWith(
          "/api/pro/document-work/a",
          expect.objectContaining({
            editing_context: "preparation",
            reviewed: false,
          }),
        ),
      { timeout: 2500 },
    );
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Concluir conferência e avançar" }),
      ).toBeEnabled(),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Concluir conferência e avançar" }),
    );
    await waitFor(() =>
      expect(request).toHaveBeenCalledWith(
        "/api/pro/document-work/a",
        expect.objectContaining({ expected_version: 5, reviewed: true }),
      ),
    );
    expect(
      request.mock.calls.some(([path]) =>
        path.includes("financial-incorporations"),
      ),
    ).toBe(false);
  });
  it("keeps the original and registration available together and stages the changes until saved", async () => {
    request.mockResolvedValue({
      ...doc,
      state: "prepared",
      client_id: null,
      blockers: [],
      movements: [{ ...doc.movements[0], account_id: null }],
    });
    const onCatalog = vi.fn();
    render(
      <Review
        id="a"
        catalog={{
          clients: [
            {
              id: "known",
              name: "Mercado Aurora",
              tax_id: null,
              trade_name: "",
            },
          ],
          accounts: [],
          periods: [],
        }}
        close={vi.fn()}
        sent={vi.fn()}
        onCatalog={onCatalog}
      />,
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Cadastrar cliente" }),
    );
    let editor = screen.getByRole("form", { name: "Cadastrar cliente" });
    expect(editor.closest("dialog")).toBeNull();
    expect(screen.getByLabelText("Seleção de texto")).toHaveTextContent("true");
    fireEvent.change(within(editor).getByLabelText("Nome"), {
      target: { value: "mercado aurora" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Original" }));
    fireEvent.click(screen.getByRole("button", { name: "Dados" }));
    expect(within(editor).getByLabelText("Nome")).toHaveValue("mercado aurora");
    expect(
      within(editor).getByRole("button", { name: /Usar Mercado Aurora/ }),
    ).toBeVisible();
    const stage = within(editor).getByRole("button", {
      name: "Usar neste documento",
    });
    expect(stage).toBeDisabled();
    fireEvent.click(within(editor).getByLabelText("É outro cliente"));
    fireEvent.click(stage);
    expect(screen.getByLabelText("Seleção de texto")).toHaveTextContent(
      "false",
    );
    fireEvent.click(screen.getByRole("button", { name: "Cadastrar conta" }));
    editor = screen.getByRole("form", { name: "Cadastrar conta bancária" });
    expect(editor.closest("dialog")).toBeNull();
    expect(screen.getByLabelText("Seleção de texto")).toHaveTextContent("true");
    fireEvent.change(within(editor).getByLabelText("Nome"), {
      target: { value: "Conta teste" },
    });
    fireEvent.change(within(editor).getByLabelText("Número da conta"), {
      target: { value: "00123-4" },
    });
    fireEvent.click(
      within(editor).getByRole("button", { name: "Usar neste documento" }),
    );
    expect(identify).not.toHaveBeenCalled();
    expect(onCatalog).not.toHaveBeenCalled();
    fireEvent.click(
      screen.getByRole("button", { name: "Salvar identificação" }),
    );
    await waitFor(() => expect(onCatalog).toHaveBeenCalledOnce());
    const payload = identify.mock.calls[0][1];
    expect(payload.client_id).toBeNull();
    expect(payload.new_client).toMatchObject({
      name: "mercado aurora",
      confirm_same_name: true,
    });
    expect(payload.new_accounts[payload.accounts.m]).toMatchObject({
      name: "Conta teste",
      account_number: "00123-4",
    });
  });
  it("resolves an unknown save with the same operation identity before unlocking edits", async () => {
    let attempts = 0;
    request.mockImplementation((path, body) => {
      if (body) {
        attempts++;
        return attempts === 1
          ? Promise.reject(new Error("Conexão interrompida"))
          : Promise.resolve({});
      }
      if (path.includes("/operations/"))
        return Promise.reject(
          Object.assign(new Error("Ainda não confirmada"), { status: 404 }),
        );
      return Promise.resolve(structuredClone(doc));
    });
    render(
      <Review
        id="a"
        catalog={{ clients: [], accounts: [], periods: [] }}
        close={() => {}}
        sent={() => {}}
        onCatalog={() => {}}
      />,
    );
    fireEvent.change(await screen.findByLabelText("Descrição de Original"), {
      target: { value: "Corrigido" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar correção no Financeiro" }),
    );
    fireEvent.change(screen.getByLabelText("Motivo da correção"), {
      target: { value: "Conferido no PDF" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar atualização" }),
    );
    await screen.findByText("Conexão interrompida");
    expect(screen.getByLabelText("Descrição de Corrigido")).toBeDisabled();
    expect(screen.getByLabelText("Motivo da correção")).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Exportar como" }),
    ).toBeDisabled();
    // The confirmation remains reviewable; retry does not issue a new command.
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmar atualização" }),
    );
    await waitFor(() => expect(attempts).toBe(2));
    const writes = request.mock.calls.filter(([, body]) => body);
    expect(writes[1][1]).toEqual(writes[0][1]);
  });
  it("excludes and restores a row locally without affecting Finance before confirmation", async () => {
    render(
      <Review
        id="a"
        catalog={{ clients: [], accounts: [], periods: [] }}
        close={() => {}}
        sent={() => {}}
        onCatalog={() => {}}
      />,
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Remover Original" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Excluir movimento" }));
    expect(screen.getByLabelText("Descrição de Original")).toHaveAttribute(
      "readonly",
    );
    expect(request.mock.calls.filter(([, body]) => body)).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Restaurar Original" }));
    expect(screen.getByLabelText("Descrição de Original")).not.toHaveAttribute(
      "readonly",
    );
    expect(
      screen.getByRole("button", { name: "Confirmar correção no Financeiro" }),
    ).toBeDisabled();
  });
});
