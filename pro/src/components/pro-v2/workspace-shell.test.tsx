import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { WorkspaceShell } from "./workspace-shell";
import { WorkspaceClientsPage } from "./clients-page";

const catalog = vi.hoisted(() => vi.fn());
vi.mock("@/data/organization-service", () => ({
  organizationService: { catalog, saveClient: vi.fn() },
}));
vi.mock("@/components/pro-session-gate", () => ({
  useProSession: () => ({
    user: { user_id: "owner_a", name: "Escritório local" },
    logout: vi.fn(),
  }),
}));
vi.mock("next/navigation", async () => {
  const { useSyncExternalStore } = await import("react");
  function useUrl() {
    return useSyncExternalStore(
      (fn) => {
        window.addEventListener("test-url", fn);
        return () => window.removeEventListener("test-url", fn);
      },
      () => window.location.href,
    );
  }
  return {
    usePathname: () => new URL(useUrl()).pathname,
    useSearchParams: () => new URL(useUrl()).searchParams,
    useRouter: () => ({
      push: (url: string) => {
        window.history.pushState(null, "", url);
        window.dispatchEvent(new Event("test-url"));
      },
    }),
  };
});
const data = {
  clients: [
    {
      id: "client_a",
      name: "Café Aurora",
      tax_id: "11111111000111",
      trade_name: "Cafeteria",
    },
    {
      id: "client_b",
      name: "Estúdio Forma",
      tax_id: null,
      trade_name: "Arquitetura",
    },
  ],
  accounts: [{ id: "acc_a", client_id: "client_a", name: "Conta Aurora" }],
  periods: [],
};
beforeEach(() => {
  vi.clearAllMocks();
  window.history.replaceState(null, "", "/dashboard");
  catalog.mockResolvedValue(data);
});

describe("escritório e empresa V2", () => {
  it("reutiliza o catálogo em carteira tabular e abre diretamente o Financeiro", async () => {
    render(
      <WorkspaceShell>
        <WorkspaceClientsPage />
      </WorkspaceShell>,
    );
    const row = (
      await screen.findByRole("link", { name: "Café Aurora Cafeteria" })
    ).closest("tr")!;
    expect(
      within(row).getByRole("link", { name: "Financeiro" }),
    ).toHaveAttribute("href", "/financial/client_a");
    expect(
      within(row).getByRole("link", { name: "Documentos" }),
    ).toHaveAttribute("href", "/documents?client=client_a");
    expect(
      screen.queryByRole("heading", { name: /dashboard/i }),
    ).not.toBeInTheDocument();
    expect(catalog).toHaveBeenCalledTimes(1);
    fireEvent.change(
      screen.getByRole("searchbox", { name: "Buscar cliente" }),
      { target: { value: "cafe" } },
    );
    expect(
      screen.queryByRole("link", { name: "Estúdio Forma Arquitetura" }),
    ).not.toBeInTheDocument();
  });
  it("troca de empresa sem transportar conta ou origem e recupera o recorte da primeira", async () => {
    window.history.replaceState(
      null,
      "",
      "/financial/client_a?month=2026-04&accounts=acc_a&source=move_a",
    );
    render(
      <WorkspaceShell>
        <p>Consulta</p>
      </WorkspaceShell>,
    );
    const select = await screen.findByRole("combobox", {
      name: "Empresa ativa",
    });
    await waitFor(() => expect(select).toHaveValue("client_a"));
    expect(screen.getByRole("link", { name: "Movimentações" })).toHaveAttribute(
      "href",
      "/financial/client_a?month=2026-04&accounts=acc_a",
    );
    fireEvent.change(select, { target: { value: "client_b" } });
    expect(window.location.pathname).toBe("/financial/client_b");
    expect(window.location.search).toBe("");
    fireEvent.change(select, { target: { value: "client_a" } });
    expect(window.location.search).toBe("?month=2026-04&accounts=acc_a");
    expect(
      screen.getByRole("link", { name: "Conversor independente" }),
    ).toHaveAttribute("href", "/conversions");
    expect(
      screen.queryByRole("link", {
        name: /Conciliação|Resumo mensal|Importar/,
      }),
    ).not.toBeInTheDocument();
  });
  it("recupera falha de catálogo e mantém o conversor acessível", async () => {
    catalog.mockRejectedValueOnce(new Error("offline"));
    render(
      <WorkspaceShell>
        <WorkspaceClientsPage />
      </WorkspaceShell>,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Não foi possível carregar os clientes",
    );
    expect(screen.getByRole("link", { name: "Conversor" })).toHaveAttribute(
      "href",
      "/conversions",
    );
    fireEvent.click(screen.getByRole("button", { name: "Tentar novamente" }));
    await screen.findByRole("link", { name: "Café Aurora Cafeteria" });
  });
  it("fecha o menu por Escape e devolve foco ao acionador", async () => {
    render(
      <WorkspaceShell>
        <p>Consulta</p>
      </WorkspaceShell>,
    );
    await act(async () => {});
    const toggle = screen.getByRole("button", { name: "Abrir menu" });
    fireEvent.click(toggle);
    const firstLink = screen.getByRole("link", { name: /^ofx\s*simples/ });
    expect(firstLink).toHaveFocus();
    screen.getByRole("button", { name: "Sair" }).focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(firstLink).toHaveFocus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveFocus();
  });
});
