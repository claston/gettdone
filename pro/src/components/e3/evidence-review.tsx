"use client";
import { useEffect, useState } from "react";
import { Check, ChevronLeft, Download, RefreshCw } from "lucide-react";
import {
  mapDocumentReview,
  type ApiAnalysis,
} from "@/data/http-workspace-repository";
import {
  createOrganizationService,
  type ConversionContext,
  type DocumentClientDraft,
  type OrganizationCatalog,
} from "@/data/organization-service";
import { DocumentTypeControl } from "@/components/workspace/document-type-control";
import { DocumentEvidenceReview } from "@/components/workspace/document-evidence-review";
import { FinancialReportReview } from "@/components/workspace/financial-report-review";
import { Original } from "./original";
import { request, download, type DocumentDeletionTarget } from "./api";
import { NEW_DOCUMENT_CLIENT, Registration } from "./registration";
import { ReimportDocument } from "./reimport-document";
import { DocumentOptions } from "./document-options";
import { ImportReference } from "./import-reference";

export type EvidenceDocument = {
  review_only: true;
  analysis_id: string;
  job_id: string;
  batch_id: string;
  filename: string;
  analysis: ApiAnalysis;
  context: ConversionContext;
  reviewed: boolean;
  imported_at: string;
} & Pick<DocumentDeletionTarget, "delete_blocker">;
const organization = createOrganizationService();
export function EvidenceReview({
  initial,
  catalog,
  close,
  complete,
  onDirtyChange,
  onCatalog,
  onReimported,
  onDeleted,
}: {
  initial: EvidenceDocument;
  catalog: OrganizationCatalog;
  close(): void;
  complete?(): Promise<void>;
  onDirtyChange?(value: boolean): void;
  onCatalog(): void | Promise<void>;
  onReimported?(batchId: string): void;
  onDeleted?(): void;
}) {
  const [doc, setDoc] = useState(initial),
    [client, setClient] = useState(initial.context.client_id ?? ""),
    [newClient, setNewClient] = useState<DocumentClientDraft>(),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [conflict, setConflict] = useState(false),
    [original, setOriginal] = useState(false),
    [registration, setRegistration] = useState<HTMLButtonElement | null>(null),
    [pendingType, setPendingType] = useState<Record<string, unknown> | null>(
      null,
    );
  const dirty =
    !!registration || client !== (doc.context.client_id ?? "") || !!pendingType;
  useEffect(() => {
    onDirtyChange?.(dirty);
    const leaving = (event: BeforeUnloadEvent) => {
      if (dirty) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", leaving);
    return () => {
      onDirtyChange?.(false);
      window.removeEventListener("beforeunload", leaving);
    };
  }, [dirty, onDirtyChange]);
  async function run(action: () => Promise<unknown>, next = false) {
    setBusy(true);
    setError("");
    try {
      await action();
      const latest = await request<EvidenceDocument>(
        `/api/pro/document-work/${doc.analysis_id}/review`,
      );
      setDoc(latest);
      setClient(latest.context.client_id ?? "");
      setNewClient(undefined);
      setRegistration(null);
      setPendingType(null);
      setConflict(false);
      if (next) await complete?.();
      return true;
    } catch (failure) {
      if (
        failure &&
        typeof failure === "object" &&
        "status" in failure &&
        failure.status === 409
      ) {
        setConflict(true);
      }
      setError(
        failure instanceof Error
          ? failure.message
          : "Não foi possível salvar a conferência.",
      );
      return false;
    } finally {
      setBusy(false);
    }
  }
  async function changeType(type: string) {
    const body = pendingType ?? {
      edits: [],
      document_type: type,
      operation_id: crypto.randomUUID(),
      batch_id: doc.batch_id,
      job_id: doc.job_id,
      expected_updated_at: doc.analysis.updated_at,
    };
    setPendingType(body);
    const saved = await run(async () => {
      try {
        await request(`/api/pro/convert-edits/${doc.analysis_id}`, body);
      } catch (failure) {
        if (
          failure &&
          typeof failure === "object" &&
          "status" in failure &&
          failure.status === 409
        ) {
          setPendingType(null);
          throw failure;
        }
        if (
          failure &&
          typeof failure === "object" &&
          "status" in failure &&
          typeof failure.status === "number" &&
          failure.status >= 400 &&
          failure.status < 500
        ) {
          setPendingType(null);
          throw failure;
        }
        try {
          await request(
            `/api/pro/convert-edits/${doc.analysis_id}/operations/${body.operation_id}`,
          );
        } catch {
          throw failure;
        }
      }
    });
    if (!saved)
      throw new Error(
        "Não foi possível confirmar a alteração. Seu documento continua disponível para consulta.",
      );
  }
  const conversion = mapDocumentReview(doc.analysis, doc),
    report = conversion.financialDocument!;
  const kind = report.document_type;
  return (
    <div className="w-review">
      <header className="w-review-header">
        <button className="button" disabled={busy} onClick={close}>
          <ChevronLeft size={17} />
          Voltar à fila
        </button>
        <div>
          <strong>{doc.filename}</strong>
          <small>
            {catalog.clients.find((c) => c.id === doc.context.client_id)
              ?.name ?? "Cliente a identificar"}
          </small>
          <small>
            <ImportReference timestamp={doc.imported_at} jobId={doc.job_id} />
          </small>
        </div>
        <div className="e3-review-actions">
          <button
            className="button"
            disabled={busy || (dirty && !conflict)}
            onClick={() => void run(async () => {})}
          >
            <RefreshCw size={16} />
            Atualizar
          </button>
          {onReimported && (
            <ReimportDocument
              document={doc}
              busy={busy}
              hasDraft={dirty}
              onQueued={onReimported}
            />
          )}
          {report.export.available_formats.includes("xlsx") && (
            <button
              className="button"
              disabled={busy || dirty}
              onClick={() =>
                void run(() =>
                  download(
                    `/convert-report/${doc.analysis_id}?format=xlsx`,
                    doc.filename.replace(/\.[^.]+$/, ".xlsx"),
                  ),
                )
              }
            >
              <Download size={16} />
              Exportar Excel
            </button>
          )}
          <DocumentOptions
            document={{ ...doc, created_at: doc.imported_at }}
            busy={busy}
            hasDraft={dirty}
            showPrivacy
            onDeleted={onDeleted}
          />
        </div>
      </header>
      <div className="w-mobile-tabs">
        <button
          className={!original ? "active" : ""}
          onClick={() => setOriginal(false)}
        >
          Dados
        </button>
        <button
          className={original ? "active" : ""}
          onClick={() => setOriginal(true)}
        >
          Original
        </button>
      </div>
      <div className="w-review-grid">
        <section
          className={`w-review-data ${!original ? "mobile-active" : ""}`}
          aria-label="Dados do documento"
        >
          <div className="w-review-intro">
            <span className="eyebrow">CONFERÊNCIA DO DOCUMENTO</span>
            <h1>Confira os dados com o original</h1>
            <p>
              Este documento permanece organizado para consulta. Sua conferência
              não cria movimentos bancários nem confirma pagamento.
            </p>
          </div>
          <div className="w-identification">
            <label>
              Cliente
              <select
                aria-label="Cliente"
                value={client}
                disabled={busy || !!pendingType || !!registration}
                onChange={(event) => {
                  setClient(event.target.value);
                  setNewClient(undefined);
                }}
              >
                <option value="">Identificar cliente</option>
                {catalog.clients.map((c) => (
                  <option value={c.id} key={c.id}>
                    {c.name}
                  </option>
                ))}
                {newClient && (
                  <option value={NEW_DOCUMENT_CLIENT}>
                    {newClient.name} · Novo cadastro
                  </option>
                )}
              </select>
            </label>
          </div>
          {client !== (doc.context.client_id ?? "") && (
            <button
              className="button"
              disabled={busy || conflict || !client || !!registration}
              onClick={async () => {
                const saved = await run(() =>
                  organization.organize(doc.batch_id, doc.job_id, {
                    ...doc.context,
                    client_id: newClient ? null : client,
                    account_id: null,
                    period_ids: [],
                    new_client: newClient,
                  }),
                );
                if (saved) {
                  try {
                    await onCatalog();
                  } catch {
                    setError(
                      "A identificação foi salva. Atualize a página para ver os cadastros.",
                    );
                  }
                }
              }}
            >
              Salvar identificação
            </button>
          )}
          <button
            className="text-button"
            disabled={busy || !!pendingType || !!registration}
            aria-expanded={!!registration}
            onClick={(event) => setRegistration(event.currentTarget)}
          >
            Cadastrar cliente
          </button>
          {registration && (
            <Registration
              kind="client"
              batchId={doc.batch_id}
              jobId={doc.job_id}
              clients={catalog.clients}
              close={() => setRegistration(null)}
              returnFocusTo={registration}
              useExisting={(id) => {
                setClient(id);
                setNewClient(undefined);
              }}
              useDraft={(draft) => {
                setClient(NEW_DOCUMENT_CLIENT);
                setNewClient(draft);
              }}
            />
          )}
          <DocumentTypeControl
            conversion={conversion}
            disabled={busy || dirty}
            onChange={changeType}
          />
          {["bank_receipt", "fiscal_invoice", "support_document"].includes(
            kind,
          ) ? (
            <DocumentEvidenceReview report={report} />
          ) : (
            <FinancialReportReview report={report} />
          )}
          <details className="e3-history-event">
            <summary>Histórico da importação</summary>
            <p>
              Importado em {new Date(doc.imported_at).toLocaleString("pt-BR")}.
              O original permanece preservado.
            </p>
            {doc.reviewed && <p>Documento conferido na versão atual.</p>}
          </details>
        </section>
        <section
          className={`w-review-original ${original ? "mobile-active" : ""}`}
        >
          <Original
            batch={doc.batch_id}
            job={doc.job_id}
            filename={doc.filename}
            selectText={!!registration}
          />
        </section>
      </div>
      <footer className="w-review-footer">
        <div>
          {error ? (
            <p className="w-error" role="alert">
              {error}
            </p>
          ) : (
            <span>
              {busy
                ? "Salvando…"
                : doc.reviewed
                  ? "Documento conferido"
                  : "Confira os dados antes de confirmar"}
            </span>
          )}
        </div>
        {pendingType && error && (
          <button
            className="button"
            disabled={busy}
            onClick={() =>
              void changeType(String(pendingType.document_type)).catch(() => {})
            }
          >
            Tentar salvar novamente
          </button>
        )}
        {!doc.reviewed && (
          <button
            className="button primary"
            disabled={busy || dirty || !doc.context.client_id}
            onClick={() =>
              void run(
                () =>
                  request(
                    `/api/pro/conversion-batches/${doc.batch_id}/jobs/${doc.job_id}/review`,
                    {
                      preparation_context_version: doc.context.version,
                      expected_updated_at: doc.analysis.updated_at,
                    },
                  ),
                true,
              )
            }
          >
            <Check size={17} />
            Concluir conferência e avançar
          </button>
        )}
        {doc.reviewed && (
          <button className="button" disabled={busy} onClick={close}>
            Voltar à fila
          </button>
        )}
      </footer>
    </div>
  );
}
