import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ProSessionGate } from "@/components/pro-session-gate";
import { createMockWorkspaceRepository } from "@/data/mock-workspace-repository";
import type { Batch, WorkspaceRepository } from "@/domain/workspace";
import { WorkspaceScreen } from "./workspace-screen";

afterEach(() => vi.unstubAllGlobals());

const processingBatch: Batch = {
  id: "batch-live",
  name: "Lote em processamento",
  clientName: "Workspace OFX Simples PRO",
  period: "em processamento",
  createdAt: "2026-10-14T12:00:00Z",
  quota: { used: 1, limit: 50, unit: "FILES" },
  conversions: [
    {
      id: "job-live",
      batchId: "batch-live",
      fileName: "extrato-outubro.pdf",
      bankName: "Instituição não identificada",
      period: "Período indisponível",
      status: "PROCESSING",
      reviewStatus: "PENDING",
      transactionCount: 0,
      suspectedCount: 0,
      editedCount: 0,
      pdf: {
        url: "/mock-statement?bank=Processando",
        pageCount: 1,
        fileName: "extrato-outubro.pdf",
      },
      transactions: [],
    },
  ],
};

const completedBatch: Batch = {
  ...processingBatch,
  name: "Lote 14/10/2026–14/10/2026",
  period: "14/10/2026–14/10/2026",
  conversions: [
    {
      ...processingBatch.conversions[0],
      bankName: "Banco Teste",
      period: "14/10/2026–14/10/2026",
      status: "READY",
      transactionCount: 1,
      transactions: [
        {
          id: "row_1",
          date: "14/10/2026",
          description: "PIX concluído",
          credit: 100,
          debit: null,
          balance: 100,
          fieldStates: {
            date: "ORIGINAL",
            description: "ORIGINAL",
            credit: "ORIGINAL",
            debit: "ORIGINAL",
            balance: "ORIGINAL",
          },
        },
      ],
    },
  ],
};

describe("WorkspaceScreen", () => {
  it.each([
    ["undated_grid_excluded", "Somente a primeira tabela. A outra contém um lançamento sem data."],
    ["post_period_entries", "1 lançamento posterior a 09/03/2032 ficou fora dos arquivos."],
  ])("mostra a exclusão %s sem sugerir que faltam páginas", async (reason, statementScope) => {
    const fixture = {
      ...completedBatch,
      conversions: [{
        ...completedBatch.conversions[0], statementScope, partialStatement: true,
        reviewWarnings: [reason, "partial_statement"],
      }],
    };
    render(
      <WorkspaceScreen
        embedded
        batchId={fixture.id}
        repository={createMockWorkspaceRepository({ fixture, latencyMs: 0 })}
      />,
    );
    expect(await screen.findByText(statementScope)).toHaveAttribute("role", "note");
    expect(screen.queryByText(/páginas ausentes/)).not.toBeInTheDocument();
  });
  it("shows the scope of the selected statement before exporting the batch", async () => {
    const statementScope = "Os lançamentos das seções adicionais ficaram de fora.";
    const fixture = {
      ...completedBatch,
      conversions: [{ ...completedBatch.conversions[0], statementScope }],
    };
    render(
      <WorkspaceScreen
        embedded
        batchId={fixture.id}
        repository={createMockWorkspaceRepository({ fixture, latencyMs: 0 })}
      />,
    );
    expect(await screen.findByText(statementScope)).toHaveAttribute("role", "note");
  });

  it("shows a single financial refusal without promising other files or a saved result", async () => {
    const fixture: Batch = {
      ...completedBatch,
      name: "Lote em processamento",
      conversions: [{
        ...completedBatch.conversions[0],
        status: "FAILED",
        errorCode: "PdfFinancialValidationError",
        errorMessage: "Confira o sinal do valor na página 1.",
      }],
    };
    render(
      <WorkspaceScreen
        embedded
        batchId={fixture.id}
        repository={createMockWorkspaceRepository({ fixture, latencyMs: 0 })}
      />,
    );
    expect(await screen.findByText("Confira o sinal do valor na página 1.")).toBeVisible();
    expect(screen.getByText("Não foi possível confirmar os dados financeiros")).toBeVisible();
    expect(screen.getByText("Prévia indisponível")).toBeVisible();
    expect(screen.queryByText(/restante do lote|^Salvo$|Lote em processamento/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Baixar" })).toBeNull();
  });

  it("keeps failed fiscal conversions out of the old financial import flow", async () => {
    const fixture: Batch = {
      ...completedBatch,
      conversions: [
        {
          ...completedBatch.conversions[0],
          status: "FAILED",
          errorCode: "fiscal_invoice",
          errorMessage:
            "Este arquivo é uma nota fiscal eletrônica (NF-e ou NFS-e).",
        },
      ],
    };
    render(
      <WorkspaceScreen
        embedded
        batchId={fixture.id}
        repository={createMockWorkspaceRepository({ fixture, latencyMs: 0 })}
      />,
    );
    await screen.findByText(/Este arquivo é uma nota fiscal/);
    expect(
      screen.queryByLabelText("Empresa da nota fiscal"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Importar na gestão fiscal" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Abrir Central de Documentos" }),
    ).toHaveAttribute("href", "/central");
  });
  it("embeds converter review without its old menu or historical batch quota", async () => {
    const repository = createMockWorkspaceRepository({
      fixture: completedBatch,
      latencyMs: 0,
    });
    render(
      <WorkspaceScreen
        embedded
        batchId={completedBatch.id}
        repository={repository}
        dataMode="demo"
      />,
    );
    await screen.findByRole("heading", { name: completedBatch.name });
    expect(screen.getByRole("button", { name: "Exportar lote" })).toHaveAccessibleDescription(/duplicidades/);
    expect(
      screen.queryByRole("complementary", { name: "Navegação rápida" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Cota")).not.toBeInTheDocument();
  });
  it("abre a página de origem do evento mesmo quando seu ID difere da projeção bancária", async () => {
    const batch: Batch = {
      ...completedBatch,
      conversions: [
        {
          ...completedBatch.conversions[0],
          pdf: { url: "/mock-statement", pageCount: 3 },
          financialDocument: {
            document_type: "receivables_report",
            origin: "Banco sintético",
            notice: "Relatório de recebimentos.",
            validations: [],
            export: {
              available_formats: ["xlsx"],
              requires_destination_account: false,
            },
            events: [
              {
                event_id: "event-original",
                event_type: "receipt",
                status: "paid",
                reference: "123",
                description: "Recebimento sintético",
                dates: { payment: "2026-10-14" },
                amount: "100",
                cash_effect: "100",
                source_refs: [{ page: 2, line: 4 }],
              },
            ],
          },
        },
      ],
    };
    const repository = {
      ...createMockWorkspaceRepository({ latencyMs: 0 }),
      getBatch: vi.fn(async () => batch),
    };
    render(<WorkspaceScreen batchId={batch.id} repository={repository} />);
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Ver origem do evento Recebimento sintético",
      }),
    );
    expect(
      within(screen.getByLabelText("Documento original")).getByText("2", {
        selector: "strong",
      }),
    ).toBeVisible();
  });

  it("conclui extrato sem movimentação com aviso e download disponível", async () => {
    const batch: Batch = {
      ...completedBatch,
      conversions: [
        {
          ...completedBatch.conversions[0],
          noActivity: true,
          transactions: [],
          transactionCount: 0,
          downloadUrl: "/convert-report/an_empty?format=ofx",
        },
      ],
    };
    const repository: WorkspaceRepository = {
      getBatch: vi.fn(async () => batch),
      saveTransactions: vi.fn(),
      markReviewed: vi.fn(),
      retryConversion: vi.fn(),
      exportBatch: vi.fn(async () => ({
        fileName: "lote.zip",
        conversionCount: 1,
      })),
    };
    render(<WorkspaceScreen batchId={batch.id} repository={repository} />);
    expect(
      await screen.findByText("Extrato sem movimentação no período."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/duplicidades/)).not.toBeInTheDocument();
    expect(
      screen.getByText(
        "A conversão foi concluída. Você pode baixar o OFX sem lançamentos.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Baixar" }),
    ).toBeEnabled();
    expect(
      screen.getByRole("button", { name: "Marcar revisado" }),
    ).toBeEnabled();
    expect(
      screen.queryByText("Conversão interrompida"),
    ).not.toBeInTheDocument();
  });

  it("explica o extrato parcial e preserva os movimentos disponíveis", async () => {
    const batch: Batch = {
      ...completedBatch,
      conversions: [
        { ...completedBatch.conversions[0], partialStatement: true },
      ],
    };
    const repository = {
      ...createMockWorkspaceRepository({ latencyMs: 0 }),
      getBatch: vi.fn(async () => batch),
    };
    render(<WorkspaceScreen batchId={batch.id} repository={repository} />);
    const notice = await screen.findByText(/^Extrato parcial\b/);
    expect(notice).toHaveAttribute("role", "status");
    expect(notice).toHaveTextContent("Os movimentos disponíveis foram convertidos");
    expect(notice).toHaveTextContent("antes de usar os totais");
    expect(notice).toHaveTextContent("extrato consolidado completo");
    expect(
      screen.getByDisplayValue(
        batch.conversions[0].transactions[0].description,
      ),
    ).toBeInTheDocument();
  });
  it("mantém a linha excluída no lugar e permite restaurar sem perder seus valores", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    const repository = createMockWorkspaceRepository({ latencyMs: 0 });
    try {
      render(
        <WorkspaceScreen
          batchId="batch-setembro-2026"
          repository={repository}
        />,
      );
      const input = (
        await screen.findAllByDisplayValue("Pagamento de boleto")
      )[0];
      const row = input.closest("tr")!;
      const originalIndex = screen.getAllByRole("row").indexOf(row);
      fireEvent.click(within(row).getByRole("button", { name: /Remover/ }));
      expect(input).toBeInTheDocument();
      expect(row).toHaveClass("deleted-row");
      expect(input).toHaveAttribute("readonly");
      expect(within(row).getByText("Excluído")).toBeInTheDocument();
      fireEvent.click(within(row).getByRole("button", { name: /Restaurar/ }));
      expect(row).not.toHaveClass("deleted-row");
      expect(input).not.toHaveAttribute("readonly");
      expect(screen.getAllByRole("row").indexOf(row)).toBe(originalIndex);
    } finally {
      confirm.mockRestore();
    }
  });

  it("localiza a primeira ocorrência sem ocultar outras linhas e ignora acentos", async () => {
    const batch = structuredClone(completedBatch);
    const original = batch.conversions[0].transactions[0];
    batch.conversions[0].transactions = [
      { ...original, id: "one", description: "Crédito salário" },
      { ...original, id: "two", description: "Outro crédito" },
      { ...original, id: "three", description: "Pagamento" },
    ];
    const scrollIntoView = vi.fn();
    const descriptor = Object.getOwnPropertyDescriptor(
      HTMLElement.prototype,
      "scrollIntoView",
    );
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
      configurable: true,
      value: scrollIntoView,
    });
    try {
      const repository: WorkspaceRepository = {
        getBatch: vi.fn().mockResolvedValue(batch),
        saveTransactions: vi.fn(),
        markReviewed: vi.fn(),
        retryConversion: vi.fn(),
        exportBatch: vi.fn(),
      };
      render(<WorkspaceScreen batchId={batch.id} repository={repository} />);
      const locator = await screen.findByRole("searchbox", {
        name: "Buscar lançamentos",
      });
      locator.focus();
      fireEvent.change(locator, { target: { value: "CREDITO" } });
      expect(screen.getAllByRole("row")).toHaveLength(4);
      expect(
        screen.getByDisplayValue("Crédito salário").closest("tr"),
      ).toHaveClass("located-row");
      expect(
        screen.getByDisplayValue("Outro crédito").closest("tr"),
      ).not.toHaveClass("located-row");
      expect(scrollIntoView).toHaveBeenCalled();
      expect(locator).toHaveFocus();
      expect(repository.saveTransactions).not.toHaveBeenCalled();
      fireEvent.change(locator, { target: { value: "inexistente" } });
      expect(document.querySelector(".located-row")).toBeNull();
      expect(screen.getAllByRole("row")).toHaveLength(4);
    } finally {
      if (descriptor)
        Object.defineProperty(
          HTMLElement.prototype,
          "scrollIntoView",
          descriptor,
        );
      else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
    }
  });

  it("mantém a posição de origem ao corrigir a data sem mostrar a sequência interna", async () => {
    const batch = structuredClone(completedBatch);
    const original = batch.conversions[0].transactions[0];
    batch.conversions[0].transactions = [
      {
        ...original,
        id: "first",
        description: "PRIMEIRO",
        date: "30/04/2026",
        sourceSequence: 1,
      },
      {
        ...original,
        id: "second",
        description: "SEGUNDO",
        date: "30/04/2026",
        sourceSequence: 2,
      },
      {
        ...original,
        id: "third",
        description: "TERCEIRO",
        date: "29/04/2026",
        sourceSequence: 3,
      },
    ];
    const repository: WorkspaceRepository = {
      getBatch: vi.fn().mockResolvedValue(batch),
      saveTransactions: vi.fn().mockImplementation(async (_id, rows) => rows),
      markReviewed: vi.fn(),
      retryConversion: vi.fn(),
      exportBatch: vi.fn(),
    };
    render(<WorkspaceScreen batchId={batch.id} repository={repository} />);
    const first = (await screen.findAllByDisplayValue("30/04/2026"))[0];
    fireEvent.change(first, { target: { value: "01/04/2026" } });
    fireEvent.blur(first);
    await waitFor(() => expect(screen.getByText("Salvo")).toBeInTheDocument(), {
      timeout: 2000,
    });
    expect(screen.getAllByRole("row")[1]).toContainElement(
      screen.getByDisplayValue("PRIMEIRO"),
    );
    expect(screen.getAllByRole("row")[2]).toContainElement(
      screen.getByDisplayValue("SEGUNDO"),
    );
    expect(
      screen.getAllByRole("columnheader").map((cell) => cell.textContent),
    ).toEqual([
      "Data",
      "Descrição",
      "Documento",
      "Crédito",
      "Débito",
      "Saldo",
      "Ações",
    ]);
  });

  it("valida a inclusão e permite cancelar sem alterar o documento", async () => {
    const repository: WorkspaceRepository = {
      getBatch: vi.fn().mockResolvedValue(completedBatch),
      saveTransactions: vi.fn(),
      markReviewed: vi.fn(),
      retryConversion: vi.fn(),
      exportBatch: vi.fn(),
    };
    render(
      <WorkspaceScreen batchId={completedBatch.id} repository={repository} />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Adicionar" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Descrição"), {
      target: { value: "Não incluir" },
    });
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Incluir lançamento" }),
    );
    expect(within(dialog).getByRole("alert")).toHaveTextContent(
      "Informe um valor positivo",
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByDisplayValue("Não incluir")).not.toBeInTheDocument();
    expect(repository.saveTransactions).not.toHaveBeenCalled();
    expect(screen.getAllByRole("row")).toHaveLength(2);
  });
  it("inclui pelo diálogo, mostra no início e ordena pela data depois de salvar", async () => {
    let finish: (() => void) | undefined;
    const repository: WorkspaceRepository = {
      getBatch: vi.fn().mockResolvedValue(completedBatch),
      saveTransactions: vi.fn().mockImplementation(
        () =>
          new Promise<void>((resolve) => {
            finish = resolve;
          }),
      ),
      markReviewed: vi.fn(),
      retryConversion: vi.fn(),
      exportBatch: vi.fn(),
    };
    render(
      <WorkspaceScreen batchId={completedBatch.id} repository={repository} />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Adicionar" }));
    const dialog = screen.getByRole("dialog", { name: "Adicionar lançamento" });
    fireEvent.change(within(dialog).getByLabelText("Data"), {
      target: { value: "20/10/2026" },
    });
    fireEvent.change(within(dialog).getByLabelText("Descrição"), {
      target: { value: "Transação manual" },
    });
    fireEvent.change(within(dialog).getByLabelText("Documento (opcional)"), {
      target: { value: "000MANUAL" },
    });
    fireEvent.change(within(dialog).getByLabelText("Crédito"), {
      target: { value: "50,00" },
    });
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Incluir lançamento" }),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getAllByRole("row")[1]).toContainElement(
      screen.getByDisplayValue("Transação manual"),
    );
    expect(screen.getByLabelText("Documento de Transação manual")).toHaveValue(
      "000MANUAL",
    );
    await waitFor(
      () => expect(repository.saveTransactions).toHaveBeenCalled(),
      { timeout: 1800 },
    );
    await act(async () => finish!());
    expect(screen.getAllByRole("row")[2]).toContainElement(
      screen.getByDisplayValue("Transação manual"),
    );
  });

  it("agrupa pela página de origem e permite abrir a página correspondente", async () => {
    const batch = structuredClone(completedBatch);
    batch.conversions[0].pdf!.pageCount = 3;
    batch.conversions[0].transactions[0].sourcePage = 3;
    const repository: WorkspaceRepository = {
      getBatch: vi.fn().mockResolvedValue(batch),
      saveTransactions: vi.fn(),
      markReviewed: vi.fn(),
      retryConversion: vi.fn(),
      exportBatch: vi.fn(),
    };
    render(<WorkspaceScreen batchId={batch.id} repository={repository} />);
    fireEvent.change(await screen.findByLabelText("Organizar lançamentos"), {
      target: { value: "PAGES" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Ver página 3 no PDF" }),
    );
    expect(
      screen.getByText("3", { selector: ".pdf-controls strong" }),
    ).toBeInTheDocument();
    expect(screen.getByDisplayValue("PIX concluído")).toBeInTheDocument();
  });

  it("carrega o PDF autenticado, mostra retry e libera o blob ao sair", async () => {
    const batch = structuredClone(completedBatch);
    batch.conversions[0].pdf!.url =
      "/api/pro/conversion-batches/b/jobs/j/document";
    const create = vi.fn().mockReturnValue("blob:test-pdf");
    const revoke = vi.fn();
    vi.stubGlobal(
      "URL",
      class extends URL {
        static createObjectURL = create;
        static revokeObjectURL = revoke;
      },
    );
    const repository: WorkspaceRepository = {
      getBatch: vi.fn().mockResolvedValue(batch),
      saveTransactions: vi.fn(),
      markReviewed: vi.fn(),
      retryConversion: vi.fn(),
      exportBatch: vi.fn(),
      loadDocument: vi
        .fn()
        .mockRejectedValueOnce(new Error("Falha temporária"))
        .mockResolvedValue(new Blob(["%PDF"], { type: "application/pdf" })),
    };
    const { unmount } = render(
      <WorkspaceScreen batchId={batch.id} repository={repository} />,
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Recarregar PDF" }),
    );
    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(document.querySelector("iframe")).toBeNull();
    expect(repository.loadDocument).toHaveBeenCalledTimes(2);
    unmount();
    expect(revoke).toHaveBeenCalledWith("blob:test-pdf");
    vi.unstubAllGlobals();
  });
  it.each(["ofx", "csv", "xlsx"])(
    "mostra o formato %s sem erro de PDF e mantém os lançamentos",
    async (extension) => {
      const batch: Batch = {
        ...completedBatch,
        conversions: [
          {
            ...completedBatch.conversions[0],
            fileName: `extrato.${extension}`,
            pdf: null,
          },
        ],
      };
      const repository: WorkspaceRepository = {
        getBatch: vi.fn().mockResolvedValue(batch),
        saveTransactions: vi.fn(),
        markReviewed: vi.fn(),
        retryConversion: vi.fn(),
        exportBatch: vi.fn(),
      };
      render(<WorkspaceScreen batchId={batch.id} repository={repository} />);

      expect(
        await screen.findByText(
          `Arquivo original em ${extension.toUpperCase()}`,
        ),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("table", { name: "Lançamentos extraídos" }),
      ).toBeInTheDocument();
      expect(screen.getByDisplayValue("PIX concluído")).toBeInTheDocument();
      expect(
        screen.queryByText("Prévia indisponível"),
      ).not.toBeInTheDocument();
      expect(document.querySelector("iframe")).toBeNull();
    },
  );

  it("identifica a demonstração e preserva sua rota ao trocar de conversão", async () => {
    render(
      <WorkspaceScreen
        batchId="batch-setembro-2026"
        dataMode="demo"
        repository={createMockWorkspaceRepository({ latencyMs: 0 })}
      />,
    );

    expect(
      await screen.findByText("Dados de demonstração"),
    ).toBeInTheDocument();
    expect(screen.getByTitle("Usuário de demonstração")).toHaveTextContent(
      "UD",
    );

    fireEvent.click(screen.getByRole("option", { name: /Nubank/ }));

    expect(window.location.pathname).toBe(
      "/demo/review/batch-setembro-2026/conv-nubank",
    );
  });

  it("usa a identidade autenticada no workspace real", async () => {
    const authService = {
      currentUser: vi.fn().mockResolvedValue({
        user_id: "usr-1",
        name: "Usuário Canário",
        email: "canario@example.com",
      }),
      login: vi.fn(),
      logout: vi.fn(),
    };

    render(
      <ProSessionGate authService={authService}>
        <WorkspaceScreen
          batchId="batch-setembro-2026"
          repository={createMockWorkspaceRepository({ latencyMs: 0 })}
        />
      </ProSessionGate>,
    );

    expect(await screen.findByTitle("Usuário Canário")).toHaveTextContent("UC");
    expect(screen.queryByText("Dados de demonstração")).not.toBeInTheDocument();
  });

  it("integra navegador, PDF e lançamentos usando somente o repository mock", async () => {
    render(
      <WorkspaceScreen
        batchId="batch-setembro-2026"
        repository={createMockWorkspaceRepository({ latencyMs: 0 })}
      />,
    );

    expect(
      (await screen.findAllByText("Santander_092026.pdf"))[0],
    ).toBeInTheDocument();
    expect(
      screen.getByLabelText("Visualizador do extrato original"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("table", { name: "Lançamentos extraídos" }),
    ).toBeInTheDocument();
  });

  it("mantém o PDF visível e atualiza os dados quando o processamento termina", async () => {
    let finishRefresh: ((batch: Batch) => void) | undefined;
    const repository: WorkspaceRepository = {
      getBatch: vi
        .fn()
        .mockResolvedValueOnce(processingBatch)
        .mockImplementationOnce(
          () =>
            new Promise<Batch>((resolve) => {
              finishRefresh = resolve;
            }),
        )
        .mockResolvedValue(completedBatch),
      saveTransactions: vi.fn(),
      markReviewed: vi.fn(),
      retryConversion: vi.fn(),
      exportBatch: vi.fn(),
    };

    render(
      <WorkspaceScreen
        batchId="batch-live"
        repository={repository}
        pollIntervalMs={10}
      />,
    );

    expect(
      await screen.findByLabelText("Visualizador do extrato original"),
    ).toBeInTheDocument();
    expect(screen.getByText("Aguardando lançamentos")).toBeInTheDocument();

    await waitFor(() => expect(repository.getBatch).toHaveBeenCalledTimes(2));
    await act(async () => finishRefresh?.(completedBatch));

    expect(
      await screen.findByRole("table", { name: "Lançamentos extraídos" }),
    ).toBeInTheDocument();
    expect(screen.getByDisplayValue("PIX concluído")).toBeInTheDocument();
  });

  it("edita inline, preserva a alteração e apresenta o autosave", async () => {
    render(
      <WorkspaceScreen
        batchId="batch-setembro-2026"
        repository={createMockWorkspaceRepository({ latencyMs: 0 })}
      />,
    );

    const input = (
      await screen.findAllByDisplayValue("Pagamento de boleto")
    )[0];
    fireEvent.change(input, { target: { value: "Pagamento de fornecedor" } });

    expect(screen.getByDisplayValue("Pagamento de fornecedor")).toHaveClass(
      "is-edited",
    );
    await waitFor(() => expect(screen.getByText("Salvo")).toBeInTheDocument(), {
      timeout: 2500,
    });
  });

  it("filtra rapidamente os campos suspeitos", async () => {
    render(
      <WorkspaceScreen
        batchId="batch-setembro-2026"
        repository={createMockWorkspaceRepository({ latencyMs: 0 })}
      />,
    );

    await screen.findAllByText("Santander_092026.pdf");
    fireEvent.click(screen.getByRole("button", { name: /A conferir/ }));

    const movements = screen.getAllByRole("row").filter((row) => row.dataset.transactionId);
    expect(movements.map((row) => row.dataset.transactionId)).toEqual([
      "conv-santander-tx-2",
      "conv-santander-tx-5",
      "conv-santander-tx-10",
    ]);
    for (const row of movements) {
      expect(row.nextElementSibling?.querySelector("summary")).toHaveTextContent(
        "Lançamento a conferir",
      );
    }
  });

  it("preserva a edição ao alternar entre conversões", async () => {
    render(
      <WorkspaceScreen
        batchId="batch-setembro-2026"
        repository={createMockWorkspaceRepository({ latencyMs: 0 })}
      />,
    );

    const input = (
      await screen.findAllByDisplayValue("Pagamento de boleto")
    )[0];
    fireEvent.change(input, { target: { value: "Fornecedor confirmado" } });
    fireEvent.click(screen.getByRole("option", { name: /Nubank/ }));
    fireEvent.click(screen.getByRole("option", { name: /Santander/ }));

    expect(
      screen.getByDisplayValue("Fornecedor confirmado"),
    ).toBeInTheDocument();
  });
});
