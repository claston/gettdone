import { useState } from "react";
import { Columns3, Copy, Download, FileText } from "lucide-react";
import { saveBlob, type FinancialReport } from "./api";
import {
  amount,
  dateLabel,
  totals,
  type FinancialMovement,
} from "./financial-data";
import { decimalCents } from "@/data/financial-center-service";
import { movementCsv } from "./movement-export";
import { Modal } from "./modal";
export function Movements({
  data,
  open,
}: {
  data: FinancialReport;
  open(row: FinancialMovement, original?: boolean): void;
}) {
  const [selected, setSelected] = useState<string[]>([]),
    [columns, setColumns] = useState(false),
    [showAccount, setShowAccount] = useState(true),
    [showSource, setShowSource] = useState(true),
    [exporting, setExporting] = useState(false),
    [copyText, setCopyText] = useState<string | null>(null);
  const rows = data.movements;
  const chosen = rows.filter((r) => selected.includes(r.id));
  const output = chosen.length ? chosen : rows;
  return (
    <>
      <div className="ef-table-actions">
        <span>
          {data.total}{" "}
          {data.total === 1 ? "movimento encontrado" : "movimentos encontrados"}
          {chosen.length ? ` · ${chosen.length} selecionados` : ""}
        </span>
        <div className="inline-actions">
          <button className="ef-button" onClick={() => setColumns(true)}>
            <Columns3 size={15} />
            Colunas
          </button>
          <button
            className="ef-button"
            disabled={!rows.length}
            onClick={async () => {
              const text = output
                .map((r) =>
                  [
                    r.date,
                    r.description,
                    r.amount,
                    r.currency,
                    r.source.filename,
                  ].join("\t"),
                )
                .join("\n");
              try {
                await navigator.clipboard.writeText(text);
                setCopyText("");
              } catch {
                setCopyText(text);
              }
            }}
          >
            <Copy size={15} />
            Copiar
          </button>
          <button
            className="ef-button"
            disabled={!rows.length}
            onClick={() => setExporting(true)}
          >
            <Download size={15} />
            Exportar
          </button>
        </div>
      </div>
      <div
        className="ef-table-scroll"
        tabIndex={0}
        aria-label="Movimentações; role para consultar todas as colunas"
      >
        <table className="ef-movement-table">
          <thead>
            <tr>
              <th className="ef-check">
                <input
                  type="checkbox"
                  aria-label="Selecionar movimentos desta página"
                  checked={rows.length > 0 && chosen.length === rows.length}
                  onChange={(e) =>
                    setSelected(e.target.checked ? rows.map((r) => r.id) : [])
                  }
                />
              </th>
              <th>Data</th>
              <th>Descrição</th>
              {showAccount && <th>Conta</th>}
              <th className="ef-number">Entradas</th>
              <th className="ef-number">Saídas</th>
              {showSource && <th>Documento de origem</th>}
              <th className="ef-row-action">
                <span className="e3-sr-only">Detalhes</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td className="ef-check">
                  <input
                    type="checkbox"
                    aria-label={`Selecionar movimento ${row.description}`}
                    checked={selected.includes(row.id)}
                    onChange={(e) =>
                      setSelected((old) =>
                        e.target.checked
                          ? [...old, row.id]
                          : old.filter((id) => id !== row.id),
                      )
                    }
                  />
                </td>
                <td>{dateLabel(row.date)}</td>
                <td>
                  <button className="ef-description" onClick={() => open(row)}>
                    {row.description}
                  </button>
                  {row.pending && (
                    <small className="ef-pending">Conferir</small>
                  )}
                </td>
                {showAccount && (
                  <td>
                    {data.accounts.find((a) => a.id === row.account_id)
                      ?.label || "Conta a confirmar"}
                  </td>
                )}
                {["in", "out"].map((direction) => {
                  const cents = decimalCents(row.amount);
                  const included = direction === "in" ? cents > 0n : cents < 0n;
                  return (
                    <td className="ef-number" key={direction}>
                      {included ? (
                        <button
                          className={`ef-amount-link ${direction === "in" ? "ef-in" : ""}`}
                          onClick={() => open(row)}
                        >
                          {amount(cents < 0n ? -cents : cents, row.currency)}
                        </button>
                      ) : (
                        "—"
                      )}
                    </td>
                  );
                })}
                {showSource && (
                  <td>
                    <button
                      className="text-button"
                      onClick={() => open(row, true)}
                    >
                      <FileText size={14} />
                      {row.source.filename}
                      {row.source.page ? ` · p. ${row.source.page}` : ""}
                    </button>
                  </td>
                )}
                <td className="ef-row-action">
                  <button
                    className="icon-button"
                    aria-label={`Detalhar ${row.description}`}
                    onClick={() => open(row)}
                  >
                    <FileText size={16} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {[...new Set(data.reports.map((r) => r.currency))].map((currency) => {
        const t = totals(data.reports, currency);
        return (
          <div className="ef-table-footer" key={currency}>
            <span>
              Total de {t.count} movimentos · {currency}
              <small>Resultados filtrados · inclui transferências</small>
            </span>
            <span>
              Entradas<strong>{amount(t.inflows, currency)}</strong>
            </span>
            <span>
              Saídas<strong>{amount(t.outflows, currency)}</strong>
            </span>
            <span>
              Variação<strong>{amount(t.net, currency)}</strong>
            </span>
          </div>
        );
      })}
      {columns && (
        <Modal title="Colunas da tabela" close={() => setColumns(false)}>
          <label className="e3-check">
            <input
              type="checkbox"
              checked={showAccount}
              onChange={(e) => setShowAccount(e.target.checked)}
            />
            Conta bancária
          </label>
          <label className="e3-check">
            <input
              type="checkbox"
              checked={showSource}
              onChange={(e) => setShowSource(e.target.checked)}
            />
            Documento de origem
          </label>
        </Modal>
      )}
      {exporting && (
        <Modal title="Exportar movimentações" close={() => setExporting(false)}>
          <p>
            {chosen.length
              ? `${chosen.length} movimentos selecionados`
              : `${rows.length} movimentos desta página`}
            . O arquivo inclui as datas, descrições, valores, contas e
            documentos de origem apresentados.
          </p>
          <button
            className="button primary"
            onClick={() => {
              saveBlob(
                new Blob([movementCsv(output, data.accounts)], {
                  type: "text/csv;charset=utf-8",
                }),
                "movimentacoes.csv",
              );
              setExporting(false);
            }}
          >
            <Download size={16} />
            Baixar CSV
          </button>
        </Modal>
      )}
      {copyText !== null && (
        <Modal
          title={copyText ? "Copiar movimentações" : "Movimentações copiadas"}
          close={() => setCopyText(null)}
        >
          {copyText ? (
            <>
              <p>Selecione o texto para copiar.</p>
              <textarea
                aria-label="Texto para copiar"
                readOnly
                value={copyText}
                onFocus={(e) => e.target.select()}
              />
            </>
          ) : (
            <p>{output.length} movimentos copiados.</p>
          )}
        </Modal>
      )}
    </>
  );
}
