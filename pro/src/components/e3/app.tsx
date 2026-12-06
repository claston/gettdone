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
import { request, saveBlob, statusNames, type WorkPage } from "./api";
import { Review } from "./review";
import { Finance } from "./finance";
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
            {error && (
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
                    <h1>Menos pendências. Mais feito.</h1>
                    <p>
                      Identifique, confira e escolha onde utilizar os dados.
                    </p>
                  </div>
                  <button
                    className="button primary"
                    onClick={() => setImporting((v) => !v)}
                  >
                    Importar documentos
                  </button>
                </div>
                {importing && (
                  <section className="e3-card">
                    <h2>Importar documentos</h2>
                    <p>
                      Selecione até 12 extratos em PDF, OFX, CSV ou XLSX.
                      Identifique o cliente e as contas após o processamento.
                    </p>
                    <input
                      aria-label="Arquivos para importar"
                      type="file"
                      multiple
                      accept=".pdf,.ofx,.csv,.xlsx"
                      disabled={busy}
                      onChange={(e) =>
                        setFiles(Array.from(e.target.files ?? []))
                      }
                    />
                    <p>{files.map((f) => f.name).join(" · ")}</p>
                    <button
                      className="button primary"
                      disabled={busy || files.length < 1 || files.length > 12}
                      onClick={() =>
                        void run(async () => {
                          await upload.createAndSubmit(files, {
                            purpose: "financial_import",
                          });
                          setImporting(false);
                          setFiles([]);
                          setSuccess(
                            "Arquivos recebidos. Acompanhe a preparação na sua fila.",
                          );
                          setRefresh((n) => n + 1);
                        })
                      }
                    >
                      {busy ? "Enviando…" : "Importar"}
                    </button>
                  </section>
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
                  {selected.length > 0 && (
                    <button
                      className="button primary"
                      disabled={busy}
                      onClick={() => prepare(selected)}
                    >
                      Enviar para… ({selected.length})
                    </button>
                  )}
                </div>
                {!data && !error ? (
                  <p role="status">Carregando documentos…</p>
                ) : (
                  data && (
                    <>
                      <div className="e3-table">
                        <table>
                          <thead>
                            <tr>
                              <th>Selecionar</th>
                              <th>Documento</th>
                              <th>Cliente</th>
                              <th>Próxima ação</th>
                            </tr>
                          </thead>
                          <tbody>
                            {data.items.map((d) => (
                              <tr key={d.job_id}>
                                <td>
                                  <input
                                    type="checkbox"
                                    aria-label={`Selecionar ${d.filename}`}
                                    disabled={
                                      d.work_status !== "reviewed" ||
                                      !d.analysis_id
                                    }
                                    checked={selected.includes(
                                      d.analysis_id ?? "",
                                    )}
                                    onChange={(e) =>
                                      setSelected((old) =>
                                        e.target.checked
                                          ? [...old, d.analysis_id!]
                                          : old.filter(
                                              (x) => x !== d.analysis_id,
                                            ),
                                      )
                                    }
                                  />
                                </td>
                                <td>
                                  {d.analysis_id ? (
                                    <button
                                      onClick={() =>
                                        navigate({ review: d.analysis_id })
                                      }
                                    >
                                      {d.filename}
                                    </button>
                                  ) : (
                                    d.filename
                                  )}
                                </td>
                                <td>{d.client_name ?? "A identificar"}</td>
                                <td>
                                  {d.status === "failed"
                                    ? "Não foi possível extrair os dados"
                                    : statusNames[d.work_status]}
                                  {d.work_status === "unsupported" && (
                                    <p>
                                      Este documento não possui movimentos
                                      preparados para envio ao Financeiro.
                                      <button
                                        className="button"
                                        disabled={busy}
                                        onClick={() =>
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
                                      >
                                        Baixar original
                                      </button>
                                    </p>
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      {data.total === 0 && (
                        <div className="e3-card">
                          Nenhum documento neste filtro. Importe um extrato ou
                          ajuste sua busca.
                        </div>
                      )}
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
            {preview && (
              <section
                className="e3-card"
                role="region"
                aria-label="Confirmar envio"
              >
                <h2>Enviar para a Central Financeira</h2>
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
                <div className="e3-filters">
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
              </section>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
