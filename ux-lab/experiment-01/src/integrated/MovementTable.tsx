import { useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Columns3,
  Copy,
  Download,
  FileText,
  Search,
  X,
} from "lucide-react";
import {
  accountLabel,
  categories,
  dateLabel,
  groupRows,
  money,
  parseMoney,
  selectRows,
  totals,
  type Context,
  type FinanceState,
  type Group,
  type Movement,
  type TableFilter,
} from "./model";
import { download, exportRows, tableText } from "./files";

export function MovementTable({
  state,
  context,
  sourceRows,
  filter,
  setFilter,
  open,
  bulkCategory,
}: {
  state: FinanceState;
  context: Context;
  sourceRows: Movement[];
  filter: TableFilter;
  setFilter: (f: TableFilter) => void;
  open: (id: string, original?: boolean) => void;
  bulkCategory?: (ids: string[], category: string) => void;
}) {
  const [page, setPage] = useState(0),
    [selection, setSelection] = useState<string[]>([]),
    [expanded, setExpanded] = useState<string[]>([]),
    [message, setMessage] = useState(""),
    [exporting, setExporting] = useState(false),
    [extra, setExtra] = useState(false);
  const [copyFallback, setCopyFallback] = useState("");
  const search = useRef<HTMLInputElement>(null);
  const rows = selectRows(sourceRows, filter, state),
    sum = totals(rows),
    selected = rows.filter((r) => selection.includes(r.id));
  const output = selected.length ? selected : rows;
  const pageCount = Math.max(1, Math.ceil(rows.length / filter.pageSize)),
    safePage = Math.min(page, pageCount - 1);
  const visible = rows.slice(
    safePage * filter.pageSize,
    (safePage + 1) * filter.pageSize,
  );
  const patch = (f: Partial<TableFilter>) => {
    setFilter({ ...filter, ...f });
    setPage(0);
  };
  const toggle = (id: string) =>
    setSelection((s) =>
      s.includes(id) ? s.filter((i) => i !== id) : [...s, id],
    );
  const sort = (key: TableFilter["sort"]) =>
    patch({
      sort: key,
      order: filter.sort === key && filter.order === "asc" ? "desc" : "asc",
    });
  const has = (column: string) => filter.columns.includes(column);
  const columns = 5 + filter.columns.length + 1;
  const isFiltered =
    !!filter.query ||
    filter.direction !== "all" ||
    !!filter.category ||
    !!filter.min ||
    !!filter.max;
  const invalidAmount =
    (filter.min !== "" && !Number.isFinite(parseMoney(filter.min))) ||
    (filter.max !== "" && !Number.isFinite(parseMoney(filter.max))) ||
    (filter.min !== "" &&
      filter.max !== "" &&
      parseMoney(filter.min) > parseMoney(filter.max));
  const exportFile = async (format: "csv" | "xlsx") => {
    setExporting(true);
    try {
      const file = await exportRows(state, context, output, format);
      download(file.blob, file.name);
      setMessage(
        `${output.length} ${output.length === 1 ? "movimentação exportada" : "movimentações exportadas"}.`,
      );
    } catch {
      setMessage("Não foi possível gerar o arquivo. Tente novamente.");
    } finally {
      setExporting(false);
    }
  };
  const copy = async () => {
    const text = tableText(output, state);
    try {
      await navigator.clipboard.writeText(text);
      setMessage(`${output.length} linhas copiadas com cabeçalhos.`);
    } catch {
      setCopyFallback(text);
    }
  };
  const th = (label: string, key: TableFilter["sort"]) => (
    <th
      aria-sort={
        filter.sort === key
          ? filter.order === "asc"
            ? "ascending"
            : "descending"
          : "none"
      }
    >
      <button onClick={() => sort(key)}>
        {label}
        {filter.sort === key ? (
          filter.order === "asc" ? (
            <ArrowUp size={12} />
          ) : (
            <ArrowDown size={12} />
          )
        ) : (
          <ChevronDown size={12} />
        )}
      </button>
    </th>
  );
  const renderRow = (r: Movement) => (
    <tr
      key={r.id}
      data-testid={`finance-row-${r.id}`}
      className={selection.includes(r.id) ? "is-selected" : ""}
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.target !== e.currentTarget) return;
        if (e.key === "Enter") {
          e.preventDefault();
          open(r.id);
        }
        if (e.key === " ") {
          e.preventDefault();
          toggle(r.id);
        }
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          const all = [
            ...e.currentTarget.parentElement!.querySelectorAll<HTMLTableRowElement>(
              "tr[tabindex]",
            ),
          ];
          all[
            all.indexOf(e.currentTarget) + (e.key === "ArrowDown" ? 1 : -1)
          ]?.focus();
        }
      }}
      onClick={(e) => {
        if (!(e.target as HTMLElement).closest("button,input,a")) open(r.id);
      }}
    >
      <td className="ef-check">
        <input
          type="checkbox"
          aria-label={`Selecionar movimentação ${r.id}`}
          checked={selection.includes(r.id)}
          onChange={() => toggle(r.id)}
        />
      </td>
      <td className="ef-date">{dateLabel(r.date)}</td>
      <td className="ef-description">
        <button
          className="ef-description-link"
          onClick={() => open(r.id)}
          title={r.description}
        >
          {r.description}
        </button>
        {state.edits[r.id] && <small className="ef-edited">Editado</small>}
      </td>
      {has("counterparty") && (
        <td className="ef-counterparty" title={r.counterparty}>
          {r.counterparty || <span className="ef-muted">Não identificado</span>}
        </td>
      )}
      {has("category") && (
        <td className="ef-category">
          {r.transfer ? (
            <span className="ef-transfer-tag">Transferência</span>
          ) : (
            r.category || <span className="ef-muted">Sem categoria</span>
          )}
        </td>
      )}
      {has("account") && (
        <td className="ef-account-cell">
          {accountLabel(r.accountId, state).replace("Banco ", "")}
        </td>
      )}
      <td className="ef-number ef-in">
        {r.amount > 0 ? money(r.amount) : "—"}
      </td>
      <td className="ef-number">{r.amount < 0 ? money(-r.amount) : "—"}</td>
      {has("balance") && <td className="ef-number">{money(r.balance)}</td>}
      <td className="ef-row-action">
        <button
          className="ef-icon-button"
          aria-label={`Ver extrato da movimentação ${r.id}`}
          title="Ver extrato original"
          onClick={() => open(r.id, true)}
        >
          <FileText size={15} />
        </button>
      </td>
    </tr>
  );
  return (
    <section
      className="ef-ledger"
      aria-label="Consulta de movimentações"
      onKeyDown={(e) => {
        if (
          e.key === "/" &&
          !(e.target as HTMLElement).closest("input,textarea,select")
        ) {
          e.preventDefault();
          search.current?.focus();
        }
      }}
    >
      <div className="ef-table-tools">
        <label className="ef-search">
          <Search size={16} />
          <input
            ref={search}
            aria-label="Pesquisar movimentações"
            value={filter.query}
            onChange={(e) => patch({ query: e.target.value })}
            placeholder="Descrição, valor, data ou pagador / recebedor"
          />
          {filter.query && (
            <button
              aria-label="Limpar pesquisa"
              onClick={() => patch({ query: "" })}
            >
              <X size={14} />
            </button>
          )}
          <kbd>/</kbd>
        </label>
        <select
          aria-label="Tipo de movimentação"
          value={filter.direction}
          onChange={(e) =>
            patch({ direction: e.target.value as TableFilter["direction"] })
          }
        >
          <option value="all">Entradas e saídas</option>
          <option value="in">Todas as entradas</option>
          <option value="out">Todas as saídas</option>
          <option value="external-in">Entradas sem transferências</option>
          <option value="external-out">Saídas sem transferências</option>
          <option value="transfer">Transferências entre contas</option>
          <option value="transfer-in">Transferências recebidas</option>
          <option value="transfer-out">Transferências enviadas</option>
        </select>
        <button
          className={`ef-button ${extra ? "active" : ""}`}
          onClick={() => setExtra(!extra)}
          aria-expanded={extra}
        >
          Filtros
          {filter.category || filter.min || filter.max ? (
            <span className="ef-dot" />
          ) : (
            <ChevronDown size={13} />
          )}
        </button>
        <details className="ef-popover">
          <summary className="ef-button">
            <Columns3 size={15} />
            <span>Colunas</span>
          </summary>
          <div className="ef-popover-body">
            <strong>Colunas visíveis</strong>
            {[
              { id: "counterparty", name: "Pagador / recebedor" },
              { id: "category", name: "Categoria" },
              { id: "account", name: "Conta bancária" },
              { id: "balance", name: "Saldo no extrato" },
            ].map((c) => (
              <label key={c.id}>
                <input
                  type="checkbox"
                  checked={has(c.id)}
                  onChange={() =>
                    patch({
                      columns: has(c.id)
                        ? filter.columns.filter((v) => v !== c.id)
                        : [...filter.columns, c.id],
                    })
                  }
                />
                {c.name}
              </label>
            ))}
          </div>
        </details>
        <details className="ef-popover ef-export-popover">
          <summary
            className={`ef-button ${!output.length ? "ef-disabled" : ""}`}
          >
            <Download size={15} /> Exportar
          </summary>
          <div className="ef-popover-body">
            <strong>
              {output.length}{" "}
              {selected.length
                ? output.length === 1
                  ? "selecionada"
                  : "selecionadas"
                : output.length === 1
                  ? "movimentação filtrada"
                  : "movimentações filtradas"}
            </strong>
            <button
              disabled={!output.length || exporting}
              onClick={() => void exportFile("xlsx")}
            >
              Excel (.xlsx)
            </button>
            <button
              disabled={!output.length || exporting}
              onClick={() => void exportFile("csv")}
            >
              CSV (.csv)
            </button>
            <button disabled={!output.length} onClick={() => void copy()}>
              <Copy size={14} /> Copiar linhas
            </button>
            <small>Inclui todas as páginas do recorte.</small>
          </div>
        </details>
      </div>
      {extra && (
        <div className="ef-advanced-filters">
          <label>
            Categoria
            <select
              aria-label="Filtrar categoria"
              value={filter.category}
              onChange={(e) => patch({ category: e.target.value })}
            >
              <option value="">Todas as categorias</option>
              {[
                ...categories,
                "Sem categoria",
                "Transferência entre contas",
              ].map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
          <label>
            Valor mínimo (R$)
            <input
              aria-label="Valor mínimo"
              inputMode="decimal"
              value={filter.min}
              onChange={(e) => patch({ min: e.target.value })}
              placeholder="0,00"
            />
          </label>
          <label>
            Valor máximo (R$)
            <input
              aria-label="Valor máximo"
              inputMode="decimal"
              value={filter.max}
              onChange={(e) => patch({ max: e.target.value })}
              placeholder="Sem limite"
            />
          </label>
          <span>Compara valores absolutos.</span>
        </div>
      )}
      <div className="ef-table-subtools">
        <span>
          <strong>{rows.length}</strong>{" "}
          {rows.length === 1 ? "movimentação" : "movimentações"}
          {isFiltered && (
            <button
              className="ef-link"
              onClick={() =>
                patch({
                  query: "",
                  direction: "all",
                  category: "",
                  min: "",
                  max: "",
                })
              }
            >
              Limpar filtros
            </button>
          )}
        </span>
        <label>
          Agrupar por{" "}
          <select
            aria-label="Agrupar movimentações"
            value={filter.group}
            onChange={(e) => {
              patch({ group: e.target.value as Group });
              setExpanded([]);
            }}
          >
            <option value="none">Sem agrupamento</option>
            <option value="category">Categoria</option>
            <option value="counterparty">Pagador / recebedor</option>
            <option value="account">Conta bancária</option>
            <option value="month">Mês</option>
          </select>
        </label>
      </div>
      {invalidAmount && (
        <p className="ef-alert" role="alert">
          Revise os limites de valor. Use valores como 1.250,00 e mantenha o
          mínimo menor ou igual ao máximo.
        </p>
      )}
      {message && (
        <p className="ef-notice" role="status">
          {message}
          <button
            aria-label="Fechar mensagem da tabela"
            onClick={() => setMessage("")}
          >
            <X size={13} />
          </button>
        </p>
      )}
      {copyFallback && (
        <div className="ef-copy-fallback">
          <label>
            Copie as linhas abaixo
            <textarea
              aria-label="Dados para copiar"
              readOnly
              value={copyFallback}
              onFocus={(e) => e.target.select()}
            />
          </label>
          <button className="ef-button" onClick={() => setCopyFallback("")}>
            Fechar cópia
          </button>
        </div>
      )}
      {selected.length > 0 && (
        <div className="ef-selection">
          <strong>
            {selected.length}{" "}
            {selected.length === 1 ? "selecionada" : "selecionadas"}
          </strong>
          <span>Entradas {money(totals(selected).inflow)}</span>
          <span>Saídas {money(totals(selected).outflow)}</span>
          <span>Variação {money(totals(selected).net)}</span>
          <button className="ef-link" onClick={() => void copy()}>
            <Copy size={13} /> Copiar
          </button>
          {bulkCategory && (
            <select
              aria-label="Aplicar categoria à seleção"
              value=""
              onChange={(e) => {
                bulkCategory(
                  selected.filter((r) => !r.transfer).map((r) => r.id),
                  e.target.value,
                );
                setMessage(
                  "Categoria aplicada à seleção, preservando as transferências conhecidas.",
                );
              }}
            >
              <option value="" disabled>
                Alterar categoria…
              </option>
              {categories.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          )}
          <button
            className="ef-icon-button"
            aria-label="Limpar seleção"
            onClick={() => setSelection([])}
          >
            <X size={15} />
          </button>
        </div>
      )}
      <div
        className="ef-table-scroll"
        tabIndex={0}
        aria-label="Tabela de movimentações; role horizontalmente para ver todas as colunas"
      >
        <table className="ef-movement-table">
          <thead>
            <tr>
              <th className="ef-check">
                <input
                  type="checkbox"
                  aria-label="Selecionar todos os resultados"
                  checked={!!rows.length && selected.length === rows.length}
                  disabled={!rows.length}
                  onChange={() =>
                    setSelection(
                      selected.length === rows.length
                        ? []
                        : rows.map((r) => r.id),
                    )
                  }
                />
              </th>
              {th("Data", "date")}
              {th("Descrição", "description")}
              {has("counterparty") && th("Pagador / recebedor", "counterparty")}
              {has("category") && <th>Categoria</th>}
              {has("account") && <th>Conta</th>}
              <th className="ef-number">
                <button onClick={() => sort("amount")}>
                  Entradas <ChevronDown size={12} />
                </button>
              </th>
              <th className="ef-number">
                <button onClick={() => sort("amount")}>
                  Saídas <ChevronDown size={12} />
                </button>
              </th>
              {has("balance") && (
                <th className="ef-number">Saldo no extrato</th>
              )}
              <th className="ef-row-action">
                <span className="visually-hidden">Origem</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {filter.group === "none"
              ? visible.map(renderRow)
              : groupRows(rows, filter.group, state).map((g) => (
                  <GroupRows
                    key={g.key}
                    label={g.label}
                    count={g.rows.length}
                    sum={g.totals}
                    columns={columns}
                    expanded={expanded.includes(g.key)}
                    toggle={() =>
                      setExpanded((s) =>
                        s.includes(g.key)
                          ? s.filter((k) => k !== g.key)
                          : [...s, g.key],
                      )
                    }
                  >
                    {g.rows.map(renderRow)}
                  </GroupRows>
                ))}
            {!rows.length && (
              <tr>
                <td colSpan={columns} className="ef-empty">
                  <strong>Nenhuma movimentação neste recorte</strong>
                  <p>
                    Ajuste os filtros ou consulte os períodos dos extratos
                    importados.
                  </p>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="ef-table-footer">
        <span>
          Total de {rows.length}{" "}
          {rows.length === 1 ? "movimentação" : "movimentações"}{" "}
          <small>
            {rows.some((r) => r.transfer)
              ? "Resultados filtrados · inclui transferências"
              : "Todos os resultados filtrados"}
          </small>
        </span>
        <span>
          Entradas{" "}
          <strong className="ef-in" data-testid="filtered-inflow">
            {money(sum.inflow)}
          </strong>
        </span>
        <span>
          Saídas{" "}
          <strong data-testid="filtered-outflow">{money(sum.outflow)}</strong>
        </span>
        <span>
          Variação <strong data-testid="filtered-net">{money(sum.net)}</strong>
        </span>
      </div>
      <div className="ef-pagination">
        <span>
          {has("balance")
            ? "Saldo da conta conforme o original; não é a soma das linhas filtradas."
            : "Enter abre o detalhe · ↑ ↓ percorrem as linhas · Espaço seleciona"}
        </span>
        {filter.group === "none" && (
          <div>
            <label>
              Linhas{" "}
              <select
                aria-label="Linhas por página"
                value={filter.pageSize}
                onChange={(e) => patch({ pageSize: Number(e.target.value) })}
              >
                {[25, 50, 100].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            <span>
              {rows.length ? safePage * filter.pageSize + 1 : 0}–
              {Math.min(rows.length, (safePage + 1) * filter.pageSize)} de{" "}
              {rows.length}
            </span>
            <button
              className="ef-icon-button"
              aria-label="Página anterior"
              disabled={!safePage}
              onClick={() => setPage(safePage - 1)}
            >
              <ChevronLeft size={16} />
            </button>
            <button
              className="ef-icon-button"
              aria-label="Próxima página"
              disabled={safePage >= pageCount - 1}
              onClick={() => setPage(safePage + 1)}
            >
              <ChevronRight size={16} />
            </button>
          </div>
        )}
      </div>
    </section>
  );
}
function GroupRows({
  label,
  count,
  sum,
  columns,
  expanded,
  toggle,
  children,
}: {
  label: string;
  count: number;
  sum: ReturnType<typeof totals>;
  columns: number;
  expanded: boolean;
  toggle: () => void;
  children: React.ReactNode;
}) {
  return (
    <>
      <tr className="ef-group-row">
        <td colSpan={columns}>
          <button aria-expanded={expanded} onClick={toggle}>
            <ChevronRight size={14} className={expanded ? "ef-rotated" : ""} />
            <strong>{label}</strong>
            <small>
              {count} {count === 1 ? "movimentação" : "movimentações"}
            </small>
            <span>
              Entradas <b>{money(sum.inflow)}</b>
            </span>
            <span>
              Saídas <b>{money(sum.outflow)}</b>
            </span>
            <span>
              Variação <b>{money(sum.net)}</b>
            </span>
          </button>
        </td>
      </tr>
      {expanded && children}
    </>
  );
}
