import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { CentralShell } from "./central-shell";

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  refreshUser: vi.fn(),
  logout: vi.fn(),
  user: {
    user_id: "user",
    name: "Conta de teste",
    email: "test@example.test",
    quota_mode: "pages",
    quota_limit: 150,
    quota_remaining: 127,
    plan_name: "Profissional",
  },
}));
vi.mock("next/navigation", () => ({
  usePathname: () => "/conversions",
  useRouter: () => ({ push: mocks.push }),
}));
vi.mock("@/components/pro-session-gate", () => ({
  useProSession: () => mocks,
}));

beforeEach(() => {
  vi.clearAllMocks();
  mocks.refreshUser.mockResolvedValue(undefined);
  mocks.logout.mockResolvedValue(undefined);
});

it.each(["documents", "finance", "converter"] as const)(
  "keeps the same modules and real account usage in %s",
  async (area) => {
    render(
      <CentralShell area={area}>
        <p>Conteúdo do módulo</p>
      </CentralShell>,
    );
    const modules = screen.getByRole("navigation", { name: "Módulos" });
    expect(
      within(modules).getByRole("button", { name: "Central de Documentos" }),
    ).toBeInTheDocument();
    expect(
      within(modules).getByRole("button", { name: "Central Financeira" }),
    ).toBeInTheDocument();
    expect(
      within(modules).getByRole("link", { name: "Conversor" }),
    ).toHaveAttribute("href", "/conversions");
    expect(
      screen.getByRole("link", { name: "Consumo: 23 de 150 páginas" }),
    ).toHaveAttribute("href", "/account");
    expect(screen.getByRole("link", { name: "Conta e plano" })).toHaveAttribute(
      "href",
      "/account",
    );
    expect(
      screen.queryByRole("link", { name: "Clientes" }),
    ).not.toBeInTheDocument();
    expect(screen.getByText("Conteúdo do módulo")).toBeInTheDocument();
    await waitFor(() => expect(mocks.refreshUser).toHaveBeenCalled());
  },
);

it("selects the converter and navigates back through the same mobile menu", () => {
  render(
    <CentralShell area="converter">
      <p>Conversão</p>
    </CentralShell>,
  );
  expect(screen.getByRole("link", { name: "Conversor" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  fireEvent.click(screen.getByRole("button", { name: "Menu" }));
  expect(screen.getByRole("button", { name: "Menu" })).toHaveAttribute(
    "aria-expanded",
    "true",
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Central de Documentos" }),
  );
  expect(mocks.push).toHaveBeenCalledWith("/central");
  expect(screen.getByRole("button", { name: "Menu" })).toHaveAttribute(
    "aria-expanded",
    "false",
  );
});

it("lets the document flow handle module changes and preserve its navigation guard", () => {
  const navigate = vi.fn();
  render(
    <CentralShell area="documents" onAreaChange={navigate}>
      <p>Documentos</p>
    </CentralShell>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Central Financeira" }));
  expect(navigate).toHaveBeenCalledWith("finance");
  expect(mocks.push).not.toHaveBeenCalled();
});
