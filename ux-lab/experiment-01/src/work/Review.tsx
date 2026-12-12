import { useState } from "react";
import {
  ChevronLeft,
  Check,
  Clock,
  FileText,
  Download,
  Send,
  ChevronRight,
} from "lucide-react";
import {
  companies,
  companyName,
  accountLabel,
  monthLabel,
  statements,
  money,
  numericMoney,
  parseMoney,
  dateLabel,
} from "../finance/model";
import {
  accountOptions,
  difference,
  editDocument,
  isReviewed,
  kindNames,
  pendingReason,
  reviewDocument,
  updateFinancial,
  type WorkState,
  type WorkDocument,
} from "./model";
import { Original } from "./Original";
import { Modal } from "../Modal";
import { exportDocument, originalBlob, download } from "./files";

export function Review({
  state: s,
  change,
  close,
  send,
}: {
  state: WorkState;
  change: (s: WorkState) => void;
  close: () => void;
  send: (ids: string[]) => void;
}) {
  const review = s.review!,
    d = s.docs.find((d) => d.id === review.id)!;
  const source = statements.find((x) => x.id === d.sourceId);
  const delivered = s.deliveries.find((x) => x.docId === d.id);
  const dirty = Boolean(delivered && delivered.version !== d.version);
  const [mobileTab, setMobileTab] = useState("data"),
    [history, setHistory] = useState(false),
    [reason, setReason] = useState(""),
    [updating, setUpdating] = useState(false),
    [error, setError] = useState(""),
    [format, setFormat] = useState(false);
  const initialIndex = d.rows.findIndex((r) => r.id === review.rowId);
  const [page, setPage] = useState(Math.floor(Math.max(0, initialIndex) / 10)),
    [originalPage, setOriginalPage] = useState(
      Math.floor(Math.max(0, initialIndex) / 18) + 1,
    );
  const patch = (p: Parameters<typeof editDocument>[2]) => {
    try {
      change(editDocument(s, d.id, p, review.origin));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const saveRow = (
    id: string,
    field: "amount" | "description",
    value: string,
  ) => {
    const parsed = field === "amount" ? parseMoney(value) : value.trim();
    if (
      (field === "amount" && !Number.isSafeInteger(parsed)) ||
      parsed === ""
    ) {
      setError("Confira o valor ou a descrição antes de continuar.");
      return;
    }
    patch({
      rows: d.rows.map((r) => (r.id === id ? { ...r, [field]: parsed } : r)),
    });
  };
  const confirm = () => {
    try {
      const next = reviewDocument(s, d.id);
      const nextId = review.queue.find(
        (id) =>
          id !== d.id && next.docs.some((x) => x.id === id && !isReviewed(x)),
      );
      change({
        ...next,
        review: nextId ? { ...review, id: nextId, rowId: undefined } : null,
      });
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const exportAs = async (format: "csv" | "xlsx" | "ofx") => {
    try {
      await exportDocument(d, format);
      setFormat(false);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const blocker = pendingReason(d);
  const events = s.history
    .filter((x) => x.docId === d.id)
    .slice()
    .reverse();
  return (
    <div className="w-review">
      <header className="w-review-header">
        <button className="button" onClick={close}>
          <ChevronLeft size={17} />
          {review.origin === "Financeiro"
            ? "Voltar ao Financeiro"
            : "Voltar à fila"}
        </button>
        <div>
          <strong>{d.name}</strong>
          <small>
            {companyName(d.companyId) || "Cliente a identificar"} ·{" "}
            {kindNames[d.kind]}
          </small>
        </div>
        <button className="button" onClick={() => setHistory(true)}>
          <Clock size={16} />
          Histórico
        </button>
        <button className="button" onClick={() => setFormat(true)}>
          <Download size={16} />
          Exportar como
        </button>
      </header>
      <div className="w-mobile-tabs">
        <button
          className={mobileTab === "data" ? "active" : ""}
          onClick={() => setMobileTab("data")}
        >
          Dados
        </button>
        <button
          className={mobileTab === "original" ? "active" : ""}
          onClick={() => setMobileTab("original")}
        >
          Original
        </button>
      </div>
      <div className="w-review-grid">
        <div
          className={`w-review-data ${mobileTab === "data" ? "mobile-active" : ""}`}
        >
          <div className="w-review-intro">
            <span className="eyebrow">CONFERÊNCIA DO DOCUMENTO</span>
            <h1>
              {delivered
                ? "Revisar extrato de origem"
                : "Confira o que precisa de atenção"}
            </h1>
            <p>
              {delivered
                ? "As correções são feitas neste documento. Confirme a atualização para aplicá-las aos movimentos do Financeiro."
                : "O original permanece preservado. Conferir não envia os dados ao Financeiro."}
            </p>
          </div>
          {d.uploaded && (
            <p className="w-notice">
              Arquivo recebido e preservado. Este protótipo não extrai dados de
              arquivos enviados; você pode organizar e conferir o original. Use
              os exemplos para experimentar a extração.
            </p>
          )}
          <div className="w-identification">
            <label>
              Cliente
              <select
                aria-label="Cliente do documento"
                value={d.companyId}
                disabled={Boolean(delivered)}
                onChange={(e) =>
                  patch({ companyId: e.target.value, accountId: "" })
                }
              >
                <option value="">Identificar cliente</option>
                {companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Tipo
              <select
                aria-label="Tipo do documento"
                value={d.kind}
                disabled={Boolean(d.sourceId)}
                onChange={(e) =>
                  patch({ kind: e.target.value as WorkDocument["kind"] })
                }
              >
                {Object.entries(kindNames).map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Período
              <input
                aria-label="Período do documento"
                type="month"
                value={d.month}
                onChange={(e) => patch({ month: e.target.value })}
              />
            </label>
            {d.kind === "statement" && (
              <label>
                Conta bancária
                <select
                  aria-label="Conta do documento"
                  value={d.accountId}
                  disabled={Boolean(delivered) || !d.companyId}
                  onChange={(e) => patch({ accountId: e.target.value })}
                >
                  <option value="">Identificar conta</option>
                  {accountOptions(d.companyId).map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.bank} · {a.number}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
          {source ? (
            <>
              <div className={`w-balance ${difference(d) ? "warning" : ""}`}>
                <div>
                  <small>Saldo inicial no extrato</small>
                  <strong>{money(source.opening)}</strong>
                </div>
                <div>
                  <small>Saldo final no extrato</small>
                  <strong>{money(source.closing)}</strong>
                </div>
                <div>
                  <small>
                    {difference(d)
                      ? "Diferença a conferir"
                      : "Conferência de saldo"}
                  </small>
                  <strong>
                    {difference(d) ? money(difference(d)) : "Sem diferença"}
                  </strong>
                </div>
              </div>
              {Boolean(difference(d)) && (
                <p className="w-notice">
                  Os movimentos não fecham com os saldos do original. Confira os
                  valores antes de confirmar. Nenhum movimento será ajustado
                  automaticamente.
                </p>
              )}
              <div className="w-section-heading">
                <h2>
                  Movimentos do extrato <span>{d.rows.length}</span>
                </h2>
                <small>Alterações salvas neste navegador</small>
              </div>
              <p className="w-scroll-hint">
                Deslize a tabela para ver valores e origem.
              </p>
              <div className="w-grid-scroll">
                <table className="w-edit-grid">
                  <thead>
                    <tr>
                      <th>Data</th>
                      <th>Descrição</th>
                      <th>Valor (R$)</th>
                      <th>Origem</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.rows
                      .slice(page * 10, (page + 1) * 10)
                      .map((r, index) => (
                        <tr
                          key={r.id}
                          className={r.id === review.rowId ? "highlight" : ""}
                        >
                          <td>{dateLabel(r.date)}</td>
                          <td>
                            <input
                              key={`${r.id}-${r.description}`}
                              aria-label={`Descrição do movimento ${page * 10 + index + 1}`}
                              defaultValue={r.description}
                              onBlur={(e) =>
                                saveRow(r.id, "description", e.target.value)
                              }
                            />
                          </td>
                          <td>
                            <input
                              className={r.amount < 0 ? "debit" : "credit"}
                              key={`${r.id}-${r.amount}`}
                              aria-label={`Valor do movimento ${page * 10 + index + 1}`}
                              defaultValue={numericMoney(r.amount)}
                              onBlur={(e) =>
                                saveRow(r.id, "amount", e.target.value)
                              }
                            />
                          </td>
                          <td>
                            <button
                              className="text-button"
                              onClick={() => {
                                setOriginalPage(
                                  Math.floor((page * 10 + index) / 18) + 1,
                                );
                                setMobileTab("original");
                              }}
                            >
                              <FileText size={14} />
                              {Math.floor((page * 10 + index) / 18) + 1}
                            </button>
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
              <div className="w-pagination">
                <span>
                  {page * 10 + 1}–{Math.min((page + 1) * 10, d.rows.length)} de{" "}
                  {d.rows.length} movimentos
                </span>
                <button
                  className="icon-button"
                  aria-label="Movimentos anteriores"
                  disabled={!page}
                  onClick={() => setPage(page - 1)}
                >
                  <ChevronLeft size={18} />
                </button>
                <button
                  className="icon-button"
                  aria-label="Próximos movimentos"
                  disabled={(page + 1) * 10 >= d.rows.length}
                  onClick={() => setPage(page + 1)}
                >
                  <ChevronRight size={18} />
                </button>
              </div>
            </>
          ) : (
            <div className="w-support-fields">
              <h2>Informações do documento</h2>
              <p>
                {d.kind === "other"
                  ? "Organize o documento e registre uma observação para a conferência."
                  : "Esses dados descrevem o documento; não criam uma movimentação bancária."}
              </p>
              <label>
                Participante
                <input
                  aria-label="Participante"
                  defaultValue={d.fields.party}
                  onBlur={(e) =>
                    patch({ fields: { ...d.fields, party: e.target.value } })
                  }
                />
              </label>
              <div className="w-identification">
                <label>
                  Data
                  <input
                    type="date"
                    value={d.fields.date}
                    onChange={(e) =>
                      patch({ fields: { ...d.fields, date: e.target.value } })
                    }
                  />
                </label>
                <label>
                  Referência
                  <input
                    defaultValue={d.fields.number}
                    onBlur={(e) =>
                      patch({ fields: { ...d.fields, number: e.target.value } })
                    }
                  />
                </label>
                <label>
                  Valor informado
                  <input
                    aria-label="Valor do documento"
                    key={`${d.id}-${d.fields.amount}`}
                    defaultValue={
                      d.fields.amount === null
                        ? ""
                        : numericMoney(d.fields.amount)
                    }
                    onBlur={(e) => {
                      if (!e.target.value.trim())
                        patch({ fields: { ...d.fields, amount: null } });
                      else {
                        const amount = parseMoney(e.target.value);
                        if (Number.isSafeInteger(amount))
                          patch({ fields: { ...d.fields, amount } });
                        else setError("Confira o valor informado.");
                      }
                    }}
                  />
                </label>
              </div>
            </div>
          )}
          <label className="w-note">
            Observação da conferência
            <textarea
              defaultValue={d.note}
              onBlur={(e) => patch({ note: e.target.value })}
              placeholder="Registre uma informação útil para este documento."
            />
          </label>
          {delivered && (
            <p className="w-notice subtle">
              {dirty
                ? "Há alterações ainda não aplicadas ao Financeiro. A consulta mantém a última versão confirmada."
                : "Este extrato já está no Financeiro. Seus movimentos mantêm a referência a este documento."}
            </p>
          )}
        </div>
        <div
          className={`w-review-original ${mobileTab === "original" ? "mobile-active" : ""}`}
        >
          <Original doc={d} page={originalPage} />
        </div>
      </div>
      <footer className="w-review-footer">
        <div>
          {error ? (
            <p role="alert" className="w-error">
              {error}
            </p>
          ) : blocker ? (
            <span>{blocker}</span>
          ) : (
            <span>
              <Check size={16} />{" "}
              {isReviewed(d)
                ? "Documento conferido"
                : "Pronto para confirmar a conferência"}
            </span>
          )}
        </div>
        <div className="inline-actions">
          {delivered ? (
            <button
              className="button primary"
              disabled={Boolean(blocker) || !dirty || Boolean(error)}
              onClick={() => setUpdating(true)}
            >
              Confirmar correção no Financeiro
            </button>
          ) : isReviewed(d) ? (
            <>
              <button className="button" onClick={close}>
                Voltar à fila
              </button>
              {d.kind === "statement" && (
                <button className="button primary" onClick={() => send([d.id])}>
                  <Send size={16} />
                  Enviar para…
                </button>
              )}
            </>
          ) : (
            <button
              className="button primary"
              disabled={Boolean(blocker) || Boolean(error)}
              onClick={confirm}
            >
              <Check size={17} />
              Confirmar e próximo
            </button>
          )}
        </div>
      </footer>
      {updating && (
        <Modal
          title="Confirmar correção no Financeiro"
          onClose={() => setUpdating(false)}
        >
          <div className="w-dialog-body">
            <p>
              Os movimentos deste extrato serão atualizados com a versão
              conferida. O arquivo original e o histórico permanecem
              preservados.
            </p>
            <label>
              Motivo da correção
              <textarea
                autoFocus
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="O que foi corrigido e por quê?"
              />
            </label>
            <button
              className="button primary"
              disabled={!reason.trim() || Boolean(blocker)}
              onClick={() => {
                try {
                  change(updateFinancial(s, d.id, reason));
                  setUpdating(false);
                  setReason("");
                } catch (e) {
                  setError((e as Error).message);
                }
              }}
            >
              Confirmar atualização
            </button>
          </div>
        </Modal>
      )}
      {history && (
        <Modal title="Histórico do documento" onClose={() => setHistory(false)}>
          <div className="w-dialog-body">
            <p>
              Original preservado · {events.length} registro
              {events.length === 1 ? "" : "s"} neste experimento.
            </p>
            {events.map((e) => (
              <article className="w-history" key={e.id}>
                <strong>{e.action}</strong>
                <small>
                  {new Date(e.at).toLocaleString("pt-BR")} · {e.origin} · Você
                </small>
                {e.reason && <p>{e.reason}</p>}
                {e.before && e.after && (
                  <>
                    <p>
                      Versão {e.before.version} → {e.after.version}
                    </p>
                    {e.after.rows
                      .filter(
                        (r, i) =>
                          r.description !== e.before!.rows[i]?.description ||
                          r.amount !== e.before!.rows[i]?.amount,
                      )
                      .map((r) => {
                        const old = e.before!.rows.find((x) => x.id === r.id);
                        return (
                          <div key={r.id}>
                            <p>
                              {dateLabel(r.date)} · {old?.description} →{" "}
                              {r.description}
                            </p>
                            {old?.amount !== r.amount && (
                              <p>
                                {money(old?.amount ?? 0)} → {money(r.amount)}
                              </p>
                            )}
                          </div>
                        );
                      })}
                    {[
                      [
                        "Cliente",
                        companyName(e.before.companyId),
                        companyName(e.after.companyId),
                      ],
                      [
                        "Conta",
                        e.before.accountId
                          ? accountLabel(e.before.accountId)
                          : "",
                        e.after.accountId
                          ? accountLabel(e.after.accountId)
                          : "",
                      ],
                      [
                        "Tipo",
                        kindNames[e.before.kind],
                        kindNames[e.after.kind],
                      ],
                      [
                        "Período",
                        e.before.month ? monthLabel(e.before.month) : "",
                        e.after.month ? monthLabel(e.after.month) : "",
                      ],
                      [
                        "Participante",
                        e.before.fields.party,
                        e.after.fields.party,
                      ],
                      [
                        "Data",
                        e.before.fields.date
                          ? dateLabel(e.before.fields.date)
                          : "",
                        e.after.fields.date
                          ? dateLabel(e.after.fields.date)
                          : "",
                      ],
                      [
                        "Referência",
                        e.before.fields.number,
                        e.after.fields.number,
                      ],
                      [
                        "Valor informado",
                        e.before.fields.amount === null
                          ? ""
                          : money(e.before.fields.amount),
                        e.after.fields.amount === null
                          ? ""
                          : money(e.after.fields.amount),
                      ],
                      ["Observação", e.before.note, e.after.note],
                    ]
                      .filter(([, before, after]) => before !== after)
                      .map(([label, before, after]) => (
                        <p key={label}>
                          {label}: {before || "Não informado"} →{" "}
                          {after || "Não informado"}
                        </p>
                      ))}
                  </>
                )}
              </article>
            ))}
            {!events.length && (
              <p>
                Este documento faz parte da base inicial de demonstração. Novas
                conferências, envios e correções aparecerão aqui.
              </p>
            )}
          </div>
        </Modal>
      )}
      {format && (
        <Modal title="Exportar como" onClose={() => setFormat(false)}>
          <div className="w-dialog-body">
            <p>{d.name}</p>
            <button
              className="button"
              onClick={() => download(originalBlob(d), d.name)}
            >
              Baixar original
            </button>
            {isReviewed(d) ? (
              <div className="w-format-buttons">
                {d.sourceId && (
                  <button
                    className="button"
                    onClick={() => void exportAs("ofx")}
                  >
                    OFX
                  </button>
                )}
                <button
                  className="button"
                  onClick={() => void exportAs("xlsx")}
                >
                  Excel
                </button>
                <button className="button" onClick={() => void exportAs("csv")}>
                  CSV
                </button>
              </div>
            ) : (
              <p>
                Confirme a conferência para exportar os dados. O original já
                está disponível.
              </p>
            )}
            <small>Exportar um arquivo não envia dados a outro módulo.</small>
          </div>
        </Modal>
      )}
    </div>
  );
}
