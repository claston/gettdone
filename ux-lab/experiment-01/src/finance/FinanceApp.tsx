import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BarChart3,
  Building2,
  Check,
  ChevronDown,
  Download,
  FileText,
  Landmark,
  Layers2,
  Menu,
  RotateCcw,
  Table2,
  Upload,
  X,
} from "lucide-react";
import { Modal } from "../Modal";
import { MovementTable } from "./MovementTable";
import { ImportDialog, MovementDetail, StatementView } from "./Detail";
import {
  Amount,
  BalanceReport,
  MonthlyReport,
  Overview,
  Summary,
  type Drill,
} from "./Reports";
import {
  accountLabel,
  accounts,
  companies,
  companyName,
  coverage,
  dateLabel,
  emptyFilter,
  FINANCE_KEY,
  initialFinance,
  money,
  monthContexts,
  monthLabel,
  position,
  rawMovements,
  rowsFor,
  scopedAccounts,
  seed,
  selectRows,
  statements,
  updateMovement,
  type Context,
  type FinanceState,
  type FinanceView as View,
} from "./model";
import { download, exportReport } from "./files";
import "./finance.css";

function loadState(): FinanceState {
  try {
    const s = JSON.parse(localStorage.getItem(FINANCE_KEY) ?? "null");
    if (
      Array.isArray(s?.imported) &&
      s?.context &&
      s?.table &&
      s?.edits &&
      Array.isArray(s?.history)
    )
      return { ...s, views: { ...initialFinance().views, ...s.views } };
  } catch {
    /* Recomeçar com dados fictícios se o armazenamento não estiver disponível. */
  }
  return initialFinance();
}
export default function FinanceApp({ variant }: { variant: "a" | "b" }) {
  const [state, setState] = useState<FinanceState>(loadState);
  const view = state.views[variant];
  const [detail, setDetail] = useState<{
      id: string;
      original?: boolean;
      sequence: string[];
    } | null>(null),
    [drill, setDrill] = useState<Drill | null>(null),
    [drillFilter, setDrillFilter] = useState(emptyFilter),
    [backDrill, setBackDrill] = useState<Drill | null>(null);
  const [source, setSource] = useState<string | null>(null),
    [importing, setImporting] = useState<string[] | null>(null),
    [notice, setNotice] = useState(""),
    [mobile, setMobile] = useState(false),
    [reset, setReset] = useState(false),
    [saveError, setSaveError] = useState(false),
    [reportBusy, setReportBusy] = useState(false);
  useEffect(() => {
    try {
      localStorage.setItem(FINANCE_KEY, JSON.stringify(state));
      setSaveError(false);
    } catch {
      setSaveError(true);
    }
  }, [state]);
  useEffect(() => {
    const sync = (e: StorageEvent) => {
      if (e.key === FINANCE_KEY) setState(loadState());
    };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);
  const ctx = state.context,
    p = position(state, ctx),
    missing = coverage(state, ctx),
    rows = rowsFor(state, ctx);
  const setContext = (context: Context) => {
    setState((s) => ({ ...s, context }));
    setDrill(null);
    setDetail(null);
  };
  const openDrill = (d: Drill) => {
    if (drill?.balance) setBackDrill(drill);
    else if (!drill) setBackDrill(null);
    setDrill(d);
    setDrillFilter({ ...emptyFilter(), ...d.filter });
  };
  const open = (
    id: string,
    original = false,
    sequence = selectRows(rows, state.table).map((r) => r.id),
  ) => setDetail({ id, original, sequence });
  const changeView = (v: View) => {
    setState((s) => ({ ...s, views: { ...s.views, [variant]: v } }));
    setMobile(false);
  };
  const title = {
    movements: "Movimentações",
    overview: "Financeiro",
    accounts: "Contas bancárias",
    statements: "Extratos importados",
    monthly: "Resumo mensal",
  }[view];
  const exportSummary = async () => {
    setReportBusy(true);
    try {
      const f = await exportReport(state, ctx);
      download(f.blob, f.name);
      setNotice(
        "Resumo mensal exportado com o período e as contas selecionadas.",
      );
    } catch {
      setNotice("Não foi possível exportar o relatório. Tente novamente.");
    } finally {
      setReportBusy(false);
    }
  };
  const nav: { view: View; label: string; icon: typeof Table2 }[] =
    variant === "a"
      ? [
          { view: "movements", label: "Movimentações", icon: Table2 },
          { view: "accounts", label: "Contas bancárias", icon: Landmark },
          { view: "monthly", label: "Resumo mensal", icon: BarChart3 },
          { view: "statements", label: "Extratos importados", icon: FileText },
        ]
      : [
          { view: "overview", label: "Financeiro", icon: BarChart3 },
          { view: "movements", label: "Movimentações", icon: Table2 },
          { view: "accounts", label: "Contas bancárias", icon: Landmark },
          { view: "statements", label: "Extratos importados", icon: FileText },
        ];
  return (
    <div className={`ef-app ef-variant-${variant}`}>
      <div className="ef-labbar">
        <a href="/">
          UX Lab <span>/</span> Experimento E.1
        </a>
        <nav aria-label="Alternativas E.1">
          <a
            className={variant === "a" ? "active" : ""}
            aria-current={variant === "a" ? "page" : undefined}
            href="/e1/a"
          >
            E1-A <span>Movimentações</span>
          </a>
          <a
            className={variant === "b" ? "active" : ""}
            aria-current={variant === "b" ? "page" : undefined}
            href="/e1/b"
          >
            E1-B <span>Financeiro</span>
          </a>
        </nav>
        <span>Dados fictícios</span>
      </div>
      <div className="ef-shell">
        <aside className={`ef-sidebar ${mobile ? "open" : ""}`}>
          <a className="ef-brand" href="/">
            <span>
              <Layers2 size={20} />
            </span>
            <strong>
              ofx<span>simples</span>
            </strong>
          </a>
          <div className="ef-sidebar-label">CONSULTA FINANCEIRA</div>
          <nav aria-label="Navegação financeira">
            {nav.map((n) => (
              <button
                key={n.view}
                className={view === n.view ? "active" : ""}
                onClick={() => changeView(n.view)}
              >
                <n.icon size={17} />
                {n.label}
              </button>
            ))}
          </nav>
          <div className="ef-sidebar-bottom">
            <button onClick={() => setReset(true)}>
              <RotateCcw size={14} /> Reiniciar E.1
            </button>
            <a href="/">
              Outros experimentos <ArrowRight size={13} />
            </a>
            <small>Base compartilhada entre E1-A e E1-B.</small>
          </div>
        </aside>
        <main className="ef-main">
          <header className="ef-topbar">
            <div>
              <button
                className="ef-icon-button ef-mobile-menu"
                aria-label="Menu financeiro"
                onClick={() => setMobile(!mobile)}
              >
                <Menu size={19} />
              </button>
              <Building2 size={18} />
              <label className="visually-hidden" htmlFor="ef-company">
                Empresa
              </label>
              <select
                id="ef-company"
                aria-label="Empresa"
                value={ctx.companyId}
                onChange={(e) => {
                  setContext({
                    ...ctx,
                    companyId: e.target.value,
                    accountIds: [],
                  });
                  setState((s) => ({
                    ...s,
                    table: { ...s.table, query: "", category: "" },
                  }));
                }}
              >
                {companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
              <span className="ef-company-sector">
                {companies.find((c) => c.id === ctx.companyId)!.sector}
              </span>
            </div>
            <span className="ef-local-status">
              {saveError
                ? "Não foi possível salvar"
                : "Alterações salvas neste navegador"}
            </span>
          </header>
          <div className="ef-content">
            <div className="ef-page-heading">
              <div>
                <span className="ef-breadcrumb">
                  {companyName(ctx.companyId)} <span>/</span> {title}
                </span>
                <h1>{title}</h1>
              </div>
              <div className="ef-actions">
                {(view === "overview" || view === "monthly") && (
                  <button
                    className="ef-button"
                    disabled={reportBusy}
                    onClick={() => void exportSummary()}
                  >
                    <Download size={15} /> Exportar relatório
                  </button>
                )}
                <button
                  className="ef-button ef-primary"
                  onClick={() => setImporting([])}
                >
                  <Upload size={16} /> Importar extratos
                </button>
              </div>
            </div>
            <ContextFilters context={ctx} setContext={setContext} />
            {saveError && (
              <p className="ef-alert" role="alert">
                As alterações não foram salvas no navegador. Mantenha esta aba
                aberta e exporte os dados antes de sair.
              </p>
            )}
            {notice && (
              <p className="ef-notice" role="status">
                <Check size={15} />
                <span>{notice}</span>
                <button
                  className="ef-icon-button"
                  aria-label="Fechar aviso financeiro"
                  onClick={() => setNotice("")}
                >
                  <X size={15} />
                </button>
              </p>
            )}
            {!missing.complete && (
              <div className="ef-coverage-alert" role="status">
                <span>
                  <strong>Cobertura parcial nas contas selecionadas.</strong> Há
                  datas sem extrato importado. Os totais consideram apenas os
                  movimentos disponíveis.
                </span>
                <button
                  className="ef-link"
                  onClick={() => changeView("statements")}
                >
                  Ver períodos <ArrowRight size={13} />
                </button>
              </div>
            )}
            {rows.some((r) => r.amount !== r.originalAmount) && (
              <div className="ef-coverage-alert">
                <span>
                  <strong>Valores corrigidos na consulta.</strong> Saldos dos
                  extratos preservados
                  {p.difference !== null
                    ? `. Diferença no saldo calculado: ${money(p.difference)}`
                    : ""}
                  .
                </span>
                <button
                  className="ef-link"
                  onClick={() =>
                    openDrill({
                      title: "Comparação dos saldos",
                      context: ctx,
                      filter: {},
                      balance: true,
                    })
                  }
                >
                  Comparar saldos
                </button>
              </div>
            )}
            {(view === "movements" || view === "overview") && (
              <>
                <Summary state={state} context={ctx} open={openDrill} />
                <div className="ef-scope-note">
                  <span>
                    {missing.complete
                      ? "Período coberto pelos extratos importados"
                      : "Movimentações disponíveis · cobertura parcial"}{" "}
                    · {scopedAccounts(ctx).length}{" "}
                    {scopedAccounts(ctx).length === 1
                      ? "conta selecionada"
                      : "contas selecionadas"}
                  </span>
                  <span>
                    Transferências:{" "}
                    <button
                      className="ef-link"
                      onClick={() =>
                        openDrill({
                          title: "Transferências entre contas",
                          context: ctx,
                          filter: { direction: "transfer" },
                        })
                      }
                    >
                      recebidas {money(p.totals.transferIn)} · enviadas{" "}
                      {money(p.totals.transferOut)}
                    </button>
                  </span>
                </div>
              </>
            )}
            {view === "movements" && (
              <MovementTable
                state={state}
                context={ctx}
                sourceRows={rows}
                filter={state.table}
                setFilter={(table) => setState((s) => ({ ...s, table }))}
                open={open}
                bulkCategory={(ids, category) => {
                  setState((s) =>
                    ids.reduce(
                      (updated, id) =>
                        updateMovement(updated, id, { category }),
                      s,
                    ),
                  );
                }}
              />
            )}
            {view === "overview" && (
              <Overview state={state} context={ctx} open={openDrill} />
            )}
            {view === "monthly" && (
              <MonthlyReport state={state} context={ctx} open={openDrill} />
            )}
            {view === "accounts" && (
              <>
                <div className="ef-section-heading">
                  <h2>Posição das contas em {dateLabel(ctx.to)}</h2>
                  <span>Somente contas cadastradas e extratos disponíveis</span>
                </div>
                <BalanceReport
                  state={state}
                  context={ctx}
                  open={openDrill}
                  source={setSource}
                />
                <CoverageGrid
                  state={state}
                  context={ctx}
                  importMissing={setImporting}
                  showSource={setSource}
                />
              </>
            )}
            {view === "statements" && (
              <>
                <CoverageGrid
                  state={state}
                  context={ctx}
                  importMissing={setImporting}
                  showSource={setSource}
                />
                <StatementList state={state} context={ctx} open={setSource} />
              </>
            )}
            <p className="ef-page-footnote">
              Extratos importados · sem projeções ou obrigações a pagar/receber.
              Entradas, saídas e variação bancária não representam receita,
              despesa ou lucro contábil.
            </p>
          </div>
        </main>
      </div>
      {drill && (
        <Modal
          title={drill.title}
          className="ef-dialog ef-drill"
          onClose={() => {
            setDrill(null);
            setBackDrill(null);
          }}
        >
          <div className="ef-drill-context">
            {backDrill && !drill.balance && (
              <button
                className="ef-link"
                onClick={() => {
                  setDrill(backDrill);
                  setBackDrill(null);
                }}
              >
                <ArrowLeft size={14} /> Voltar à composição
              </button>
            )}
            <strong>{companyName(drill.context.companyId)}</strong>
            <span>
              {dateLabel(drill.context.from)} a {dateLabel(drill.context.to)} ·{" "}
              {scopedAccounts(drill.context)
                .map((a) => a.bank)
                .join(" e ")}
            </span>
          </div>
          {!coverage(state, drill.context).complete && (
            <p className="ef-alert">
              Cobertura parcial. Este detalhamento contém somente as
              movimentações disponíveis.
            </p>
          )}
          {drill.balance ? (
            <BalanceReport
              state={state}
              context={drill.context}
              open={openDrill}
              source={setSource}
            />
          ) : (
            <MovementTable
              state={state}
              context={drill.context}
              sourceRows={rowsFor(state, drill.context)}
              filter={drillFilter}
              setFilter={setDrillFilter}
              open={(id, original) =>
                open(
                  id,
                  original,
                  selectRows(rowsFor(state, drill.context), drillFilter).map(
                    (r) => r.id,
                  ),
                )
              }
            />
          )}
          <footer className="ef-dialog-footer">
            <span>Empresa, período e contas preservados</span>
            <button
              className="ef-button"
              onClick={() => {
                setDrill(null);
                setBackDrill(null);
              }}
            >
              Voltar ao financeiro
            </button>
          </footer>
        </Modal>
      )}
      {detail && (
        <MovementDetail
          key={detail.id}
          state={state}
          setState={setState}
          id={detail.id}
          original={detail.original}
          sequence={detail.sequence}
          move={(id) => setDetail({ ...detail, id, original: false })}
          close={() => setDetail(null)}
        />
      )}
      {source && (
        <Modal
          title="Extrato original"
          className="ef-dialog ef-statement-modal"
          onClose={() => setSource(null)}
        >
          <StatementView source={statements.find((s) => s.id === source)!} />
        </Modal>
      )}
      {importing && (
        <ImportDialog
          state={state}
          preferred={importing}
          close={() => setImporting(null)}
          done={(s, message) => {
            setState(s);
            setNotice(message);
            setImporting(null);
          }}
        />
      )}
      {reset && (
        <Modal
          title="Reiniciar as alternativas E.1?"
          className="ef-dialog ef-reset"
          onClose={() => setReset(false)}
        >
          <p>
            As importações e edições de E1-A e E1-B serão substituídas pelos
            exemplos iniciais. Os experimentos A, B, C e D permanecem com seus
            dados.
          </p>
          <footer className="ef-dialog-footer">
            <button className="ef-button" onClick={() => setReset(false)}>
              Cancelar
            </button>
            <button
              className="ef-button ef-primary"
              onClick={() => {
                setState(initialFinance());
                setReset(false);
                setNotice("Base financeira inicial restaurada.");
                setMobile(false);
              }}
            >
              Reiniciar dados E.1
            </button>
          </footer>
        </Modal>
      )}
    </div>
  );
}

function ContextFilters({
  context: ctx,
  setContext,
}: {
  context: Context;
  setContext: (ctx: Context) => void;
}) {
  const [from, setFrom] = useState(ctx.from),
    [to, setTo] = useState(ctx.to);
  useEffect(() => {
    setFrom(ctx.from);
    setTo(ctx.to);
  }, [ctx.from, ctx.to]);
  const valid = from >= "2026-06-01" && to <= "2026-11-30" && from <= to;
  const own = accounts.filter((a) => a.companyId === ctx.companyId),
    chosen = scopedAccounts(ctx);
  return (
    <div className="ef-context-filters">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) setContext({ ...ctx, from, to });
        }}
      >
        <label>
          De
          <input
            type="date"
            aria-label="Data inicial"
            min="2026-06-01"
            max="2026-11-30"
            required
            value={from}
            onChange={(e) => setFrom(e.target.value)}
          />
        </label>
        <span className="ef-date-separator">—</span>
        <label>
          Até
          <input
            type="date"
            aria-label="Data final"
            min="2026-06-01"
            max="2026-11-30"
            required
            value={to}
            onChange={(e) => setTo(e.target.value)}
          />
        </label>
        {(from !== ctx.from || to !== ctx.to) && (
          <button className="ef-button" disabled={!valid}>
            Aplicar período
          </button>
        )}
      </form>
      <select
        aria-label="Atalho de período"
        value={
          ctx.from === "2026-06-01" && ctx.to === "2026-11-30"
            ? "six"
            : ctx.from === "2026-11-01" && ctx.to === "2026-11-30"
              ? "nov"
              : ctx.from === "2026-10-01" && ctx.to === "2026-10-31"
                ? "oct"
                : "custom"
        }
        onChange={(e) => {
          if (e.target.value !== "custom")
            setContext({
              ...ctx,
              from:
                e.target.value === "six"
                  ? "2026-06-01"
                  : e.target.value === "nov"
                    ? "2026-11-01"
                    : "2026-10-01",
              to: e.target.value === "oct" ? "2026-10-31" : "2026-11-30",
            });
        }}
      >
        <option value="six">Junho a novembro de 2026</option>
        <option value="nov">Novembro de 2026</option>
        <option value="oct">Outubro de 2026</option>
        <option value="custom">Período personalizado</option>
      </select>
      <details className="ef-popover ef-account-filter">
        <summary className="ef-button">
          <Landmark size={15} />
          {chosen.length === own.length ? "Todas as contas" : chosen[0].bank}
          <span>{chosen.length}</span>
          <ChevronDown size={13} />
        </summary>
        <div className="ef-popover-body">
          <strong>Contas bancárias</strong>
          {own.map((a) => (
            <label key={a.id}>
              <input
                type="checkbox"
                aria-label={`Incluir ${a.bank}`}
                checked={chosen.some((c) => c.id === a.id)}
                disabled={chosen.length === 1 && chosen[0].id === a.id}
                onChange={() => {
                  const ids = chosen.some((c) => c.id === a.id)
                    ? chosen.filter((c) => c.id !== a.id).map((c) => c.id)
                    : [...chosen.map((c) => c.id), a.id];
                  setContext({
                    ...ctx,
                    accountIds: ids.length === own.length ? [] : ids,
                  });
                }}
              />
              {a.bank}
              <small>{a.number}</small>
            </label>
          ))}
          <button
            className="ef-link"
            onClick={() => setContext({ ...ctx, accountIds: [] })}
          >
            Selecionar todas
          </button>
        </div>
      </details>
      {!valid && (
        <p className="ef-period-error" role="alert">
          Selecione um período válido entre junho e novembro de 2026.
        </p>
      )}
    </div>
  );
}
function CoverageGrid({
  state,
  context: ctx,
  importMissing,
  showSource,
}: {
  state: FinanceState;
  context: Context;
  importMissing: (ids: string[]) => void;
  showSource: (id: string) => void;
}) {
  const periods = monthContexts(ctx);
  const gaps = coverage(state, ctx).gaps;
  return (
    <section className="ef-coverage-grid">
      <div className="ef-section-heading">
        <h2>Períodos dos extratos importados</h2>
        <span>Conta e datas cobertas pelos arquivos</span>
      </div>
      <div className="ef-report-scroll">
        <table className="ef-coverage-table">
          <thead>
            <tr>
              <th>Conta bancária</th>
              {periods.map((c) => (
                <th key={c.from}>
                  {monthLabel(c.from.slice(0, 7), true)} / 26
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {scopedAccounts(ctx).map((a) => (
              <tr key={a.id}>
                <th>{accountLabel(a.id)}</th>
                {periods.map((c) => {
                  const active = statements.filter(
                    (s) =>
                      s.accountId === a.id &&
                      s.from <= c.to &&
                      s.to >= c.from &&
                      state.imported.includes(s.id),
                  );
                  const complete = coverage(state, {
                    ...c,
                    accountIds: [a.id],
                  }).complete;
                  const ids = seed.missing.filter((id) => {
                    const s = statements.find((s) => s.id === id)!;
                    return (
                      s.accountId === a.id && s.from <= c.to && s.to >= c.from
                    );
                  });
                  return (
                    <td key={c.from}>
                      <button
                        className={`ef-coverage-cell ${complete ? "complete" : active.length ? "partial" : "missing"}`}
                        aria-label={`Cobertura ${a.bank} ${monthLabel(c.from.slice(0, 7))}: ${complete ? "coberto" : active.length ? "parcial" : "sem extrato"}`}
                        onClick={() =>
                          complete
                            ? showSource(active[0].id)
                            : importMissing(ids)
                        }
                      >
                        {complete
                          ? "Coberto"
                          : active.length
                            ? "Parcial"
                            : "Sem extrato"}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {gaps.length > 0 && (
        <div className="ef-gap-list">
          <strong>Datas sem extrato importado</strong>
          {gaps.map((g) => (
            <p key={g.accountId + g.from}>
              {accountLabel(g.accountId)}{" "}
              <span>
                {dateLabel(g.from)} a {dateLabel(g.to)}
              </span>
            </p>
          ))}
          <button
            className="ef-button"
            onClick={() =>
              importMissing(
                seed.missing.filter(
                  (id) =>
                    !state.imported.includes(id) &&
                    statements.find((s) => s.id === id)!.companyId ===
                      ctx.companyId,
                ),
              )
            }
          >
            Importar exemplos destes períodos
          </button>
        </div>
      )}
      <p className="ef-footnote">
        “Coberto” descreve os arquivos disponíveis para as contas cadastradas.
        Não comprova a existência de todas as contas bancárias da empresa.
      </p>
    </section>
  );
}
function StatementList({
  state,
  context: ctx,
  open,
}: {
  state: FinanceState;
  context: Context;
  open: (id: string) => void;
}) {
  const rows = statements
    .filter(
      (s) =>
        state.imported.includes(s.id) &&
        s.companyId === ctx.companyId &&
        s.from <= ctx.to &&
        s.to >= ctx.from &&
        (!ctx.accountIds.length || ctx.accountIds.includes(s.accountId)),
    )
    .sort((a, b) => b.from.localeCompare(a.from));
  return (
    <section>
      <div className="ef-section-heading">
        <h2>Extratos disponíveis</h2>
        <span>{rows.length} arquivos no período</span>
      </div>
      <div className="ef-report-scroll">
        <table className="ef-source-table">
          <thead>
            <tr>
              <th>Arquivo</th>
              <th>Conta bancária</th>
              <th>Período do arquivo</th>
              <th className="ef-number">Movimentações</th>
              <th className="ef-number">Saldo final</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id}>
                <td>
                  <button className="ef-link" onClick={() => open(s.id)}>
                    <span className="ef-file-format">{s.format}</span>
                    {s.name}
                  </button>
                </td>
                <td>{accountLabel(s.accountId)}</td>
                <td>
                  {dateLabel(s.from)} a {dateLabel(s.to)}
                </td>
                <td className="ef-number">
                  {rawMovements.filter((r) => r.sourceId === s.id).length}
                </td>
                <td className="ef-number">
                  <Amount
                    value={s.closing}
                    label={`Saldo final de ${s.name}`}
                    click={() => open(s.id)}
                  />
                </td>
                <td>
                  <button
                    className="ef-icon-button"
                    aria-label={`Abrir ${s.name}`}
                    onClick={() => open(s.id)}
                  >
                    <FileText size={15} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="ef-footnote">
        Contagem e saldo de cada arquivo integral. A consulta de movimentações
        respeita o intervalo selecionado.
      </p>
    </section>
  );
}
