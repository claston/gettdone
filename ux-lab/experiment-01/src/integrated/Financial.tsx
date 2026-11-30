import { useState } from "react";
import { CalendarDays, ChevronDown, Download, FileText, X } from "lucide-react";
import { Modal } from "../Modal";
import { MovementTable } from "./MovementTable";
import {
  Summary,
  MonthlyReport,
  BalanceReport,
  Amount,
  type Drill,
} from "./Reports";
import { download, exportReport } from "./files";
import type { SetState } from "./Review";
import {
  accountLabel,
  categories,
  companyName,
  coverage,
  dateLabel,
  emptyFilter,
  money,
  monthContexts,
  monthLabel,
  position,
  rowsFor,
  scopedAccounts,
  statementsFor,
  sourceTemplates,
  originalRows,
  effectiveRow,
  updateMovement,
  undoEdit,
  relatedFiles,
  numericMoney,
  parseMoney,
  type FinanceState,
  type Context,
  type Navigation,
} from "./model";

export function PeriodControl({
  context,
  onChange,
}: {
  context: Context;
  onChange: (ctx: Context) => void;
}) {
  const [custom, setCustom] = useState(false),
    [from, setFrom] = useState(context.from),
    [to, setTo] = useState(context.to);
  const presets = [
    {
      value: "six",
      label: "Junho a novembro de 2026",
      from: "2026-06-01",
      to: "2026-11-30",
    },
    {
      value: "nov",
      label: "Novembro de 2026",
      from: "2026-11-01",
      to: "2026-11-30",
    },
    {
      value: "aug",
      label: "Agosto de 2026",
      from: "2026-08-01",
      to: "2026-08-31",
    },
    {
      value: "may",
      label: "Maio de 2026",
      from: "2026-05-01",
      to: "2026-05-31",
    },
  ];
  const selected =
    presets.find((p) => p.from === context.from && p.to === context.to)
      ?.value ?? "custom";
  const valid =
    from &&
    to &&
    from <= to &&
    from >= "2025-01-01" &&
    to <= "2027-12-31" &&
    new Date(to).getTime() - new Date(from).getTime() <= 366 * 86400000;
  return (
    <div className="e2-period">
      <CalendarDays size={16} />
      <select
        aria-label="Período financeiro"
        value={selected}
        onChange={(e) => {
          const p = presets.find((p) => p.value === e.target.value);
          if (p) onChange({ ...context, from: p.from, to: p.to });
          else {
            setFrom(context.from);
            setTo(context.to);
            setCustom(true);
          }
        }}
      >
        {presets.map((p) => (
          <option key={p.value} value={p.value}>
            {p.label}
          </option>
        ))}
        <option value="custom">
          {selected === "custom"
            ? `${dateLabel(context.from)} a ${dateLabel(context.to)}`
            : "Intervalo personalizado"}
        </option>
      </select>
      <button
        className="ef-link"
        onClick={() => {
          setFrom(context.from);
          setTo(context.to);
          setCustom(!custom);
        }}
      >
        Alterar datas
      </button>
      {custom && (
        <form
          className="e2-period-popover"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid) {
              onChange({ ...context, from, to });
              setCustom(false);
            }
          }}
        >
          <label>
            De
            <input
              aria-label="Data inicial"
              type="date"
              value={from}
              onChange={(e) => setFrom(e.target.value)}
            />
          </label>
          <label>
            Até
            <input
              aria-label="Data final"
              type="date"
              value={to}
              onChange={(e) => setTo(e.target.value)}
            />
          </label>
          {!valid && (
            <span role="alert">
              Escolha um intervalo válido de até um ano, entre 2025 e 2027.
            </span>
          )}
          <button className="ef-button ef-primary" disabled={!valid}>
            Aplicar período
          </button>
        </form>
      )}
    </div>
  );
}

export function Financial({
  state,
  setState,
  openFile,
  importFiles,
  documents,
}: {
  state: FinanceState;
  setState: SetState;
  openFile: (id: string) => void;
  importFiles: () => void;
  documents: (ctx: Context, month?: string, accountId?: string) => void;
}) {
  const ctx = state.context,
    p = position(state, ctx),
    view = state.nav.financeView;
  const [drill, setDrill] = useState<Drill | null>(null),
    [back, setBack] = useState<Drill | null>(null),
    [filter, setFilter] = useState(emptyFilter),
    [detail, setDetail] = useState<string | null>(null),
    [notice, setNotice] = useState("");
  const openDrill = (d: Drill) => {
    if (drill?.balance) setBack(drill);
    else if (!drill) setBack(null);
    setDrill(d);
    setFilter({ ...emptyFilter(), ...d.filter });
  };
  const sourceFile = (sourceId: string) => {
    const file =
      state.files.find(
        (f) => state.documentIds.includes(f.id) && f.sourceId === sourceId,
      ) ?? state.files.find((f) => f.sourceId === sourceId);
    if (file) openFile(file.id);
  };
  const openRow = (id: string, original = false) =>
    original
      ? sourceFile(originalRows.find((r) => r.id === id)!.sourceId)
      : setDetail(id);
  const updateContext = (context: Context) =>
    setState((s) => ({ ...s, context, sourceFilter: "" }));
  const tabs: { view: Navigation["financeView"]; label: string }[] = [
    { view: "monthly", label: "Resumo mensal" },
    { view: "movements", label: "Movimentações" },
    { view: "accounts", label: "Contas bancárias" },
    { view: "coverage", label: "Cobertura dos extratos" },
  ];
  const rows = rowsFor(state, ctx).filter(
    (r) => !state.sourceFilter || r.sourceId === state.sourceFilter,
  );
  if (!state.accounts.some((a) => a.companyId === ctx.companyId))
    return (
      <>
        <div className="e2-page-heading">
          <div>
            <span className="e2-eyebrow">
              {companyName(ctx.companyId, state)}
            </span>
            <h1>Financeiro</h1>
          </div>
          <button className="ef-button ef-primary" onClick={importFiles}>
            Importar extratos
          </button>
        </div>
        <div className="e2-upload-empty">
          <h2>Nenhum extrato importado</h2>
          <p>
            Importe um extrato para consultar as movimentações, as contas e os
            saldos desta empresa.
          </p>
          <button className="ef-button" onClick={importFiles}>
            Preparar uma importação
          </button>
        </div>
      </>
    );
  return (
    <>
      <div className="e2-page-heading">
        <div>
          <span className="e2-eyebrow">
            {companyName(ctx.companyId, state)}
          </span>
          <h1>Financeiro</h1>
        </div>
        <div className="ef-actions">
          {view === "monthly" && (
            <button
              className="ef-button"
              onClick={() =>
                void exportReport(state, ctx)
                  .then((f) => download(f.blob, f.name))
                  .catch(() =>
                    setNotice(
                      "Não foi possível exportar o relatório. Tente novamente.",
                    ),
                  )
              }
            >
              <Download size={16} /> Exportar relatório
            </button>
          )}
          <button className="ef-button ef-primary" onClick={importFiles}>
            Importar extratos
          </button>
        </div>
      </div>
      <nav className="e2-finance-tabs" aria-label="Consultas financeiras">
        {tabs.map((t) => (
          <button
            key={t.view}
            className={view === t.view ? "active" : ""}
            onClick={() =>
              setState((s) => ({
                ...s,
                nav: { ...s.nav, financeView: t.view },
              }))
            }
          >
            {t.label}
          </button>
        ))}
      </nav>
      <div className="e2-finance-controls">
        <PeriodControl context={ctx} onChange={updateContext} />
        <details className="ef-popover e2-account-filter">
          <summary className="ef-button">
            {ctx.accountIds.length === 1
              ? accountLabel(ctx.accountIds[0], state)
              : "Todas as contas"}{" "}
            <ChevronDown size={14} />
          </summary>
          <div className="ef-popover-body">
            {state.accounts
              .filter((a) => a.companyId === ctx.companyId)
              .map((a) => (
                <label key={a.id}>
                  <input
                    type="checkbox"
                    aria-label={`Incluir ${a.bank}`}
                    checked={
                      !ctx.accountIds.length || ctx.accountIds.includes(a.id)
                    }
                    disabled={
                      scopedAccounts(ctx, state).length === 1 &&
                      scopedAccounts(ctx, state)[0].id === a.id
                    }
                    onChange={(e) => {
                      const ids = scopedAccounts(ctx, state).map((a) => a.id);
                      updateContext({
                        ...ctx,
                        accountIds: e.target.checked
                          ? [...ids, a.id]
                          : ids.filter((id) => id !== a.id),
                      });
                    }}
                  />
                  {a.bank} · {a.number}
                </label>
              ))}
            {ctx.accountIds.length > 0 && (
              <button
                className="ef-link"
                onClick={() => updateContext({ ...ctx, accountIds: [] })}
              >
                Todas as contas
              </button>
            )}
          </div>
        </details>
      </div>
      {notice && (
        <p role="status" className="e2-info">
          {notice}
        </p>
      )}
      {!p.complete && (
        <div className="e2-coverage-warning">
          <span>
            <strong>Cobertura parcial.</strong> Os totais incluem somente os
            movimentos dos extratos importados.
          </span>
          <button
            className="ef-link"
            onClick={() =>
              setState((s) => ({
                ...s,
                nav: { ...s.nav, financeView: "coverage" },
              }))
            }
          >
            Ver cobertura
          </button>
        </div>
      )}
      {p.difference !== null && p.difference !== 0 && (
        <p className="ef-alert">
          As correções geram diferença de {money(p.difference)} em relação ao
          saldo original.{" "}
          <button
            className="ef-link"
            onClick={() =>
              openDrill({
                title: "Comparação de saldos",
                context: ctx,
                filter: {},
                balance: true,
              })
            }
          >
            Comparar saldos
          </button>
        </p>
      )}
      {view === "monthly" && (
        <>
          <Summary state={state} context={ctx} open={openDrill} />
          <div className="e2-report">
            <MonthlyReport state={state} context={ctx} open={openDrill} />
          </div>
        </>
      )}
      {view === "movements" && (
        <>
          <div className="e2-ledger-position">
            <span>
              Saldo inicial{" "}
              <Amount
                value={p.opening}
                label="Composição do saldo inicial"
                click={() =>
                  openDrill({
                    title: "Composição do saldo inicial",
                    context: ctx,
                    filter: {},
                    balance: true,
                  })
                }
              />
            </span>
            <span>
              Saldo final dos extratos{" "}
              <Amount
                value={p.closing}
                label="Composição do saldo final"
                click={() =>
                  openDrill({
                    title: "Composição do saldo final",
                    context: ctx,
                    filter: {},
                    balance: true,
                  })
                }
              />
            </span>
            <small>
              {scopedAccounts(ctx, state).length} contas selecionadas ·{" "}
              {p.complete ? "período coberto" : "cobertura parcial"}
            </small>
          </div>
          {state.sourceFilter && (
            <div className="e2-source-filter">
              <FileText size={14} /> Movimentações de{" "}
              {state.files.find((f) => f.sourceId === state.sourceFilter)?.name}
              <button
                className="ef-icon-button"
                aria-label="Limpar filtro de extrato"
                onClick={() => setState((s) => ({ ...s, sourceFilter: "" }))}
              >
                <X size={14} />
              </button>
            </div>
          )}
          <MovementTable
            state={state}
            context={ctx}
            sourceRows={rows}
            filter={state.table}
            setFilter={(table) => setState((s) => ({ ...s, table }))}
            open={openRow}
            bulkCategory={(ids, category) =>
              setState((s) =>
                ids.reduce((n, id) => updateMovement(n, id, { category }), s),
              )
            }
          />
        </>
      )}
      {view === "accounts" && (
        <BalanceReport
          state={state}
          context={ctx}
          open={openDrill}
          source={sourceFile}
        />
      )}
      {view === "coverage" && (
        <section className="e2-coverage">
          <h2>Períodos disponíveis nos arquivos</h2>
          <p>
            Cobertura das contas cadastradas. Isso não confirma que todas as
            contas da empresa foram recebidas.
          </p>
          <div className="ef-report-scroll">
            <table className="ef-report-table">
              <thead>
                <tr>
                  <th>Conta</th>
                  {monthContexts(ctx).map((c) => (
                    <th key={c.from}>{monthLabel(c.from.slice(0, 7), true)}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {scopedAccounts(ctx, state).map((a) => (
                  <tr key={a.id}>
                    <th>{accountLabel(a.id, state)}</th>
                    {monthContexts(ctx).map((c) => {
                      const complete = coverage(state, {
                          ...c,
                          accountIds: [a.id],
                        }).complete,
                        files = statementsFor(state).filter(
                          (f) =>
                            f.accountId === a.id &&
                            f.from <= c.to &&
                            f.to >= c.from,
                        );
                      return (
                        <td key={c.from}>
                          <button
                            className={`e2-coverage-cell ${complete ? "complete" : ""}`}
                            onClick={() =>
                              documents(ctx, c.from.slice(0, 7), a.id)
                            }
                          >
                            {complete
                              ? "Coberto"
                              : files.length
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
          {coverage(state, ctx).gaps.length > 0 && (
            <div className="e2-gap-list">
              <h3>Datas sem extrato importado</h3>
              {coverage(state, ctx).gaps.map((g) => (
                <p key={`${g.accountId}-${g.from}`}>
                  <span>{accountLabel(g.accountId, state)}</span>
                  <strong>
                    {dateLabel(g.from)} a {dateLabel(g.to)}
                  </strong>
                </p>
              ))}
              <button className="ef-button" onClick={importFiles}>
                Importar extratos
              </button>
            </div>
          )}
        </section>
      )}
      <p className="e2-finance-footnote">
        Dados dos extratos importados. Entradas e saídas bancárias não equivalem
        a receitas e despesas contábeis; variação de saldo não é lucro.
      </p>
      {drill && (
        <Modal
          title={drill.title}
          className="ef-dialog ef-drill e2-drill"
          onClose={() => {
            setDrill(null);
            setBack(null);
          }}
        >
          <div className="ef-drill-context">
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
            <strong>{companyName(drill.context.companyId, state)}</strong>
            <span>
              {dateLabel(drill.context.from)} a {dateLabel(drill.context.to)}
            </span>
          </div>
          {!coverage(state, drill.context).complete && (
            <p className="ef-alert">
              Cobertura parcial: apenas movimentos disponíveis.
            </p>
          )}
          {drill.balance ? (
            <BalanceReport
              state={state}
              context={drill.context}
              open={openDrill}
              source={sourceFile}
            />
          ) : (
            <MovementTable
              state={state}
              context={drill.context}
              sourceRows={rowsFor(state, drill.context)}
              filter={filter}
              setFilter={setFilter}
              open={openRow}
            />
          )}
          <footer className="e2-dialog-footer">
            <button
              className="ef-button"
              onClick={() => {
                setDrill(null);
                setBack(null);
              }}
            >
              Voltar ao Financeiro
            </button>
          </footer>
        </Modal>
      )}
      {detail && (
        <MovementDetails
          key={detail}
          state={state}
          setState={setState}
          id={detail}
          close={() => setDetail(null)}
          openFile={openFile}
          sourceFile={sourceFile}
        />
      )}
    </>
  );
}

function MovementDetails({
  state,
  setState,
  id,
  close,
  openFile,
  sourceFile,
}: {
  state: FinanceState;
  setState: SetState;
  id: string;
  close: () => void;
  openFile: (id: string) => void;
  sourceFile: (id: string) => void;
}) {
  const row = effectiveRow(
      state,
      originalRows.find((r) => r.id === id)!,
    ),
    source = sourceTemplates.find((f) => f.id === row.sourceId)!;
  const [editing, setEditing] = useState(false),
    [description, setDescription] = useState(row.description),
    [counterparty, setCounterparty] = useState(row.counterparty),
    [category, setCategory] = useState(row.category),
    [note, setNote] = useState(row.note),
    [amount, setAmount] = useState(numericMoney(row.amount)),
    [error, setError] = useState("");
  return (
    <Modal
      title="Detalhe da movimentação"
      className="ef-dialog e2-movement-detail"
      onClose={close}
    >
      <div className="e2-detail-body">
        <span className="e2-muted">
          {companyName(row.companyId, state)} ·{" "}
          {accountLabel(row.accountId, state)}
        </span>
        <h3>{money(row.amount)}</h3>
        <p>
          {dateLabel(row.date)} ·{" "}
          {row.counterparty || "Pagador / recebedor não identificado"}
        </p>
        <dl>
          <dt>Descrição original</dt>
          <dd>{row.originalDescription}</dd>
          <dt>Descrição para consulta</dt>
          <dd>{row.description}</dd>
          <dt>Categoria financeira</dt>
          <dd>
            {row.transfer
              ? "Transferência entre contas"
              : row.category || "Sem categoria"}
          </dd>
          <dt>Referência</dt>
          <dd>{row.reference}</dd>
          <dt>Saldo no extrato</dt>
          <dd>{money(row.balance)}</dd>
        </dl>
        <button className="ef-button" onClick={() => sourceFile(source.id)}>
          <FileText size={16} /> Extrato original
        </button>
        {row.amount !== row.originalAmount && (
          <p className="ef-alert">
            Valor corrigido para consulta. No original:{" "}
            {money(row.originalAmount)}.
          </p>
        )}
        {editing ? (
          <form
            className="e2-edit-form"
            onSubmit={(e) => {
              e.preventDefault();
              try {
                setState(
                  updateMovement(state, id, {
                    description,
                    counterparty,
                    category,
                    note,
                    amount: parseMoney(amount),
                  }),
                );
                setEditing(false);
                setError("");
              } catch (e) {
                setError((e as Error).message);
              }
            }}
          >
            <label>
              Descrição
              <input
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                required
              />
            </label>
            <label>
              Pagador / recebedor
              <input
                value={counterparty}
                onChange={(e) => setCounterparty(e.target.value)}
              />
            </label>
            <label>
              Categoria
              <select
                value={category}
                disabled={row.transfer}
                onChange={(e) => setCategory(e.target.value)}
              >
                <option value="">Sem categoria</option>
                {categories.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
            <label>
              Observação
              <textarea
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </label>
            <details>
              <summary>Corrigir valor extraído</summary>
              <label>
                Valor corrigido
                <input
                  aria-label="Valor corrigido"
                  value={amount}
                  inputMode="decimal"
                  disabled={row.transfer}
                  onChange={(e) => setAmount(e.target.value)}
                />
              </label>
              <small>O saldo e o arquivo original não serão modificados.</small>
            </details>
            {error && <p role="alert">{error}</p>}
            <div className="ef-actions">
              <button
                type="button"
                className="ef-button"
                onClick={() => setEditing(false)}
              >
                Cancelar
              </button>
              <button className="ef-button ef-primary">
                Salvar informações
              </button>
            </div>
          </form>
        ) : (
          <button
            className="ef-link e2-edit-trigger"
            onClick={() => {
              setDescription(row.description);
              setCounterparty(row.counterparty);
              setCategory(row.category);
              setAmount(numericMoney(row.amount));
              setEditing(true);
            }}
          >
            Editar informações
          </button>
        )}
        {relatedFiles(id).length > 0 && (
          <section className="e2-related">
            <h4>Documentos relacionados</h4>
            <p>
              Exemplos de apoio já relacionados. Não geram outros movimentos.
            </p>
            {relatedFiles(id).map((fid) => (
              <button
                key={fid}
                className="ef-link"
                onClick={() => openFile(fid)}
              >
                <FileText size={14} />
                {state.files.find((f) => f.id === fid)?.name}
              </button>
            ))}
          </section>
        )}
        <details className="e2-history">
          <summary>
            Histórico ({state.history.filter((h) => h.movementId === id).length}
            )
          </summary>
          {state.history
            .filter((h) => h.movementId === id)
            .map((h) => (
              <p key={h.id}>
                {h.action}
                {h.undone ? " · desfeito" : ""}
              </p>
            ))}
          <button
            className="ef-button"
            disabled={
              !state.history.some((h) => h.movementId === id && !h.undone)
            }
            onClick={() => setState(undoEdit(state, id))}
          >
            Desfazer última alteração
          </button>
        </details>
      </div>
      <footer className="e2-dialog-footer">
        <button className="ef-button" onClick={close}>
          Fechar detalhe
        </button>
      </footer>
    </Modal>
  );
}
