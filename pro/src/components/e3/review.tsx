"use client";
import { useEffect, useState } from "react";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  FileText,
  RefreshCw,
  Send,
} from "lucide-react";
import { centralService, importBlockers } from "@/data/central-service";
import { type OrganizationCatalog } from "@/data/organization-service";
import { decimalCents, financialMoney } from "@/data/financial-center-service";
import { request, download, type Document } from "./api";
import { Modal } from "./modal";
import { Original } from "./original";
import { Registration } from "./registration";
import { PrivacySettings } from "./privacy-settings";
export function Review({
  id,
  catalog,
  close,
  sent,
  onCatalog,
  onDirtyChange,
  origin = "documents",
  complete,
  focusMovement,
}: {
  id: string;
  catalog: OrganizationCatalog;
  close(): void;
  sent(id: string): void;
  onCatalog(): void | Promise<void>;
  onDirtyChange?(dirty: boolean): void;
  origin?: string;
  complete?(): Promise<void>;
  focusMovement?: string;
}) {
  const [doc, setDoc] = useState<Document | null>(null),
    [rows, setRows] = useState<Document["movements"]>([]),
    [client, setClient] = useState(""),
    [mapping, setMapping] = useState<Record<string, string>>({}),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [reason, setReason] = useState(""),
    [confirm, setConfirm] = useState(false),
    [history, setHistory] = useState(false),
    [format, setFormat] = useState(false),
    [registration, setRegistration] = useState<"client" | "account" | null>(
      null,
    ),
    [discardReload, setDiscardReload] = useState(false),
    [originalPage, setOriginalPage] = useState(1),
    [page, setPage] = useState(0),
    [mobileOriginal, setMobileOriginal] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    request<Document>(
      `/api/pro/document-work/${encodeURIComponent(id)}`,
      undefined,
      abort.signal,
    )
      .then((d) => {
        setDoc(d);
        setRows(d.movements);
        const index = d.movements.findIndex((m) => m.id === focusMovement);
        setPage(Math.floor(Math.max(0, index) / 10));
        setOriginalPage(
          d.movements[Math.max(0, index)]?.source.source_page ?? 1,
        );
        setClient(d.client_id ?? "");
        setMapping(
          Object.fromEntries(
            d.movements.map((r) => [r.id, r.account_id ?? ""]),
          ),
        );
        setError("");
      })
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message);
      });
    return () => abort.abort();
  }, [id, focusMovement]);
  const accepted =
    doc?.state === "accepted" || doc?.state === "legacy_accepted";
  const dirty =
    !!doc &&
    rows.some(
      (r, i) =>
        r.date !== doc.movements[i].date ||
        r.amount !== doc.movements[i].amount ||
        r.description !== doc.movements[i].description,
    );
  const identityDirty =
    !!doc &&
    (client !== (doc.client_id ?? "") ||
      doc.movements.some(
        (r) => (mapping[r.id] ?? "") !== (r.account_id ?? ""),
      ));
  useEffect(() => {
    onDirtyChange?.(dirty || identityDirty);
    const leaving = (event: BeforeUnloadEvent) => {
      if (dirty || identityDirty) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", leaving);
    return () => {
      window.removeEventListener("beforeunload", leaving);
      onDirtyChange?.(false);
    };
  }, [dirty, identityDirty, onDirtyChange]);
  async function run(
    action: () => Promise<unknown>,
    reload = true,
    after?: () => Promise<void>,
  ) {
    setBusy(true);
    setError("");
    try {
      await action();
      if (reload) {
        // Keep inputs locked until the committed version has been read back.
        // Otherwise a late refresh can replace a new user edit with old rows.
        const committed = await request<Document>(
          `/api/pro/document-work/${encodeURIComponent(id)}`,
        );
        setDoc(committed);
        setRows(committed.movements);
        setClient(committed.client_id ?? "");
        setMapping(
          Object.fromEntries(
            committed.movements.map((r) => [r.id, r.account_id ?? ""]),
          ),
        );
      }
      await after?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Não foi possível salvar.");
    } finally {
      setBusy(false);
    }
  }
  async function save(reviewed = false) {
    if (!doc) return;
    const edits = reviewed
      ? []
      : rows
          .filter(
            (r, i) =>
              r.date !== doc.movements[i].date ||
              r.amount !== doc.movements[i].amount ||
              r.description !== doc.movements[i].description,
          )
          .map((r) => {
            if (!/^-?\d+(\.\d{1,2})?$/.test(r.amount))
              throw new Error("Informe um valor com até duas casas decimais.");
            const amount = Number(r.amount);
            return {
              movement_id: r.id,
              action: "update",
              date: r.date,
              description: r.description,
              credit: amount >= 0 ? amount : 0,
              debit: amount < 0 ? -amount : 0,
            };
          });
    await request(`/api/pro/document-work/${id}`, {
      expected_version: doc.version,
      operation_id: crypto.randomUUID(),
      editing_context: accepted ? "financial" : "preparation",
      reason,
      edits,
      reviewed,
    });
    setConfirm(false);
  }
  const groups = new Map<string, Document["movements"]>();
  for (const row of doc?.movements ?? []) {
    const source = row.source.statement_account;
    const key = source
      ? `${source.bank_code ? `Banco ${source.bank_code} · ` : ""}Agência ${source.bank_branch || "não informada"} · Conta ${source.account_number || "não informada"}`
      : "Conta não identificada no arquivo";
    groups.set(key, [...(groups.get(key) ?? []), row]);
  }
  if (!doc)
    return (
      <div className="w-review">
        <header className="w-review-header">
          <button className="button" onClick={close}>
            <ChevronLeft size={17} />
            Voltar à consulta
          </button>
        </header>
        <p className="w-dialog-body" role={error ? "alert" : "status"}>
          {error || "Carregando documento…"}
        </p>
      </div>
    );
  const balance = (value: string | null) =>
    value == null
      ? "Não identificado"
      : financialMoney(decimalCents(value), doc.currency || "BRL");
  const blocked =
    busy ||
    dirty ||
    identityDirty ||
    !doc.client_id ||
    doc.movements.some((r) => !r.account_id);
  const back = origin === "finance" ? "Voltar ao Financeiro" : "Voltar à fila";
  return (
    <div className="w-review">
      <header className="w-review-header">
        <button className="button" disabled={busy} onClick={close}>
          <ChevronLeft size={17} />
          {back}
        </button>
        <div>
          <strong>{doc.filename}</strong>
          <small>{doc.client_name || "Cliente a identificar"} · Extrato</small>
        </div>
        <button
          className="button"
          disabled={busy}
          onClick={() => {
            if (dirty || identityDirty) setDiscardReload(true);
            else void run(() => Promise.resolve());
          }}
          aria-label="Atualizar consulta"
        >
          <RefreshCw size={16} />
          <span className="e3-wide-label">Atualizar</span>
        </button>
        <button className="button" onClick={() => setHistory(true)}>
          <Clock size={16} />
          Histórico
        </button>
        <button
          className="button"
          disabled={busy || dirty || identityDirty}
          onClick={() => setFormat(true)}
        >
          <Download size={16} />
          Exportar como
        </button>
      </header>
      <div className="w-mobile-tabs">
        <button
          className={!mobileOriginal ? "active" : ""}
          onClick={() => setMobileOriginal(false)}
        >
          Dados
        </button>
        <button
          className={mobileOriginal ? "active" : ""}
          onClick={() => setMobileOriginal(true)}
        >
          Original
        </button>
      </div>
      <div className="w-review-grid">
        <section
          className={`w-review-data ${!mobileOriginal ? "mobile-active" : ""}`}
          aria-label="Dados do documento"
        >
          <div className="w-review-intro">
            <span className="eyebrow">CONFERÊNCIA DO DOCUMENTO</span>
            <h1>
              {accepted
                ? "Revisar extrato de origem"
                : "Confira o que precisa de atenção"}
            </h1>
            <p>
              {accepted
                ? "As correções são feitas neste documento. Confirme a atualização para aplicá-las aos movimentos do Financeiro."
                : "O original permanece preservado. Conferir não envia os dados ao Financeiro."}
            </p>
          </div>
          <div className="w-identification">
            <label>
              Cliente
              <select
                aria-label="Cliente"
                value={client}
                disabled={busy || accepted || dirty}
                onChange={(e) => {
                  setClient(e.target.value);
                  setMapping({});
                }}
              >
                <option value="">Identificar cliente</option>
                {catalog.clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Tipo
              <span className="e3-read-field">Documento financeiro</span>
            </label>
            <label>
              Período dos movimentos
              <span className="e3-read-field">
                {doc.movement_period?.start?.split("-").reverse().join("/") ||
                  "A confirmar"}
                {doc.movement_period?.end
                  ? ` a ${doc.movement_period.end.split("-").reverse().join("/")}`
                  : ""}
              </span>
            </label>
            {[...groups].map(([key, members]) => (
              <label key={key}>
                {key}
                <select
                  aria-label={key}
                  disabled={busy || accepted || dirty || !client}
                  value={
                    members.every(
                      (r) => mapping[r.id] === mapping[members[0].id],
                    )
                      ? (mapping[members[0].id] ?? "")
                      : ""
                  }
                  onChange={(e) =>
                    setMapping((old) => ({
                      ...old,
                      ...Object.fromEntries(
                        members.map((r) => [r.id, e.target.value]),
                      ),
                    }))
                  }
                >
                  <option value="">Identificar conta</option>
                  {catalog.accounts
                    .filter((a) => a.client_id === client)
                    .map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name} · {a.account_number}
                      </option>
                    ))}
                </select>
              </label>
            ))}
          </div>
          {!accepted && (
            <div className="inline-actions e3-identification-actions">
              <button
                className="text-button"
                disabled={busy || dirty}
                onClick={() => setRegistration("client")}
              >
                Cadastrar cliente
              </button>
              <button
                className="text-button"
                disabled={busy || dirty || !client}
                onClick={() => setRegistration("account")}
              >
                Cadastrar conta
              </button>
              <button
                className="button"
                disabled={
                  busy ||
                  dirty ||
                  !client ||
                  !rows.length ||
                  rows.some((r) => !mapping[r.id])
                }
                onClick={() =>
                  void run(() =>
                    centralService.identify(id, {
                      client_id: client,
                      accounts: mapping,
                      expected_version: doc.version,
                      expected_context_version: doc.context_version ?? 0,
                      operation_id: crypto.randomUUID(),
                    }),
                  )
                }
              >
                Salvar identificação
              </button>
            </div>
          )}
          {identityDirty && (
            <p className="w-notice">
              Salve a identificação para continuar a conferência.
            </p>
          )}
          {doc.blockers
            .filter(
              (b) =>
                b !== "already_accepted" &&
                !(b === "review_required" && !identityDirty),
            )
            .map((b) => (
              <p className="w-notice" key={b}>
                {importBlockers[b] ??
                  "Confira os dados extraídos antes de continuar."}
              </p>
            ))}
          {doc.warnings.length > 0 && (
            <p className="w-notice">
              A extração indicou pontos para revisão. Compare datas, valores e
              contas com o original antes de confirmar.
            </p>
          )}
          <div className="w-balance warning">
            <div>
              <small>Saldo inicial no extrato</small>
              <strong>{balance(doc.opening_balance)}</strong>
            </div>
            <div>
              <small>Saldo final no extrato</small>
              <strong>{balance(doc.closing_balance)}</strong>
            </div>
            <div>
              <small>Conferência de saldo</small>
              <strong>Não confirmada</strong>
            </div>
          </div>
          <div className="w-section-heading">
            <h2>
              Movimentos do extrato <span>{rows.length}</span>
            </h2>
            <small>
              {dirty ? "Alterações ainda não salvas" : "Versão salva"}
            </small>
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
                  <th>Valor ({doc.currency || "BRL"})</th>
                  <th>Origem</th>
                </tr>
              </thead>
              <tbody>
                {rows.slice(page * 10, (page + 1) * 10).map((r, index) => {
                  const i = page * 10 + index;
                  const change = (
                    field: "date" | "description" | "amount",
                    value: string,
                  ) =>
                    setRows((old) =>
                      old.map((x) =>
                        x.id === r.id ? { ...x, [field]: value } : x,
                      ),
                    );
                  return (
                    <tr
                      key={r.id}
                      className={r.id === focusMovement ? "highlight" : ""}
                    >
                      <td>
                        <input
                          aria-label={`Data ${i + 1}`}
                          type="date"
                          value={r.date}
                          disabled={busy || identityDirty}
                          onChange={(e) => change("date", e.target.value)}
                        />
                      </td>
                      <td>
                        <input
                          aria-label={`Descrição ${i + 1}`}
                          value={r.description ?? ""}
                          disabled={busy || identityDirty}
                          onChange={(e) =>
                            change("description", e.target.value)
                          }
                        />
                      </td>
                      <td>
                        <input
                          className={
                            r.amount.startsWith("-") ? "debit" : "credit"
                          }
                          aria-label={`Valor ${i + 1}`}
                          inputMode="decimal"
                          value={r.amount.replace(".", ",")}
                          disabled={busy || identityDirty}
                          onChange={(e) =>
                            change("amount", e.target.value.replace(",", "."))
                          }
                        />
                      </td>
                      <td>
                        <button
                          className="text-button"
                          aria-label={`Ver origem do movimento ${i + 1}`}
                          onClick={() => {
                            setOriginalPage(r.source.source_page ?? 1);
                            setMobileOriginal(true);
                          }}
                        >
                          <FileText size={14} />
                          {r.source.source_page ?? "Original"}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="w-pagination">
            <span>
              {rows.length ? page * 10 + 1 : 0}–
              {Math.min((page + 1) * 10, rows.length)} de {rows.length}{" "}
              movimentos
            </span>
            <button
              className="icon-button"
              aria-label="Movimentos anteriores"
              disabled={!page}
              onClick={() => setPage((p) => p - 1)}
            >
              <ChevronLeft size={18} />
            </button>
            <button
              className="icon-button"
              aria-label="Próximos movimentos"
              disabled={(page + 1) * 10 >= rows.length}
              onClick={() => setPage((p) => p + 1)}
            >
              <ChevronRight size={18} />
            </button>
          </div>
          {accepted && (
            <p className="w-notice subtle">
              {dirty
                ? "Há alterações ainda não confirmadas. O Financeiro mantém a última versão salva."
                : "Este extrato já está no Financeiro. Seus movimentos mantêm a referência a este documento."}
            </p>
          )}
        </section>
        <section
          className={`w-review-original ${mobileOriginal ? "mobile-active" : ""}`}
        >
          <Original
            key={doc.job_id}
            batch={doc.batch_id}
            job={doc.job_id}
            filename={doc.filename}
            page={originalPage}
          />
        </section>
      </div>
      <footer className="w-review-footer">
        <div>
          <PrivacySettings />
          {error && !confirm && !format ? (
            <p className="w-error" role="alert">
              {error}
            </p>
          ) : (
            <span>
              <Check size={16} />
              {busy
                ? "Salvando…"
                : dirty || identityDirty
                  ? "Há alterações ainda não salvas"
                  : doc.reviewed
                    ? "Documento conferido"
                    : "Confira o documento antes de confirmar"}
            </span>
          )}
        </div>
        <div className="inline-actions">
          {accepted ? (
            <button
              className="button primary"
              disabled={busy || !dirty || identityDirty}
              onClick={() => setConfirm(true)}
            >
              Confirmar correção no Financeiro
            </button>
          ) : (
            <>
              {dirty && (
                <button
                  className="button"
                  disabled={busy || identityDirty}
                  onClick={() => void run(() => save())}
                >
                  Salvar alterações
                </button>
              )}
              {!doc.reviewed && (
                <button
                  className="button primary"
                  disabled={blocked}
                  onClick={() => void run(() => save(true), true, complete)}
                >
                  <Check size={17} />
                  Confirmar e próximo
                </button>
              )}
              {doc.reviewed && (
                <>
                  <button className="button" disabled={busy} onClick={close}>
                    {back}
                  </button>
                  <button
                    className="button primary"
                    disabled={
                      busy || dirty || identityDirty || doc.blockers.length > 0
                    }
                    onClick={() => sent(id)}
                  >
                    <Send size={16} />
                    Enviar para…
                  </button>
                </>
              )}
            </>
          )}
        </div>
      </footer>
      {confirm && (
        <Modal
          title="Confirmar correção no Financeiro"
          busy={busy}
          close={() => setConfirm(false)}
        >
          <p>
            Os movimentos deste extrato serão atualizados. O arquivo original e
            o histórico permanecem preservados.
          </p>
          <label>
            Motivo da correção
            <textarea
              value={reason}
              placeholder="O que foi corrigido e por quê?"
              disabled={busy}
              onChange={(e) => setReason(e.target.value)}
            />
          </label>
          {error && (
            <p className="w-error" role="alert">
              {error}
            </p>
          )}
          <div className="w-dialog-actions">
            <button
              className="button"
              disabled={busy}
              onClick={() => setConfirm(false)}
            >
              Cancelar
            </button>
            <button
              className="button primary"
              disabled={busy || !reason.trim()}
              onClick={() => void run(() => save())}
            >
              Confirmar atualização
            </button>
          </div>
        </Modal>
      )}
      {format && (
        <Modal
          title="Exportar documento como"
          busy={busy}
          close={() => setFormat(false)}
        >
          <p>Exporte os dados da versão conferida deste documento.</p>
          <div className="e3-export-options">
            {(
              [
                ["ofx", "OFX"],
                ["csv", "CSV"],
                ["xlsx", "Excel"],
              ] as const
            ).map(([type, label]) => (
              <button
                key={type}
                className="button"
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    await download(
                      `/convert-report/${id}?format=${type}&expected_version=${doc.version}`,
                      doc.filename.replace(/\.[^.]+$/, "") + "." + type,
                    );
                    setFormat(false);
                  }, false)
                }
              >
                <Download size={18} />
                {label}
              </button>
            ))}
          </div>
          {error && (
            <p className="w-error" role="alert">
              {error}
            </p>
          )}
        </Modal>
      )}
      {history && (
        <Modal title="Histórico do documento" close={() => setHistory(false)}>
          {doc.history.length ? (
            doc.history.map((h) => (
              <article className="e3-history-event" key={h.operation_id}>
                <strong>
                  {h.metadata_change.reason ||
                    "Conferência ou identificação registrada"}
                </strong>
                <small>
                  {h.created_at
                    ? new Date(h.created_at).toLocaleString("pt-BR")
                    : ""}{" "}
                  · Versão {h.version}
                </small>
                {h.changes
                  ?.filter((c) => c.before_value?.row && c.after_value.row)
                  .map((c, i) => (
                    <p key={i}>
                      Antes: {c.before_value?.row?.date} ·{" "}
                      {c.before_value?.row?.description} ·{" "}
                      {c.before_value?.row?.amount}
                      <br />
                      Depois: {c.after_value.row?.date} ·{" "}
                      {c.after_value.row?.description} ·{" "}
                      {c.after_value.row?.amount}
                    </p>
                  ))}
              </article>
            ))
          ) : (
            <p>Nenhuma alteração registrada neste documento.</p>
          )}
        </Modal>
      )}
      {discardReload && (
        <Modal
          title="Atualizar documento"
          close={() => setDiscardReload(false)}
        >
          <p>
            Descartar as alterações ainda não salvas e carregar a versão atual?
          </p>
          <div className="w-dialog-actions">
            <button className="button" onClick={() => setDiscardReload(false)}>
              Continuar conferência
            </button>
            <button
              className="button primary"
              onClick={() => {
                setDiscardReload(false);
                void run(() => Promise.resolve());
              }}
            >
              Descartar e atualizar
            </button>
          </div>
        </Modal>
      )}
      {registration && (
        <Registration
          kind={registration}
          client={client}
          close={() => setRegistration(null)}
          saved={async (newId) => {
            await onCatalog();
            if (registration === "client") {
              setClient(newId);
              setMapping({});
            } else if (groups.size === 1)
              setMapping(Object.fromEntries(rows.map((r) => [r.id, newId])));
          }}
        />
      )}
    </div>
  );
}
