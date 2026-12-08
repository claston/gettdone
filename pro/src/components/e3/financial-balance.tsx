import type { BalancePoint, BalanceSummary } from "./api";
import { amount, dateLabel, totals } from "./financial-data";
import { Modal } from "./modal";

const labels = {
  reported: "Informado pelo banco",
  last_reported: "Último saldo informado",
  calculated: "Saldo calculado",
};

export function BalanceValue({
  point,
  currency,
  show,
  multipleAccounts,
  difference,
}: {
  point: BalancePoint | null | undefined;
  currency: string;
  show(): void;
  multipleAccounts: boolean;
  difference?: string | null;
}) {
  if (!point)
    return (
      <span className="ef-unavailable">
        {multipleAccounts
          ? "Selecione uma conta para ver o saldo"
          : "Saldo indisponível"}
      </span>
    );
  return (
    <button className="ef-amount-link e3-balance-value" onClick={show}>
      {amount(point.amount, currency)}
      <small>
        {labels[point.kind]} · {dateLabel(point.date)}
      </small>
      {difference && Number(difference) !== 0 && (
        <small>Diferença a conferir</small>
      )}
    </button>
  );
}

export function BalanceDetail({
  summary,
  movementTotals,
  close,
  original,
  movements,
}: {
  summary: BalanceSummary;
  movementTotals: ReturnType<typeof totals>;
  close(): void;
  original(source: BalancePoint["source"]): void;
  movements(): void;
}) {
  const { opening, closing, currency } = summary;
  return (
    <Modal title="Composição do saldo" close={close}>
      <p>
        {dateLabel(summary.start)} a {dateLabel(summary.end)}
      </p>
      <dl className="e3-balance-breakdown">
        <dt>Saldo inicial</dt>
        <dd>
          {opening ? amount(opening.amount, currency) : "Saldo indisponível"}
        </dd>
        <dt>Entradas</dt>
        <dd>{amount(movementTotals.inflows, currency)}</dd>
        <dt>Saídas</dt>
        <dd>{amount(movementTotals.outflows, currency)}</dd>
        {summary.yield && (
          <>
            <dt>Rendimento líquido do extrato</dt>
            <dd>{amount(summary.yield, currency)}</dd>
          </>
        )}
        {summary.movement_closing && (
          <>
            <dt>Saldo pela soma do período</dt>
            <dd>{amount(summary.movement_closing, currency)}</dd>
          </>
        )}
        {closing && (
          <>
            <dt>
              {labels[closing.kind]} em {dateLabel(closing.date)}
            </dt>
            <dd>{amount(closing.amount, currency)}</dd>
          </>
        )}
        {summary.difference && (
          <>
            <dt>Diferença para o saldo informado</dt>
            <dd>{amount(summary.difference, currency)}</dd>
          </>
        )}
      </dl>
      {(opening?.kind === "last_reported" ||
        closing?.kind === "last_reported") && (
        <p className="w-notice">
          Saldo de{" "}
          {dateLabel(
            (closing?.kind === "last_reported" ? closing : opening!).date,
          )}
          . Confira o extrato para confirmar o saldo na data do resumo.
        </p>
      )}
      {summary.difference && Number(summary.difference) !== 0 && (
        <p className="w-notice">
          O saldo pelos movimentos difere do saldo informado. Confira os
          movimentos e o extrato.
        </p>
      )}
      {summary.undated_yield && (
        <p>
          O extrato informa o rendimento líquido para o período completo, sem
          detalhar o valor deste recorte.
        </p>
      )}
      <div className="w-dialog-actions">
        {opening && (
          <button className="button" onClick={() => original(opening.source)}>
            {opening.kind === "calculated"
              ? "Extrato usado no saldo inicial"
              : "Original do saldo inicial"}
          </button>
        )}
        {closing && (
          <button className="button" onClick={() => original(closing.source)}>
            {closing.kind === "calculated"
              ? "Extrato usado no saldo final"
              : "Original do saldo final"}
          </button>
        )}
        <button className="button" onClick={movements}>
          Ver movimentos
        </button>
      </div>
    </Modal>
  );
}
