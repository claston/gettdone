"use client";
import { useEffect, useState, useRef, useCallback } from "react";
import {
  Check,
  ChevronLeft,
  Clock,
  Download,
  Undo2,
  RefreshCw,
  Send,
} from "lucide-react";
import {
  centralService,
  importBlockers,
  type DocumentDestination,
} from "@/data/central-service";
import type {
  DocumentAccountDraft,
  DocumentClientDraft,
  OrganizationCatalog,
} from "@/data/organization-service";
import { decimalCents, financialMoney } from "@/data/financial-center-service";
import { request, download } from "./api";
import { Modal } from "./modal";
import { Original } from "./original";
import { NEW_DOCUMENT_CLIENT, Registration } from "./registration";
import {
  reviewConversion,
  reviewEdits,
  type ReviewDocument,
  type ReviewRow,
} from "@/data/document-review";
import {
  validateTransactionField,
  parseBrazilianCurrency,
  type TransactionDraft,
  type TransactionField,
} from "@/domain/workspace";
import { recoverDraft } from "@/domain/recover-draft";
import { TransactionGrid } from "@/components/workspace/transaction-grid";
import { DocumentTypeControl } from "@/components/workspace/document-type-control";
import { DocumentEvidenceReview } from "@/components/workspace/document-evidence-review";
import { FinancialReportReview } from "@/components/workspace/financial-report-review";
import {
  sourceLocation,
  type PdfNavigationRequest,
  type PdfReadingPosition,
  type SourceSelectionOptions,
} from "@/components/workspace/source-location";
import type { PdfReviewControls } from "@/components/workspace/pdf-interactions";
import { EvidenceReview, type EvidenceDocument } from "./evidence-review";
import { ReviewHistory } from "./review-history";
import { ReimportDocument } from "./reimport-document";
import { DocumentOptions } from "./document-options";
import { ImportReference } from "./import-reference";
import { StatementBalance } from "./statement-balance";
import { ReviewPanels } from "@/components/workspace/review-panels";

function accountDetails(
  bank?: string,
  branch?: string,
  number?: string,
  cooperative?: string,
) {
  return [
    bank && `Banco ${bank}`,
    branch && `Agência ${branch}`,
    cooperative && `Cooperativa ${cooperative}`,
    number && `Conta ${number}`,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function Review({
  id,
  catalog,
  close,
  sent,
  onCatalog,
  onDirtyChange,
  onReimported,
  onDeleted,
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
  onReimported?(batchId: string): void;
  onDeleted?(): void;
  origin?: string;
  complete?(): Promise<void>;
  focusMovement?: string;
}) {
  const [doc, setDoc] = useState<ReviewDocument | null>(null),
    [evidenceDocument, setEvidenceDocument] = useState<EvidenceDocument | null>(
      null,
    ),
    [rows, setRows] = useState<ReviewRow[]>([]),
    [client, setClient] = useState(""),
    [mapping, setMapping] = useState<Record<string, string>>({}),
    [newClient, setNewClient] = useState<DocumentClientDraft>(),
    [newAccounts, setNewAccounts] = useState<
      Record<string, DocumentAccountDraft>
    >({}),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [reason, setReason] = useState(""),
    [confirm, setConfirm] = useState(false),
    [history, setHistory] = useState(false),
    [format, setFormat] = useState(false),
    [registration, setRegistration] = useState<{
      kind: "client" | "account";
      trigger: HTMLButtonElement;
    } | null>(null),
    [discardReload, setDiscardReload] = useState(false),
    [originalPage, setOriginalPage] = useState(1),
    [mobileOriginal, setMobileOriginal] = useState(false),
    [groupByPage, setGroupByPage] = useState(false),
    [selected, setSelected] = useState<string>(),
    [insertionAnchor, setInsertionAnchor] = useState(""),
    [removal, setRemoval] = useState<string | null>(null),
    [navigation, setNavigation] = useState<PdfNavigationRequest | null>(null),
    [reading, setReading] = useState<PdfReadingPosition>(),
    [drawing, setDrawing] = useState<string | null>(null),
    [editing, setEditing] = useState(false),
    [undo, setUndo] = useState<ReviewRow[][]>([]),
    [conflict, setConflict] = useState(false),
    [comparison, setComparison] = useState<ReviewDocument | null>(null);
  const [pending, setPending] = useState<Record<string, unknown> | null>(null);
  const running = useRef(false);
  const destination = useRef<{ intent: string; operation: string } | null>(
    null,
  );
  const applyDocument = useCallback((d: ReviewDocument) => {
    setDoc(d);
    setRows(reviewConversion(d).transactions);
    setClient(d.client_id ?? "");
    setNewClient(undefined);
    setNewAccounts({});
    setRegistration(null);
    destination.current = null;
    setMapping(
      Object.fromEntries(d.movements.map((r) => [r.id, r.account_id ?? ""])),
    );
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    request<ReviewDocument | EvidenceDocument>(
      `/api/pro/document-work/${encodeURIComponent(id)}/review`,
      undefined,
      abort.signal,
    )
      .then((d) => {
        if ("review_only" in d) {
          setEvidenceDocument(d);
          return;
        }
        applyDocument(d);
        const target = Object.entries(d.analysis.movement_ids ?? {}).find(
          ([, uuid]) => uuid === focusMovement,
        )?.[0];
        const row = reviewConversion(d).transactions.find(
          (r) => r.id === target,
        );
        if (row) {
          setSelected(row.id);
          const location = sourceLocation(row);
          if (location) {
            setOriginalPage(location.page);
            setNavigation({ ...location, token: 1 });
          }
        }
        setError("");
      })
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message);
      });
    return () => abort.abort();
  }, [id, focusMovement, applyDocument]);
  const accepted =
    doc?.state === "accepted" || doc?.state === "legacy_accepted";
  const dirty = !!doc && reviewEdits(doc, rows).length > 0;
  const unresolved = !!pending || conflict;
  const identityDirty =
    !!doc &&
    (!!registration ||
      client !== (doc.client_id ?? "") ||
      doc.movements.some(
        (r) => (mapping[r.id] ?? "") !== (r.account_id ?? ""),
      ));
  useEffect(() => {
    onDirtyChange?.(dirty || identityDirty || !!pending);
    const leaving = (event: BeforeUnloadEvent) => {
      if (dirty || identityDirty || pending) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", leaving);
    return () => {
      window.removeEventListener("beforeunload", leaving);
      onDirtyChange?.(false);
    };
  }, [dirty, identityDirty, pending, onDirtyChange]);
  async function run(
    action: () => Promise<unknown>,
    reload = true,
    after?: () => Promise<void>,
  ) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError("");
    try {
      await action();
      if (reload) {
        const committed = await request<ReviewDocument>(
          `/api/pro/document-work/${encodeURIComponent(id)}/review`,
        );
        applyDocument(committed);
        setPending(null);
        setConflict(false);
      }
      await after?.();
      return true;
    } catch (e) {
      if (e && typeof e === "object" && "status" in e && e.status === 409) {
        setConflict(true);
        setPending(null);
        setConfirm(false);
      }
      setError(e instanceof Error ? e.message : "Não foi possível salvar.");
      return false;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  async function save(reviewed = false, documentType?: string) {
    if (!doc) return;
    const body = pending ?? {
      expected_version: doc.version,
      operation_id: crypto.randomUUID(),
      editing_context: accepted ? "financial" : "preparation",
      reason,
      expected_movement_versions: doc.analysis.movement_versions,
      edits: reviewed || documentType ? [] : reviewEdits(doc, rows),
      reviewed,
      ...(documentType ? { document_type: documentType } : {}),
    };
    setPending(body);
    try {
      await request(`/api/pro/document-work/${id}`, body);
    } catch (failure) {
      // A lost response is not permission to create another operation.
      const status =
        failure && typeof failure === "object" && "status" in failure
          ? failure.status
          : null;
      if (status === 409) throw failure;
      if (typeof status === "number" && status >= 400 && status < 500) {
        setPending(null);
        throw failure;
      }
      try {
        await request(
          `/api/pro/document-work/${id}/operations/${body.operation_id}`,
        );
      } catch {
        throw failure;
      }
    }
    if (reviewed || documentType) setUndo([]);
    setConfirm(false);
  }
  function chooseClient(value: string, draft?: DocumentClientDraft) {
    if (value === client && !draft) return;
    setClient(value);
    setNewClient(draft);
    setMapping({});
    setNewAccounts({});
  }
  async function saveIdentification() {
    if (!doc) return;
    const usedAccounts = new Set(Object.values(mapping));
    const accountDrafts = Object.fromEntries(
      Object.entries(newAccounts).filter(([key]) => usedAccounts.has(key)),
    );
    const body: Omit<DocumentDestination, "operation_id"> = {
      client_id: newClient ? null : client,
      accounts: mapping,
      expected_version: doc.version,
      expected_context_version: doc.context_version ?? 0,
      ...(newClient ? { new_client: newClient } : {}),
      ...(Object.keys(accountDrafts).length
        ? { new_accounts: accountDrafts }
        : {}),
    };
    const intent = JSON.stringify(body);
    if (destination.current?.intent !== intent) {
      destination.current = { intent, operation: crypto.randomUUID() };
    }
    const operation = destination.current.operation;
    try {
      await centralService.identify(id, { ...body, operation_id: operation });
    } catch (failure) {
      const status =
        failure && typeof failure === "object" && "status" in failure
          ? failure.status
          : null;
      if (typeof status === "number" && status >= 400 && status < 500)
        throw failure;
      try {
        await request(`/api/pro/document-work/${id}/operations/${operation}`);
      } catch {
        throw failure;
      }
    }
  }
  const autosave = useRef(() => {});
  useEffect(() => {
    autosave.current = () => {
      void run(() => save());
    };
  });
  useEffect(() => {
    if (
      accepted ||
      !dirty ||
      identityDirty ||
      busy ||
      error ||
      conflict ||
      editing ||
      !doc?.client_id ||
      doc.movements.some((r) => !r.account_id)
    )
      return;
    const timer = setTimeout(() => autosave.current(), 700);
    return () => clearTimeout(timer);
  }, [
    accepted,
    dirty,
    identityDirty,
    busy,
    error,
    conflict,
    editing,
    rows,
    doc,
  ]);
  const replaceRows = (next: ReviewRow[]) => {
    if (busy || identityDirty || pending || conflict) return;
    setUndo((old) => [...old.slice(-19), structuredClone(rows)]);
    setRows(next);
    setError("");
  };
  function update(rowId: string, field: TransactionField, value: string) {
    if (busy || identityDirty || pending || conflict)
      return "Resolva a gravação antes de editar.";
    const invalid = validateTransactionField(field, value);
    if (invalid) return invalid;
    const row = rows.find((r) => r.id === rowId);
    if (!row || row.isDeleted) return "Restaure o movimento antes de editar.";
    if (field === "balance")
      return "O saldo é verificado a partir do documento.";
    const parsed =
      field === "documentNumber"
        ? value.trim() || null
        : field === "date" || field === "description"
          ? value
          : parseBrazilianCurrency(value);
    if (row[field] === parsed) return null;
    if (
      (field === "credit" || field === "debit") &&
      (parsed === 0 ||
        (parsed !== null && Number(parsed) < 0) ||
        (parsed === null &&
          row[field === "credit" ? "debit" : "credit"] === null))
    )
      return "Informe um valor positivo em crédito ou débito.";
    replaceRows(
      rows.map((r) =>
        r.id !== rowId
          ? r
          : {
              ...r,
              [field]: parsed,
              ...((field === "credit" || field === "debit") && parsed !== null
                ? { [field === "credit" ? "debit" : "credit"]: null }
                : {}),
              fieldStates: { ...r.fieldStates, [field]: "EDITED" },
            },
      ),
    );
    return null;
  }
  function add(draft: TransactionDraft) {
    const anchor =
      rows.find(
        (r) =>
          r.id === insertionAnchor &&
          !r.isDeleted &&
          doc?.analysis.movement_ids?.[r.id],
      ) ?? rows.find((r) => !r.isDeleted && doc?.analysis.movement_ids?.[r.id]);
    const accounts = new Set(doc?.movements.map((r) => r.account_id));
    if (accounts.size > 1 && insertionAnchor !== anchor?.id) {
      setError("Escolha a conta para o novo movimento antes de adicionar.");
      return;
    }
    const row: ReviewRow = {
      ...draft,
      id: `manual-${crypto.randomUUID()}`,
      balance: null,
      anchorId: anchor?.id,
      statementAccount: anchor?.statementAccount,
      fieldStates: {
        date: "EDITED",
        description: "EDITED",
        documentNumber: "EDITED",
        credit: "EDITED",
        debit: "EDITED",
        balance: "ORIGINAL",
      },
    };
    replaceRows([...rows, row]);
    setSelected(row.id);
  }
  function locate(rowId: string, options?: SourceSelectionOptions) {
    const row = rows.find((r) => r.id === rowId);
    if (!row) return;
    setSelected(rowId);
    setDrawing(null);
    const location = sourceLocation(row);
    if (location) {
      if (options?.scroll !== false) setOriginalPage(location.page);
      setNavigation((old) => ({
        ...location,
        ...options,
        origin: options?.origin ?? "grid",
        token: (old?.token ?? 0) + 1,
      }));
    }
  }
  function showOriginalPage(page: number) {
    setReading(undefined);
    setDrawing(null);
    setOriginalPage(page);
    setMobileOriginal(true);
    setNavigation((old) => ({
      page,
      regions: [],
      token: (old?.token ?? 0) + 1,
    }));
  }
  function select(rowId: string, page = originalPage, fromEditor = false) {
    const row = rows.find((r) => r.id === rowId);
    if (!row || row.isDeleted) return;
    setSelected(rowId);
    setDrawing(null);
    if (!fromEditor) setReading(undefined);
    setOriginalPage(page);
    setNavigation((old) => ({
      ...(sourceLocation(row) ?? { transactionId: rowId, regions: [] }),
      page,
      scroll: false,
      origin: fromEditor ? "pdf" : "pdf-selection",
      token: (old?.token ?? 0) + 1,
    }));
  }
  const selectedRow = rows.find((r) => r.id === selected);
  const pdfReview: PdfReviewControls = {
    transactions: rows,
    selectedId: selected,
    paused: busy || editing || identityDirty || conflict || !!pending,
    drawingFor: drawing
      ? {
          id: drawing,
          description: rows.find((r) => r.id === drawing)?.description ?? "",
        }
      : null,
    onSelect: (rowId, page) => {
      select(rowId, page);
      setMobileOriginal(false);
    },
    onStartDrawing: () => {
      if (selectedRow && !selectedRow.isDeleted) setDrawing(selectedRow.id);
    },
    onCancelDrawing: () => setDrawing(null),
    onCreateRegion: (region) => {
      if (drawing)
        replaceRows(
          rows.map((r) =>
            r.id === drawing
              ? {
                  ...r,
                  reviewRegions: [...(r.reviewRegions ?? []), region].slice(
                    -50,
                  ),
                }
              : r,
          ),
        );
      setDrawing(null);
    },
    onClearRegions: () =>
      replaceRows(
        rows.map((r) => (r.id === selected ? { ...r, reviewRegions: [] } : r)),
      ),
  };
  const registeredAccounts = new Map(
    doc?.accounts.map((account) => [account.id, account]),
  );
  const groups = new Map<
    string,
    { label: string; members: ReviewDocument["movements"] }
  >();
  for (const row of doc?.movements ?? []) {
    const source = row.source.statement_account;
    const printed = accountDetails(
      source?.bank_code,
      source?.bank_branch,
      source?.account_number,
      source?.cooperative,
    );
    const registered = registeredAccounts.get(row.account_id ?? "");
    const key = printed
      ? `source:${printed}`
      : registered
        ? `account:${registered.id}`
        : "pending";
    const group = groups.get(key);
    if (group) {
      group.members.push(row);
      continue;
    }
    const label =
      printed ||
      (registered
        ? `Conta cadastrada · ${accountDetails(registered.bank_code, registered.branch, registered.account_number) || registered.name}`
        : "Conta a vincular");
    groups.set(key, { label, members: [row] });
  }
  if (evidenceDocument)
    return (
      <EvidenceReview
        initial={evidenceDocument}
        catalog={catalog}
        close={close}
        complete={complete}
        onDirtyChange={onDirtyChange}
        onCatalog={onCatalog}
        onReimported={onReimported}
        onDeleted={onDeleted}
      />
    );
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
  const conversion = {
    ...reviewConversion(doc),
    transactions: rows,
    transactionCount: rows.filter((r) => !r.isDeleted).length,
  };
  const evidence = conversion.financialDocument;
  const balance = (value: ReviewDocument["opening_balance"]) =>
    value == null
      ? "Não identificado"
      : financialMoney(decimalCents(String(value)), doc.currency || "BRL");
  const blocked =
    busy ||
    dirty ||
    identityDirty ||
    !doc.client_id ||
    doc.movements.some((r) => !r.account_id);
  const back = origin === "finance" ? "Voltar ao Financeiro" : "Voltar à fila";
  const clientAccounts = catalog.accounts.filter(
    (account) => account.client_id === client,
  );
  const listedAccounts = new Set(clientAccounts.map((account) => account.id));
  const selectableAccounts =
    client === doc.client_id
      ? [
          ...clientAccounts,
          ...doc.accounts.filter((account) => !listedAccounts.has(account.id)),
        ]
      : clientAccounts;
  return (
    <div className="w-review">
      <header className="w-review-header">
        <button className="button" disabled={busy} onClick={close}>
          <ChevronLeft size={17} />
          {back}
        </button>
        <div>
          <strong>{doc.filename}</strong>
          <small>
            {doc.client_name || "Cliente a identificar"} ·{" "}
            {evidence ? "Documento de apoio" : "Extrato"}
          </small>
          <small>
            <ImportReference timestamp={doc.imported_at} jobId={doc.job_id} />
          </small>
        </div>
        <div className="e3-review-actions">
          <button
            className="button"
            disabled={busy}
            onClick={() => {
              if (dirty || identityDirty || unresolved) setDiscardReload(true);
              else void run(() => Promise.resolve());
            }}
            aria-label="Atualizar consulta"
          >
            <RefreshCw size={16} />
            Atualizar
          </button>
          {onReimported && (
            <ReimportDocument
              document={doc}
              busy={busy}
              hasDraft={dirty || identityDirty || unresolved || editing}
              onQueued={onReimported}
            />
          )}
          <button className="button" onClick={() => setHistory(true)}>
            <Clock size={16} />
            Histórico
          </button>
          <button
            className="button"
            disabled={busy || dirty || identityDirty || unresolved}
            onClick={() => setFormat(true)}
          >
            <Download size={16} />
            Exportar como
          </button>
          <DocumentOptions
            document={{ ...doc, created_at: doc.imported_at }}
            busy={busy}
            hasDraft={dirty || identityDirty || unresolved || editing}
            showPrivacy
            onDeleted={onDeleted}
          />
        </div>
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
      <ReviewPanels
        className="w-review-grid"
        dataFirst
        originalLabel="original"
        keepOpen={!!registration}
      >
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
                disabled={
                  busy || accepted || dirty || unresolved || !!registration
                }
                onChange={(e) => chooseClient(e.target.value)}
              >
                <option value="">Identificar cliente</option>
                {catalog.clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
                {doc.client_id &&
                  doc.client_name &&
                  !catalog.clients.some(
                    (item) => item.id === doc.client_id,
                  ) && <option value={doc.client_id}>{doc.client_name}</option>}
                {newClient && (
                  <option value={NEW_DOCUMENT_CLIENT}>
                    {newClient.name} · Novo cadastro
                  </option>
                )}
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
            {[...groups].map(([key, { label, members }]) => (
              <label key={key}>
                {label}
                <select
                  aria-label={label}
                  disabled={
                    busy ||
                    accepted ||
                    dirty ||
                    unresolved ||
                    !client ||
                    !!registration
                  }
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
                  {selectableAccounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} · {a.account_number}
                    </option>
                  ))}
                  {Object.entries(newAccounts).map(([id, account]) => (
                    <option key={id} value={id}>
                      {account.name} · {account.account_number} · Nova conta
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
                disabled={busy || dirty || unresolved || !!registration}
                aria-expanded={registration?.kind === "client"}
                onClick={(event) =>
                  setRegistration({
                    kind: "client",
                    trigger: event.currentTarget,
                  })
                }
              >
                Cadastrar cliente
              </button>
              <button
                className="text-button"
                disabled={
                  busy || dirty || unresolved || !client || !!registration
                }
                aria-expanded={registration?.kind === "account"}
                onClick={(event) =>
                  setRegistration({
                    kind: "account",
                    trigger: event.currentTarget,
                  })
                }
              >
                {client === doc.client_id && registeredAccounts.size > 0
                  ? "Cadastrar outra conta"
                  : "Cadastrar conta"}
              </button>
              <button
                className="button"
                disabled={
                  busy ||
                  dirty ||
                  unresolved ||
                  !!registration ||
                  !client ||
                  (!doc.movements.length && !evidence) ||
                  doc.movements.some((r) => !mapping[r.id])
                }
                onClick={() =>
                  void run(saveIdentification, true, async () => {
                    try {
                      await onCatalog();
                    } catch {
                      setError(
                        "A identificação foi salva. Atualize a página para ver os cadastros.",
                      );
                    }
                  })
                }
              >
                Salvar identificação
              </button>
            </div>
          )}
          {registration?.kind === "client" && (
            <Registration
              kind="client"
              batchId={doc.batch_id}
              jobId={doc.job_id}
              clients={catalog.clients}
              useExisting={chooseClient}
              useDraft={(draft) => chooseClient(NEW_DOCUMENT_CLIENT, draft)}
              close={() => setRegistration(null)}
              returnFocusTo={registration.trigger}
            />
          )}
          {registration?.kind === "account" && (
            <Registration
              kind="account"
              close={() => setRegistration(null)}
              returnFocusTo={registration.trigger}
              useDraft={(draft) => {
                const id = crypto.randomUUID();
                setNewAccounts((accounts) => ({ ...accounts, [id]: draft }));
                if (groups.size === 1)
                  setMapping(
                    Object.fromEntries(doc.movements.map((r) => [r.id, id])),
                  );
              }}
            />
          )}
          {identityDirty && !registration && (
            <p className="w-notice">
              Salve a identificação para continuar a conferência.
            </p>
          )}
          {!evidence &&
            doc.blockers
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
          <DocumentTypeControl
            conversion={conversion}
            disabled={busy || dirty || identityDirty || accepted || unresolved}
            onChange={async (type) => {
              if (!(await run(() => save(false, type))))
                throw new Error(
                  "Não foi possível alterar o tipo. Confira o aviso e tente novamente.",
                );
            }}
          />
          {!evidence && conversion.pdf && (
            <StatementBalance
              doc={doc}
              rows={rows}
              conversion={conversion}
              onShowPage={showOriginalPage}
            />
          )}
          {!evidence && !conversion.pdf && (
            <div className="w-balance">
              <div>
                <small>Saldo inicial no extrato</small>
                <strong>{balance(doc.opening_balance)}</strong>
              </div>
              <div>
                <small>Saldo final no extrato</small>
                <strong>{balance(doc.closing_balance)}</strong>
              </div>
            </div>
          )}
          <div className="w-section-heading">
            <h2>
              {evidence ? "Dados do documento" : "Movimentos do extrato"}{" "}
              <span>{rows.filter((r) => !r.isDeleted).length || ""}</span>
            </h2>
            <button
              className="button"
              disabled={
                !undo.length || busy || identityDirty || conflict || !!pending
              }
              onClick={() => {
                setRows(undo[undo.length - 1]);
                setUndo((old) => old.slice(0, -1));
                setError("");
              }}
            >
              <Undo2 size={15} />
              Desfazer
            </button>
          </div>
          {!evidence && doc.accounts.length > 1 && (
            <label className="e3-insertion-account">
              Conta para inclusões e restaurações
              <select
                value={insertionAnchor}
                disabled={busy || identityDirty || unresolved}
                onChange={(event) => setInsertionAnchor(event.target.value)}
              >
                <option value="">Escolha a conta</option>
                {doc.accounts.map((account) => {
                  const member = doc.movements.find(
                    (m) => m.account_id === account.id,
                  );
                  const anchor = Object.entries(
                    doc.analysis.movement_ids ?? {},
                  ).find(([, uuid]) => uuid === member?.id)?.[0];
                  return anchor ? (
                    <option key={account.id} value={anchor}>
                      {account.name} · {account.account_number}
                    </option>
                  ) : null;
                })}
              </select>
            </label>
          )}
          {evidence ? (
            ["bank_receipt", "fiscal_invoice", "support_document"].includes(
              evidence.document_type,
            ) ? (
              <DocumentEvidenceReview report={evidence} />
            ) : (
              <FinancialReportReview report={evidence} />
            )
          ) : (
            <fieldset
              className="e3-review-editor"
              disabled={busy || identityDirty || conflict || !!pending}
            >
              <TransactionGrid
                conversion={conversion}
                onUpdate={update}
                onAdd={add}
                addDisabled={doc.accounts.length > 1 && !insertionAnchor}
                onRequestRemove={setRemoval}
                onRemove={(rowId) =>
                  replaceRows(
                    rows.map((r) =>
                      r.id === rowId ? { ...r, isDeleted: true } : r,
                    ),
                  )
                }
                onRestore={(rowId) =>
                  replaceRows(
                    rows.map((r) =>
                      r.id === rowId
                        ? {
                            ...r,
                            isDeleted: false,
                            anchorId: insertionAnchor || r.anchorId,
                          }
                        : r,
                    ),
                  )
                }
                groupByPage={groupByPage}
                onGroupChange={setGroupByPage}
                onSourcePage={showOriginalPage}
                onLocateTransaction={(rowId, options) => {
                  locate(rowId, options);
                  if (options?.scroll !== false) setMobileOriginal(true);
                }}
                locatedTransactionId={selected}
                onSelectTransaction={(rowId, fromEditor) =>
                  select(rowId, undefined, fromEditor)
                }
                readingPosition={reading}
                followPdf={navigation?.origin !== "grid"}
                selectedFromPdf={navigation?.origin === "pdf-selection"}
                activePage={conversion.pdf ? originalPage : null}
                onEditingChange={setEditing}
                syncPaused={busy || editing || drawing !== null}
                onClearSource={() => {
                  setSelected(undefined);
                  setNavigation(null);
                  setDrawing(null);
                }}
              />
            </fieldset>
          )}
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
            onPage={setOriginalPage}
            navigation={navigation}
            review={pdfReview}
            selectText={!!registration}
            onReadingPosition={(position) => {
              if (drawing) return;
              setReading(position);
              setNavigation((current) =>
                current &&
                (current.origin === "grid" ||
                  current.origin === "pdf-selection")
                  ? {
                      ...current,
                      origin: "pdf",
                      scroll: false,
                      token: current.token + 1,
                    }
                  : current,
              );
            }}
          />
        </section>
      </ReviewPanels>
      <footer className="w-review-footer">
        <div>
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
          {error && !!pending && !conflict && (
            <button
              className="button"
              disabled={busy}
              onClick={() => void run(() => save())}
            >
              Tentar salvar novamente
            </button>
          )}
          {conflict && (
            <button
              className="button"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  setComparison(
                    await request<ReviewDocument>(
                      `/api/pro/document-work/${id}/review`,
                    ),
                  );
                }, false)
              }
            >
              Comparar alterações
            </button>
          )}
          {accepted ? (
            <button
              className="button primary"
              disabled={busy || !dirty || identityDirty || unresolved}
              onClick={() => setConfirm(true)}
            >
              Confirmar correção no Financeiro
            </button>
          ) : (
            <>
              {dirty && (
                <button
                  className="button"
                  disabled={busy || identityDirty || unresolved}
                  onClick={() => void run(() => save())}
                >
                  Salvar alterações
                </button>
              )}
              {!doc.reviewed && (
                <button
                  className="button primary"
                  disabled={blocked || conflict || !!pending}
                  onClick={() => void run(() => save(true), true, complete)}
                >
                  <Check size={17} />
                  Concluir conferência e avançar
                </button>
              )}
              {doc.reviewed && (
                <>
                  <button className="button" disabled={busy} onClick={close}>
                    {back}
                  </button>
                  {!evidence && (
                    <button
                      className="button primary"
                      disabled={
                        busy ||
                        dirty ||
                        identityDirty ||
                        unresolved ||
                        doc.blockers.length > 0
                      }
                      onClick={() => sent(id)}
                    >
                      <Send size={16} />
                      Enviar ao Financeiro
                    </button>
                  )}
                </>
              )}
            </>
          )}
        </div>
      </footer>
      {removal && (
        <Modal title="Excluir movimento" close={() => setRemoval(null)}>
          <p>
            O movimento será excluído dos dados preparados. O original e o
            histórico serão preservados, e você poderá restaurá-lo.
          </p>
          {accepted && (
            <p>
              A exclusão só será aplicada ao Financeiro quando você confirmar a
              correção.
            </p>
          )}
          <div className="w-dialog-actions">
            <button className="button" onClick={() => setRemoval(null)}>
              Cancelar
            </button>
            <button
              className="button primary"
              onClick={() => {
                replaceRows(
                  rows.map((r) =>
                    r.id === removal ? { ...r, isDeleted: true } : r,
                  ),
                );
                setRemoval(null);
              }}
            >
              Excluir movimento
            </button>
          </div>
        </Modal>
      )}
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
              disabled={busy || !!pending}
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
          <p>Exporte os dados da versão atual deste documento.</p>
          <div className="e3-export-options">
            {(
              [
                ["ofx", "OFX"],
                ["csv", "CSV"],
                ["xlsx", "Excel"],
              ] as const
            )
              .filter(
                ([type]) =>
                  !evidence || evidence.export.available_formats.includes(type),
              )
              .map(([type, label]) => (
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
          <ReviewHistory doc={doc} catalog={catalog} />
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
      {comparison && (
        <Modal title="Comparar alterações" close={() => setComparison(null)}>
          <p>
            Confira sua alteração e a versão salva. Reaplicar preserva os outros
            campos alterados por outra revisão.
          </p>
          <div className="w-grid-scroll">
            <table className="w-edit-grid">
              <thead>
                <tr>
                  <th>Suas alterações</th>
                  <th>Versão salva</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const latest = reviewConversion(comparison).transactions.find(
                    (r) => r.id === row.id,
                  );
                  const label = (r: ReviewRow) =>
                    `${r.date} · ${r.description} · crédito ${r.credit ?? 0} · débito ${r.debit ?? 0} · documento ${r.documentNumber ?? "—"}${r.isDeleted ? " · excluído" : ""}`;
                  return (
                    <tr key={row.id}>
                      <td>{label(row)}</td>
                      <td>{latest ? label(latest) : "Inclusão local"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="w-dialog-actions">
            <button className="button" onClick={() => setComparison(null)}>
              Voltar ao rascunho
            </button>
            <button
              className="button primary"
              onClick={() => {
                const next = recoverDraft(
                  reviewConversion(doc).transactions,
                  reviewConversion(comparison).transactions,
                  rows,
                );
                applyDocument(comparison);
                setRows(next);
                setComparison(null);
                setConflict(false);
                setError("");
                setUndo([]);
              }}
            >
              Reaplicar minhas alterações
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}
