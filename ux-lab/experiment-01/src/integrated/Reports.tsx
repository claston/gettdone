import { ChevronRight } from "lucide-react";
import {
  accountLabel,
  coverage,
  dateLabel,
  money,
  monthContexts,
  monthLabel,
  position,
  type Context,
  type Direction,
  type FinanceState,
  type TableFilter,
} from "./model";
export type Drill = {
  title: string;
  context: Context;
  filter: Partial<TableFilter>;
  balance?: boolean;
};
export type OpenDrill = (d: Drill) => void;
const periodTitle = (ctx: Context) =>
  ctx.from.slice(0, 7) === ctx.to.slice(0, 7)
    ? monthLabel(ctx.from.slice(0, 7))
    : `${dateLabel(ctx.from)} a ${dateLabel(ctx.to)}`;
export function Amount({
  value,
  label,
  click,
  className = "",
}: {
  value: number | null;
  label: string;
  click: () => void;
  className?: string;
}) {
  return value === null ? (
    <span
      className="ef-unavailable"
      title="Saldo não disponível para todas as contas na mesma data"
    >
      Não disponível
    </span>
  ) : (
    <button
      className={`ef-amount-link ${className}`}
      aria-label={`${label}: ${money(value)}`}
      onClick={click}
    >
      {money(value)}
    </button>
  );
}
export function Summary({
  state,
  context,
  open,
}: {
  state: FinanceState;
  context: Context;
  open: OpenDrill;
}) {
  const p = position(state, context),
    t = p.totals;
  return (
    <div className="ef-summary" aria-label="Resumo do período">
      <div>
        <span>
          Saldo inicial <small>{dateLabel(context.from)}</small>
        </span>
        <Amount
          value={p.opening}
          label="Detalhar saldo inicial"
          click={() =>
            open({
              title: "Composição do saldo inicial",
              context,
              filter: {},
              balance: true,
            })
          }
        />
      </div>
      <div>
        <span>
          Entradas <small>sem transferências</small>
        </span>
        <Amount
          value={t.externalIn}
          label="Detalhar entradas"
          className="ef-in"
          click={() =>
            open({
              title: "Entradas bancárias",
              context,
              filter: { direction: "external-in" },
            })
          }
        />
      </div>
      <div>
        <span>
          Saídas <small>sem transferências</small>
        </span>
        <Amount
          value={t.externalOut}
          label="Detalhar saídas"
          click={() =>
            open({
              title: "Saídas bancárias",
              context,
              filter: { direction: "external-out" },
            })
          }
        />
      </div>
      <div>
        <span>
          Variação do saldo{" "}
          <small>{p.complete ? "no período" : "cobertura parcial"}</small>
        </span>
        <Amount
          value={t.net}
          label="Detalhar variação"
          click={() =>
            open({ title: "Movimentações do período", context, filter: {} })
          }
        />
      </div>
      <div>
        <span>
          Saldo final dos extratos <small>{dateLabel(context.to)}</small>
        </span>
        <Amount
          value={p.closing}
          label="Detalhar saldo final"
          click={() =>
            open({
              title: "Composição do saldo final",
              context,
              filter: {},
              balance: true,
            })
          }
        />
      </div>
    </div>
  );
}
export function MonthlyReport({
  state,
  context,
  open,
}: {
  state: FinanceState;
  context: Context;
  open: OpenDrill;
}) {
  const contexts = monthContexts(context);
  const values = contexts.map((c) => position(state, c));
  const lines: {
    label: string;
    key: string;
    direction?: Direction;
    balance?: boolean;
    negative?: boolean;
    value: (p: ReturnType<typeof position>) => number | null;
  }[] = [
    {
      label: "Saldo inicial dos extratos",
      key: "opening",
      balance: true,
      value: (p) => p.opening,
    },
    {
      label: "Entradas",
      key: "in",
      direction: "external-in",
      value: (p) => p.totals.externalIn,
    },
    {
      label: "Saídas",
      key: "out",
      direction: "external-out",
      negative: true,
      value: (p) => p.totals.externalOut,
    },
    {
      label: "Transferências recebidas",
      key: "transfer-in",
      direction: "transfer-in",
      value: (p) => p.totals.transferIn,
    },
    {
      label: "Transferências enviadas",
      key: "transfer-out",
      direction: "transfer-out",
      negative: true,
      value: (p) => p.totals.transferOut,
    },
    {
      label: "Variação do saldo",
      key: "net",
      direction: "all",
      value: (p) => p.totals.net,
    },
    {
      label: "Saldo final dos extratos",
      key: "closing",
      balance: true,
      value: (p) => p.closing,
    },
  ];
  if (values.some((p) => p.difference))
    lines.push({
      label: "Saldo calculado com as edições",
      key: "calculated",
      balance: true,
      value: (p) => p.calculated,
    });
  return (
    <section className="ef-monthly">
      <div className="ef-section-heading">
        <h2>Resumo mensal</h2>
        <span>Valores em R$ · conforme extratos importados</span>
      </div>
      <div
        className="ef-report-scroll"
        tabIndex={0}
        aria-label="Resumo mensal; role para consultar todos os meses"
      >
        <table
          className="ef-report-table"
          style={{
            minWidth: `calc(var(--ef-report-label) + ${contexts.length} * var(--ef-report-value))`,
          }}
        >
          <thead>
            <tr>
              <th>Movimentação bancária</th>
              {contexts.map((c) => (
                <th key={c.from}>
                  {monthLabel(c.from.slice(0, 7), true)}{" "}
                  <small>{c.from.slice(0, 4)}</small>
                  {!coverage(state, c).complete && (
                    <span className="ef-partial-label">Parcial</span>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {lines.map((line) => (
              <tr
                key={line.key}
                className={
                  ["opening", "closing", "net", "calculated"].includes(line.key)
                    ? "ef-total-row"
                    : ""
                }
              >
                <th>{line.label}</th>
                {contexts.map((ctx, i) => (
                  <td key={ctx.from}>
                    <Amount
                      value={line.value(values[i])}
                      label={`${line.label} ${monthLabel(ctx.from.slice(0, 7))}`}
                      className={line.key === "in" ? "ef-in" : ""}
                      click={() =>
                        open({
                          title: `${line.label} · ${periodTitle(ctx)}`,
                          context: ctx,
                          filter: { direction: line.direction ?? "all" },
                          balance: line.balance,
                        })
                      }
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="ef-footnote">
        Entradas e saídas excluem as transferências, apresentadas em linhas
        próprias. Variação do saldo não equivale a lucro.
      </p>
    </section>
  );
}
export function BalanceReport({
  state,
  context,
  open,
  source,
}: {
  state: FinanceState;
  context: Context;
  open: OpenDrill;
  source: (id: string) => void;
}) {
  const p = position(state, context);
  return (
    <div className="ef-balance-report">
      <p>
        Saldo inicial do extrato + entradas − saídas = saldo calculado, quando o
        período está coberto. Saldos informados pelo banco permanecem
        preservados.
      </p>
      <div className="ef-report-scroll">
        <table className="ef-report-table">
          <thead>
            <tr>
              <th>Conta bancária</th>
              <th>Saldo inicial</th>
              <th>Entradas totais</th>
              <th>Saídas totais</th>
              <th>Saldo calculado</th>
              <th>Saldo final do extrato</th>
            </tr>
          </thead>
          <tbody>
            {p.accounts.map((a) => (
              <tr key={a.account.id}>
                <th>
                  {accountLabel(a.account.id, state)}
                  {!a.complete && (
                    <small className="ef-partial-label">
                      Cobertura parcial
                    </small>
                  )}
                </th>
                <td>
                  <Amount
                    value={a.opening}
                    label={`Origem do saldo inicial ${a.account.bank}`}
                    click={() => a.first && source(a.first.id)}
                  />
                </td>
                <td>
                  <Amount
                    value={a.totals.inflow}
                    label={`Entradas totais ${a.account.bank}`}
                    className="ef-in"
                    click={() =>
                      open({
                        title: `Entradas · ${a.account.bank}`,
                        context: { ...context, accountIds: [a.account.id] },
                        filter: { direction: "in" },
                      })
                    }
                  />
                </td>
                <td>
                  <Amount
                    value={a.totals.outflow}
                    label={`Saídas totais ${a.account.bank}`}
                    click={() =>
                      open({
                        title: `Saídas · ${a.account.bank}`,
                        context: { ...context, accountIds: [a.account.id] },
                        filter: { direction: "out" },
                      })
                    }
                  />
                </td>
                <td>
                  <Amount
                    value={a.calculated}
                    label={`Saldo calculado ${a.account.bank}`}
                    click={() =>
                      open({
                        title: `Movimentações · ${a.account.bank}`,
                        context: { ...context, accountIds: [a.account.id] },
                        filter: {},
                      })
                    }
                  />
                </td>
                <td>
                  <Amount
                    value={a.closing}
                    label={`Origem do saldo final ${a.account.bank}`}
                    click={() => a.last && source(a.last.id)}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {p.accounts
        .filter((a) => a.difference)
        .map((a) => (
          <p className="ef-alert" key={a.account.id}>
            Diferença de {money(a.difference!)} em {a.account.bank} após
            correções. O saldo do extrato foi mantido.
          </p>
        ))}
      <p className="ef-footnote">
        Esta composição inclui as transferências nas entradas e saídas de cada
        conta. A cobertura parcial impede calcular um saldo a partir de todos os
        movimentos do período.
      </p>
      <button
        className="ef-button"
        onClick={() =>
          open({ title: "Movimentações da composição", context, filter: {} })
        }
      >
        Ver movimentações <ChevronRight size={14} />
      </button>
    </div>
  );
}
