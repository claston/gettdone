"use client";

import Link from "next/link";
import { OfficeDocumentControls, OfficePackage } from "./office-controls";
import { officeService, type RetentionPolicy } from "@/data/office-service";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { DocumentTable, DocumentDialog } from "../pro-v2/document-table";
import { searchDocuments } from "@/domain/document-presentation";
import v2 from "../pro-v2/pro-v2.module.css";
import {
  organizationService,
  type OrganizationCatalog,
  type OrganizationService,
  type OrganizationClient,
} from "@/data/organization-service";
import {
  documentsService,
  type DocumentsService,
  type DocumentsPage as DocumentData,
  type DocumentCategory,
  type DocumentItem,
} from "@/data/documents-service";
import { receivedService } from "@/data/received-statements-service";
import { ConversionOrganization } from "../organization/conversion-organization";
import {
  documentAvailability,
  useAvailableImports,
} from "../use-available-imports";
import { NewConversionForm } from "../new-conversion-form";
import { DocumentConference } from "./document-conference";
import { MonthFilter } from "./month-filter";
import conferenceStyles from "./conference.module.css";
import styles from "./documents.module.css";
import {
  documentCategories,
  documentsUrl,
} from "@/domain/documents-navigation";

export function DocumentsPage({
  clientId = "",
  category = "all",
  batchId = "",
  month = "",
  accountId = "",
  service = documentsService,
  organization = organizationService,
  financialCenterVisible = false,
  initialView,
  v2Presentation = false,
}: {
  v2Presentation?: boolean;
  clientId?: string;
  category?: DocumentCategory;
  batchId?: string;
  month?: string;
  accountId?: string;
  service?: DocumentsService;
  organization?: OrganizationService;
  financialCenterVisible?: boolean;
  initialView?: "conference" | "files" | "delivery";
}) {
  const router = useRouter();
  const [search, setSearch] = useState("");
  const [searchPage, setSearchPage] = useState(0);
  const [officeCompany, setOfficeCompany] = useState("");
  const effectiveClient = clientId || officeCompany;

  const [manualSelection, setManualSelection] = useState<{
    key: string;
    ids: string[];
  } | null>(null);
  const [retention, setRetention] = useState<RetentionPolicy | null>(null);
  const [catalog, setCatalog] = useState<OrganizationCatalog | null>(null);
  const [catalogError, setCatalogError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [pagination, setPagination] = useState<{
    key: string;
    cursors: string[];
  } | null>(null);
  const [upload, setUpload] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [conferenceRevision, setConferenceRevision] = useState(0);
  const [notice, setNotice] = useState("");
  const [operationError, setOperationError] = useState("");
  const [snapshot, setSnapshot] = useState<{
    key: string;
    data?: DocumentData;
    error?: string;
  } | null>(null);
  const client = catalog?.clients.find((c) => c.id === clientId);
  const scoped = Boolean(clientId && clientId !== "unassigned");
  const canConfer = scoped && financialCenterVisible && month !== "unknown";
  const [viewChoice, setViewChoice] = useState<{
    initial: typeof initialView;
    value: "conference" | "files" | "delivery";
  } | null>(null);
  const view =
    viewChoice && viewChoice.initial === initialView
      ? viewChoice.value
      : (initialView ?? "files");
  const setView = (value: "conference" | "files" | "delivery") =>
    setViewChoice({ initial: initialView, value });
  if (viewChoice && viewChoice.initial !== initialView) setViewChoice(null);
  const activeView = view === "conference" && !canConfer ? "files" : view;
  const [selectedDocument, setSelectedDocument] = useState("");
  const [comparison, setComparison] = useState<{
    key: string;
    document: DocumentItem;
  } | null>(null);
  const [detailFor, setDetailFor] = useState<string | null>(null);
  const query = new URLSearchParams({ category });
  if (month) query.set("month", month);
  if (accountId) query.set("account_id", accountId);
  if (batchId) query.set("batch_id", batchId);
  else if (effectiveClient === "unassigned") query.set("unassigned", "true");
  else if (effectiveClient) query.set("client_id", effectiveClient);
  const filterKey = `${query.toString()}:${search.trim()}`;
  const [searchFilter, setSearchFilter] = useState(filterKey);
  if (searchFilter !== filterKey) {
    setSearchFilter(filterKey);
    if (searchPage !== 0) setSearchPage(0);
  }
  // Discard previous-filter state so returning to it starts a fresh list.
  if (pagination && pagination.key !== filterKey) setPagination(null);
  if (comparison && comparison.key !== filterKey) setComparison(null);
  if (detailFor && detailFor !== filterKey) setDetailFor(null);
  const fileDetail = detailFor === filterKey;
  const setFileDetail = (open: boolean) =>
    setDetailFor(open ? filterKey : null);
  const cursors = pagination?.key === filterKey ? pagination.cursors : [""];
  const setCursors = (update: (values: string[]) => string[]) =>
    setPagination({ key: filterKey, cursors: update(cursors) });
  const comparisonDocument =
    comparison?.key === filterKey ? comparison.document : null;
  if (cursors.at(-1)) query.set("cursor", cursors.at(-1)!);
  const request = query.toString();
  const key = `${request}:${search.trim()}`;
  const current = snapshot?.key === key ? snapshot : null;
  const items = useAvailableImports(current?.data?.items, documentAvailability);
  if (current?.data && searchPage > 0 && searchPage * 30 >= items.length)
    setSearchPage(Math.max(0, Math.ceil(items.length / 30) - 1));
  const displayedItems = search.trim()
    ? items.slice(searchPage * 30, (searchPage + 1) * 30)
    : items;
  const ready = (item: DocumentItem) =>
    item.status === "completed" &&
    item.context.client_id === clientId &&
    !item.is_expired &&
    (item.is_bank
      ? item.bank_reviewed
      : item.verification?.status === "verified");
  const selected =
    manualSelection?.key === key
      ? manualSelection.ids
      : items
          .filter(ready)
          .slice(0, 30)
          .map((item) => item.job_id);
  const setSelected = (update: (ids: string[]) => string[]) =>
    setManualSelection({ key, ids: update(selected) });
  const returnTo = documentsUrl(
    clientId,
    category,
    batchId,
    month,
    accountId,
    activeView,
  );
  const selectedFile =
    items.find((item) => item.job_id === selectedDocument) ??
    (v2Presentation ? undefined : items[0]);

  useEffect(() => {
    const abort = new AbortController();
    void officeService
      .retention(abort.signal)
      .then((value) => {
        if (!abort.signal.aborted) setRetention(value);
      })
      .catch(() => {});
    return () => abort.abort();
  }, []);

  useEffect(() => {
    const abort = new AbortController();
    void organization
      .catalog(abort.signal)
      .then((value) => {
        if (!abort.signal.aborted) {
          setCatalog(value);
          setCatalogError("");
        }
      })
      .catch(() => {
        if (!abort.signal.aborted) {
          setCatalog(null);
          setCatalogError(
            "Não foi possível carregar os clientes. Tente novamente.",
          );
        }
      });
    return () => abort.abort();
  }, [organization, attempt]);
  useEffect(() => {
    const abort = new AbortController();
    const timer = window.setTimeout(
      () => {
        const result =
          v2Presentation && search.trim()
            ? searchDocuments(service, request, search, abort.signal).then(
                (items) => ({ items, next_cursor: null }),
              )
            : service.list(request, abort.signal);
        void result
          .then((data) => {
            if (!abort.signal.aborted) setSnapshot({ key, data });
          })
          .catch((caught) => {
            if (!abort.signal.aborted)
              setSnapshot({
                key,
                error:
                  caught instanceof Error && !(caught instanceof TypeError)
                    ? caught.message
                    : "Não foi possível consultar os documentos.",
              });
          });
      },
      search.trim() ? 250 : 0,
    );
    return () => {
      window.clearTimeout(timer);
      abort.abort();
    };
  }, [service, request, key, attempt, search, v2Presentation]);
  useEffect(() => {
    const update = () => {
      if (!upload && document.visibilityState === "visible")
        setAttempt((a) => a + 1);
    };
    window.addEventListener("focus", update);
    const live = current?.data?.items.filter((item) => !item.is_expired) ?? [];
    const remaining = live
      .map((item) => Date.parse(item.expires_at) - Date.now())
      .filter((value) => Number.isFinite(value) && value > 0);
    const timer = remaining.length
      ? window.setTimeout(
          () => setAttempt((a) => a + 1),
          Math.min(...remaining, 2147483647),
        )
      : undefined;
    const poll =
      !upload &&
      live.some((item) =>
        ["uploaded", "queued", "running", "retrying"].includes(item.status),
      )
        ? window.setTimeout(update, 5000)
        : undefined;
    return () => {
      window.removeEventListener("focus", update);
      window.clearTimeout(timer);
      window.clearTimeout(poll);
    };
  }, [current, upload]);
  const refresh = async () => {
    if (refreshing) return;
    setRefreshing(true);
    setNotice("");
    setOperationError("");
    try {
      const result = await receivedService.refresh();
      if (
        result &&
        (result.pending || result.review_required || result.unavailable)
      )
        setNotice(
          "Alguns extratos ainda não estão na Central Financeira. Confira os documentos e seus avisos antes de usar os totais.",
        );
    } catch (caught) {
      setOperationError(
        caught instanceof Error
          ? caught.message
          : "Não foi possível atualizar os documentos.",
      );
    } finally {
      setAttempt((a) => a + 1);
      setConferenceRevision((value) => value + 1);
      setRefreshing(false);
    }
  };
  return (
    <main
      className={
        v2Presentation
          ? `${v2.page} ${v2.documentsPage}`
          : `standard-page ${styles.page}`
      }
    >
      {v2Presentation && (
        <header className={v2.heading}>
          <h1>Documentos</h1>
          <div className={v2.documentActions}>
            {scoped && (
              <>
                {activeView !== "files" && (
                  <button
                    className={v2.button}
                    onClick={() => setView("files")}
                  >
                    Voltar à listagem
                  </button>
                )}
                {canConfer && activeView !== "conference" && (
                  <details>
                    <summary className={v2.button}>Outras consultas</summary>
                    <button
                      className={v2.button}
                      onClick={() => setView("conference")}
                    >
                      Relações documentais
                    </button>
                  </details>
                )}
                {activeView !== "delivery" && (
                  <button
                    className={v2.button}
                    onClick={() => setView("delivery")}
                  >
                    Preparar entrega ZIP
                  </button>
                )}
              </>
            )}
            <button
              className={v2.button}
              disabled={refreshing || upload}
              onClick={() => void refresh()}
            >
              {refreshing ? "Atualizando…" : "Atualizar"}
            </button>
            {!upload && !retention?.read_only && (
              <button
                className={v2.primary}
                disabled={scoped && !client}
                onClick={() => setUpload(true)}
              >
                Enviar documentos
              </button>
            )}
          </div>
        </header>
      )}
      {v2Presentation &&
        retention &&
        !retention.read_only &&
        (retention.retained_while_paid || retention.delete_after) && (
          <details className={v2.retention}>
            <summary>Disponibilidade e retenção</summary>
            <p>
              Seus documentos ficam guardados enquanto o plano estiver pago e
              por 30 dias após o término.
            </p>
          </details>
        )}
      {retention &&
        (!v2Presentation || retention.read_only) &&
        (retention.retained_while_paid || retention.delete_after) && (
          <p role="status" className={styles.notice}>
            {retention.read_only
              ? `Seu plano terminou. Consulte e baixe os documentos até ${new Date(retention.delete_after!).toLocaleDateString("pt-BR")}. Renove para voltar a importar e revisar.`
              : "Seus documentos ficam guardados enquanto o plano estiver pago e por 30 dias após o término."}
          </p>
        )}
      {scoped && !v2Presentation && (
        <>
          <nav className={styles.breadcrumb} aria-label="Localização">
            <Link href="/dashboard">Clientes</Link>
            <span>/</span>
            <span>{client?.name ?? "Cliente selecionado"}</span>
          </nav>
          <header className={styles.clientHeading}>
            <div>
              <h1>{client?.name ?? "Documentos do cliente"}</h1>
              <p>{client?.tax_id}</p>
            </div>
          </header>
          <nav className={styles.tabs} aria-label="Áreas do cliente">
            {canConfer && (
              <button
                aria-pressed={activeView === "conference"}
                onClick={() => setView("conference")}
              >
                Conferência
              </button>
            )}
            <button
              aria-pressed={activeView === "files"}
              onClick={() => setView("files")}
            >
              Arquivos
            </button>
            <button
              aria-pressed={activeView === "delivery"}
              onClick={() => setView("delivery")}
            >
              Entrega
            </button>
            {financialCenterVisible && (
              <Link href={`/financial/${encodeURIComponent(clientId)}`}>
                Central Financeira
              </Link>
            )}
          </nav>
        </>
      )}
      {!v2Presentation && (
        <header
          className={
            activeView === "conference"
              ? styles.conferenceToolbar
              : "page-title"
          }
        >
          {activeView !== "conference" && (
            <div>
              {scoped ? (
                <h2>
                  {activeView === "delivery"
                    ? "Preparar entrega"
                    : "Arquivos recebidos"}
                </h2>
              ) : (
                <h1>Documentos</h1>
              )}
              <p>
                {scoped
                  ? activeView === "delivery"
                    ? "Selecione os arquivos e confira o conteúdo antes de baixar."
                    : "Selecione um arquivo para consultar, conferir ou organizar."
                  : "Consulte os documentos do escritório e organize os arquivos por cliente."}
              </p>
            </div>
          )}
          <div className={styles.actions}>
            <button
              className="secondary-button"
              disabled={refreshing || upload}
              onClick={() => void refresh()}
              aria-label={
                refreshing ? "Atualizando documentos" : "Atualizar documentos"
              }
            >
              {refreshing ? "Atualizando…" : "Atualizar"}
            </button>
            {!upload && !retention?.read_only && (
              <button
                className="primary-button"
                disabled={scoped && !client}
                onClick={() => setUpload(true)}
              >
                Importar documentos
              </button>
            )}
          </div>
        </header>
      )}
      {catalogError && (
        <p role="alert">
          {catalogError}{" "}
          <button
            className="secondary-button"
            onClick={() => setAttempt((a) => a + 1)}
          >
            Tentar novamente
          </button>
        </p>
      )}
      {catalog && !v2Presentation && (
        <details className={styles.clientPicker} open={!scoped}>
          <summary>{scoped ? "Trocar cliente" : "Selecionar cliente"}</summary>
          <div className={styles.fields}>
            <label>
              Cliente
              <select
                value={clientId}
                disabled={upload}
                onChange={(e) =>
                  router.push(documentsUrl(e.target.value, category, "", month))
                }
              >
                <option value="">Todos os clientes</option>
                <option value="unassigned">Sem cliente associado</option>
                {catalog.clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </details>
      )}
      <div
        className={
          v2Presentation
            ? v2.documentFilters
            : `${styles.fields} ${styles.workFilters}`
        }
      >
        {v2Presentation && activeView !== "conference" && (
          <label className={v2.documentSearch}>
            Pesquisar arquivos
            <input
              type="search"
              placeholder="Nome do arquivo"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setSearchPage(0);
              }}
            />
          </label>
        )}
        {v2Presentation && !clientId && (
          <label>
            Empresa
            <select
              value={officeCompany}
              disabled={upload}
              onChange={(event) => {
                setOfficeCompany(event.target.value);
                setSearchPage(0);
              }}
            >
              <option value="">Todas as empresas</option>
              <option value="unassigned">Sem empresa associada</option>
              {catalog?.clients.map((company) => (
                <option key={company.id} value={company.id}>
                  {company.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {v2Presentation && activeView !== "conference" && (
          <label>
            Tipo
            <select
              value={category}
              onChange={(event) => {
                setSearchPage(0);
                router.push(
                  documentsUrl(
                    clientId,
                    event.target.value as DocumentCategory,
                    batchId,
                    month,
                    accountId,
                    activeView,
                  ),
                  { scroll: false },
                );
              }}
            >
              {Object.entries(documentCategories).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        )}
        {v2Presentation && (
          <label>
            Período
            <input
              aria-label="Mês dos documentos"
              type="month"
              value={month === "unknown" ? "" : month}
              onChange={(event) => {
                setSearchPage(0);
                router.push(
                  documentsUrl(
                    clientId,
                    category,
                    batchId,
                    event.target.value,
                    accountId,
                    activeView,
                  ),
                  { scroll: false },
                );
              }}
            />
          </label>
        )}
        {scoped && (
          <label>
            Conta{" "}
            <select
              value={accountId}
              onChange={(e) =>
                router.push(
                  documentsUrl(
                    clientId,
                    category,
                    batchId,
                    month,
                    e.target.value,
                    activeView,
                  ),
                  { scroll: false },
                )
              }
            >
              <option value="">Todas as contas</option>
              {catalog?.accounts
                .filter((account) => account.client_id === clientId)
                .map((account) => (
                  <option key={account.id} value={account.id}>
                    {account.name}
                  </option>
                ))}
            </select>
          </label>
        )}
        {!v2Presentation && (
          <MonthFilter
            month={month}
            onChange={(value) =>
              router.push(
                documentsUrl(
                  clientId,
                  category,
                  batchId,
                  value,
                  accountId,
                  activeView,
                ),
                { scroll: false },
              )
            }
            unknownHref={documentsUrl(
              clientId,
              category,
              batchId,
              "unknown",
              accountId,
              "files",
            )}
            allHref={documentsUrl(
              clientId,
              category,
              batchId,
              "",
              accountId,
              activeView,
            )}
            allLabel={
              activeView === "conference"
                ? "Mês mais recente"
                : "Todos os meses"
            }
          />
        )}
        {v2Presentation && (
          <>
            <Link
              scroll={false}
              className={v2.textButton}
              href={documentsUrl(
                clientId,
                category,
                batchId,
                "unknown",
                accountId,
                activeView,
              )}
              aria-current={month === "unknown" ? "page" : undefined}
            >
              Período a confirmar
            </Link>
            {(search ||
              month ||
              category !== "all" ||
              officeCompany ||
              accountId) && (
              <button
                className={v2.textButton}
                onClick={() => {
                  setSearch("");
                  setSearchPage(0);
                  setOfficeCompany("");
                  router.push(
                    documentsUrl(clientId, "all", batchId, "", "", activeView),
                    { scroll: false },
                  );
                }}
              >
                Limpar filtros
              </button>
            )}
          </>
        )}
      </div>
      {batchId && (
        <div className={styles.notice}>
          <p>
            Arquivos deste envio. Confira o titular e o cliente associado a cada
            documento. Importar não confirma conciliação.
          </p>
          <Link
            href={documentsUrl(clientId, category, "", month, accountId)}
            scroll={false}
          >
            Ver todos os documentos{client ? " do cliente" : ""}
          </Link>
        </div>
      )}
      {notice && (
        <p role="status" className={styles.notice}>
          {notice}
        </p>
      )}
      {operationError && <p role="alert">{operationError}</p>}
      {upload && (
        <NewConversionForm
          importContext={{ clientId: client?.id, clientName: client?.name }}
          onClose={() => setUpload(false)}
        />
      )}
      {activeView === "conference" && (
        <DocumentConference
          key={`${clientId}:${month}:${accountId}:${comparisonDocument?.job_id ?? ""}:${conferenceRevision}`}
          clientId={clientId}
          month={month}
          accountId={accountId}
          returnTo={returnTo}
          initialDocument={comparisonDocument}
        />
      )}
      {activeView !== "conference" && (
        <div className={v2Presentation ? v2.documentResults : styles.results}>
          {!v2Presentation && (
            <nav className={styles.filters} aria-label="Tipos de documento">
              {Object.entries(documentCategories).map(([value, label]) => (
                <Link
                  key={value}
                  scroll={false}
                  href={documentsUrl(
                    clientId,
                    value as DocumentCategory,
                    batchId,
                    month,
                    accountId,
                    activeView,
                  )}
                  aria-current={category === value ? "page" : undefined}
                >
                  {label}
                </Link>
              ))}
            </nav>
          )}
          {!current ? (
            <p role="status">Carregando documentos…</p>
          ) : current.error ? (
            <div role="alert">
              <p>{current.error}</p>
              <button
                className="secondary-button"
                onClick={() => setAttempt((a) => a + 1)}
              >
                Tentar novamente
              </button>
            </div>
          ) : (
            <>
              {activeView === "delivery" ? (
                <div className={styles.list}>
                  {items.map((item) => (
                    <div key={`${item.job_id}:${item.context.version}`}>
                      {scoped && (
                        <label>
                          <input
                            type="checkbox"
                            checked={selected.includes(item.job_id)}
                            disabled={
                              !ready(item) ||
                              (!selected.includes(item.job_id) &&
                                selected.length >= 30)
                            }
                            onChange={(e) =>
                              setSelected((ids) =>
                                e.target.checked
                                  ? [...ids, item.job_id]
                                  : ids.filter((id) => id !== item.job_id),
                              )
                            }
                          />
                          Selecionar {item.filename} para o pacote
                        </label>
                      )}
                      <p className={styles.type}>
                        {item.filename} · {documentCategories[item.category]}
                      </p>
                      {!ready(item) && (
                        <p>
                          Fora da entrega:{" "}
                          {item.status !== "completed"
                            ? "leitura ainda não concluída"
                            : item.context.client_id !== clientId
                              ? "cliente a confirmar"
                              : "revisão da importação pendente"}
                          .
                          {item.review_url && (
                            <Link
                              href={`${item.review_url}?return_to=${encodeURIComponent(returnTo)}`}
                            >
                              {" "}
                              Revisar importação
                            </Link>
                          )}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              ) : v2Presentation ? (
                <>
                  <p className={v2.documentCount}>
                    {displayedItems.length}{" "}
                    {displayedItems.length === 1
                      ? "arquivo nesta página"
                      : "arquivos nesta página"}
                    {search.trim()
                      ? ` · ${items.length} ${items.length === 1 ? "resultado" : "resultados"} na pesquisa`
                      : ""}
                  </p>
                  <DocumentTable
                    items={displayedItems}
                    catalog={catalog}
                    scoped={scoped}
                    onOpen={(item) => {
                      setSelectedDocument(item.job_id);
                      setFileDetail(true);
                    }}
                  />
                  {fileDetail && selectedFile && (
                    <DocumentDialog
                      key={selectedFile.job_id}
                      item={selectedFile}
                      onClose={() => setFileDetail(false)}
                    >
                      {canConfer &&
                        ["receipts", "invoices"].includes(
                          selectedFile.category,
                        ) &&
                        selectedFile.context.client_id === clientId &&
                        selectedFile.status === "completed" && (
                          <button
                            className={v2.button}
                            onClick={() => {
                              setComparison({
                                key: filterKey,
                                document: selectedFile,
                              });
                              setFileDetail(false);
                              setView("conference");
                            }}
                          >
                            Comparar com movimentação
                          </button>
                        )}
                      <DocumentRow
                        contextual
                        item={selectedFile}
                        catalog={catalog}
                        organization={organization}
                        client={batchId ? client : undefined}
                        returnTo={returnTo}
                        readOnly={retention?.read_only}
                        onSaved={() => setAttempt((value) => value + 1)}
                      />
                    </DocumentDialog>
                  )}
                </>
              ) : (
                <div
                  className={`${conferenceStyles.layout} ${fileDetail ? conferenceStyles.detailOpen : ""}`}
                >
                  <div
                    className={conferenceStyles.list}
                    aria-label="Arquivos recebidos"
                  >
                    {items.map((item) => (
                      <button
                        className={conferenceStyles.row}
                        key={item.job_id}
                        aria-pressed={selectedFile?.job_id === item.job_id}
                        onClick={() => {
                          setSelectedDocument(item.job_id);
                          setFileDetail(true);
                        }}
                      >
                        <span className={conferenceStyles.meta}>
                          {documentCategories[item.category]}
                        </span>
                        <strong>{item.filename}</strong>
                        <span className={conferenceStyles.meta}>
                          {item.movement_start_date
                            ? `Data identificada: ${item.movement_start_date.split("-").reverse().join("/")}`
                            : "Período a confirmar"}
                        </span>
                        <span className={conferenceStyles.badge}>
                          {item.status === "completed"
                            ? item.is_bank
                              ? item.bank_reviewed
                                ? "Revisão bancária concluída"
                                : "Revisão bancária pendente"
                              : item.verification?.status === "verified"
                                ? "Conferido manualmente"
                                : item.verification?.status === "attention"
                                  ? "Precisa de atenção"
                                  : item.verification?.status ===
                                      "unprocessable"
                                    ? "Não processável"
                                    : "A conferir"
                            : item.status === "failed"
                              ? "Leitura não concluída"
                              : "Em processamento"}
                        </span>
                      </button>
                    ))}
                  </div>
                  {selectedFile && (
                    <div className={conferenceStyles.detail}>
                      <button
                        className={`secondary-button ${conferenceStyles.back}`}
                        onClick={() => setFileDetail(false)}
                      >
                        Voltar aos arquivos
                      </button>
                      {canConfer &&
                        ["receipts", "invoices"].includes(
                          selectedFile.category,
                        ) &&
                        selectedFile.context.client_id === clientId &&
                        selectedFile.status === "completed" && (
                          <button
                            className="primary-button"
                            onClick={() => {
                              setComparison({
                                key: filterKey,
                                document: selectedFile,
                              });
                              setView("conference");
                            }}
                          >
                            Comparar com movimentação
                          </button>
                        )}
                      <DocumentRow
                        key={`${selectedFile.job_id}:${selectedFile.context.version}`}
                        item={selectedFile}
                        catalog={catalog}
                        organization={organization}
                        client={batchId ? client : undefined}
                        returnTo={returnTo}
                        readOnly={retention?.read_only}
                        onSaved={() => setAttempt((value) => value + 1)}
                      />
                    </div>
                  )}
                </div>
              )}
              {scoped && activeView === "delivery" && (
                <div className={styles.panel}>
                  <OfficePackage
                    key={`${request}:${selected.join(",")}`}
                    clientId={clientId}
                    month={month}
                    jobs={selected}
                  />
                </div>
              )}
              {!items.length && (
                <p>
                  {current.data?.next_cursor
                    ? "Nenhum documento com esses filtros nesta página. Consulte a próxima página."
                    : "Nenhum documento encontrado nesta lista com os filtros selecionados."}
                </p>
              )}
              <div
                className={v2Presentation ? v2.pagination : styles.pagination}
              >
                {v2Presentation && (
                  <span>
                    Página {search.trim() ? searchPage + 1 : cursors.length}
                  </span>
                )}
                {search.trim() && searchPage > 0 && (
                  <button
                    className={v2.button}
                    onClick={() => setSearchPage((page) => page - 1)}
                  >
                    Página anterior
                  </button>
                )}
                {search.trim() && (searchPage + 1) * 30 < items.length && (
                  <button
                    className={v2.button}
                    onClick={() => setSearchPage((page) => page + 1)}
                  >
                    Próxima página
                  </button>
                )}
                {!search.trim() && cursors.length > 1 && (
                  <button
                    className="secondary-button"
                    onClick={() => setCursors((values) => values.slice(0, -1))}
                  >
                    Página anterior
                  </button>
                )}
                {!search.trim() && current.data?.next_cursor && (
                  <button
                    className="secondary-button"
                    onClick={() =>
                      setCursors((values) => [
                        ...values,
                        current.data!.next_cursor!,
                      ])
                    }
                  >
                    Próxima página
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      )}
    </main>
  );
}

function DocumentRow({
  item,
  catalog,
  organization,
  client,
  returnTo,
  onSaved,
  readOnly = false,
  contextual = false,
}: {
  item: DocumentItem;
  catalog: OrganizationCatalog | null;
  organization: OrganizationService;
  client?: OrganizationClient;
  returnTo: string;
  onSaved(): void;
  readOnly?: boolean;
  contextual?: boolean;
}) {
  const expired =
    item.is_expired || ["expired", "unavailable"].includes(item.status);
  const assigned = catalog?.clients.find(
    (value) => value.id === item.context.client_id,
  );
  const account = catalog?.accounts.find(
    (value) => value.id === item.context.account_id,
  );
  return (
    <article className={styles.document} aria-label={item.filename}>
      {!contextual && (
        <>
          <p className={styles.type}>{documentCategories[item.category]}</p>
          <h3>{item.filename}</h3>
        </>
      )}
      <p>
        {assigned?.name ?? "Cliente a confirmar"}
        {account ? ` · conta final ${account.account_number.slice(-4)}` : ""}
      </p>
      {client &&
        item.context.client_id &&
        item.context.client_id !== client.id && (
          <p role="status">
            Este arquivo está associado a outro cliente. Confira o titular na
            revisão da importação.
          </p>
        )}
      {!expired && item.review_url && (
        <Link
          className="primary-button"
          href={`${item.review_url}?return_to=${encodeURIComponent(returnTo)}`}
        >
          {readOnly
            ? "Consultar documento"
            : contextual
              ? "Revisar dados extraídos"
              : "Revisar importação"}
        </Link>
      )}
      {!expired && (
        <details open={contextual || undefined}>
          <summary>Detalhes do documento</summary>
          <ConversionOrganization
            embedded
            compact={contextual}
            item={{ ...item, review_url: null }}
            catalog={catalog ?? { clients: [], accounts: [], periods: [] }}
            service={organization}
            available={Boolean(catalog) && !readOnly}
            showOrganization={!readOnly}
            documentMode
            onSaved={onSaved}
            onCatalogChanged={async () => onSaved()}
          />
          <OfficeDocumentControls
            key={`${item.source}:${item.verification?.version}`}
            item={item}
            onSaved={onSaved}
            reviewInConverter
            originalInParent={contextual}
          />
        </details>
      )}
    </article>
  );
}
