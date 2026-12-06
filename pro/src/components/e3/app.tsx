"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Archive,
  CheckCheck,
  Inbox,
  Layers2,
  ListTodo,
  Menu,
  Send,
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
} from "@/data/central-service";
import { useProSession } from "@/components/pro-session-gate";
import { request, saveBlob, type WorkPage } from "./api";
import { Review } from "./review";
import { Finance } from "./finance";
import { Modal } from "./modal";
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
  ["monthly", "Resumo mensal"],
  ["movements", "Movimentações"],
  ["accounts", "Contas bancárias"],
  ["statements", "Extratos"],
] as const;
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
    [data, setData] = useState<WorkPage | null>(null),
    [search, setSearch] = useState(""),
    [offset, setOffset] = useState(0),
    [mobile, setMobile] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [unsaved, setUnsaved] = useState(false),
    [refresh, setRefresh] = useState(0),
    [selected, setSelected] = useState<string[]>([]),
    [preview, setPreview] = useState<ImportPreview | null>(null),
    [operation, setOperation] = useState(""),
    [success, setSuccess] = useState(""),
    [files, setFiles] = useState<File[]>([]),
    [importing, setImporting] = useState(false);
  function navigate(values: Record<string, string | null>) {
    if (
      unsaved &&
      !window.confirm("Descartar as alterações ainda não confirmadas?")
    )
      return;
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
  useEffect(() => {
    const abort = new AbortController();
    organization
      .catalog(abort.signal)
      .then(setCatalog)
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message);
      });
    return () => abort.abort();
  }, [refresh]);
  useEffect(() => {
    if (area !== "documents" || review) return;
    const abort = new AbortController();
    // Clear the previous response while a different server query is in flight.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setData(null);
    setError("");
    const q = new URLSearchParams({
      search,
      client,
      status: tab,
      offset: String(offset),
    });
    request<WorkPage>(`/api/pro/document-work?${q}`, undefined, abort.signal)
      .then(setData)
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message);
      });
    return () => abort.abort();
  }, [area, review, client, tab, search, offset, refresh]);
  useEffect(() => {
    if (
      !data?.items.some(
        (i) => !["completed", "failed", "expired"].includes(i.status),
      )
    )
      return;
    const t = setTimeout(() => setRefresh((n) => n + 1), 3000);
    return () => clearTimeout(t);
  }, [data]);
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
    void run(async () => {
      const result = await centralService.preview(ids);
      setPreview(result);
      setOperation(crypto.randomUUID());
    });
  }
  return (
    <div className="w-app">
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
            <Layers2 size={24} />
            ofxsimples
          </Link>
          <button
            className="w-close-menu"
            aria-label="Fechar navegação"
            onClick={() => setMobile(false)}
          >
            <X />
          </button>
          <div className="w-area-switch">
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
              : views.map(([id, label]) => (
                  <button
                    key={id}
                    className={view === id ? "active" : ""}
                    onClick={() => navigate({ view: id, review: null })}
                  >
                    {label}
                  </button>
                ))}
          </nav>
          <div className="w-sidebar-bottom">
            <p>
              {session.user.name}
              <small>Seu espaço de trabalho</small>
            </p>
            <button onClick={() => void run(session.logout)}>Sair</button>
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
            {error && !importing && !preview && (
              <p role="alert" className="e3-notice">
                {error}
              </p>
            )}
            {success && (
              <p role="status" className="e3-success">
                {success}
              </p>
            )}
            {review ? (
              <Review
                key={review}
                id={review}
                catalog={catalog}
                onDirtyChange={setUnsaved}
                onCatalog={() => setRefresh((n) => n + 1)}
                close={() => {
                  navigate({ review: null });
                  setRefresh((n) => n + 1);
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
                    account: null,
                    q: null,
                    direction: null,
                  })
                }
                open={(id) => navigate({ review: id })}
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
                    data={data}
                    open={(id) => navigate({ review: id })}
                  />
                )}
                <div className="e3-filters">
                  <label>
                    Buscar documento ou cliente
                    <input
                      placeholder="Nome do arquivo ou cliente"
                      value={search}
                      onChange={(e) => {
                        setSearch(e.target.value);
                        setOffset(0);
                        setSelected([]);
                      }}
                    />
                  </label>
                  <label>
                    Cliente
                    <select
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
                  </label>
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
                        <Send size={16} /> Enviar para…
                      </button>
                    </div>
                  </div>
                )}
                {!data && !error ? (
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
                        busy={busy}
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
                    await upload.createAndSubmit(files, {
                      purpose: "financial_import",
                    });
                    setImporting(false);
                    setFiles([]);
                    setSearch("");
                    setSuccess(
                      "Arquivos recebidos. Acompanhe a preparação na sua fila.",
                    );
                    navigate({
                      area: "documents",
                      tab: "pending",
                      client: null,
                      review: null,
                    });
                    setRefresh((n) => n + 1);
                  })
                }
              />
            )}
            {preview && (
              <Modal
                title="Enviar para a Central Financeira"
                busy={busy}
                close={() => {
                  setPreview(null);
                  setError("");
                }}
              >
                <p>
                  Confira os documentos e confirme a inclusão de todos os seus
                  movimentos.
                </p>
                {preview.documents.map((d) => (
                  <div key={d.analysis_id}>
                    <strong>{d.filename}</strong>
                    <p>
                      {d.client_name ?? "Cliente a identificar"} ·{" "}
                      {d.movements.length} movimentos ·{" "}
                      {d.movement_period.start} a {d.movement_period.end}
                    </p>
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
                    onClick={() => setPreview(null)}
                  >
                    Voltar à conferência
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
