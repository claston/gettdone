import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { FinancialMonth } from "@/data/financial-center-service";
import { MovementsPage } from "./movements-page";

const load = vi.hoisted(() => vi.fn());
vi.mock("@/data/financial-center-service", async (original) => ({
  ...(await original<object>()),
  loadFinancialMonth: load,
}));
vi.mock("next/navigation", async () => {
  const { useSyncExternalStore } = await import("react");
  const pushState = window.history.pushState.bind(window.history);
  window.history.pushState = (...args) => {
    pushState(...args);
    window.dispatchEvent(new Event("test-url"));
  };
  const change = (url: string) => {
    window.history.pushState(null, "", url);
    window.dispatchEvent(new Event("test-url"));
  };
  return {
    useRouter: () => ({ push: change, replace: change }),
    useSearchParams: () =>
      new URLSearchParams(
        useSyncExternalStore(
          (fn) => {
            window.addEventListener("test-url", fn);
            return () => window.removeEventListener("test-url", fn);
          },
          () => window.location.search,
        ),
      ),
  };
});
vi.mock("./source-dialog", () => ({
  SourceDialog: ({
    movement,
    onClose,
  }: {
    movement: { source: { filename: string } };
    onClose(): void;
  }) => (
    <div role="dialog" aria-label="Documento original">
      <p>{movement.source.filename}</p>
      <button onClick={onClose}>Voltar às movimentações</button>
    </div>
  ),
}));

function month(client = "client_a"): FinancialMonth {
  return {
    client: { id: client, name: "Café Aurora", tax_id: null },
    month: "2026-04",
    accounts: [{ id: "acc_a", label: "Banco Jardim · 1081-1" }],
    days: [
      {
        date: "2026-04-01",
        count: 54,
        pending_count: 1,
        coverage: "unknown",
        currency: "BRL",
        inflows: "1200.10",
        outflows: "200.00",
        consolidation: "observed",
      },
    ],
    movements: [
      {
        id: "move_a",
        date: "2026-04-01",
        amount: "10.10",
        currency: "BRL",
        description: "Recebimento Aurora",
        account_id: "acc_a",
        version: 2,
        review_state: "reviewed",
        pending: false,
        possible_duplicate: false,
        source: {
          analysis_id: "an_a",
          job_id: "job_a",
          batch_id: "batch_a",
          filename: "aurora.pdf",
          page: 2,
          analysis_version: 2,
          availability: "available",
        },
      },
    ],
    next_cursor: "next-page",
    coverage: "unknown",
    financial_reconciliation: "not_implemented",
    unavailable_sources: 0,
    legacy_sources: 0,
    access_expires_at: null,
  };
}
beforeEach(() => {
  vi.clearAllMocks();
  window.history.replaceState(
    null,
    "",
    "/financial/client_a?month=2026-04&accounts=acc_a",
  );
  load.mockResolvedValue(month());
});

describe("Movimentações V2", () => {
  it("entra direto na tabela e usa os totais da consulta inteira", async () => {
    render(<MovementsPage clientId="client_a" />);
    expect(await screen.findByText("Recebimento Aurora")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Movimentações" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/54 movimentações/)).toBeInTheDocument();
    expect(screen.getByText(/1\.200,10/)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", {
        name: /Importar|Calendário|Conciliação|Fechamento/,
      }),
    ).not.toBeInTheDocument();
    expect(screen.getByText(/cobertura.*não confirmada/i)).toBeInTheDocument();
  });
  it("abre a origem e retorna ao mesmo recorte sem abrir edição financeira", async () => {
    render(<MovementsPage clientId="client_a" />);
    const source = await screen.findByRole("button", {
      name: /Ver origem de Recebimento Aurora/,
    });
    fireEvent.click(source);
    expect(
      await screen.findByRole("dialog", { name: "Documento original" }),
    ).toBeInTheDocument();
    expect(window.location.search).toContain("source=move_a");
    fireEvent.click(
      screen.getByRole("button", { name: "Voltar às movimentações" }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(window.location.search).toBe("?month=2026-04&accounts=acc_a");
    expect(load).toHaveBeenCalledTimes(1);
  });
  it("não exibe uma resposta antiga após trocar de empresa", async () => {
    let finish!: (value: FinancialMonth) => void;
    load
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            finish = resolve;
          }),
      )
      .mockResolvedValueOnce({
        ...month("client_b"),
        movements: [],
        days: [],
        next_cursor: null,
      });
    const view = render(<MovementsPage clientId="client_a" />);
    view.rerender(<MovementsPage clientId="client_b" />);
    await screen.findByText(/Nenhuma movimentação/);
    await act(async () => finish(month()));
    expect(screen.queryByText("Recebimento Aurora")).not.toBeInTheDocument();
  });
  it("mantém a ambiguidade financeira e o aviso com destino documental verdadeiro", async () => {
    const data = month();
    data.days[0] = {
      ...data.days[0],
      consolidation: "review_required",
      inflows: null,
      outflows: null,
    };
    data.legacy_sources = 2;
    data.unavailable_sources = 1;
    load.mockResolvedValue(data);
    render(<MovementsPage clientId="client_a" />);
    await screen.findByText("Recebimento Aurora");
    expect(screen.queryByText(/1\.200,10/)).not.toBeInTheDocument();
    expect(screen.getAllByText("Não consolidado").length).toBeGreaterThan(0);
    expect(
      screen.getByRole("link", { name: "Consultar documentos da empresa" }),
    ).toHaveAttribute("href", "/documents?client=client_a");
    expect(
      screen.getByText(/Há extratos da empresa que não estão incluídos/),
    ).toBeInTheDocument();
  });
  it("não apresenta totais mensais como totais do filtro de revisão", async () => {
    window.history.replaceState(
      null,
      "",
      "/financial/client_a?month=2026-04&pending=true",
    );
    render(<MovementsPage clientId="client_a" />);
    await screen.findByText("Recebimento Aurora");
    expect(screen.getByText("1 movimentação no recorte")).toBeInTheDocument();
    expect(screen.queryByText(/1\.200,10/)).not.toBeInTheDocument();
    expect(
      screen.getByText(/Os totais do filtro de revisão não estão disponíveis/),
    ).toBeInTheDocument();
  });
  it("o recorte diário não inclui totais de outro dia do mês", async () => {
    window.history.replaceState(
      null,
      "",
      "/financial/client_a?month=2026-04&day=2026-04-01",
    );
    const data = month();
    data.days.push({
      ...data.days[0],
      date: "2026-04-02",
      count: 8,
      inflows: "9000.00",
    });
    load.mockResolvedValue(data);
    render(<MovementsPage clientId="client_a" />);
    await screen.findByText("Recebimento Aurora");
    expect(screen.getByText("54 movimentações no recorte")).toBeInTheDocument();
    expect(screen.getByText(/1\.200,10/)).toBeInTheDocument();
    expect(screen.queryByText(/10\.200,10/)).not.toBeInTheDocument();
  });
});
