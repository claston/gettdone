import {
  act,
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
  query: "",
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push }),
  useSearchParams: () => new URLSearchParams(mocks.query),
}));
vi.mock("./review", () => ({
  Review: ({
    complete,
    onReimported,
  }: {
    complete(): Promise<void>;
    onReimported(batchId: string): void;
  }) => (
    <>
      <button onClick={() => void complete()}>Confirmar e próximo</button>
      <button onClick={() => onReimported("new-batch")}>Reimportar</button>
    </>
  ),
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
  mocks.request.mockReset();
  mocks.upload.mockReset();
  mocks.query = "";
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

it("continues the same filtered queue when its next pending document is on another page", async () => {
  mocks.query = "tab=all&client=client-a";
  mocks.request.mockImplementation((path: string) => {
    const query = new URL(path, "http://localhost").searchParams;
    return Promise.resolve({
      items:
        query.get("offset") === "50"
          ? [
              {
                analysis_id: "next-document",
                filename: "Novembro.pdf",
                job_id: "next-job",
                status: "completed",
                work_status: "pending",
              },
            ]
          : Array.from({ length: 50 }, (_, i) => ({
              analysis_id: `reviewed-${i}`,
              job_id: `job-${i}`,
              filename: "Conferido.pdf",
              status: "completed",
              work_status: "reviewed",
            })),
      total: 51,
      counts: { all: 51, pending: 1 },
      next_offset: query.get("offset") === "50" ? null : 50,
    });
  });
  const view = render(<E3App />);
  fireEvent.change(screen.getByLabelText("Buscar documento ou cliente"), {
    target: { value: "novembro" },
  });
  mocks.query += "&review=current";
  view.rerender(<E3App />);
  fireEvent.click(screen.getByRole("button", { name: "Confirmar e próximo" }));
  await waitFor(() =>
    expect(mocks.push).toHaveBeenCalledWith(
      expect.stringContaining("review=next-document"),
    ),
  );
  const secondPage = mocks.request.mock.calls.find(([path]) =>
    String(path).includes("offset=50"),
  );
  expect(secondPage).toBeDefined();
  const query = new URL(secondPage![0], "http://localhost").searchParams;
  expect(query.get("client")).toBe("client-a");
  expect(query.get("search")).toBe("novembro");
  expect(query.get("status")).toBe("all");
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
  let complete!: (batch: { batchId: string }) => void;
  mocks.upload.mockImplementation(
    () =>
      new Promise<{ batchId: string }>((resolve) => {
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
  complete({ batchId: "new-batch" });
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
  expect(mocks.push).toHaveBeenCalledWith(
    expect.stringContaining("tab=pending"),
  );
});

it("keeps the queue visible during processing and recommends the newly imported document when ready", async () => {
  const previous = await mocks.request();
  const incoming = {
    batch_id: "new-batch",
    job_id: "new-job",
    filename: "Novo.pdf",
  };
  const processing = {
    ...previous,
    items: [
      { ...incoming, status: "queued", work_status: "processing" },
      ...previous.items,
    ],
    total: 2,
  };
  let finishPoll!: (page: typeof processing) => void;
  mocks.request
    .mockResolvedValueOnce(previous)
    .mockResolvedValueOnce(processing)
    .mockImplementationOnce(
      () => new Promise((resolve) => (finishPoll = resolve)),
    );
  mocks.upload.mockResolvedValue({ batchId: "new-batch" });

  render(<E3App />);
  await screen.findByRole("button", { name: "Continuar trabalho" });
  fireEvent.click(screen.getByRole("button", { name: "Importar documentos" }));
  const dialog = screen.getByRole("dialog", { name: "Importar documentos" });
  fireEvent.change(within(dialog).getByLabelText("Arquivos para importar"), {
    target: { files: [new File(["pdf"], "Novo.pdf")] },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Importar" }));
  await screen.findByText("Novo.pdf");
  expect(
    screen.queryByRole("button", { name: "Continuar trabalho" }),
  ).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Atualizar" }));
  expect(screen.getByLabelText("Fila de documentos")).toBeInTheDocument();
  expect(screen.queryByText("Carregando documentos…")).toBeNull();

  await act(async () =>
    finishPoll({
      ...processing,
      items: [
        {
          ...incoming,
          analysis_id: "new-analysis",
          status: "completed",
          work_status: "pending",
        },
        ...previous.items,
      ],
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Continuar trabalho" }));
  expect(mocks.push).toHaveBeenLastCalledWith(
    expect.stringContaining("review=new-analysis"),
  );
});

it("takes a reimport to the new batch on the pending queue, even with matching filenames", async () => {
  const oldPage = await mocks.request();
  const oldItem = oldPage.items[0];
  mocks.request.mockResolvedValue({
    ...oldPage,
    items: [
      oldItem,
      {
        ...oldItem,
        job_id: "new-job",
        batch_id: "new-batch",
        analysis_id: "new-analysis",
      },
    ],
    total: 2,
  });
  mocks.query = "area=finance&client=some-client&review=a&movement=saved";
  const view = render(<E3App />);
  fireEvent.click(screen.getByRole("button", { name: "Reimportar" }));
  expect(mocks.push).toHaveBeenLastCalledWith(
    "/central?area=documents&tab=pending",
  );
  mocks.query = "area=documents&tab=pending";
  view.rerender(<E3App />);
  expect(screen.getByText(/Arquivo recebido para nova leitura/)).toBeVisible();
  fireEvent.click(
    await screen.findByRole("button", { name: "Continuar trabalho" }),
  );
  expect(mocks.push).toHaveBeenLastCalledWith(
    expect.stringContaining("review=new-analysis"),
  );
});

it("distinguishes same-name imports and deletes only the selected job", async () => {
  const data = await mocks.request();
  const item = { ...data.items[0], version: 3, delete_blocker: null };
  const imports = [
    { ...item, created_at: "2026-12-06T15:40:00Z" },
    {
      ...item,
      job_id: "same-second",
      analysis_id: "same-second-analysis",
      created_at: "2026-12-06T15:40:00.150Z",
    },
    {
      ...item,
      job_id: "later-import",
      analysis_id: "later-analysis",
      created_at: "2026-12-06T15:41:00Z",
    },
  ];
  let deleted = false;
  mocks.request.mockImplementation(async (path: string) => {
    if (path.endsWith("/jobs/j/delete")) {
      deleted = true;
      return { deleted: true };
    }
    return {
      ...data,
      items: deleted ? imports.slice(1) : imports,
      total: deleted ? 2 : 3,
    };
  });
  render(<E3App />);
  const queue = await screen.findByLabelText("Fila de documentos");
  const rows = await within(queue).findAllByRole("button", {
    name: "Extrato.csv",
  });
  expect(rows[0].querySelector("time")).toHaveAttribute(
    "datetime",
    imports[0].created_at,
  );
  expect(rows[0]).toHaveTextContent("ID da importação j");
  expect(rows[1]).toHaveTextContent("ID da importação same-second");
  expect(rows[2].querySelector("time")).toHaveAttribute(
    "datetime",
    imports[2].created_at,
  );
  expect(rows[2]).not.toHaveTextContent("ID da importação");
  const options = within(queue).getAllByLabelText("Opções para Extrato.csv");
  expect(options[0]).toHaveAccessibleDescription(/ID da importação j/);
  fireEvent.click(options[0]);
  const selectedMenu = options[0].closest("details")!;
  fireEvent.click(
    within(selectedMenu).getByRole("button", { name: "Excluir documento" }),
  );
  const dialog = screen.getByRole("dialog", { name: "Excluir documento" });
  expect(dialog).toHaveTextContent("Extrato.csv");
  expect(dialog).toHaveTextContent("06/12/2026");
  expect(dialog).toHaveTextContent("ID da importação j");
  expect(deleted).toBe(false);
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Excluir definitivamente" }),
  );
  await screen.findByText("Documento removido da Central.");
  expect(mocks.request).toHaveBeenCalledWith(
    "/api/pro/document-work/jobs/j/delete",
    { expected_version: 3 },
  );
  expect(
    await screen.findAllByRole("button", { name: "Extrato.csv" }),
  ).toHaveLength(2);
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
