import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Check,
  ChevronLeft,
  ChevronRight,
  FileText,
  X,
} from "lucide-react";
import {
  clients,
  months,
  kindNames,
  clientName,
  monthName,
  money,
  discrepancy,
  canConfirm,
  pendingReason,
  type Document,
  type Kind,
  type Variant,
} from "./data";
import { PdfPreview } from "./PdfPreview";
import { Modal } from "./Modal";

type Props = {
  doc: Document;
  docs: Document[];
  queue: string[];
  variant: Variant;
  update: (doc: Document) => void;
  open: (id: string) => void;
  close: () => void;
  confirm: () => void;
  notice: string;
  saved: boolean;
};
export function Review(props: Props) {
  const {
    doc,
    docs,
    queue,
    variant,
    update,
    open,
    close,
    confirm,
    notice,
    saved,
  } = props;
  const [mobileTab, setMobileTab] = useState("data");
  const [mobile, setMobile] = useState(
    () => matchMedia("(max-width: 650px)").matches,
  );
  const titleRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const media = matchMedia("(max-width: 650px)");
    const change = () => setMobile(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  useEffect(() => {
    if (variant !== "b" || mobile) return;
    const previous = document.activeElement as HTMLElement | null;
    titleRef.current?.focus({ preventScroll: true });
    return () => {
      if (previous?.isConnected) previous.focus({ preventScroll: true });
    };
  }, [variant, mobile]);
  const diff = discrepancy(doc);
  const invalidAmount = doc.transactions.some(
    (tx) => !Number.isFinite(tx.amount),
  );
  const index = queue.indexOf(doc.id);
  const change = (patch: Partial<Document>) =>
    update({ ...doc, ...patch, reviewed: false, exported: false });
  const title =
    variant === "a"
      ? "Uma pendência de cada vez"
      : variant === "b"
        ? "Prévia do documento"
        : `Conferência de ${doc.month ? monthName(doc.month).split(" de ")[0] : "documentos"}`;
  const content = (
    <>
      <div className="review-top">
        <div>
          <span className="eyebrow">
            {variant === "a"
              ? "Sua fila de trabalho"
              : variant === "b"
                ? "Documentos"
                : clientName(doc.clientId)}
          </span>
          <h2 ref={titleRef} tabIndex={-1}>
            {title}
          </h2>
        </div>
        <div className="inline-actions">
          <span className="secondary">
            {index + 1} de {queue.length}
          </span>
          <button
            className="icon-button"
            aria-label="Documento anterior"
            disabled={index <= 0}
            onClick={() => open(queue[index - 1])}
          >
            <ChevronLeft size={19} />
          </button>
          <button
            className="icon-button"
            aria-label="Próximo documento"
            disabled={index >= queue.length - 1}
            onClick={() => open(queue[index + 1])}
          >
            <ChevronRight size={19} />
          </button>
          <button
            className="icon-button"
            aria-label="Fechar revisão"
            onClick={close}
          >
            <X size={20} />
          </button>
        </div>
      </div>
      {variant === "c" && (
        <div className="review-steps">
          <span className="done">
            <Check size={15} /> Documentos recebidos
          </span>
          <span className="active">2. Conferir documentos</span>
          <span>3. Preparar pasta</span>
        </div>
      )}
      <div className="review-body">
        {variant === "a" && (
          <nav className="review-queue" aria-label="Documentos da fila">
            <div className="queue-label">Nesta sequência</div>
            {queue
              .map((id) => docs.find((d) => d.id === id))
              .filter((d): d is Document => !!d)
              .map((d) => (
                <button
                  key={d.id}
                  className={d.id === doc.id ? "active" : ""}
                  onClick={() => open(d.id)}
                >
                  <span>
                    {d.reviewed ? <Check size={17} /> : <FileText size={17} />}
                  </span>
                  <span>
                    <strong>{clientName(d.clientId)}</strong>
                    <small>
                      {pendingReason(d)} · {monthName(d.month, true)}
                    </small>
                  </span>
                </button>
              ))}
          </nav>
        )}
        <div className="review-work">
          <div className="review-filename">
            <FileText size={16} />
            <span>{doc.name}</span>
            <span className="autosave">
              {saved ? (
                <>
                  <Check size={13} /> Salvo neste navegador
                </>
              ) : (
                "Não foi possível salvar"
              )}
            </span>
          </div>
          <div
            className="mobile-review-tabs"
            role="tablist"
            aria-label="Visualização da conferência"
          >
            <button
              role="tab"
              aria-selected={mobileTab === "data"}
              onClick={() => setMobileTab("data")}
            >
              Dados do documento
            </button>
            <button
              role="tab"
              aria-selected={mobileTab === "original"}
              onClick={() => setMobileTab("original")}
            >
              PDF original
            </button>
          </div>
          <div className={`review-columns mobile-show-${mobileTab}`}>
            <PdfPreview key={doc.id} doc={doc} />
            <div className="review-fields">
              <div className="section-title">
                <h3>Confira os dados</h3>
                {doc.reviewed && (
                  <span className="badge green">
                    <Check size={13} /> Conferido
                  </span>
                )}
              </div>
              <div className="identity-fields">
                <label>
                  Cliente
                  <select
                    aria-label="Cliente do documento"
                    value={doc.clientId}
                    onChange={(e) => change({ clientId: e.target.value })}
                  >
                    <option value="">Identificar cliente</option>
                    {clients.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Mês de referência
                  <select
                    aria-label="Mês do documento"
                    value={doc.month}
                    onChange={(e) => change({ month: e.target.value })}
                  >
                    <option value="">Identificar mês</option>
                    {months.map((m) => (
                      <option key={m} value={m}>
                        {monthName(m)}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="full-width">
                  Tipo de documento
                  <select
                    aria-label="Tipo do documento"
                    value={doc.kind}
                    onChange={(e) => change({ kind: e.target.value as Kind })}
                  >
                    <option value="">Identificar tipo</option>
                    {(["statement", "receipt", "invoice"] as Kind[]).map(
                      (k) => (
                        <option key={k} value={k}>
                          {kindNames[k]}
                        </option>
                      ),
                    )}
                  </select>
                </label>
              </div>
              {doc.uploaded && (
                <p className="notice neutral">
                  Neste experimento, PDFs enviados podem ser identificados e
                  visualizados. Use os exemplos para experimentar a extração
                  simulada de lançamentos.
                </p>
              )}
              {doc.kind === "statement" ? (
                <>
                  <div className="account-line">
                    <span>{doc.bank || "Conta não identificada"}</span>
                    <strong>
                      {doc.account
                        ? `Conta ${doc.account}`
                        : "Sem lançamentos extraídos"}
                    </strong>
                  </div>
                  {!!diff && (
                    <div className="notice warning" role="alert">
                      <AlertCircle size={18} />
                      <div>
                        <strong>Diferença de {money(Math.abs(diff))}</strong>
                        <p>
                          O saldo final não corresponde aos lançamentos. Compare
                          os valores com o original antes de confirmar.
                        </p>
                      </div>
                    </div>
                  )}
                  {doc.transactions.length > 0 && (
                    <>
                      <div className="section-title">
                        <h3>Lançamentos</h3>
                        <span className="secondary">
                          {doc.transactions.length} · página 1
                        </span>
                      </div>
                      <p className="field-help">
                        Edite os campos. Use valores negativos para saídas.
                      </p>
                      <div className="transactions">
                        {doc.transactions.map((tx, i) => (
                          <div className="transaction" key={tx.id}>
                            <input
                              type="date"
                              aria-label={`Data do lançamento ${i + 1}`}
                              value={tx.date}
                              onChange={(e) =>
                                change({
                                  transactions: doc.transactions.map((t) =>
                                    t.id === tx.id
                                      ? { ...t, date: e.target.value }
                                      : t,
                                  ),
                                })
                              }
                            />
                            <input
                              aria-label={`Descrição do lançamento ${i + 1}`}
                              value={tx.description}
                              onChange={(e) =>
                                change({
                                  transactions: doc.transactions.map((t) =>
                                    t.id === tx.id
                                      ? { ...t, description: e.target.value }
                                      : t,
                                  ),
                                })
                              }
                            />
                            <input
                              className={
                                tx.amount < 0 ? "amount debit" : "amount"
                              }
                              aria-label={`Valor do lançamento ${i + 1}`}
                              inputMode="decimal"
                              value={
                                tx.amountText ?? (tx.amount / 100).toFixed(2)
                              }
                              onChange={(e) => {
                                const raw = e.target.value;
                                const parsed = raw.trim()
                                  ? Number(raw.replace(",", "."))
                                  : NaN;
                                change({
                                  transactions: doc.transactions.map((t) =>
                                    t.id === tx.id
                                      ? {
                                          ...t,
                                          amountText: raw,
                                          amount: Number.isFinite(parsed)
                                            ? Math.round(parsed * 100)
                                            : NaN,
                                        }
                                      : t,
                                  ),
                                });
                              }}
                            />
                          </div>
                        ))}
                      </div>
                      {invalidAmount && (
                        <p className="error-text" role="alert">
                          Informe um valor numérico em cada lançamento.
                        </p>
                      )}
                      <div className="balance-line">
                        <span>Saldo inicial no original</span>
                        <span>{money(doc.opening)}</span>
                      </div>
                      <div className="balance-line">
                        <span>Saldo final no original</span>
                        <strong>{money(doc.closing)}</strong>
                      </div>
                    </>
                  )}
                </>
              ) : (
                doc.kind && (
                  <div className="document-details">
                    <span>Favorecido / fornecedor</span>
                    <strong>
                      {doc.uploaded
                        ? "Consulte o documento original"
                        : doc.supplier}
                    </strong>
                    {!doc.uploaded && (
                      <>
                        <span>Valor no documento</span>
                        <strong className="document-total">
                          {money(doc.total)}
                        </strong>
                      </>
                    )}
                  </div>
                )
              )}
              <label className="note-field">
                Anotação para retomar depois{" "}
                <span className="secondary">opcional</span>
                <textarea
                  placeholder="Ex.: confirmar o cliente com quem enviou o documento"
                  value={doc.note}
                  onChange={(e) => update({ ...doc, note: e.target.value })}
                />
              </label>
            </div>
          </div>
        </div>
      </div>
      {notice && (
        <div className="review-notice" role="status">
          <Check size={15} />
          {notice}
        </div>
      )}
      <div className="review-footer">
        <div>
          <strong>
            {doc.reviewed ? "Documento conferido" : "Conferência documental"}
          </strong>
          <span>
            {!canConfirm(doc)
              ? "Complete os dados e resolva as diferenças para confirmar."
              : "Confirme após comparar os dados com o original."}
          </span>
        </div>
        <div className="inline-actions">
          <button className="button secondary-button" onClick={close}>
            Continuar depois
          </button>
          <button
            className="button primary"
            disabled={!canConfirm(doc) || invalidAmount}
            onClick={confirm}
          >
            <Check size={17} /> Confirmar e próximo
          </button>
        </div>
      </div>
    </>
  );
  if (variant === "b" && !mobile)
    return (
      <aside className="review-panel" aria-label="Prévia e conferência">
        {content}
      </aside>
    );
  return (
    <Modal
      title={title}
      onClose={close}
      className={`review-modal variant-${variant}`}
    >
      {content}
    </Modal>
  );
}
