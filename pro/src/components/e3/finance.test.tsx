import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { Finance } from "./finance";
const mocks = vi.hoisted(() => ({ request: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: mocks.replace }),
  useSearchParams: () =>
    new URLSearchParams(
      "area=finance&client=c&view=monthly&start=2026-10-01&end=2026-10-31&account=a",
    ),
}));
vi.mock("./api", () => ({ request: mocks.request }));
vi.mock("./original", () => ({
  Original: () => <div>Original preservado</div>,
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
