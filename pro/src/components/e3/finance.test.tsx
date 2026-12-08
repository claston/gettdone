import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { Finance } from "./finance";
const mocks = vi.hoisted(() => ({
  request: vi.fn(),
  replace: vi.fn(),
  query: "",
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: mocks.replace }),
  useSearchParams: () => new URLSearchParams(mocks.query),
}));
vi.mock("./api", () => ({ request: mocks.request }));
vi.mock("./original", () => ({
  Original: ({ page }: { page?: number }) => (
    <div>Original preservado{page ? ` · Página ${page}` : ""}</div>
  ),
}));
beforeEach(() => {
  vi.clearAllMocks();
  mocks.query =
    "area=finance&client=c&view=monthly&start=2026-10-01&end=2026-10-31&account=a";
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
    month: "2026-10",
    period: { start: "2026-10-01", end: "2026-10-31" },
    total: 2,
    movements: [],
    statements: [],
    accounts: [{ id: "a", label: "Conta" }],
    reports: [
      {
        month: "2026-10",
        account_id: "a",
        currency: "BRL",
        count: 2,
        inflows: "150.00",
        outflows: "25.00",
        net: "125.00",
      },
    ],
    unavailable_sources: 0,
    legacy_sources: 0,
  });
});

const catalog = {
  clients: [{ id: "c", name: "Cliente", trade_name: "", tax_id: null }],
  accounts: [
    {
      id: "a",
      client_id: "c",
      name: "Conta",
      bank_code: "001",
      branch: "1",
      account_number: "123",
    },
  ],
  periods: [],
};
function finance(view = "monthly") {
  return render(
    <Finance
      catalog={catalog}
      client="c"
      view={view}
      setClient={() => {}}
      open={() => {}}
    />,
  );
}

it.each(["reviewed", "unreviewed"])(
  "does not turn unknown completeness into a review task (%s)",
  async (review_state) => {
    const base = await mocks.request();
    mocks.request.mockResolvedValue({
      ...base,
      coverage: "unknown",
      movements: [{ review_state }],
    });
    finance();
    await screen.findByLabelText("Resumo do período em BRL");
    expect(screen.queryByText(/cobertura/i)).not.toBeInTheDocument();
    expect(
      screen.queryByText(/totais podem estar incompletos/i),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText(
        "Movimentos enviados ao Financeiro no período selecionado.",
      ),
    ).toBeVisible();
    expect(screen.getAllByText("Saldo indisponível").length).toBeGreaterThan(0);
  },
);

it.each(["unavailable_sources", "legacy_sources"])(
  "preserves the incomplete-totals warning for %s",
  async (field) => {
    const base = await mocks.request();
    mocks.request.mockResolvedValue({ ...base, [field]: 1 });
    finance();
    expect(
      await screen.findByText(
        /Existem documentos deste cliente fora desta consulta/,
      ),
    ).toBeVisible();
    fireEvent.click(
      screen.getByRole("button", { name: "Ir à Central de Documentos" }),
    );
    const query = new URL(mocks.replace.mock.calls[0][0], "http://localhost")
      .searchParams;
    expect(query.get("area")).toBe("documents");
    expect(query.get("tab")).toBe("all");
    expect(query.get("client")).toBe("c");
  },
);

it("shows the last bank balance with its date and opens the original page", async () => {
  const base = await mocks.request();
  const balance = {
    month: null,
    currency: "BRL",
    start: "2026-10-01",
    end: "2026-10-31",
    opening: null,
    closing: {
      amount: "120.50",
      kind: "last_reported",
      date: "2026-10-27",
      source: {
        filename: "Anual.pdf",
        analysis_id: "a1",
        batch_id: "b1",
        job_id: "j1",
        page: 23,
      },
    },
    yield: null,
    movement_closing: null,
    difference: null,
  };
  mocks.request.mockResolvedValue({
    ...base,
    balance_account_count: 1,
    balance_summaries: [balance, { ...balance, month: "2026-10" }],
  });
  finance();
  const table = await screen.findByRole("table");
  fireEvent.click(
    within(table).getByRole("button", {
      name: /120,50.*Último saldo informado.*27\/10\/2026/,
    }),
  );
  const dialog = screen.getByRole("dialog", { name: "Composição do saldo" });
  expect(within(dialog).getByText("Entradas")).toBeVisible();
  expect(
    within(dialog).getByText(/confirmar o saldo na data do resumo/),
  ).toBeVisible();
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Original do saldo final" }),
  );
  expect(screen.getByText("Original preservado · Página 23")).toBeVisible();
});

it("shows a long period in chronological month rows and opens the selected month's movements", async () => {
  mocks.query =
    "area=finance&client=c&view=monthly&start=2026-01-15&end=2026-11-20&account=a";
  const base = await mocks.request();
  mocks.request.mockResolvedValue({
    ...base,
    period: { start: "2026-01-15", end: "2026-11-20" },
    reports: [{ ...base.reports[0], month: "2026-11" }],
  });
  finance();

  const table = await screen.findByRole("table", {
    name: "Resumo mensal em BRL",
  });
  const monthHeaders = within(table).getAllByRole("rowheader");
  expect(monthHeaders).toHaveLength(11);
  expect(monthHeaders[0]).toHaveTextContent(/jan.*2026/i);
  expect(monthHeaders[10]).toHaveTextContent(/nov.*2026/i);
  expect(within(table).getAllByRole("columnheader")).toHaveLength(6);
  expect(within(table).queryByText("Ainda não separadas")).toBeNull();
  expect(
    screen.getByText(/Entradas e saídas incluem transferências/),
  ).toBeVisible();

  const november = within(table).getByRole("row", { name: /^nov.*2026/i });
  fireEvent.click(within(november).getByRole("button", { name: /150,00/ }));
  await waitFor(() => {
    const request = mocks.request.mock.calls.at(-1)?.[0];
    const params = new URL(request, "http://localhost").searchParams;
    expect(params.get("direction")).toBe("in");
    expect(params.get("start_date")).toBe("2026-11-01");
    expect(params.get("end_date")).toBe("2026-11-20");
  });
});

it("uses monthly movements rather than the first/last movement interval to link statements", async () => {
  mocks.query =
    "area=finance&client=c&view=statements&start=2026-10-15&end=2026-12-20&account=a";
  const base = await mocks.request();
  mocks.request.mockResolvedValue({
    ...base,
    reports: [base.reports[0], { ...base.reports[0], month: "2026-12" }],
    statements: [
      {
        analysis_id: "an",
        job_id: "j",
        batch_id: "b",
        filename: "Exemplo.pdf",
        account_id: "a",
        currency: "BRL",
        start: "2026-10-15",
        end: "2026-12-20",
        count: 4,
      },
    ],
  });
  finance("statements");
  const table = await screen.findByLabelText("Extratos por conta e mês");
  expect(
    within(table).getAllByRole("button", { name: "Ver extratos" }),
  ).toHaveLength(2);
  expect(within(table).getByText("Sem movimentos na consulta")).toBeVisible();
  fireEvent.click(
    within(table).getAllByRole("button", { name: "Ver extratos" })[0],
  );
  const query = new URL(mocks.replace.mock.calls[0][0], "http://localhost")
    .searchParams;
  expect(query.get("account")).toBe("a");
  expect(query.get("start")).toBe("2026-10-15");
  expect(query.get("end")).toBe("2026-10-31");
});
it("opens a composition in a dialog with the amount's period, account and currency, preserving the underlying query", async () => {
  render(
    <Finance
      catalog={{
        clients: [{ id: "c", name: "Cliente", trade_name: "", tax_id: null }],
        accounts: [
          {
            id: "a",
            client_id: "c",
            name: "Conta",
            bank_code: "001",
            branch: "1",
            account_number: "123",
          },
        ],
        periods: [],
      }}
      client="c"
      view="monthly"
      setClient={() => {}}
      open={() => {}}
    />,
  );
  const summary = await screen.findByLabelText("Resumo do período em BRL");
  fireEvent.click(within(summary).getByRole("button", { name: /150,00/ }));
  expect(
    await screen.findByRole("dialog", {
      name: "Entradas dos extratos recebidos",
    }),
  ).toBeVisible();
  await waitFor(() =>
    expect(
      mocks.request.mock.calls.some(
        ([url]) =>
          url.includes("currency=BRL") &&
          url.includes("direction=in") &&
          url.includes("account=a") &&
          url.includes("start_date=2026-10-01"),
      ),
    ).toBe(true),
  );
  expect(mocks.replace).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Fechar janela" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(within(summary).getByRole("button", { name: /150,00/ })).toBeVisible();
});
