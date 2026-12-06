import { useState } from "react";
import { Modal } from "../Modal";
import { MovementTable } from "../finance/MovementTable";
import { BalanceReport, type Drill, type OpenDrill } from "../finance/Reports";
import {
  accountLabel,
  companyName,
  coverage,
  dateLabel,
  emptyFilter,
  monthContexts,
  monthLabel,
  rowsFor,
  scopedAccounts,
  statements,
  type Context,
  type FinanceState,
} from "../finance/model";

export function Coverage({
  state,
  context,
  select,
}: {
  state: FinanceState;
  context: Context;
  select: (context: Context) => void;
}) {
  const months = monthContexts(context);
  return (
    <section className="w-coverage">
      <h2>Cobertura dos extratos</h2>
      <p>
        Períodos recebidos para as contas cadastradas. Selecione uma conta e um
        mês para consultar os extratos.
      </p>
      <div
        className="ef-report-scroll"
        tabIndex={0}
        aria-label="Cobertura por conta e mês"
      >
        <table
          className="ef-report-table"
          style={{ minWidth: `calc(202px + ${months.length} * 160px)` }}
        >
          <thead>
            <tr>
              <th>Conta bancária</th>
              {months.map((c) => (
                <th key={c.from}>{monthLabel(c.from.slice(0, 7))}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {scopedAccounts(context).map((account) => (
              <tr key={account.id}>
                <th>{accountLabel(account.id)}</th>
                {months.map((c) => {
                  const ctx = { ...c, accountIds: [account.id] };
                  const complete = coverage(state, ctx).complete;
                  const received = statements.some(
                    (s) =>
                      state.imported.includes(s.id) &&
                      s.accountId === account.id &&
                      s.from <= c.to &&
                      s.to >= c.from,
                  );
                  const label = complete
                    ? "Período coberto"
                    : received
                      ? "Cobertura parcial"
                      : "Sem extrato";
                  return (
                    <td key={c.from}>
                      <button
                        className={`w-coverage-cell ${complete ? "complete" : ""}`}
                        aria-label={`${label} · ${account.bank} · ${monthLabel(c.from.slice(0, 7))}`}
                        onClick={() => select(ctx)}
                      >
                        {label}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function DrillDialog({
  initial,
  state,
  close,
  source,
  movement,
}: {
  initial: Drill;
  state: FinanceState;
  close: () => void;
  source: (id: string) => void;
  movement: (id: string, original?: boolean) => void;
}) {
  const [drill, setDrill] = useState(initial);
  const [back, setBack] = useState<Drill | null>(null);
  const [filter, setFilter] = useState(() => ({
    ...emptyFilter(),
    ...initial.filter,
  }));
  const open: OpenDrill = (d) => {
    if (drill.balance) setBack(drill);
    setDrill(d);
    setFilter({ ...emptyFilter(), ...d.filter });
  };
  return (
    <Modal
      title={drill.title}
      onClose={close}
      className="ef-dialog ef-drill w-report-dialog"
    >
      <div className="ef-drill-context">
        <strong>{companyName(drill.context.companyId)}</strong>
        <span>
          {dateLabel(drill.context.from)} a {dateLabel(drill.context.to)}
        </span>
        {back && !drill.balance && (
          <button
            className="ef-link"
            onClick={() => {
              setDrill(back);
              setBack(null);
            }}
          >
            Voltar à composição
          </button>
        )}
      </div>
      {!coverage(state, drill.context).complete && (
        <p className="w-notice">
          Cobertura parcial. O detalhamento contém somente os movimentos dos
          extratos recebidos.
        </p>
      )}
      {drill.balance ? (
        <BalanceReport
          state={state}
          context={drill.context}
          open={open}
          source={source}
        />
      ) : (
        <MovementTable
          state={state}
          context={drill.context}
          sourceRows={rowsFor(state, drill.context)}
          filter={filter}
          setFilter={setFilter}
          open={movement}
        />
      )}
      <footer className="ef-dialog-footer">
        <button className="ef-button" onClick={close}>
          Voltar ao financeiro
        </button>
      </footer>
    </Modal>
  );
}
