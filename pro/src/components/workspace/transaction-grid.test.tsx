import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Conversion, Transaction } from "@/domain/workspace";
import { TransactionGrid } from "./transaction-grid";

const row = (id: string, sourcePage?: number): Transaction => ({
  id,
  sourcePage,
  sourceSequence: Number(id),
  date: "18/10/2026",
  description: `Linha ${id}`,
  credit: 10,
  debit: null,
  balance: null,
  fieldStates: {
    date: "ORIGINAL",
    description: "ORIGINAL",
    credit: "ORIGINAL",
    debit: "ORIGINAL",
    balance: "ORIGINAL",
  },
});
const conversion: Conversion = {
  id: "doc",
  batchId: "batch",
  fileName: "synthetic.pdf",
  bankName: "Teste",
  period: "",
  status: "READY",
  reviewStatus: "PENDING",
  transactionCount: 3,
  suspectedCount: 0,
  editedCount: 0,
  pdf: { url: "/synthetic.pdf", pageCount: 4 },
  transactions: [row("1", 1), row("2", 2), row("3")],
};

describe("grid page anchors", () => {
  it("mostra o documento original ao desfazer uma edição confirmada", () => {
    const props = {
      activePage: 1,
      groupByPage: false,
      onSourcePage: vi.fn(),
      onLocateTransaction: vi.fn(),
      onUpdate: vi.fn(),
      onGroupChange: vi.fn(),
      onAdd: vi.fn(),
      onRemove: vi.fn(),
      onRestore: vi.fn(),
    };
    const withDocument = (documentNumber: string): Conversion => ({
      ...conversion, transactions: [{ ...row("1", 1), documentNumber }],
    });
    const view = render(<TransactionGrid {...props} conversion={withDocument("001103")} />);
    const input = screen.getByLabelText("Documento de Linha 1");
    fireEvent.change(input, { target: { value: "000EDITADO" } });
    fireEvent.blur(input);
    view.rerender(<TransactionGrid {...props} conversion={withDocument("000EDITADO")} />);
    expect(input).toHaveValue("000EDITADO");
    view.rerender(<TransactionGrid {...props} conversion={withDocument("001103")} />);
    expect(input).toHaveValue("001103");
  });
  it("exibe o documento separado e preserva zeros à esquerda", () => {
    const onUpdate = vi.fn();
    render(
      <TransactionGrid
        activePage={1}
        conversion={{
          ...conversion,
          transactions: [
            { ...row("1", 1), documentNumber: "001103" },
            row("2", 1),
          ],
        }}
        groupByPage={true}
        onSourcePage={vi.fn()}
        onLocateTransaction={vi.fn()}
        onUpdate={onUpdate}
        onGroupChange={vi.fn()}
        onAdd={vi.fn()}
        onRemove={vi.fn()}
        onRestore={vi.fn()}
      />,
    );
    expect(
      screen.getByRole("columnheader", { name: "Documento" }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Data", "Descrição", "Documento", "Crédito", "Débito", "Saldo", "Ações",
    ]);
    const document = screen.getByRole("textbox", { name: "Documento de Linha 1" });
    expect(document).toHaveValue("001103");
    fireEvent.change(document, { target: { value: "000ABC-01/2" } });
    fireEvent.blur(document);
    expect(onUpdate).toHaveBeenCalledWith("1", "documentNumber", "000ABC-01/2");
    expect(screen.getByRole("textbox", { name: "Documento de Linha 2" })).toHaveValue("");
    expect(screen.getByText(/Página 1/).closest("td")).toHaveAttribute(
      "colspan",
      "7",
    );
  });
  it("mostra a conta de origem de cada lançamento do consolidado", () => {
    render(
      <TransactionGrid
        activePage={1}
        conversion={{
          ...conversion,
          transactions: [
            {
              ...row("1", 1),
              statementAccount: {
                bankBranch: "0017",
                accountNumber: "12345-6",
              },
            },
            {
              ...row("2", 1),
              statementAccount: {
                bankBranch: "0039",
                accountNumber: "98765-4",
                bankCode: "033",
                currency: "EUR",
              },
            },
          ],
        }}
        groupByPage={false}
        onSourcePage={vi.fn()}
        onLocateTransaction={vi.fn()}
        onUpdate={vi.fn()}
        onGroupChange={vi.fn()}
        onAdd={vi.fn()}
        onRemove={vi.fn()}
        onRestore={vi.fn()}
      />,
    );
    expect(
      screen.getByText("Agência 0017 · Conta 12345-6"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Banco 033 · Agência 0039 · Conta 98765-4 · EUR"),
    ).toBeInTheDocument();
  });
  it("não escolhe um lançamento de referência quando a origem é ambígua", () => {
    const reference = { ...row("1", 1), sourceLine: 10 };
    const current = {
      ...row("2", 1),
      sourceLine: 20,
      warningTypes: ["balance_consistency_failed"],
      balanceCheck: {
        referenceBalance: 1000,
        creditsTotal: 0,
        debitsTotal: 100,
        expectedBalance: 900,
        reportedBalance: 880,
        difference: -20,
        movementsCount: 1,
        order: "ascending" as const,
        referencePage: 1,
        referenceLine: 10,
      },
    };
    render(
      <TransactionGrid
        activePage={1}
        conversion={{
          ...conversion,
          transactions: [reference, { ...reference, id: "duplicate" }, current],
        }}
        groupByPage={false}
        onSourcePage={vi.fn()}
        onLocateTransaction={vi.fn()}
        onUpdate={vi.fn()}
        onGroupChange={vi.fn()}
        onAdd={vi.fn()}
        onRemove={vi.fn()}
        onRestore={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByText(/Saldo não confere/));
    expect(
      screen.queryByRole("button", { name: "Ver lançamento de referência" }),
    ).not.toBeInTheDocument();
  });
  it("abre o lançamento de referência pela posição original sem alterar valores", () => {
    const locate = vi.fn(),
      update = vi.fn();
    const first = { ...row("1", 1), sourceLine: 10 };
    const current = {
      ...row("2", 1),
      sourceLine: 20,
      warningTypes: ["balance_consistency_failed"],
      balanceCheck: {
        referenceBalance: 1000,
        creditsTotal: 0,
        debitsTotal: 100,
        expectedBalance: 900,
        reportedBalance: 880,
        difference: -20,
        movementsCount: 1,
        order: "ascending" as const,
        referencePage: 1,
        referenceLine: 10,
      },
    };
    render(
      <TransactionGrid
        activePage={1}
        conversion={{ ...conversion, transactions: [first, current] }}
        groupByPage={false}
        onSourcePage={vi.fn()}
        onLocateTransaction={locate}
        onUpdate={update}
        onGroupChange={vi.fn()}
        onAdd={vi.fn()}
        onRemove={vi.fn()}
        onRestore={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByText(/Saldo não confere/));
    fireEvent.click(
      screen.getByRole("button", { name: "Ver lançamento de referência" }),
    );
    expect(locate).toHaveBeenCalledWith("1", { origin: "grid", scroll: true });
    expect(update).not.toHaveBeenCalled();
  });
  afterEach(() => vi.useRealTimers());
  it("lets real table scrolling lead the PDF but ignores scrolls produced by following it", () => {
    vi.useFakeTimers();
    const locate = vi.fn();
    render(
      <TransactionGrid
        conversion={conversion}
        activePage={1}
        groupByPage={false}
        onSourcePage={vi.fn()}
        onLocateTransaction={locate}
        onUpdate={vi.fn()}
        onGroupChange={vi.fn()}
        onAdd={vi.fn()}
        onRemove={vi.fn()}
        onRestore={vi.fn()}
      />,
    );
    const container = document.querySelector(".table-scroll") as HTMLElement;
    Object.defineProperties(container, {
      clientHeight: { value: 400 },
      scrollHeight: { value: 1000 },
    });
    vi.spyOn(container, "getBoundingClientRect").mockReturnValue({
      top: 0,
      bottom: 400,
    } as DOMRect);
    vi.spyOn(
      screen.getByDisplayValue("Linha 1").closest("tr")!,
      "getBoundingClientRect",
    ).mockReturnValue({ top: -100, bottom: -60, height: 40 } as DOMRect);
    vi.spyOn(
      screen.getByDisplayValue("Linha 2").closest("tr")!,
      "getBoundingClientRect",
    ).mockReturnValue({ top: 50, bottom: 90, height: 40 } as DOMRect);
    container.scrollTop = 100;
    fireEvent.pointerDown(
      screen.getByRole("button", { name: "Remover Linha 2" }),
    );
    fireEvent.scroll(container);
    act(() => vi.advanceTimersByTime(40));
    expect(locate).not.toHaveBeenCalled();
    fireEvent.wheel(container, { deltaY: 100 });
    fireEvent.scroll(container);
    act(() => vi.advanceTimersByTime(40));
    expect(locate).toHaveBeenCalledExactlyOnceWith("2", {
      origin: "grid",
      scroll: true,
    });
  });
  it("previews a hovered source without a click and pauses while editing", () => {
    vi.useFakeTimers();
    const locate = vi.fn();
    const update = vi.fn();
    render(
      <TransactionGrid
        conversion={conversion}
        activePage={1}
        groupByPage={false}
        onSourcePage={vi.fn()}
        onLocateTransaction={locate}
        onUpdate={update}
        onGroupChange={vi.fn()}
        onAdd={vi.fn()}
        onRemove={vi.fn()}
        onRestore={vi.fn()}
      />,
    );
    const first = screen.getByDisplayValue("Linha 1");
    fireEvent.pointerMove(first.closest("tr")!, {
      clientX: 10,
      clientY: 20,
      pointerType: "mouse",
    });
    act(() => vi.advanceTimersByTime(150));
    expect(locate).toHaveBeenCalledWith("1", { origin: "grid", scroll: true });
    locate.mockClear();
    act(() => first.focus());
    fireEvent.pointerMove(screen.getByDisplayValue("Linha 2").closest("tr")!, {
      clientX: 20,
      clientY: 60,
      pointerType: "mouse",
    });
    act(() => vi.advanceTimersByTime(150));
    expect(locate).not.toHaveBeenCalled();
    expect(first).toHaveFocus();
    expect(update).not.toHaveBeenCalled();
  });
  it("follows PDF regions within the same page, retaining filters and avoiding PDF feedback", () => {
    const locate = vi.fn();
    const rows = [row("1", 1), row("2", 1)].map((row, index) => ({
      ...row,
      sourceRegions: [
        {
          page: 1,
          left: 0.1,
          top: index ? 0.7 : 0.1,
          width: 0.6,
          height: 0.03,
        },
      ],
    }));
    const props = {
      conversion: { ...conversion, transactions: rows },
      activePage: 1,
      groupByPage: false,
      onSourcePage: vi.fn(),
      onLocateTransaction: locate,
      onUpdate: vi.fn(),
      onGroupChange: vi.fn(),
      onAdd: vi.fn(),
      onRemove: vi.fn(),
      onRestore: vi.fn(),
    };
    const { rerender } = render(
      <TransactionGrid
        {...props}
        readingPosition={{ page: 1, fraction: 0.75 }}
      />,
    );
    expect(locate).toHaveBeenCalledWith("2", { origin: "pdf", scroll: false });
    locate.mockClear();
    rerender(
      <TransactionGrid
        {...props}
        readingPosition={{ page: 1, fraction: 0.75 }}
        locatedTransactionId="2"
      />,
    );
    expect(screen.getByDisplayValue("Linha 2").closest("tr")).toHaveClass(
      "source-active-row",
    );
    fireEvent.scroll(document.querySelector(".table-scroll")!);
    expect(locate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /A conferir/ }));
    expect(screen.getAllByRole("row")).toHaveLength(1);
    expect(locate).not.toHaveBeenCalled();
  });
  it.each([false, true])(
    "follows visible provenance in layout grouped=%s, preserving focus and edits",
    (groupByPage) => {
      vi.useFakeTimers();
      const locate = vi.fn();
      const update = vi.fn();
      const props = {
        conversion,
        activePage: 1,
        groupByPage,
        onSourcePage: vi.fn(),
        onLocateTransaction: locate,
        onUpdate: update,
        onGroupChange: vi.fn(),
        onAdd: vi.fn(),
        onRemove: vi.fn(),
        onRestore: vi.fn(),
      };
      const { rerender } = render(<TransactionGrid {...props} />);
      expect(
        screen.queryByRole("checkbox", {
          name: "Sincronizar PDF e lançamentos",
        }),
      ).not.toBeInTheDocument();
      expect(screen.queryByText(/Acompanhando página/)).not.toBeInTheDocument();
      const container = document.querySelector(".table-scroll") as HTMLElement;
      const second = screen.getByDisplayValue("Linha 2").closest("tr")!;
      vi.spyOn(second, "getBoundingClientRect").mockReturnValue({
        top: 400,
      } as DOMRect);
      const input = screen.getByDisplayValue("Linha 1");
      act(() => input.focus());
      fireEvent.change(input, { target: { value: "Edição preservada" } });
      const before = container.scrollTop;
      rerender(<TransactionGrid {...props} activePage={2} />);
      expect(input).toHaveFocus();
      expect(locate).not.toHaveBeenCalled();
      expect(container.scrollTop).toBe(before);
      act(() => input.blur());
      expect(container.scrollTop).toBeGreaterThan(before);
      fireEvent.pointerMove(second, {
        pointerType: "mouse",
        clientX: 400,
        clientY: 440,
      });
      act(() => vi.advanceTimersByTime(120));
      expect(locate).toHaveBeenCalledExactlyOnceWith("2", {
        origin: "grid",
        scroll: true,
      });
      expect(screen.getByDisplayValue("Edição preservada")).toBeInTheDocument();
      expect(update).toHaveBeenCalledTimes(1);
    },
  );
  it("reports missing and filtered pages without removing filters or inventing origins", () => {
    const props = {
      conversion,
      activePage: 4,
      groupByPage: false,
      onSourcePage: vi.fn(),
      onLocateTransaction: vi.fn(),
      onUpdate: vi.fn(),
      onGroupChange: vi.fn(),
      onAdd: vi.fn(),
      onRemove: vi.fn(),
      onRestore: vi.fn(),
    };
    const { rerender } = render(<TransactionGrid {...props} />);
    expect(
      screen.getByText(/Página 4: sem lançamentos associados/),
    ).toBeInTheDocument();
    expect(
      screen.getByDisplayValue("Linha 3").closest("tr"),
    ).not.toHaveAttribute("data-source-page");
    fireEvent.click(screen.getByRole("button", { name: /A conferir/ }));
    rerender(<TransactionGrid {...props} activePage={2} />);
    expect(
      screen.getByText(/Página 2: nenhum lançamento visível neste filtro/),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("row")).toHaveLength(1);
  });
  it("retains the chosen row on its continuation page without a per-row origin button", () => {
    const locate = vi.fn();
    const multi = {
      ...row("2", 1),
      sourceRegions: [
        { page: 1, left: 0.1, top: 0.8, width: 0.6, height: 0.03 },
        { page: 2, left: 0.1, top: 0.1, width: 0.6, height: 0.03 },
      ],
    };
    render(
      <TransactionGrid
        conversion={{ ...conversion, transactions: [multi] }}
        activePage={2}
        locatedTransactionId="2"
        groupByPage={false}
        onSourcePage={vi.fn()}
        onLocateTransaction={locate}
        onUpdate={vi.fn()}
        onGroupChange={vi.fn()}
        onAdd={vi.fn()}
        onRemove={vi.fn()}
        onRestore={vi.fn()}
      />,
    );
    expect(
      screen.queryByRole("button", { name: /Localizar origem/ }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTitle("Destacar origem no PDF"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Remover Linha 2" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/sem lançamentos associados/),
    ).not.toBeInTheDocument();
  });
});

it.each([
  ["posting_outside_period", ["Data"]],
  ["daily_position_date_unconfirmed", ["Data","Saldo"]],
  ["native_amount_overlap", ["Descrição","Crédito"]],
  ["position_interval_mismatch", ["Saldo"]],
  ["ocr_direction_from_printed_shape", ["Crédito"]],
  ["ocr_position_from_printed_shape", ["Saldo"]],
  ["ocr_merged_direction_separated", ["Crédito", "Saldo"]],
  ["ocr_decimal_separator_recovered", ["Crédito"]],
  ["amount_sign_from_explicit_pix_label", []],
  ["scheduled_transactions_excluded", []],
  ["future_warning_without_a_field", []],
] as const)("localiza %s sem alterar a decisão original", (code, labels) => {
  const entry = row("1", 1);
  entry.warningTypes = [code];
  entry.fieldStates.description = "SUSPECTED";
  entry.fieldStates.credit = "SUSPECTED";
  render(<TransactionGrid activePage={null} groupByPage={false} onSourcePage={vi.fn()}
    onLocateTransaction={vi.fn()} onUpdate={vi.fn()} onGroupChange={vi.fn()}
    onAdd={vi.fn()} onRemove={vi.fn()} onRestore={vi.fn()}
    conversion={{...conversion,transactions:[entry]}} />);
  for (const input of document.querySelectorAll("input[aria-label$=' de Linha 1']")) {
    const name = input.getAttribute("aria-label")!.split(" de ")[0];
    const marked = (labels as readonly string[]).includes(name);
    expect(input.hasAttribute("aria-describedby")).toBe(marked);
    expect(input.classList.contains("is-suspected")).toBe(marked);
  }
  expect(document.querySelectorAll(".is-suspected")).toHaveLength(labels.length);
  expect(entry.fieldStates.description).toBe("SUSPECTED");
});

it("separa o aviso de linha desconhecido da dúvida localizada, sem fabricar alvos", () => {
  const entry = row("1", 1);
  entry.warningTypes = ["future_warning_without_a_field", "ocr_date_confidence_unconfirmed"];
  entry.fieldStates.date = "SUSPECTED";
  entry.fieldStates.credit = "SUSPECTED";
  render(<TransactionGrid activePage={null} groupByPage={false} onSourcePage={vi.fn()}
    onLocateTransaction={vi.fn()} onUpdate={vi.fn()} onGroupChange={vi.fn()}
    onAdd={vi.fn()} onRemove={vi.fn()} onRestore={vi.fn()}
    conversion={{...conversion, transactions: [entry]}} />);
  expect(screen.getByLabelText("Data de Linha 1")).toHaveClass("is-suspected");
  expect(screen.getByLabelText("Crédito de Linha 1")).not.toHaveClass("is-suspected");
  expect(screen.getByLabelText("Descrição de Linha 1")).not.toHaveClass("is-suspected");
  expect(screen.getByRole("button", { name: /A conferir 1/ })).toBeVisible();
  expect(document.querySelector(".transaction-review-note"))
    .toHaveTextContent(/Confira a data, a descrição e o valor/);
});

it("percorre lançamentos ativos na ordem da grade sem editar ou repetir a mesma linha", () => {
  const first = row("1", 3);
  first.fieldStates.balance = "SUSPECTED";
  first.warningTypes = ["balance_consistency_failed", "ocr_reference_confidence_unconfirmed"];
  const last = row("4", 1);
  last.fieldStates.description = "SUSPECTED";
  last.warningTypes = ["ocr_description_confidence_unconfirmed"];
  const rows = [
    first,
    { ...first, id: "2", description: "Linha 2", isDeleted: true },
    { ...first, id: "3", description: "Linha 3", warningTypes: ["scheduled_transactions_excluded"] },
    last,
  ];
  const onUpdate = vi.fn();
  const props = {
    activePage: null, groupByPage: false, onSourcePage: vi.fn(),
    onLocateTransaction: vi.fn(), onUpdate, onGroupChange: vi.fn(),
    onAdd: vi.fn(), onRemove: vi.fn(), onRestore: vi.fn(),
    conversion: { ...conversion, transactions: rows },
  };
  const view = render(<TransactionGrid {...props} />);
  const next = screen.getByRole("button", { name: "Próximo lançamento a conferir" });
  const previous = screen.getByRole("button", { name: "Lançamento anterior a conferir" });
  expect(screen.getByRole("button", { name: /A conferir 2/ })).toBeVisible();
  const legend = document.querySelector(".grid-legend")!;
  expect(legend).toHaveTextContent(/\? Conferir.*≠ Divergência/);
  expect(legend.querySelector(".legend-suspect")).toBeNull();
  fireEvent.click(next);
  const summary = document.querySelector("#review-1 summary");
  expect(summary).toHaveFocus();
  expect(summary).toHaveTextContent(/Saldo não confere.*Documento/);
  expect(summary?.closest("td")).toHaveAttribute("colspan", "7");
  expect(screen.getByLabelText("Saldo de Linha 1")).toHaveAttribute("aria-describedby", "review-1");
  fireEvent.click(screen.getByRole("button", { name: /Próximo aviso após o lançamento 1 de 2/ }));
  expect(document.querySelector("#review-4 summary")).toHaveFocus();
  fireEvent.click(previous);
  expect(summary).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: /A conferir 2/ }));
  expect(document.querySelectorAll("tr[data-transaction-id]")).toHaveLength(2);
  view.rerender(<TransactionGrid {...props} groupByPage />);
  expect(document.querySelector("tr[data-transaction-id]")).toHaveAttribute("data-transaction-id", "4");
  expect(onUpdate).not.toHaveBeenCalled();
});

it("sincroniza o aviso com a página certa e não reaplica um destaque sem origem", () => {
  const entries = [row("1", 1), row("2", 3), row("3")];
  for (const entry of entries) {
    entry.fieldStates.description = "SUSPECTED";
    entry.warningTypes = ["ocr_description_confidence_unconfirmed"];
  }
  const props = {
    conversion: { ...conversion, transactions: entries },
    activePage: 1, groupByPage: false, onSourcePage: vi.fn(),
    onUpdate: vi.fn(), onGroupChange: vi.fn(), onLocateTransaction: vi.fn(),
    onClearSource: vi.fn(), onAdd: vi.fn(), onRemove: vi.fn(), onRestore: vi.fn(),
  };
  const view = render(<TransactionGrid {...props} />);
  const next = screen.getByRole("button", { name: "Próximo lançamento a conferir" });
  fireEvent.click(next);
  expect(props.onLocateTransaction).toHaveBeenLastCalledWith("1", { origin: "grid", scroll: true });
  view.rerender(<TransactionGrid {...props} locatedTransactionId="1" followPdf={false} />);
  fireEvent.click(document.querySelector("#review-1 summary")!);
  fireEvent.click(screen.getByRole("button", { name: /Próximo aviso após o lançamento 1 de 3/ }));
  expect(props.onLocateTransaction).toHaveBeenLastCalledWith("2", { origin: "grid", scroll: true });
  expect(document.querySelector("#review-2 summary")).toHaveFocus();

  const pageThree = { ...props, activePage: 3, readingPosition: { page: 3, fraction: 0.5 } };
  view.rerender(<TransactionGrid {...pageThree} locatedTransactionId="2" />);
  fireEvent.click(next);
  expect(props.onClearSource).toHaveBeenCalledOnce();
  view.rerender(<TransactionGrid {...pageThree} />);
  expect(document.querySelector("#review-3 summary")).toHaveFocus();
  expect(props.onLocateTransaction).toHaveBeenCalledTimes(2);
  view.rerender(<TransactionGrid {...pageThree} syncPaused />);
  fireEvent.click(next);
  expect(props.onLocateTransaction).toHaveBeenCalledTimes(2);
  expect(props.onClearSource).toHaveBeenCalledOnce();
  expect(props.onUpdate).not.toHaveBeenCalled();
});

it.each([1, 5, 20, 50, 100])(
  "resume %i históricos incertos sem acrescentar linhas à grade",
  (count) => {
    const entries = Array.from({ length: count }, (_, i) => {
      const entry = row(String(i + 1), 1);
      entry.fieldStates.description = "SUSPECTED";
      entry.warningTypes = ["ocr_description_confidence_unconfirmed"];
      return entry;
    });
    const onUpdate = vi.fn();
    render(
      <TransactionGrid
        conversion={{
          ...conversion,
          transactionCount: count,
          transactions: entries,
          reviewGuidance: {
            category: "validation_incomplete",
            title: "Confira os textos marcados",
            message: "A leitura de alguns históricos ou números de documento ficou incerta. Compare os campos marcados com o extrato antes de exportar.",
          },
        }}
        activePage={1} groupByPage={false} onSourcePage={vi.fn()}
        onUpdate={onUpdate} onGroupChange={vi.fn()} onLocateTransaction={vi.fn()}
        onAdd={vi.fn()} onRemove={vi.fn()} onRestore={vi.fn()}
      />,
    );
    const notice = screen.getByRole("status", { name: "Conferência do documento" });
    expect(notice).toHaveClass("is-information");
    expect(notice).toHaveTextContent(`${count} ${count === 1 ? "lançamento" : "lançamentos"}`);
    expect(notice).toHaveTextContent(/histórico.*leitura automática.*mantenha/i);
    expect(notice).not.toHaveTextContent(/números de documento|validado/i);
    expect(document.querySelectorAll("tbody tr")).toHaveLength(count);
    expect(document.querySelectorAll("td[data-label='Histórico'] summary")).toHaveLength(count);
    expect(document.querySelector(".field-marker")).toBeNull();
    const legend = document.querySelector(".grid-legend")!;
    expect(legend).toHaveTextContent("? Conferir");
    expect(legend).not.toHaveTextContent(/Divergência|Campo alterado/);
    const summary = document.querySelector("#review-1 summary")!;
    expect(summary).toHaveAccessibleName(/Histórico a conferir.*Pág. 1/);
    fireEvent.click(summary);
    expect(document.querySelector("#review-1 p")).toBeVisible();
    expect(onUpdate).not.toHaveBeenCalled();
  },
);
