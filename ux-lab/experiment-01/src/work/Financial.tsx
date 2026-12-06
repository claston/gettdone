import { useState } from "react";
import { FileText, FolderOpen, Download } from "lucide-react";
import { MovementTable } from "../finance/MovementTable";
import {
  Amount,
  Summary,
  MonthlyReport,
  BalanceReport,
  type Drill,
} from "../finance/Reports";
import { Coverage, DrillDialog } from "./Reports";
import {
  accounts,
  allRows,
  companies,
  companyName,
  contextFor,
  emptyFilter,
  rowsFor,
  statements,
  position,
  accountLabel,
  money,
  dateLabel,
  monthLabel,
  type Context,
} from "../finance/model";
import { financialState, type WorkState, type WorkDocument } from "./model";
import { Modal } from "../Modal";
import { Original } from "./Original";
import { download, originalBlob } from "./files";
import "../finance/finance.css";

export function Financial({
  state: s,
  patch,
  open,
}: {
  state: WorkState;
  patch: (p: Partial<WorkState>) => void;
  open: (d: WorkDocument, rowId?: string) => void;
}) {
  const finance = financialState(s),
    context = s.context,
    rows = rowsFor(finance, context),
    balance = position(finance, context);
  const [detail, setDetail] = useState<{
    id: string;
    original: boolean;
  } | null>(null);
  const [drill, setDrill] = useState<Drill | null>(null);
  const [source, setSource] = useState<string | null>(null);
  const sourceDoc = s.docs.find((d) => d.sourceId === source);
  const movement = allRows(finance).find((r) => r.id === detail?.id);
  const doc = movement
    ? s.docs.find((d) => d.sourceId === movement.sourceId)
    : null;
  const sources = s.deliveries
    .map((x) => ({
      ...x,
      source: statements.find((a) => a.id === x.sourceId)!,
      doc: s.docs.find((d) => d.id === x.docId)!,
    }))
    .filter(
      (x) =>
        x.source.companyId === context.companyId &&
        x.source.from <= context.to &&
        x.source.to >= context.from &&
        (!context.accountIds.length ||
          context.accountIds.includes(x.source.accountId)),
    );
  const changeContext = (p: Partial<Context>) => {
    patch({ context: { ...context, ...p } });
    setDetail(null);
    setDrill(null);
    setSource(null);
  };
  return (
    <div className="ef-app w-financial">
      <div className="w-page-heading">
        <div>
          <span className="eyebrow">
            CENTRAL FINANCEIRA · {companyName(context.companyId).toUpperCase()}
          </span>
          <h1>
            {
              {
                monthly: "Resumo mensal",
                movements: "Movimentações",
                accounts: "Contas bancárias",
                statements: "Extratos recebidos",
              }[s.financeView]
            }
          </h1>
          <p>
            {
              {
                monthly: "Entradas, saídas e saldos por mês.",
                movements: "Movimentos recebidos, com acesso à origem.",
                accounts: "Saldos e movimentos por conta bancária.",
                statements:
                  "Extratos enviados ao Financeiro e cobertura do período.",
              }[s.financeView]
            }
          </p>
        </div>
        <button
          className="ef-button"
          onClick={() =>
            patch({
              area: "documents",
              company: context.companyId,
              tab: "all",
              search: "",
              month: "",
              kind: "",
            })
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
            aria-label="Empresa no Financeiro"
            value={context.companyId}
            onChange={(e) =>
              changeContext({ companyId: e.target.value, accountIds: [] })
            }
          >
            {companies.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Período
          <select
            aria-label="Período no Financeiro"
            value={
              context.from === "2026-10-01" && context.to === "2026-11-30"
                ? "oct-nov"
                : context.from.slice(0, 7) === context.to.slice(0, 7)
                  ? context.from.slice(0, 7)
                  : "custom"
            }
            onChange={(e) => {
              if (e.target.value === "oct-nov")
                changeContext({ from: "2026-10-01", to: "2026-11-30" });
              else if (e.target.value !== "custom")
                changeContext(contextFor(context.companyId, e.target.value));
            }}
          >
            <option value="custom">Intervalo personalizado</option>
            <option value="oct-nov">Outubro a novembro de 2026</option>
            {["2026-11", "2026-10", "2026-09", "2026-08"].map((m) => (
              <option key={m} value={m}>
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
            value={context.from}
            max={context.to}
            onChange={(e) => {
              if (e.target.value && e.target.value <= context.to)
                changeContext({ from: e.target.value });
            }}
          />
        </label>
        <label>
          Até
          <input
            type="date"
            aria-label="Data final"
            value={context.to}
            min={context.from}
            onChange={(e) => {
              if (e.target.value && e.target.value >= context.from)
                changeContext({ to: e.target.value });
            }}
          />
        </label>
      </div>
      <div className="w-account-filter">
        <span>Contas</span>
        {accounts
          .filter((a) => a.companyId === context.companyId)
          .map((a) => (
            <label key={a.id}>
              <input
                type="checkbox"
                checked={
                  !context.accountIds.length ||
                  context.accountIds.includes(a.id)
                }
                onChange={() => {
                  const current = context.accountIds.length
                    ? context.accountIds
                    : accounts
                        .filter((x) => x.companyId === context.companyId)
                        .map((x) => x.id);
                  const ids = current.includes(a.id)
                    ? current.filter((id) => id !== a.id)
                    : [...current, a.id];
                  if (ids.length) changeContext({ accountIds: ids });
                }}
              />
              {a.bank} · {a.number}
            </label>
          ))}
      </div>
      <div className="w-finance-tabs">
        <button
          className={s.financeView === "monthly" ? "active" : ""}
          onClick={() => patch({ financeView: "monthly" })}
        >
          Resumo mensal
        </button>
        <button
          className={s.financeView === "movements" ? "active" : ""}
          onClick={() => patch({ financeView: "movements" })}
        >
          Movimentações <span>{rows.length}</span>
        </button>
        <button
          className={s.financeView === "accounts" ? "active" : ""}
          onClick={() => patch({ financeView: "accounts" })}
        >
          Contas bancárias
        </button>
        <button
          className={s.financeView === "statements" ? "active" : ""}
          onClick={() => patch({ financeView: "statements" })}
        >
          Extratos <span>{sources.length}</span>
        </button>
      </div>
      {!balance.complete && (
        <div className="w-notice">
          A consulta é parcial: faltam extratos para cobrir todo o período e as
          contas selecionadas. O saldo consolidado não está disponível.{" "}
          <button
            className="text-button"
            onClick={() => patch({ financeView: "statements" })}
          >
            Conferir extratos recebidos
          </button>
        </div>
      )}
      {s.financeView === "monthly" && (
        <>
          <Summary state={finance} context={context} open={setDrill} />
          <MonthlyReport state={finance} context={context} open={setDrill} />
        </>
      )}
      {s.financeView === "accounts" && (
        <BalanceReport
          state={finance}
          context={context}
          open={setDrill}
          source={setSource}
        />
      )}
      {s.financeView === "movements" ? (
        <>
          <div className="w-financial-summary">
            <div>
              <small>Saldo inicial do período</small>
              <Amount
                value={balance.complete ? balance.opening : null}
                label="Detalhar saldo inicial"
                click={() =>
                  setDrill({
                    title: "Composição do saldo inicial",
                    context,
                    filter: {},
                    balance: true,
                  })
                }
              />
            </div>
            <div>
              <small>Entradas dos extratos recebidos</small>
              <Amount
                value={balance.totals.inflow}
                label="Detalhar entradas totais"
                click={() =>
                  setDrill({
                    title: "Entradas dos extratos recebidos",
                    context,
                    filter: { direction: "in" },
                  })
                }
              />
            </div>
            <div>
              <small>Saídas dos extratos recebidos</small>
              <Amount
                value={balance.totals.outflow}
                label="Detalhar saídas totais"
                click={() =>
                  setDrill({
                    title: "Saídas dos extratos recebidos",
                    context,
                    filter: { direction: "out" },
                  })
                }
              />
            </div>
            <div>
              <small>Saldo final do período</small>
              <Amount
                value={balance.complete ? balance.closing : null}
                label="Detalhar saldo final"
                click={() =>
                  setDrill({
                    title: "Composição do saldo final",
                    context,
                    filter: {},
                    balance: true,
                  })
                }
              />
            </div>
          </div>
          <p className="w-scope-note">
            Entradas e saídas bancárias, incluindo transferências. Os filtros da
            tabela alteram os totais das linhas, não os saldos informados nos
            extratos.
          </p>
          <MovementTable
            key={`${context.companyId}:${context.from}:${context.to}:${context.accountIds.join()}`}
            state={finance}
            context={context}
            sourceRows={rows}
            filter={s.table}
            setFilter={(table) => patch({ table })}
            open={(id, original) =>
              setDetail({ id, original: Boolean(original) })
            }
          />
        </>
      ) : s.financeView === "statements" ? (
        <div className="w-statements">
          <Coverage
            state={finance}
            context={context}
            select={(ctx) => changeContext(ctx)}
          />
          {sources.map((item) => (
            <article key={item.docId}>
              <div className="w-statement-heading">
                <FileText size={23} />
                <div>
                  <h2>{item.doc.name}</h2>
                  <p>
                    {accountLabel(item.source.accountId)} ·{" "}
                    {dateLabel(item.source.from)} a {dateLabel(item.source.to)}
                  </p>
                </div>
                <span className="badge green">Recebido</span>
              </div>
              <div className="w-statement-values">
                <span>{item.rows.length} movimentos</span>
                <span>
                  Inicial <strong>{money(item.source.opening)}</strong>
                </span>
                <span>
                  Final <strong>{money(item.source.closing)}</strong>
                </span>
                <span>Versão enviada {item.version}</span>
              </div>
              {item.doc.version !== item.version && (
                <p className="w-notice">
                  Este documento tem alterações ainda não confirmadas. O
                  Financeiro mantém a última versão enviada.
                </p>
              )}
              <div className="inline-actions">
                <button className="ef-button" onClick={() => open(item.doc)}>
                  Revisar documento de origem
                </button>
                <button
                  className="ef-button"
                  onClick={() =>
                    download(originalBlob(item.doc), item.doc.name)
                  }
                >
                  <Download size={15} />
                  Original
                </button>
                <button
                  className="ef-button"
                  onClick={() => {
                    patch({
                      financeView: "movements",
                      context: {
                        ...contextFor(
                          item.source.companyId,
                          item.source.from.slice(0, 7),
                        ),
                        accountIds: [item.source.accountId],
                      },
                      table: emptyFilter(),
                    });
                  }}
                >
                  Ver movimentos
                </button>
              </div>
            </article>
          ))}
          {!sources.length && (
            <div className="empty-state">
              <FileText size={28} />
              <h2>Nenhum extrato recebido neste recorte</h2>
              <p>
                Importe, confira e confirme o envio pela Central de Documentos.
              </p>
            </div>
          )}
        </div>
      ) : null}
      {drill && (
        <DrillDialog
          initial={drill}
          state={finance}
          close={() => setDrill(null)}
          source={(id) => {
            setDrill(null);
            setSource(id);
          }}
          movement={(id, original) => {
            setDrill(null);
            setDetail({ id, original: Boolean(original) });
          }}
        />
      )}
      {sourceDoc && (
        <Modal
          title="Extrato de origem"
          onClose={() => setSource(null)}
          className="w-source-dialog"
        >
          <div className="w-dialog-body">
            <strong>{sourceDoc.name}</strong>
            <button className="button primary" onClick={() => open(sourceDoc)}>
              Revisar documento de origem
            </button>
            <Original doc={sourceDoc} />
          </div>
        </Modal>
      )}
      {movement && doc && (
        <Modal
          title="Movimentação e origem"
          onClose={() => setDetail(null)}
          className={detail?.original ? "w-source-dialog" : ""}
        >
          <div className="w-dialog-body">
            <div className="w-movement-amount">{money(movement.amount)}</div>
            <h3>{movement.description}</h3>
            <p>
              {dateLabel(movement.date)} · {accountLabel(movement.accountId)}
            </p>
            <div className="w-notice subtle">
              <strong>Documento de origem</strong>
              <p>{doc.name}</p>
              <p>
                O movimento é revisado no próprio extrato. O original e o
                histórico são preservados.
              </p>
            </div>
            <div className="w-dialog-actions">
              <button
                className="button"
                onClick={() =>
                  setDetail({ ...detail!, original: !detail?.original })
                }
              >
                {detail?.original ? "Ocultar original" : "Ver original"}
              </button>
              <button
                className="button primary"
                onClick={() => open(doc, movement.id)}
              >
                Revisar documento de origem
              </button>
            </div>
            {detail?.original && <Original doc={doc} />}
          </div>
        </Modal>
      )}
    </div>
  );
}
