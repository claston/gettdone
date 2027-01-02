import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { BalanceCheck, Conversion, Transaction } from "@/domain/workspace";
import { BalanceReviewNotice, TransactionReviewNote } from "./balance-review";

const check: BalanceCheck = {
  referenceBalance: 1000,
  creditsTotal: 0,
  debitsTotal: 100,
  expectedBalance: 900,
  reportedBalance: 880,
  difference: -20,
  movementsCount: 1,
  order: "ascending",
  referenceDate: "01/08/2026",
  referencePage: 2,
};
const transaction: Transaction = {
  id: "synthetic",
  description: "LANÇAMENTO SINTÉTICO",
  balanceCheck: check,
  warningTypes: ["balance_consistency_failed"],
  date: "02/08/2026",
  credit: null,
  debit: 100,
  balance: 880,
  fieldStates: {
    date: "ORIGINAL",
    description: "ORIGINAL",
    credit: "ORIGINAL",
    debit: "ORIGINAL",
    balance: "SUSPECTED",
  },
};

it("revela o detalhe aberto no fim da grade sem deslocar a leitura ao fechar", () => {
  render(
    <div className="table-scroll">
      <TransactionReviewNote transaction={transaction} />
    </div>,
  );
  const note = document.querySelector("details")!;
  const scroll = vi.fn();
  note.scrollIntoView = scroll;
  vi.spyOn(note, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 100, 300, 240));
  vi.spyOn(note.parentElement!, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 300, 150));
  note.open = true;
  fireEvent(note, new Event("toggle"));
  expect(scroll).toHaveBeenCalledWith({ block: "start" });
  note.open = false;
  fireEvent(note, new Event("toggle"));
  expect(scroll).toHaveBeenCalledTimes(1);
});

it("mantém um aviso geral quando só há recomendação genérica de revisão", () => {
  const row = {
    ...transaction,
    balanceCheck: undefined,
    warningTypes: ["manual_review_recommended"],
    fieldStates: { ...transaction.fieldStates, balance: "ORIGINAL" as const },
  };
  render(
    <>
      <BalanceReviewNotice
        conversion={
          {
            transactions: [row],
            reviewWarnings: row.warningTypes,
          } as unknown as Conversion
        }
      />
      <TransactionReviewNote transaction={row} />
    </>,
  );
  expect(
    screen.getByRole("status", { name: "Conferência do documento" }),
  ).toHaveTextContent("Revise os lançamentos");
  expect(
    screen.queryByText(/Confira a data, a descrição e o valor/),
  ).not.toBeInTheDocument();
});

it("usa o aviso financeiro genérico apenas na ausência da orientação específica", () => {
  const conversion = {
    transactions: [],
    reviewWarnings: ["financial_validation_failed"],
  } as unknown as Conversion;
  const { rerender } = render(
    <BalanceReviewNotice
      conversion={{
        ...conversion,
        reviewGuidance: {
          category: "financial_discrepancy",
          title: "Confira os saldos",
          message: "Compare os lançamentos com os saldos impressos.",
        },
      }}
    />,
  );
  expect(screen.getByText(/Compare os lançamentos/)).toBeVisible();
  const fallback = /Os controles financeiros do extrato/;
  expect(screen.queryByText(fallback)).not.toBeInTheDocument();
  rerender(<BalanceReviewNotice conversion={conversion} />);
  expect(screen.getByText(fallback)).toBeVisible();
});

it("mostra o alcance da validação do documento sem afirmar erro financeiro", () => {
  render(
    <BalanceReviewNotice
      conversion={
        {
          transactions: [],
          reviewGuidance: {
            category: "validation_incomplete",
            title: "Validação automática incompleta",
            message:
              "164 verificações entre saldos conferiram. A cobertura ainda precisa de conferência.",
          },
        } as unknown as Conversion
      }
    />,
  );
  expect(screen.getByText("Validação automática incompleta")).toBeVisible();
  expect(screen.getByRole("status", { name: "Conferência do documento" }))
    .toHaveAttribute("tabindex", "0");
  expect(screen.getByText(/164 verificações/)).toBeVisible();
  expect(screen.queryByText(/Saldo final não confere/)).not.toBeInTheDocument();
});

it("não repete informação positiva antiga quando há divergência atual", () => {
  render(
    <BalanceReviewNotice
      conversion={
        {
          transactions: [transaction],
          reviewGuidance: {
            category: "information",
            title: "Referências compartilhadas",
            message: "Controles conferiram.",
          },
        } as unknown as Conversion
      }
    />,
  );
  expect(screen.queryByText("Controles conferiram.")).not.toBeInTheDocument();
  expect(screen.getByText(/lançamento com saldo divergente/)).toBeVisible();
});

it("não apresenta os controles originais como validação de valores editados", () => {
  render(
    <BalanceReviewNotice
      conversion={
        {
          transactions: [
            {
              ...transaction,
              warningTypes: [],
              balanceCheck: undefined,
              fieldStates: { ...transaction.fieldStates, debit: "EDITED" },
            },
          ],
          reviewGuidance: {
            category: "information",
            title: "Referências compartilhadas",
            message: "Controles conferiram.",
          },
        } as unknown as Conversion
      }
    />,
  );
  expect(screen.queryByText("Controles conferiram.")).not.toBeInTheDocument();
});

it("separa a soma que confere da confiança nos saldos lidos", () => {
  render(
    <BalanceReviewNotice
      conversion={
        {
          transactions: [],
          ocrBalanceMatches: true,
          reviewWarnings: ["ocr_control_confidence_unconfirmed"],
        } as unknown as Conversion
      }
    />,
  );
  expect(
    screen.getByText(/Saldo calculado confere com os saldos lidos/),
  ).toBeVisible();
  expect(screen.getByText(/Confira os saldos no PDF/)).toBeVisible();
  expect(screen.queryByText(/Saldo final não confere/)).not.toBeInTheDocument();
});

it("uma divergência atual impede a confirmação positiva do OCR", () => {
  render(
    <BalanceReviewNotice
      conversion={
        {
          transactions: [],
          ocrBalanceMatches: true,
          reviewWarnings: ["financial_validation_failed"],
        } as unknown as Conversion
      }
    />,
  );
  expect(screen.queryByText(/Saldo calculado confere/)).not.toBeInTheDocument();
  expect(screen.getByText(/não fecharam/)).toBeVisible();
});

it("explica a dúvida da data sem acusar descrição ou valor", () => {
  render(
    <TransactionReviewNote
      transaction={{
        ...transaction,
        balanceCheck: undefined,
        warningTypes: ["ocr_date_confidence_unconfirmed"],
      }}
    />,
  );
  expect(screen.getByText(/Data a conferir/)).toBeVisible();
  fireEvent.click(screen.getByText(/Data a conferir/));
  expect(screen.getByText(/Confira a data no PDF/)).toBeVisible();
  expect(screen.queryByText(/a descrição e o valor/)).not.toBeInTheDocument();
});

it("avisa sobre período desconhecido sem afirmar divergência de saldo", () => {
  render(
    <BalanceReviewNotice
      conversion={
        {
          transactions: [],
          reviewWarnings: ["document_period_unavailable"],
        } as unknown as Conversion
      }
    />,
  );
  expect(
    screen.getByText(/Período do documento não identificado/),
  ).toBeVisible();
  expect(
    screen.getByText(/não comprovam que o mês está completo/),
  ).toBeVisible();
  expect(
    screen.queryByText(/Saldos precisam de conferência/),
  ).not.toBeInTheDocument();
});

it("explica blocos independentes sem afirmar divergência dentro de um bloco", () => {
  render(
    <BalanceReviewNotice
      conversion={
        {
          transactions: [],
          reviewWarnings: ["statement_blocks_not_contiguous"],
        } as unknown as Conversion
      }
    />,
  );
  expect(
    screen.getByText(/Blocos do extrato precisam de conferência/),
  ).toBeVisible();
  expect(screen.getByText(/não há saldo global confirmado/)).toBeVisible();
  expect(
    screen.queryByText(/Saldos precisam de conferência/),
  ).not.toBeInTheDocument();
});

it("mostra no topo o motivo e a conta que não fecha", () => {
  render(
    <BalanceReviewNotice
      conversion={
        {
          transactions: [transaction],
          statementBalanceCheck: check,
        } as Conversion
      }
    />,
  );
  expect(screen.getByText(/1 lançamento com saldo divergente/)).toBeVisible();
  expect(screen.getByText(/Saldo final não confere/)).toBeVisible();
  expect(screen.getByText(/Saldo informado/)).toHaveTextContent("880,00");
  expect(screen.getByText(/Saldo informado/)).not.toHaveTextContent("R$");
  expect(screen.getByText(/Saldo calculado/)).toHaveTextContent("900,00");
  expect(screen.getByText(/Diferença/)).toHaveTextContent("20,00");
});

it("explica na linha o saldo usado, os movimentos e a diferença", () => {
  render(<TransactionReviewNote transaction={transaction} />);
  fireEvent.click(screen.getByText(/Saldo não confere/));
  expect(screen.getByText(/Saldo de referência/)).toHaveTextContent("1.000,00");
  expect(screen.getByText(/01\/08\/2026/)).toHaveTextContent("pág. 2");
  expect(screen.getByText(/Saldo calculado/)).toHaveTextContent("900,00");
  expect(screen.getByText(/Saldo informado/)).toHaveTextContent("880,00");
});

it("explica avisos antigos sem inventar valores de comparação", () => {
  render(
    <TransactionReviewNote
      transaction={{ ...transaction, balanceCheck: undefined }}
    />,
  );
  expect(screen.getByText(/Saldo não confere/, { selector: "strong" })).toBeVisible();
  fireEvent.click(screen.getByText(/Saldo não confere/, { selector: "strong" }));
  expect(screen.getByText(/Confira o valor deste lançamento/)).toBeVisible();
  expect(screen.queryByText(/Saldo calculado/)).not.toBeInTheDocument();
});

it("mostra a dúvida do histórico junto da conferência do saldo", () => {
  render(
    <TransactionReviewNote
      transaction={{
        ...transaction,
        warningTypes: [
          "balance_consistency_failed",
          "ocr_description_confidence_unconfirmed",
        ],
      }}
    />,
  );
  expect(screen.getByText(/Histórico a conferir/)).toBeVisible();
  expect(screen.getByText(/Saldo não confere/)).toHaveTextContent("−20,00");
  expect(screen.getByText(/Saldo calculado/)).not.toBeVisible();
  fireEvent.click(screen.getByText(/Saldo não confere/));
  expect(screen.getByText(/leitura automática/)).toBeVisible();
  expect(screen.getByText(/Saldo calculado/)).toHaveTextContent("900,00");
  expect(screen.getByText(/Confira o histórico no PDF/)).toBeVisible();
  expect(screen.queryByText(/a descrição e o valor/)).not.toBeInTheDocument();
});

it("mantém a cobertura, a agência e o sinal da diferença no resumo de atenção", () => {
  render(<BalanceReviewNotice conversion={{
    transactions: [{
      ...transaction,
      warningTypes: ["balance_consistency_failed", "ocr_description_confidence_unconfirmed"],
      fieldStates: { ...transaction.fieldStates, description: "SUSPECTED" },
    }],
    statementBalanceCheck: check,
    excludedRows: 1,
    reviewGuidance: {
      category: "financial_discrepancy",
      title: "Confira o intervalo",
      message: "Confira também a agência.",
    },
  }} />);
  const notice = screen.getByRole("status", { name: "Conferência do documento" });
  expect(notice).toHaveClass("has-discrepancy");
  expect(notice).toHaveTextContent(/Uma linha ficou de fora.*−20,00.*agência/);
  expect(notice).not.toHaveTextContent(/Histórico a conferir em/);
});

it("conserva instruções adicionais do documento junto à contagem de históricos", () => {
  const entry = {
    ...transaction,
    balanceCheck: undefined,
    warningTypes: ["ocr_description_confidence_unconfirmed"],
    fieldStates: { ...transaction.fieldStates, balance: "ORIGINAL" as const, description: "SUSPECTED" as const },
  };
  render(<BalanceReviewNotice conversion={{
    transactions: [entry, { ...entry, id: "excluido", isDeleted: true }],
    reviewGuidance: {
      category: "validation_incomplete",
      title: "Confira os textos marcados",
      message: "Confira também a agência antes de importar o OFX.",
    },
  }} />);
  const notice = screen.getByRole("status", { name: "Conferência do documento" });
  expect(notice).toHaveTextContent("1 lançamento");
  expect(notice).toHaveTextContent("Confira também a agência");
});

it("avisa quando é preciso desfazer movimentos na ordem decrescente", () => {
  render(
    <TransactionReviewNote
      transaction={{
        ...transaction,
        balanceCheck: { ...check, order: "descending" },
      }}
    />,
  );
  fireEvent.click(screen.getByText(/Saldo não confere/));
  expect(screen.getByText(/desfaz os movimentos/i)).toBeVisible();
});

it("separa a leitura original da comparação registrada após edição", () => {
  render(
    <BalanceReviewNotice
      conversion={
        {
          transactions: [
            {
              ...transaction,
              fieldStates: { ...transaction.fieldStates, debit: "EDITED" },
            },
          ],
          statementBalanceCheck: {
            ...check,
            expectedBalance: 5999,
            reportedBalance: 15518.45,
            difference: 9519.45,
          },
          reviewGuidance: {
            category: "financial_discrepancy",
            title: "Confira o intervalo",
            message:
              "Ficou de fora 1 lançamento futuro. Confira também a agência.",
          },
        } as Conversion
      }
    />,
  );
  const notice = screen.getByRole("status", {
    name: "Conferência do documento",
  });
  expect(notice).toHaveTextContent(
    /Leitura original.*lançamento futuro.*agência/,
  );
  expect(notice).toHaveTextContent(/5.999,00.*15.518,45.*9.519,45/);
  expect(notice).toHaveTextContent("última conferência registrada");
});

it("não confirma a soma diante de uma divergência de intervalo", () => {
  render(
    <BalanceReviewNotice
      conversion={
        {
          transactions: [],
          ocrBalanceMatches: true,
          reviewGuidance: {
            category: "financial_discrepancy",
            title: "Confira o intervalo",
            message: "Há uma divergência entre saldos.",
          },
        } as unknown as Conversion
      }
    />,
  );
  expect(screen.getByText("Confira o intervalo")).toBeVisible();
  expect(screen.queryByText(/Saldo calculado confere/)).not.toBeInTheDocument();
});

it("mostra exclusão de agenda no documento, sem atribuir erro à primeira linha", () => {
  const row = {
    ...transaction,
    warningTypes: ["scheduled_transactions_excluded"],
  };
  render(
    <>
      <BalanceReviewNotice
        conversion={{ transactions: [row], ocrBalanceMatches: true }}
      />
      <TransactionReviewNote transaction={row} />
    </>,
  );
  expect(screen.getByRole("status")).toHaveTextContent("agendados");
  expect(screen.getByRole("status")).not.toHaveTextContent("campos destacados");
  expect(document.querySelector(".transaction-review-note")).toBeNull();
});
