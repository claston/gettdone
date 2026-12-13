"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Archive,
  Building2,
  CalendarDays,
  CheckCheck,
  FileText,
  Inbox,
  Layers2,
  ListTodo,
  List,
  LoaderCircle,
  Menu,
  Send,
  Search,
  Upload,
  X,
} from "lucide-react";
import {
  createOrganizationService,
  type OrganizationCatalog,
} from "@/data/organization-service";
import { createBatchUploadService } from "@/data/batch-upload-service";
import {
  centralService,
  importBlockers,
  type ImportPreview,
  type PreparedDocument,
} from "@/data/central-service";
import { useProSession } from "@/components/pro-session-gate";
import { request, saveBlob, type WorkItem, type WorkPage } from "./api";
import { Review } from "./review";
import { Finance } from "./finance";
import { Modal } from "./modal";
import { PrivacySettings } from "./privacy-settings";
import { ImportDocuments } from "./import-documents";
import { DocumentQueue, NextDocument } from "./document-queue";
const organization = createOrganizationService();
const upload = createBatchUploadService({
  apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
});
const tabs = [
  ["pending", "Minha fila", ListTodo],
  ["identity", "A identificar", Inbox],
  ["reviewed", "Conferidos", CheckCheck],
  ["sent", "Enviados", Send],
  ["all", "Todos os documentos", Archive],
] as const;
const views = [
  ["monthly", "Resumo mensal", CalendarDays],
  ["movements", "Movimentações", List],
  ["accounts", "Contas bancárias", Building2],
  ["statements", "Extratos", FileText],
] as const;

function isProcessing(item: WorkItem) {
  return !["completed", "failed", "expired"].includes(item.status);
}

function previewPeriod({ start, end }: PreparedDocument["movement_period"]) {
  if (!start || !end) return null;
  const firstDay = start.split("-").reverse().join("/");
  return start === end
    ? firstDay
    : `${firstDay} a ${end.split("-").reverse().join("/")}`;
}

export function E3App() {
  const session = useProSession(),
    router = useRouter(),
    query = useSearchParams();
  const area = query.get("area") === "finance" ? "finance" : "documents",
    tab = query.get("tab") ?? "pending",
    view = query.get("view") ?? "movements",
    review = query.get("review"),
    client = query.get("client") ?? "";
  const [catalog, setCatalog] = useState<OrganizationCatalog>({
      clients: [],
      accounts: [],
      periods: [],
    }),
    [queue, setQueue] = useState<{
      query: string;
      refresh: number;
      data: WorkPage | null;
      error?: string;
    } | null>(null),
    [search, setSearch] = useState(""),
    [offset, setOffset] = useState(0),
    [mobile, setMobile] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [unsaved, setUnsaved] = useState(false),
    [refresh, setRefresh] = useState(0),
    [recentImport, setRecentImport] = useState<{
      batchId: string;
      refresh: number;
    } | null>(null),
    [selected, setSelected] = useState<string[]>([]),
    [preview, setPreview] = useState<ImportPreview | null>(null),
    [previewTrigger, setPreviewTrigger] = useState<HTMLElement | null>(null),
    [operation, setOperation] = useState(""),
    [success, setSuccess] = useState(""),
    [files, setFiles] = useState<File[]>([]),
    [pendingNavigation, setPendingNavigation] = useState<Record<
      string,
      string | null
    > | null>(null),
    [importing, setImporting] = useState(false);
  const queueQuery = new URLSearchParams({
    search,
    client,
    status: tab,
    offset: String(offset),
  }).toString();
  const activeQueue = queue?.query === queueQuery ? queue : null;
  const data = activeQueue?.data;
  const importedItems = data?.items.filter(
    (item) => item.batch_id === recentImport?.batchId,
  );
  const awaitingImportedItems =
    recentImport && (activeQueue?.refresh ?? -1) < recentImport.refresh;
  const prioritizingImport =
    recentImport &&
    !search &&
    !client &&
    offset === 0 &&
    (awaitingImportedItems || !!importedItems?.length);
  const processingImport =
    area === "documents" &&
    tab === "pending" &&
    !activeQueue?.error &&
    prioritizingImport &&
    (awaitingImportedItems || importedItems?.some(isProcessing));
  function navigate(values: Record<string, string | null>) {
    if (unsaved) {
      setPendingNavigation(values);
      return;
    }
    performNavigation(values);
  }
  function performNavigation(values: Record<string, string | null>) {
    const p = new URLSearchParams(query.toString());
    for (const [key, value] of Object.entries(values)) {
      if (value) p.set(key, value);
      else p.delete(key);
    }
    router.push(`/central?${p}`);
    setMobile(false);
    setOffset(0);
    setSelected([]);
  }
  function showSubmittedImport(batchId: string, message: string) {
    setSearch("");
    setSuccess(message);
    navigate({
      area: "documents",
      tab: "pending",
      client: null,
      review: null,
      movement: null,
    });
    setRecentImport({ batchId, refresh: refresh + 1 });
    setRefresh((n) => n + 1);
  }
  function finishDeletion(analysisId: string | null) {
    setSelected((ids) => ids.filter((id) => id !== analysisId));
    setQueue(null);
    setSuccess("Documento removido da Central.");
    if (review) performNavigation({ review: null, movement: null });
    else if (offset && data && data.total - 1 <= offset) setOffset(offset - 50);
    setRefresh((n) => n + 1);
  }
  useEffect(() => {
    const abort = new AbortController();
    organization
      .catalog(abort.signal)
      .then((result) => {
        if (!abort.signal.aborted) setCatalog(result);
      })
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message);
      });
    return () => abort.abort();
  }, [refresh]);
  useEffect(() => {
    if (area !== "documents" || review) return;
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let processing = false;
    async function loadQueue() {
      try {
        const page = await request<WorkPage>(
          `/api/pro/document-work?${queueQuery}`,
          undefined,
          abort.signal,
        );
        if (abort.signal.aborted) return;
        setQueue({ query: queueQuery, refresh, data: page });
        processing = page.items.some(isProcessing);
      } catch (e) {
        if (abort.signal.aborted) return;
        setQueue((current) => ({
          query: queueQuery,
          refresh: current?.query === queueQuery ? current.refresh : -1,
          data: current?.query === queueQuery ? current.data : null,
          error:
            e instanceof Error
              ? e.message
              : "Não foi possível carregar a fila. Use Atualizar para tentar novamente.",
        }));
      }
      if (processing) timer = setTimeout(loadQueue, 3000);
    }
    void loadQueue();
    return () => {
      abort.abort();
      clearTimeout(timer);
    };
  }, [area, review, queueQuery, refresh]);
  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Não foi possível concluir a operação.",
      );
    } finally {
      setBusy(false);
    }
  }
  function prepare(ids: string[]) {
    const trigger = document.activeElement;
    void run(async () => {
      const result = await centralService.preview(ids);
      setPreviewTrigger(trigger instanceof HTMLElement ? trigger : null);
      setPreview(result);
      setOperation(crypto.randomUUID());
    });
  }
  function closePreview() {
    setPreview(null);
    setPreviewTrigger(null);
    setError("");
  }
  return (
    <div className={`w-app ${review ? "is-review" : ""}`}>
      <div className="w-layout">
        {mobile && (
          <button
            className="w-backdrop"
            aria-label="Fechar menu"
            onClick={() => setMobile(false)}
          />
        )}
        <aside className={`w-sidebar ${mobile ? "open" : ""}`}>
          <Link href="/central" className="brand">
            <span className="brand-symbol">
              <Layers2 size={22} />
            </span>
            <span>
              ofx<span className="brand-light">simples</span>
            </span>
          </Link>
          <button
            className="w-close-menu"
            aria-label="Fechar navegação"
            onClick={() => setMobile(false)}
          >
            <X />
          </button>
          <div className="w-area-switch" role="navigation" aria-label="Módulos">
            <button
              className={area === "documents" ? "active" : ""}
              onClick={() => navigate({ area: "documents", review: null })}
            >
              Central de Documentos
            </button>
            <button
              className={area === "finance" ? "active" : ""}
              onClick={() => navigate({ area: "finance", review: null })}
            >
              Central Financeira
            </button>
            <Link href="/conversions">Conversor</Link>
          </div>
          <div className="w-side-label">
            {area === "documents" ? "TRABALHO" : "CONSULTA POR EMPRESA"}
          </div>
          <nav
            aria-label={
              area === "documents" ? "Fila de trabalho" : "Consulta financeira"
            }
          >
            {area === "documents"
              ? tabs.map(([id, label, Icon]) => (
                  <button
                    key={id}
                    className={tab === id ? "active" : ""}
                    onClick={() => navigate({ tab: id, review: null })}
                  >
                    <Icon size={18} />
                    <span>{label}</span>
                    {data && <small>{data.counts[id] ?? 0}</small>}
                  </button>
                ))
              : views.map(([id, label, Icon]) => (
                  <button
                    key={id}
                    className={view === id ? "active" : ""}
                    onClick={() => navigate({ view: id, review: null })}
                  >
                    <Icon size={18} />
                    <span>{label}</span>
                  </button>
                ))}
          </nav>
          <div className="w-sidebar-bottom">
            <p>
              {session.user.name}
              <small>Seu espaço de trabalho</small>
            </p>
            <button onClick={() => void run(session.logout)}>Sair</button>
            <PrivacySettings />
          </div>
        </aside>
        <main className="w-main">
          <div className="w-topbar">
            <button
              className="w-menu"
              aria-label="Menu"
              onClick={() => setMobile(true)}
            >
              <Menu size={21} />
            </button>
            <span>
              {area === "documents" ? "Trabalho" : "Consulta financeira"}
            </span>
          </div>
          <div className="w-content">
            {error && !review && !importing && !preview && (
              <p role="alert" className="e3-notice">
                {error}
              </p>
            )}
            {processingImport && !review && (
              <p role="status" className="e3-import-progress">
                <LoaderCircle size={18} aria-hidden="true" />
                Preparando documentos…
              </p>
            )}
            {success && !review && !processingImport && (
              <p role="status" className="e3-success">
                <span>{success}</span>
                <button
                  className="icon-button"
                  aria-label="Fechar aviso"
                  onClick={() => setSuccess("")}
                >
                  <X size={16} />
                </button>
              </p>
            )}
            {review ? (
              <Review
                key={review}
                id={review}
                origin={area}
                focusMovement={query.get("movement") ?? undefined}
                catalog={catalog}
                onDirtyChange={setUnsaved}
                onDeleted={() => finishDeletion(review)}
                onReimported={(batchId) =>
                  showSubmittedImport(
                    batchId,
                    "Arquivo recebido para nova leitura. Acompanhe a preparação na sua fila.",
                  )
                }
                onCatalog={async () => setCatalog(await organization.catalog())}
                close={() => {
                  navigate({ review: null, movement: null });
                  setRefresh((n) => n + 1);
                }}
                complete={async () => {
                  const q = new URLSearchParams({
                    search,
                    client,
                    status: tab,
                    offset: "0",
                  });
                  let current: WorkPage;
                  let next;
                  do {
                    current = await request<WorkPage>(
                      `/api/pro/document-work?${q}`,
                    );
                    next = current.items.find(
                      (d) =>
                        d.analysis_id !== review &&
                        d.status === "completed" &&
                        ["identity", "pending"].includes(d.work_status),
                    );
                    if (next || current.next_offset === null) break;
                    q.set("offset", String(current.next_offset));
                  } while (true);
                  setQueue({ query: q.toString(), refresh, data: current });
                  navigate({
                    review: next?.analysis_id ?? null,
                    movement: null,
                  });
                }}
                sent={(id) => prepare([id])}
              />
            ) : area === "finance" ? (
              <Finance
                key={`${view}:${client}`}
                catalog={catalog}
                view={view}
                client={client}
                setClient={(id) =>
                  navigate({
                    client: id,
                    from: null,
                    until: null,
                    start: null,
                    end: null,
                    source: null,
                    account: null,
                    q: null,
                    direction: null,
                  })
                }
                open={(id, movement) =>
                  navigate({ review: id, movement: movement ?? null })
                }
              />
            ) : (
              <>
                <div className="w-page-heading">
                  <div>
                    <span className="eyebrow">CENTRAL DE DOCUMENTOS</span>
                    <h1>
                      {tab === "reviewed"
                        ? "Conferidos. Prontos para seguir."
                        : tab === "sent"
                          ? "O trabalho segue conectado."
                          : tab === "all"
                            ? "Seus documentos, em um lugar."
                            : "Menos pendências. Mais feito."}
                    </h1>
                    <p>
                      Identifique, confira e escolha onde utilizar os dados.
                    </p>
                  </div>
                  <button
                    className="button primary"
                    onClick={() => {
                      setError("");
                      setImporting(true);
                    }}
                  >
                    <Upload size={17} />
                    Importar documentos
                  </button>
                </div>
                {tab === "pending" && data && (
                  <NextDocument
                    items={
                      prioritizingImport ? (importedItems ?? []) : data.items
                    }
                    open={(id) => navigate({ review: id })}
                  />
                )}
                <div className="w-filters">
                  <label className="search-field">
                    <Search size={17} />
                    <input
                      aria-label="Buscar documento ou cliente"
                      placeholder="Buscar documento ou cliente…"
                      value={search}
                      onChange={(e) => {
                        setSearch(e.target.value);
                        setOffset(0);
                        setSelected([]);
                      }}
                    />
                  </label>
                  <select
                    aria-label="Filtrar cliente"
                    value={client}
                    onChange={(e) => navigate({ client: e.target.value })}
                  >
                    <option value="">Todos os clientes</option>
                    {catalog.clients.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                  <button
                    className="button"
                    onClick={() => setRefresh((n) => n + 1)}
                  >
                    Atualizar
                  </button>
                </div>
                {selected.length > 0 && (
                  <div className="selection-bar">
                    <strong>
                      {selected.length}{" "}
                      {selected.length === 1 ? "selecionado" : "selecionados"}
                    </strong>
                    <div className="inline-actions">
                      <button
                        className="text-button"
                        onClick={() => setSelected([])}
                      >
                        Limpar seleção
                      </button>
                      <button
                        className="button primary"
                        disabled={busy}
                        onClick={() => prepare(selected)}
                      >
                        <Send size={16} aria-hidden="true" /> Enviar{" "}
                        {selected.length}{" "}
                        {selected.length === 1 ? "documento" : "documentos"} ao
                        Financeiro
                      </button>
                    </div>
                  </div>
                )}
                {activeQueue?.error && (
                  <p role="alert" className="e3-notice">
                    {activeQueue.error}
                  </p>
                )}
                {!data && !activeQueue?.error ? (
                  <p role="status">Carregando documentos…</p>
                ) : (
                  data && (
                    <>
                      <DocumentQueue
                        data={data}
                        tab={tab}
                        selected={selected}
                        select={setSelected}
                        open={(id) => navigate({ review: id })}
                        send={(id) => prepare([id])}
                        busy={busy}
                        onDeleted={(document) =>
                          finishDeletion(document.analysis_id)
                        }
                        original={(d) =>
                          void run(async () =>
                            saveBlob(
                              await centralService.original(
                                d.batch_id,
                                d.job_id,
                              ),
                              d.filename,
                            ),
                          )
                        }
                        clearFilters={() => {
                          setSearch("");
                          navigate({ tab: "all", client: null });
                        }}
                      />
                      <div className="e3-filters">
                        <span>
                          {data.total}{" "}
                          {data.total === 1 ? "documento" : "documentos"}
                        </span>
                        {offset > 0 && (
                          <button
                            className="button"
                            onClick={() => setOffset(Math.max(0, offset - 50))}
                          >
                            Anterior
                          </button>
                        )}
                        {data.next_offset !== null && (
                          <button
                            className="button"
                            onClick={() => setOffset(data.next_offset!)}
                          >
                            Próxima página
                          </button>
                        )}
                      </div>
                    </>
                  )
                )}
              </>
            )}
            {importing && (
              <ImportDocuments
                files={files}
                setFiles={setFiles}
                busy={busy}
                error={error}
                close={() => {
                  setImporting(false);
                  setFiles([]);
                  setError("");
                }}
                submit={() =>
                  void run(async () => {
                    const { batchId } = await upload.createAndSubmit(files, {
                      purpose: "financial_import",
                    });
                    setImporting(false);
                    setFiles([]);
                    showSubmittedImport(
                      batchId,
                      "Arquivos recebidos. Acompanhe a preparação na sua fila.",
                    );
                  })
                }
              />
            )}
            {pendingNavigation && (
              <Modal
                title="Sair da conferência"
                close={() => setPendingNavigation(null)}
              >
                <p>
                  Há alterações ainda não salvas. Descartá-las para continuar?
                </p>
                <div className="w-dialog-actions">
                  <button
                    className="button"
                    onClick={() => setPendingNavigation(null)}
                  >
                    Continuar conferência
                  </button>
                  <button
                    className="button primary"
                    onClick={() => {
                      const next = pendingNavigation;
                      setPendingNavigation(null);
                      setUnsaved(false);
                      performNavigation(next);
                    }}
                  >
                    Descartar e continuar
                  </button>
                </div>
              </Modal>
            )}
            {preview && (
              <Modal
                title="Enviar para a Central Financeira"
                busy={busy}
                close={closePreview}
                returnFocusTo={previewTrigger}
              >
                <p>
                  Confira o destino dos movimentos antes de confirmar o envio.
                </p>
                {preview.documents.map((d) => (
                  <div key={d.analysis_id}>
                    <strong>{d.filename}</strong>
                    <p>
                      {[
                        d.client_name ?? "Cliente a identificar",
                        `${d.movements.length} ${d.movements.length === 1 ? "movimento" : "movimentos"}`,
                        previewPeriod(d.movement_period),
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                    {d.accounts.length > 0 && (
                      <p>
                        {d.accounts
                          .map(({ name, account_number }) =>
                            account_number
                              ? `${name} (${account_number})`
                              : name,
                          )
                          .join(" · ")}
                      </p>
                    )}
                    {d.blockers.map((b) => (
                      <p key={b} className="e3-notice">
                        {importBlockers[b] ??
                          "Confira o documento antes de enviar."}
                      </p>
                    ))}
                  </div>
                ))}
                {error && (
                  <p className="w-error" role="alert">
                    {error}
                  </p>
                )}
                <div className="w-dialog-actions">
                  <button
                    className="button"
                    disabled={busy}
                    onClick={closePreview}
                  >
                    {review ? "Voltar à conferência" : "Cancelar"}
                  </button>
                  <button
                    className="button primary"
                    disabled={busy || !preview.can_confirm}
                    onClick={() =>
                      void run(async () => {
                        const receipt = await centralService.confirm(
                          preview.token,
                          operation,
                        );
                        setPreview(null);
                        setSelected([]);
                        setSuccess(
                          receipt.accepted_count === 1
                            ? "1 movimento enviado ao Financeiro."
                            : `${receipt.accepted_count} movimentos enviados ao Financeiro.`,
                        );
                        navigate({
                          area: "finance",
                          client: preview.documents[0].client_id,
                          review: null,
                        });
                        setRefresh((n) => n + 1);
                      })
                    }
                  >
                    {busy ? "Confirmando…" : "Confirmar envio"}
                  </button>
                </div>
              </Modal>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
