import { useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  FileText,
  RotateCcw,
} from "lucide-react";
import { Modal } from "../Modal";
import { PdfPreview } from "../PdfPreview";
import {
  accountLabel,
  categories,
  categoryLabel,
  companyName,
  dateLabel,
  effectiveRow,
  importStatements,
  money,
  numericMoney,
  parseMoney,
  rawMovements,
  seed,
  statements,
  undoEdit,
  updateMovement,
  type FinanceState,
  type Statement,
} from "./model";
import {
  download,
  originalFile,
  pageOf,
  previewDocument,
  statementOfx,
} from "./files";

export function StatementView({
  source,
  movementId,
}: {
  source: Statement;
  movementId?: string;
}) {
  const row = rawMovements.find((r) => r.id === movementId);
  return (
    <div className="ef-source">
      <div className="ef-source-title">
        <FileText size={18} />
        <div>
          <strong>{source.name}</strong>
          <span>
            {accountLabel(source.accountId)} · {dateLabel(source.from)} a{" "}
            {dateLabel(source.to)}
          </span>
        </div>
        <button
          className="ef-icon-button"
          aria-label="Baixar extrato original"
          title="Baixar extrato original"
          onClick={() => download(originalFile(source), source.name)}
        >
          <Download size={17} />
        </button>
      </div>
      {row && (
        <div className="ef-original-excerpt">
          <span>
            LANÇAMENTO NO ORIGINAL
            {source.format === "PDF"
              ? ` · PÁGINA ${pageOf(source, row.id)}`
              : ""}
          </span>
          <strong>{row.originalDescription}</strong>
          <dl>
            <div>
              <dt>Data</dt>
              <dd>{dateLabel(row.date)}</dd>
            </div>
            <div>
              <dt>Valor</dt>
              <dd>{money(row.originalAmount)}</dd>
            </div>
            <div>
              <dt>Saldo após o movimento</dt>
              <dd>{money(row.balance)}</dd>
            </div>
            <div>
              <dt>Referência</dt>
              <dd>{row.reference}</dd>
            </div>
          </dl>
        </div>
      )}
      {source.format === "PDF" ? (
        <PdfPreview
          key={`${source.id}-${movementId}`}
          doc={previewDocument(source)}
          initialPage={movementId ? pageOf(source, movementId) : 1}
        />
      ) : (
        <details className="ef-ofx-source">
          <summary>Ver conteúdo do arquivo OFX</summary>
          <pre>{statementOfx(source)}</pre>
        </details>
      )}
      <p className="ef-footnote">
        Extrato sintético de demonstração. O arquivo original permanece
        preservado após as edições.
      </p>
    </div>
  );
}
export function MovementDetail({
  state,
  setState,
  id,
  original = false,
  close,
  sequence,
  move,
}: {
  state: FinanceState;
  setState: (s: FinanceState) => void;
  id: string;
  original?: boolean;
  close: () => void;
  sequence: string[];
  move: (id: string) => void;
}) {
  const base = rawMovements.find((r) => r.id === id)!;
  const row = effectiveRow(state, base),
    source = statements.find((s) => s.id === row.sourceId)!;
  const [tab, setTab] = useState(original ? "original" : "information"),
    [editing, setEditing] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [description, setDescription] = useState(row.description),
    [counterparty, setCounterparty] = useState(row.counterparty),
    [category, setCategory] = useState(row.category),
    [amount, setAmount] = useState(numericMoney(row.amount)),
    [note, setNote] = useState(row.note),
    [changeValue, setChangeValue] = useState(false);
  const history = state.history.filter((h) => h.movementId === id);
  const index = sequence.indexOf(id);
  const undo = () => {
    setState(undoEdit(state, id));
    setNotice("Alteração desfeita. Os dados anteriores foram restaurados.");
  };
  return (
    <Modal
      title="Detalhe da movimentação"
      className="ef-dialog ef-detail"
      onClose={close}
    >
      <div className="ef-detail-context">
        <span>
          {companyName(row.companyId)} · {accountLabel(row.accountId)}
        </span>
        <div>
          <button
            className="ef-icon-button"
            aria-label="Movimentação anterior"
            disabled={index <= 0}
            onClick={() => move(sequence[index - 1])}
          >
            <ChevronLeft size={16} />
          </button>
          <span>{index >= 0 ? `${index + 1} de ${sequence.length}` : ""}</span>
          <button
            className="ef-icon-button"
            aria-label="Próxima movimentação"
            disabled={index < 0 || index >= sequence.length - 1}
            onClick={() => move(sequence[index + 1])}
          >
            <ChevronRight size={16} />
          </button>
        </div>
      </div>
      <div className="ef-detail-amount">
        <span>
          {row.transfer
            ? "Transferência entre contas"
            : row.amount > 0
              ? "Entrada bancária"
              : "Saída bancária"}{" "}
          · {dateLabel(row.date)}
        </span>
        <strong className={row.amount > 0 ? "ef-in" : ""}>
          {money(row.amount)}
        </strong>
        <h3>{row.counterparty || "Pagador / recebedor não identificado"}</h3>
        <p>{row.description}</p>
      </div>
      <nav className="ef-detail-tabs" aria-label="Detalhes da movimentação">
        {[
          { id: "information", label: "Informações" },
          { id: "original", label: "Extrato original" },
          {
            id: "history",
            label: `Histórico${history.length ? ` (${history.length})` : ""}`,
          },
        ].map((t) => (
          <button
            key={t.id}
            className={tab === t.id ? "active" : ""}
            onClick={() => {
              setTab(t.id);
              setEditing(false);
            }}
          >
            {t.label}
          </button>
        ))}
      </nav>
      <div className="ef-detail-body">
        {error && (
          <p className="ef-alert" role="alert">
            {error}
          </p>
        )}
        {notice && (
          <p className="ef-notice" role="status">
            {notice}
          </p>
        )}
        {tab === "original" ? (
          <StatementView source={source} movementId={id} />
        ) : tab === "history" ? (
          <div className="ef-history">
            {!history.length ? (
              <p>Nenhuma alteração nesta movimentação.</p>
            ) : (
              <>
                {history.map((h) => (
                  <article key={h.id}>
                    <strong>
                      {h.action}
                      {h.undone ? " · desfeita" : ""}
                    </strong>
                    <time>{new Date(h.at).toLocaleString("pt-BR")}</time>
                    {h.after && (
                      <p>
                        {h.after.counterparty || row.counterparty} ·{" "}
                        {h.after.amount !== undefined
                          ? money(h.after.amount)
                          : money(base.originalAmount)}
                        {h.after.category ? ` · ${h.after.category}` : ""}
                      </p>
                    )}
                  </article>
                ))}
                {history.some(
                  (h) => h.action === "Informações atualizadas" && !h.undone,
                ) && (
                  <button className="ef-button" onClick={undo}>
                    <RotateCcw size={14} /> Desfazer última alteração
                  </button>
                )}
              </>
            )}
          </div>
        ) : (
          <>
            {row.amount !== row.originalAmount && (
              <div className="ef-alert">
                <strong>Valor alterado para consulta</strong>
                <p>
                  O extrato informa {money(row.originalAmount)}. Os totais usam{" "}
                  {money(row.amount)}; o saldo original foi preservado.
                </p>
                <button className="ef-link" onClick={() => setTab("original")}>
                  Comparar com o original
                </button>
              </div>
            )}
            {editing ? (
              <form
                className="ef-edit-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  try {
                    setState(
                      updateMovement(state, id, {
                        description,
                        counterparty,
                        category: row.transfer ? "" : category,
                        note,
                        amount: changeValue ? parseMoney(amount) : row.amount,
                      }),
                    );
                    setEditing(false);
                    setError("");
                    setNotice("Informações salvas. A consulta foi atualizada.");
                  } catch (e) {
                    setError((e as Error).message);
                  }
                }}
              >
                <label>
                  Descrição para consulta
                  <input
                    aria-label="Descrição para consulta"
                    required
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                  />
                </label>
                <label>
                  Pagador / recebedor
                  <input
                    aria-label="Pagador ou recebedor"
                    value={counterparty}
                    onChange={(e) => setCounterparty(e.target.value)}
                    placeholder="Não identificado"
                  />
                </label>
                <label>
                  Categoria financeira
                  <select
                    aria-label="Categoria da movimentação"
                    disabled={row.transfer}
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                  >
                    <option value="">
                      {row.transfer
                        ? "Transferência entre contas"
                        : "Sem categoria"}
                    </option>
                    {categories.map((c) => (
                      <option key={c}>{c}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Observação
                  <textarea
                    aria-label="Observação da movimentação"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    rows={3}
                  />
                </label>
                {!row.transfer && (
                  <details
                    open={changeValue}
                    onToggle={(e) => setChangeValue(e.currentTarget.open)}
                  >
                    <summary>Corrigir valor extraído</summary>
                    <p>
                      Compare com o original antes de alterar. Os saldos
                      informados pelo banco permanecem preservados.
                    </p>
                    <label>
                      Valor em R$ (negativo para saída)
                      <input
                        aria-label="Valor corrigido da movimentação"
                        inputMode="decimal"
                        value={amount}
                        onChange={(e) => setAmount(e.target.value)}
                      />
                    </label>
                  </details>
                )}
                <div className="ef-actions">
                  <button
                    type="button"
                    className="ef-button"
                    onClick={() => {
                      setEditing(false);
                      setError("");
                    }}
                  >
                    Cancelar edição
                  </button>
                  <button className="ef-button ef-primary" type="submit">
                    Salvar alterações
                  </button>
                </div>
              </form>
            ) : (
              <>
                <dl className="ef-detail-fields">
                  <div>
                    <dt>Descrição bancária original</dt>
                    <dd>{row.originalDescription}</dd>
                  </div>
                  <div>
                    <dt>Categoria</dt>
                    <dd>{categoryLabel(row)}</dd>
                  </div>
                  <div>
                    <dt>Pagador / recebedor</dt>
                    <dd>{row.counterparty || "Não identificado no extrato"}</dd>
                  </div>
                  <div>
                    <dt>Referência bancária</dt>
                    <dd>{row.reference}</dd>
                  </div>
                  <div>
                    <dt>Saldo no extrato após o movimento</dt>
                    <dd>{money(row.balance)}</dd>
                  </div>
                  {row.note && (
                    <div>
                      <dt>Observação</dt>
                      <dd>{row.note}</dd>
                    </div>
                  )}
                </dl>
                <button
                  className="ef-button"
                  onClick={() => {
                    setDescription(row.description);
                    setCounterparty(row.counterparty);
                    setCategory(row.category);
                    setAmount(numericMoney(row.amount));
                    setNote(row.note);
                    setEditing(true);
                    setChangeValue(false);
                  }}
                >
                  Editar informações
                </button>
              </>
            )}
            <button
              className="ef-source-link"
              onClick={() => setTab("original")}
            >
              <FileText size={18} />
              <span>
                <strong>{source.name}</strong>
                <small>Ver lançamento no extrato original</small>
              </span>
              <ExternalLink size={15} />
            </button>
            {row.document && (
              <details className="ef-related-document">
                <summary>Documento relacionado</summary>
                <p>{row.document}</p>
                <small>
                  Valor informado no documento sintético:{" "}
                  {money(
                    base.originalAmount < 0
                      ? -base.originalAmount
                      : base.originalAmount,
                  )}
                  .
                </small>
              </details>
            )}
          </>
        )}
      </div>
      <footer className="ef-dialog-footer">
        <span>Dados disponíveis no extrato importado</span>
        <button className="ef-button" onClick={close}>
          Fechar detalhe
        </button>
      </footer>
    </Modal>
  );
}

export function ImportDialog({
  state,
  done,
  close,
  preferred,
}: {
  state: FinanceState;
  done: (s: FinanceState, message: string) => void;
  close: () => void;
  preferred?: string[];
}) {
  const examples = [
    ...seed.missing,
    statements.find(
      (s) => s.accountId === "aurora-1" && s.from === "2026-11-01",
    )!.id,
    statements.find(
      (s) => s.accountId === "forma-1" && s.from === "2026-11-01",
    )!.id,
  ];
  const [selected, setSelected] = useState(
    preferred?.length
      ? preferred
      : seed.missing.filter((id) => !state.imported.includes(id)),
  );
  return (
    <Modal
      title="Importar extratos"
      className="ef-dialog ef-import"
      onClose={close}
    >
      <p className="ef-dialog-intro">
        Exemplos fictícios de PDF e OFX. Empresa, conta e período são
        identificados pelos dados de cada extrato.
      </p>
      <div className="ef-import-list">
        {examples.map((id) => {
          const f = statements.find((s) => s.id === id)!;
          return (
            <label key={id}>
              <input
                type="checkbox"
                aria-label={`Importar ${f.name}`}
                checked={selected.includes(id)}
                onChange={() =>
                  setSelected((s) =>
                    s.includes(id) ? s.filter((v) => v !== id) : [...s, id],
                  )
                }
              />
              <span className="ef-file-format">{f.format}</span>
              <span>
                <strong>
                  {companyName(f.companyId)} · {accountLabel(f.accountId)}
                </strong>
                <small>
                  {dateLabel(f.from)} a {dateLabel(f.to)} ·{" "}
                  {rawMovements.filter((r) => r.sourceId === id).length}{" "}
                  movimentações
                </small>
                <small>{f.name}</small>
              </span>
              {state.imported.includes(id) && (
                <span className="ef-import-known">Já importado</span>
              )}
            </label>
          );
        })}
      </div>
      <p className="ef-footnote">
        A importação disponibiliza os dados para consulta imediatamente.
        Arquivos repetidos não criam novas movimentações.
      </p>
      <footer className="ef-dialog-footer">
        <button className="ef-button" onClick={close}>
          Cancelar
        </button>
        <button
          className="ef-button ef-primary"
          disabled={!selected.length}
          onClick={() => {
            const result = importStatements(state, selected);
            const parts = [];
            if (result.added.length)
              parts.push(
                `${result.added.length} ${result.added.length === 1 ? "extrato importado" : "extratos importados"} · ${result.count} movimentações adicionadas`,
              );
            if (result.duplicates.length)
              parts.push(
                `${result.duplicates.length} ${result.duplicates.length === 1 ? "arquivo já estava disponível" : "arquivos já estavam disponíveis"}, sem duplicar movimentações`,
              );
            done(result.state, parts.join(". ") + ".");
          }}
        >
          Importar {selected.length}{" "}
          {selected.length === 1 ? "extrato" : "extratos"}
        </button>
      </footer>
    </Modal>
  );
}
