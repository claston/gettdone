"use client";
import { useState, type MouseEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  FolderOpen,
  Search,
} from "lucide-react";
import type { OrganizationCatalog } from "@/data/organization-service";
import type { BalanceSummary } from "./api";
import { BalanceDetail, BalanceValue } from "./financial-balance";
import { Modal } from "./modal";
import { Original } from "./original";
import { Movements } from "./movements";
import {
  amount,
  dateLabel,
  monthLabel,
  monthEnd,
  months,
  totals,
  useFinancialData,
  type Drill,
  type FinancialMovement,
} from "./financial-data";

type Source = {
  analysis_id: string;
  batch_id: string;
  job_id: string;
  filename: string;
  page?: number | null;
};
function openDatePicker(event: MouseEvent<HTMLInputElement>) {
  try {
    event.currentTarget.showPicker?.();
  } catch {
    // Keep native editing available when the browser cannot open its picker.
  }
}
const titles: Record<string, string> = {
  monthly: "Resumo mensal",
  movements: "Movimentações",
  accounts: "Contas bancárias",
  statements: "Extratos recebidos",
};
const monthlyMovements = [
  { label: "Entradas", direction: "in", total: "inflows" },
  { label: "Saídas", direction: "out", total: "outflows" },
  { label: "Variação dos movimentos", direction: "all", total: "net" },
] as const;
function UnavailableBalance() {
  return (
    <details className="e3-balance-info">
      <summary className="ef-unavailable">Saldo indisponível</summary>
      <p>
        Os saldos dos extratos ainda não são consolidados nesta consulta.
        Consulte os valores identificados no documento de origem.
      </p>
    </details>
  );
}
function PageControls({
  next,
  previous,
  first,
  count,
}: {
  next?: () => void;
  previous?: () => void;
  first?: () => void;
  count: number;
}) {
  return (
    <div className="w-pagination">
      <span>{count} movimentos nesta página</span>
      {first && (
        <button className="text-button" onClick={first}>
          Primeira página
        </button>
      )}
      <button
        className="icon-button"
        aria-label="Página anterior"
        disabled={!previous}
        onClick={previous}
      >
        <ChevronLeft size={18} />
      </button>
      <button
        className="icon-button"
        aria-label="Próxima página"
        disabled={!next}
        onClick={next}
      >
        <ChevronRight size={18} />
      </button>
    </div>
  );
}
function Composition({
  client,
  drill,
  close,
  open,
}: {
  client: string;
  drill: Drill;
  close(): void;
  open(m: FinancialMovement, original?: boolean): void;
}) {
  const [cursor, setCursor] = useState("");
  const q = new URLSearchParams(drill.params);
  q.set("limit", "50");
  if (cursor) q.set("cursor", cursor);
  const { data, error } = useFinancialData(client, q.toString());
  return (
    <Modal title={drill.title} close={close} className="e3-wide-dialog">
      <p>
        Movimentos que compõem este valor, com acesso ao documento de origem.
      </p>
      {error ? (
        <p className="w-error" role="alert">
          {error}
        </p>
      ) : !data ? (
        <p role="status">Consultando composição…</p>
      ) : (
        <>
          <p>
            {dateLabel(data.period.start)} a {dateLabel(data.period.end)} ·{" "}
            {data.total} movimentos
          </p>
          <Movements key={cursor} data={data} open={open} />
          <PageControls
            count={data.movements.length}
            first={cursor ? () => setCursor("") : undefined}
            next={
              data.next_cursor ? () => setCursor(data.next_cursor!) : undefined
            }
          />
        </>
      )}
    </Modal>
  );
}
export function Finance({
  catalog,
  view,
  client,
  setClient,
  open,
}: {
  catalog: OrganizationCatalog;
  view: string;
  client: string;
  setClient(id: string): void;
  open(id: string, movement?: string): void;
}) {
  const router = useRouter(),
    query = useSearchParams();
  const [page, setPage] = useState<{
      key: string;
      cursor: string;
      history: string[];
    }>({ key: "", cursor: "", history: [] }),
    [drill, setDrill] = useState<Drill | null>(null),
    [balanceDetail, setBalanceDetail] = useState<BalanceSummary | null>(null),
    [source, setSource] = useState<Source | null>(null),
    [detail, setDetail] = useState<{
      row: FinancialMovement;
      original: boolean;
    } | null>(null);
  const accounts = query.getAll("account"),
    queryKey = query.toString(),
    search = query.get("q") || "",
    direction = query.get("direction") || "all",
    limit = query.get("size") || "25",
    sourceId = query.get("source") || "";
  const context = new URLSearchParams({ limit: "1" });
  if (query.get("start") && query.get("end")) {
    context.set("start_date", query.get("start")!);
    context.set("end_date", query.get("end")!);
  } else {
    if (query.get("from")) context.set("month", query.get("from")!);
    if (query.get("until")) context.set("end_month", query.get("until")!);
  }
  for (const id of accounts) context.append("account", id);
  const contextResult = useFinancialData(client, context.toString());
  const data = contextResult.data;
  const start = query.get("start") || data?.period.start || "",
    end = query.get("end") || data?.period.end || "";
  const cursor = page.key === queryKey ? page.cursor : "";
  const fixedContext = new URLSearchParams(context);
  if (data?.period) {
    fixedContext.set("start_date", data.period.start);
    fixedContext.set("end_date", data.period.end);
  }
  const tableParams = new URLSearchParams(fixedContext);
  tableParams.set("balances", "false");
  tableParams.set("limit", limit);
  tableParams.set("search", search);
  tableParams.set("direction", direction);
  if (sourceId) tableParams.set("source", sourceId);
  if (cursor) tableParams.set("cursor", cursor);
  const table = useFinancialData(
    client,
    tableParams.toString(),
    view === "movements" && !!data,
  );
  const scopeAccounts = catalog.accounts.filter((a) => a.client_id === client);
  if (data?.reports.some((r) => r.account_id === null))
    scopeAccounts.push({
      id: "unidentified",
      client_id: client,
      name: "Conta a confirmar",
      bank_code: "",
      branch: "",
      account_number: "",
    });
  const selectedAccounts = scopeAccounts.filter(
    (a) => !accounts.length || accounts.includes(a.id),
  );
  const name = (id: string | null) =>
    catalog.accounts.find((a) => a.id === id)?.name || "Conta a confirmar";
  const currencies = [
    ...new Set([
      ...(data?.reports.map((r) => r.currency) ?? []),
      ...(data?.balance_summaries?.map((r) => r.currency) ?? []),
    ]),
  ];
  const multipleBalanceAccounts = (data?.balance_account_count ?? 0) > 1;
  const balanceFor = (currency: string, month: string | null) =>
    data?.balance_summaries?.find(
      (r) => r.currency === currency && r.month === month,
    );
  function showBalance(balance: BalanceSummary | undefined) {
    if (balance) setBalanceDetail(balance);
  }
  const periods = start && end ? months(start, end) : [];
  function filter(values: Record<string, string | string[] | null>) {
    const p = new URLSearchParams(query.toString());
    for (const [key, value] of Object.entries(values)) {
      p.delete(key);
      if (Array.isArray(value)) value.forEach((v) => p.append(key, v));
      else if (value) p.set(key, value);
    }
    router.replace(`/central?${p}`);
    setPage({ key: "", cursor: "", history: [] });
    setDrill(null);
    setBalanceDetail(null);
    setSource(null);
    setDetail(null);
  }
  function compose(
    title: string,
    kind = "all",
    month?: string,
    account?: string | null,
    currency?: string,
  ) {
    const params = new URLSearchParams(fixedContext);
    params.set("balances", "false");
    params.set("direction", kind);
    if (currency) params.set("currency", currency);
    if (month) {
      params.set("start_date", month + "-01" < start ? start : month + "-01");
      params.set("end_date", monthEnd(month) > end ? end : monthEnd(month));
    }
    if (account) {
      params.delete("account");
      params.append("account", account);
    }
    setDrill({ title, params: params.toString() });
  }
  function showMovement(row: FinancialMovement, original = false) {
    setDetail({ row, original });
  }
  const changeView = (next: string) => filter({ view: next });
  const summary =
    data &&
    currencies.map((currency) => {
      const t = totals(data.reports, currency);
      const balance = balanceFor(currency, null);
      return (
        <div
          className="ef-summary"
          aria-label={`Resumo do período em ${currency}`}
          key={currency}
        >
          <div>
            <span>
              Saldo inicial<small>{start && dateLabel(start)}</small>
            </span>
            <BalanceValue
              point={balance?.opening}
              currency={currency}
              show={() => showBalance(balance)}
            />
          </div>
          <div>
            <span>
              Entradas<small>incluindo transferências · {currency}</small>
            </span>
            <button
              className="ef-amount-link ef-in"
              onClick={() =>
                compose(
                  "Entradas dos extratos recebidos",
                  "in",
                  undefined,
                  undefined,
                  currency,
                )
              }
            >
              {amount(t.inflows, currency)}
            </button>
          </div>
          <div>
            <span>
              Saídas<small>incluindo transferências · {currency}</small>
            </span>
            <button
              className="ef-amount-link"
              onClick={() =>
                compose(
                  "Saídas dos extratos recebidos",
                  "out",
                  undefined,
                  undefined,
                  currency,
                )
              }
            >
              {amount(t.outflows, currency)}
            </button>
          </div>
          <div>
            <span>
              Saldo final<small>{end && dateLabel(end)}</small>
            </span>
            <BalanceValue
              point={balance?.closing}
              currency={currency}
              show={() => showBalance(balance)}
              difference={balance?.difference}
            />
          </div>
        </div>
      );
    });
  return (
    <div className="ef-app w-financial">
      <div className="w-page-heading">
        <div>
          <span className="eyebrow">
            CENTRAL FINANCEIRA
            {client
              ? ` · ${catalog.clients.find((c) => c.id === client)?.name || ""}`
              : ""}
          </span>
          <h1>{titles[view] || titles.movements}</h1>
          <p>
            {
              {
                monthly: "Entradas, saídas e saldos por mês.",
                movements: "Movimentos recebidos, com acesso à origem.",
                accounts: "Saldos e movimentos por conta bancária.",
                statements:
                  "Consulte os extratos enviados ao Financeiro por conta e mês.",
              }[view]
            }
          </p>
        </div>
        <button
          className="ef-button"
          onClick={() =>
            filter({ area: "documents", tab: "all", review: null })
          }
        >
          <FolderOpen size={16} />
          Ir à Central de Documentos
        </button>
      </div>
      <div className="w-finance-context">
        <label>
          Empresa
          <select
            aria-label="Cliente"
            value={client}
            onChange={(e) => setClient(e.target.value)}
          >
            <option value="">Selecione um cliente</option>
            {catalog.clients.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        {client && (
          <>
            <label>
              Período
              <select
                aria-label="Período no Financeiro"
                value={
                  start &&
                  start === start.slice(0, 7) + "-01" &&
                  end === monthEnd(start.slice(0, 7))
                    ? start.slice(0, 7)
                    : "custom"
                }
                disabled={!data}
                onChange={(e) => {
                  if (e.target.value !== "custom")
                    filter({
                      start: e.target.value + "-01",
                      end: monthEnd(e.target.value),
                      from: null,
                      until: null,
                      source: null,
                    });
                }}
              >
                <option value="custom">Intervalo personalizado</option>
                {[
                  ...new Set([
                    ...(data
                      ? Array.from({ length: 12 }, (_, i) => {
                          const [y, m] = data.month.split("-").map(Number);
                          return new Date(Date.UTC(y, m - 1 - i, 1))
                            .toISOString()
                            .slice(0, 7);
                        })
                      : []),
                    ...periods,
                  ]),
                ]
                  .sort()
                  .reverse()
                  .map((m) => (
                    <option value={m} key={m}>
                      {monthLabel(m)}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              De
              <input
                type="date"
                aria-label="Data inicial"
                onClick={openDatePicker}
                value={start}
                max={end || undefined}
                disabled={!client}
                onChange={(e) => {
                  if (e.target.value && e.target.value <= end)
                    filter({
                      start: e.target.value,
                      end,
                      from: null,
                      until: null,
                    });
                }}
              />
            </label>
            <label>
              Até
              <input
                type="date"
                aria-label="Data final"
                onClick={openDatePicker}
                value={end}
                min={start || undefined}
                disabled={!client}
                onChange={(e) => {
                  if (e.target.value && e.target.value >= start)
                    filter({
                      start,
                      end: e.target.value,
                      from: null,
                      until: null,
                    });
                }}
              />
            </label>
          </>
        )}
      </div>
      {scopeAccounts.length > 0 && (
        <div className="w-account-filter">
          <span>Contas</span>
          {scopeAccounts.map((a) => (
            <label key={a.id}>
              <input
                type="checkbox"
                checked={!accounts.length || accounts.includes(a.id)}
                onChange={() => {
                  const current = accounts.length
                    ? accounts
                    : scopeAccounts.map((x) => x.id);
                  const next = current.includes(a.id)
                    ? current.filter((id) => id !== a.id)
                    : [...current, a.id];
                  if (next.length) filter({ account: next, source: null });
                }}
              />
              {a.name} · {a.account_number}
            </label>
          ))}
        </div>
      )}
      <nav className="w-finance-tabs" aria-label="Visões financeiras">
        {Object.entries(titles).map(([key, title]) => (
          <button
            key={key}
            className={view === key ? "active" : ""}
            onClick={() => changeView(key)}
          >
            {key === "statements" ? "Extratos" : title}
            {key === "movements" && data && <span>{data.total}</span>}
          </button>
        ))}
      </nav>
      {contextResult.error && (
        <p className="w-error" role="alert">
          {contextResult.error}
        </p>
      )}
      {!client && (
        <div className="empty-state">
          <FolderOpen size={28} />
          <h2>Selecione um cliente</h2>
          <p>Consulte os movimentos e extratos enviados ao Financeiro.</p>
        </div>
      )}
      {client && !data && !contextResult.error && (
        <p role="status">Consultando movimentos…</p>
      )}
      {data && (
        <>
          <p className="ef-footnote">
            Movimentos enviados ao Financeiro no período selecionado.
          </p>
          {(data.unavailable_sources > 0 || data.legacy_sources > 0) && (
            <p className="w-notice">
              Existem documentos deste cliente fora desta consulta. Os totais
              podem estar incompletos.
            </p>
          )}
          {(view === "monthly" || view === "movements") && (
            <>
              {multipleBalanceAccounts && currencies.length > 0 && (
                <p className="ef-footnote">
                  Selecione uma conta para consultar os saldos.
                </p>
              )}
              {summary}
            </>
          )}
          {view === "monthly" &&
            currencies.map((currency) => (
              <section className="ef-monthly" key={currency}>
                <div className="ef-section-heading">
                  <h2>Resumo mensal</h2>
                  <span>Valores em {currency} · movimentos recebidos</span>
                </div>
                <div className="e3-monthly-report">
                  <table
                    className="e3-monthly-table"
                    role="table"
                    aria-label={`Resumo mensal em ${currency}`}
                  >
                    <thead role="rowgroup">
                      <tr role="row">
                        <th scope="col" role="columnheader">
                          Mês
                        </th>
                        <th scope="col" role="columnheader">
                          Saldo inicial
                        </th>
                        {monthlyMovements.map(({ label, direction }) => (
                          <th
                            key={direction}
                            scope="col"
                            role="columnheader"
                            className="e3-monthly-number"
                          >
                            {label}
                          </th>
                        ))}
                        <th scope="col" role="columnheader">
                          Saldo final
                        </th>
                      </tr>
                    </thead>
                    <tbody role="rowgroup">
                      {periods.map((month) => {
                        const balance = balanceFor(currency, month);
                        const monthlyTotals = totals(
                          data.reports.filter((r) => r.month === month),
                          currency,
                        );
                        const label = monthLabel(month);
                        return (
                          <tr key={month} role="row" aria-label={label}>
                            <th scope="row" role="rowheader">
                              {label}
                            </th>
                            <td role="cell">
                              <span
                                className="e3-monthly-label"
                                aria-hidden="true"
                              >
                                Saldo inicial
                              </span>
                              <BalanceValue
                                point={balance?.opening}
                                currency={currency}
                                show={() => showBalance(balance)}
                              />
                            </td>
                            {monthlyMovements.map(
                              ({ label: movement, direction, total }) => (
                                <td
                                  key={direction}
                                  role="cell"
                                  className="e3-monthly-number"
                                >
                                  <span
                                    className="e3-monthly-label"
                                    aria-hidden="true"
                                  >
                                    {movement}
                                  </span>
                                  <button
                                    className={`ef-amount-link ${direction === "in" ? "ef-in" : ""}`}
                                    onClick={() =>
                                      compose(
                                        `${movement} · ${label}`,
                                        direction,
                                        month,
                                        undefined,
                                        currency,
                                      )
                                    }
                                  >
                                    {amount(monthlyTotals[total], currency)}
                                  </button>
                                </td>
                              ),
                            )}
                            <td role="cell">
                              <span
                                className="e3-monthly-label"
                                aria-hidden="true"
                              >
                                Saldo final
                              </span>
                              <BalanceValue
                                point={balance?.closing}
                                currency={currency}
                                show={() => showBalance(balance)}
                                difference={balance?.difference}
                              />
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <p className="ef-footnote">
                  Entradas e saídas incluem transferências, ainda não separadas.
                  A variação não equivale a lucro.
                </p>
              </section>
            ))}
          {view === "accounts" && (
            <section className="ef-monthly">
              <div className="ef-section-heading">
                <h2>Posição por conta bancária</h2>
                <span>
                  {dateLabel(start)} a {dateLabel(end)}
                </span>
              </div>
              <div
                className="ef-report-scroll"
                tabIndex={0}
                aria-label="Saldos e movimentos por conta"
              >
                <table className="ef-report-table">
                  <thead>
                    <tr>
                      <th>Conta bancária</th>
                      <th>Saldo inicial</th>
                      <th>Entradas</th>
                      <th>Saídas</th>
                      <th>Variação</th>
                      <th>Saldo final</th>
                      <th>Extratos</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedAccounts
                      .filter(
                        (a) =>
                          !data.reports.some(
                            (r) => (r.account_id ?? "unidentified") === a.id,
                          ),
                      )
                      .map((a) => (
                        <tr key={a.id}>
                          <th>
                            {a.name}
                            <small>{a.account_number}</small>
                          </th>
                          <td colSpan={6}>
                            Nenhum movimento recebido neste período.
                            <UnavailableBalance />
                          </td>
                        </tr>
                      ))}
                    {selectedAccounts.flatMap((a) =>
                      [
                        ...new Set(
                          data.reports
                            .filter(
                              (r) => (r.account_id ?? "unidentified") === a.id,
                            )
                            .map((r) => r.currency),
                        ),
                      ].map((currency) => {
                        const t = totals(
                          data.reports.filter(
                            (r) => (r.account_id ?? "unidentified") === a.id,
                          ),
                          currency,
                        );
                        return (
                          <tr key={a.id + currency}>
                            <th>
                              {a.name}
                              <small>
                                {a.account_number} · {currency}
                              </small>
                            </th>
                            <td>
                              <UnavailableBalance />
                            </td>
                            <td>
                              <button
                                className="ef-amount-link ef-in"
                                onClick={() =>
                                  compose(
                                    `Entradas · ${a.name}`,
                                    "in",
                                    undefined,
                                    a.id,
                                    currency,
                                  )
                                }
                              >
                                {amount(t.inflows, currency)}
                              </button>
                            </td>
                            <td>
                              <button
                                className="ef-amount-link"
                                onClick={() =>
                                  compose(
                                    `Saídas · ${a.name}`,
                                    "out",
                                    undefined,
                                    a.id,
                                    currency,
                                  )
                                }
                              >
                                {amount(t.outflows, currency)}
                              </button>
                            </td>
                            <td>
                              <button
                                className="ef-amount-link"
                                onClick={() =>
                                  compose(
                                    `Movimentos · ${a.name}`,
                                    "all",
                                    undefined,
                                    a.id,
                                    currency,
                                  )
                                }
                              >
                                {amount(t.net, currency)}
                              </button>
                            </td>
                            <td>
                              <UnavailableBalance />
                            </td>
                            <td>
                              <button
                                className="text-button"
                                onClick={() =>
                                  filter({
                                    view: "statements",
                                    account: [a.id],
                                  })
                                }
                              >
                                <FileText size={15} />
                                Consultar
                              </button>
                            </td>
                          </tr>
                        );
                      }),
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          )}
          {view === "movements" && (
            <>
              <p className="w-scope-note">
                Entradas e saídas incluem transferências. Os filtros da tabela
                alteram a lista; o resumo mantém o período e as contas
                selecionadas.
              </p>
              <div className="ef-table-filters">
                <label className="search-field">
                  <Search size={16} />
                  <input
                    aria-label="Buscar movimentação"
                    placeholder="Buscar descrição…"
                    value={search}
                    onChange={(e) => filter({ q: e.target.value })}
                  />
                </label>
                <label>
                  Movimentos
                  <select
                    value={direction}
                    onChange={(e) => filter({ direction: e.target.value })}
                  >
                    <option value="all">Todos</option>
                    <option value="in">Entradas</option>
                    <option value="out">Saídas</option>
                  </select>
                </label>
                <label>
                  Por página
                  <select
                    value={limit}
                    onChange={(e) => filter({ size: e.target.value })}
                  >
                    <option>10</option>
                    <option>25</option>
                    <option>50</option>
                    <option>100</option>
                  </select>
                </label>
                {sourceId && (
                  <button
                    className="text-button"
                    onClick={() => filter({ source: null })}
                  >
                    Limpar filtro do extrato
                  </button>
                )}
              </div>
              {table.error ? (
                <p className="w-error" role="alert">
                  {table.error}
                </p>
              ) : !table.data ? (
                <p role="status">Consultando movimentos…</p>
              ) : (
                <>
                  <Movements
                    key={tableParams.toString()}
                    data={table.data}
                    open={showMovement}
                  />
                  <PageControls
                    count={table.data.movements.length}
                    first={
                      cursor
                        ? () =>
                            setPage({ key: queryKey, cursor: "", history: [] })
                        : undefined
                    }
                    previous={
                      cursor && page.history.length
                        ? () =>
                            setPage({
                              key: queryKey,
                              cursor: page.history[page.history.length - 1],
                              history: page.history.slice(0, -1),
                            })
                        : undefined
                    }
                    next={
                      table.data.next_cursor
                        ? () =>
                            setPage({
                              key: queryKey,
                              cursor: table.data!.next_cursor!,
                              history: [
                                ...(page.key === queryKey ? page.history : []),
                                cursor,
                              ],
                            })
                        : undefined
                    }
                  />
                </>
              )}
            </>
          )}
          {view === "statements" && (
            <div className="w-statements">
              <section className="w-coverage">
                <h2>Extratos por conta e mês</h2>
                <p>
                  Consulte os extratos pelas datas dos movimentos enviados ao
                  Financeiro. A lista não indica se todos os extratos do mês
                  foram enviados.
                </p>
                <div
                  className="ef-report-scroll"
                  tabIndex={0}
                  aria-label="Extratos por conta e mês"
                >
                  <table className="ef-report-table">
                    <thead>
                      <tr>
                        <th>Conta bancária</th>
                        {periods.map((m) => (
                          <th key={m}>{monthLabel(m)}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {selectedAccounts.map((a) => (
                        <tr key={a.id}>
                          <th>
                            {a.name}
                            <small>{a.account_number}</small>
                          </th>
                          {periods.map((m) => (
                            <td key={m}>
                              {data.reports.some(
                                (r) =>
                                  (r.account_id ?? "unidentified") === a.id &&
                                  r.month === m &&
                                  r.count > 0,
                              ) ? (
                                <button
                                  className="text-button"
                                  onClick={() =>
                                    filter({
                                      account: [a.id],
                                      start:
                                        m + "-01" < start ? start : m + "-01",
                                      end:
                                        monthEnd(m) > end ? end : monthEnd(m),
                                    })
                                  }
                                >
                                  Ver extratos
                                </button>
                              ) : (
                                <span>Sem movimentos na consulta</span>
                              )}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
              {data.statements.map((s) => (
                <article
                  key={s.analysis_id + (s.account_id || "") + s.currency}
                >
                  <div className="w-statement-heading">
                    <FileText size={23} />
                    <div>
                      <h2>
                        <button onClick={() => setSource(s)}>
                          {s.filename}
                        </button>
                      </h2>
                      <p>
                        {name(s.account_id)} · Movimentos de{" "}
                        {dateLabel(s.start)} a {dateLabel(s.end)}
                      </p>
                    </div>
                    <span className="badge green">Recebido</span>
                  </div>
                  <div className="w-statement-values">
                    <span>{s.count} movimentos</span>
                    <div>
                      Saldo inicial <UnavailableBalance />
                    </div>
                    <div>
                      Saldo final <UnavailableBalance />
                    </div>
                  </div>
                  <div className="inline-actions">
                    <button
                      className="ef-button"
                      onClick={() => open(s.analysis_id)}
                    >
                      Revisar documento de origem
                    </button>
                    <button className="ef-button" onClick={() => setSource(s)}>
                      <Download size={15} />
                      Original
                    </button>
                    <button
                      className="ef-button"
                      onClick={() =>
                        filter({
                          view: "movements",
                          source: s.analysis_id,
                          q: null,
                          direction: null,
                        })
                      }
                    >
                      Ver movimentos
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )}
          {data.total === 0 && (
            <div className="empty-state">
              <FileText size={28} />
              <h2>Nenhum movimento recebido neste período</h2>
              <p>
                Confira os filtros ou envie um documento conferido pela Central
                de Documentos.
              </p>
            </div>
          )}
        </>
      )}
      {drill && (
        <Composition
          client={client}
          drill={drill}
          close={() => setDrill(null)}
          open={(m, original) => {
            setDrill(null);
            showMovement(m, original);
          }}
        />
      )}
      {data && balanceDetail && (
        <BalanceDetail
          summary={balanceDetail}
          movementTotals={totals(
            data.reports.filter(
              (r) => !balanceDetail.month || r.month === balanceDetail.month,
            ),
            balanceDetail.currency,
          )}
          close={() => setBalanceDetail(null)}
          original={(original) => {
            setBalanceDetail(null);
            setSource(original);
          }}
          movements={() => {
            setBalanceDetail(null);
            compose(
              "Movimentos do saldo",
              "all",
              balanceDetail.month ?? undefined,
              undefined,
              balanceDetail.currency,
            );
          }}
        />
      )}
      {source && (
        <Modal
          title="Extrato de origem"
          close={() => setSource(null)}
          className="w-source-dialog"
        >
          <strong>{source.filename}</strong>
          <button
            className="button primary"
            onClick={() => open(source.analysis_id)}
          >
            Revisar documento de origem
          </button>
          <Original
            key={source.job_id}
            batch={source.batch_id}
            job={source.job_id}
            filename={source.filename}
            page={source.page ?? 1}
          />
        </Modal>
      )}
      {detail && (
        <Modal
          title="Movimentação e origem"
          close={() => setDetail(null)}
          className={detail.original ? "w-source-dialog" : ""}
        >
          <div className="w-movement-amount">
            {amount(detail.row.amount, detail.row.currency)}
          </div>
          <h3>{detail.row.description}</h3>
          <p>
            {dateLabel(detail.row.date)} · {name(detail.row.account_id)}
          </p>
          <div className="w-notice subtle">
            <strong>Documento de origem</strong>
            <p>{detail.row.source.filename}</p>
            <p>
              O movimento é revisado no próprio extrato. O original e o
              histórico são preservados.
            </p>
          </div>
          <div className="w-dialog-actions">
            <button
              className="button"
              onClick={() =>
                setDetail({ ...detail, original: !detail.original })
              }
            >
              {detail.original ? "Ocultar original" : "Ver original"}
            </button>
            <button
              className="button primary"
              onClick={() => open(detail.row.source.analysis_id, detail.row.id)}
            >
              Revisar documento de origem
            </button>
          </div>
          {detail.original && (
            <Original
              key={detail.row.source.job_id}
              batch={detail.row.source.batch_id}
              job={detail.row.source.job_id}
              filename={detail.row.source.filename}
              page={detail.row.source.page ?? 1}
            />
          )}
        </Modal>
      )}
    </div>
  );
}
