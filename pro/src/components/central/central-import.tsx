"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, Check, FileText, Upload } from "lucide-react";
import { createBatchUploadService } from "@/data/batch-upload-service";
import {
  createOrganizationService,
  type OrganizationCatalog,
} from "@/data/organization-service";
import { createHttpWorkspaceRepository } from "@/data/http-workspace-repository";
import { centralService, type ImportPreview } from "@/data/central-service";
import { useWorkspaceController } from "@/components/workspace/use-workspace-controller";
import { TransactionGrid } from "@/components/workspace/transaction-grid";
import { ReviewPanels } from "@/components/workspace/review-panels";
import { RealDocumentViewer } from "@/components/workspace/real-document-viewer";
import { OriginalDocument } from "./original-document";
import { ImportDestination } from "./import-destination";
import { ConfirmImport } from "./confirm-import";
import styles from "./central.module.css";
const organization = createOrganizationService();
export function CentralImport({
  clientId,
  batchId,
  documentId,
}: {
  clientId: string;
  batchId?: string;
  documentId?: string;
}) {
  const [catalog, setCatalog] = useState<OrganizationCatalog | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    void organization
      .catalog(abort.signal)
      .then(setCatalog)
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message);
      });
    return () => abort.abort();
  }, []);
  return (
    <>
      <Link className={styles.back} href={`/central/${clientId}`}>
        <ArrowLeft size={16} /> Movimentações
      </Link>
      <div className={styles.heading}>
        <div>
          <span className={styles.eyebrow}>
            {catalog?.clients.find((c) => c.id === clientId)?.name ?? "Empresa"}
          </span>
          <h1>Importar extratos</h1>
          <p>
            Envie os arquivos, confira os dados e confirme o que deve entrar nas
            movimentações.
          </p>
        </div>
      </div>
      <ol className={styles.steps} aria-label="Etapas da importação">
        <li data-active={!batchId}>1. Enviar</li>
        <li data-active={!!batchId && !confirming}>2. Conferir</li>
        <li data-active={!!batchId && confirming}>3. Confirmar</li>
      </ol>
      {error && (
        <p role="alert" className={styles.notice}>
          {error}
        </p>
      )}
      {catalog && !catalog.clients.some((c) => c.id === clientId) ? (
        <p role="alert">Esta empresa não está disponível para sua conta.</p>
      ) : catalog ? (
        batchId ? (
          <ImportReview
            key={batchId}
            clientId={clientId}
            batchId={batchId}
            documentId={documentId}
            catalog={catalog}
            onConfirmationChange={setConfirming}
          />
        ) : (
          <ImportUpload clientId={clientId} />
        )
      ) : (
        <p role="status">Carregando empresa…</p>
      )}
    </>
  );
}
function ImportUpload({ clientId }: { clientId: string }) {
  const router = useRouter();
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const upload = useMemo(
    () =>
      createBatchUploadService({
        apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
      }),
    [],
  );
  async function send() {
    setBusy(true);
    setError("");
    try {
      const result = await upload.createAndSubmit(files, {
        clientId,
        purpose: "financial_import",
      });
      router.push(
        `/central/${clientId}/importar?batch=${encodeURIComponent(result.batchId)}`,
      );
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Não foi possível enviar os arquivos.",
      );
      setBusy(false);
    }
  }
  return (
    <section className={styles.upload}>
      <Upload size={32} />
      <h2>Selecione seus extratos</h2>
      <p>
        PDF, CSV, XLSX ou OFX. Até 12 arquivos por envio, de uma mesma empresa.
        Você pode enviar diferentes meses.
      </p>
      <label className={styles.filePicker}>
        Escolher arquivos
        <input
          type="file"
          aria-label="Arquivos de extrato"
          multiple
          accept=".pdf,.csv,.xlsx,.ofx"
          disabled={busy}
          onChange={(e) => {
            setFiles(Array.from(e.target.files ?? []));
            setError("");
          }}
        />
      </label>
      <ul>
        {files.map((f, i) => (
          <li key={`${f.name}:${i}`}>
            <FileText size={15} />
            {f.name} · {Math.ceil(f.size / 1024)} KB
          </li>
        ))}
      </ul>
      {error && (
        <p role="alert" className={styles.notice}>
          {error}
        </p>
      )}
      {busy && (
        <p role="status">Enviando e preparando a conferência dos extratos…</p>
      )}
      <button
        className={styles.primary}
        disabled={busy || files.length < 1 || files.length > 12}
        onClick={() => void send()}
      >
        {busy ? "Enviando…" : "Enviar extratos"}
      </button>
      <p className={styles.muted}>
        Nenhuma movimentação será incorporada sem sua confirmação.
      </p>
    </section>
  );
}
function ImportReview({
  clientId,
  batchId,
  documentId,
  catalog,
  onConfirmationChange,
}: {
  clientId: string;
  batchId: string;
  documentId?: string;
  catalog: OrganizationCatalog;
  onConfirmationChange(confirming: boolean): void;
}) {
  const router = useRouter();
  const repository = useMemo(
    () =>
      createHttpWorkspaceRepository({
        apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
      }),
    [],
  );
  const href = useCallback(
    (id: string) =>
      `/central/${clientId}/importar?${new URLSearchParams({ batch: batchId, document: id })}`,
    [clientId, batchId],
  );
  const controller = useWorkspaceController(
    batchId,
    repository,
    documentId,
    "/central",
    2500,
    href,
  );
  const { activeConversion: active, batch } = controller;
  const [page, setPage] = useState(1);
  const [group, setGroup] = useState(false);
  const [excluded, setExcluded] = useState<string[]>([]);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  useEffect(() => {
    onConfirmationChange(preview !== null);
    return () => onConfirmationChange(false);
  }, [preview, onConfirmationChange]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [destinationRevision, setDestinationRevision] = useState(0);
  const saving = ["DIRTY", "SAVING", "ERROR"].includes(controller.saveStatus);
  const selected =
    batch?.conversions.filter(
      (c) =>
        !excluded.includes(c.id) &&
        c.financialLifecycle !== "accepted" &&
        c.financialLifecycle !== "legacy_accepted",
    ) ?? [];
  const all = batch?.conversions ?? [];
  async function prepareReview() {
    const current = (await centralService.preview([active!.analysisId!]))
      .documents[0];
    if (
      current.client_id !== clientId ||
      current.blockers.includes("destination_required")
    )
      throw new Error(
        "Salve a identificação da empresa e das contas antes de concluir a conferência.",
      );
    return current.context_version;
  }
  async function prepareConfirmation() {
    setBusy(true);
    setError("");
    try {
      const result = await centralService.preview(
        selected.map((c) => c.analysisId!),
      );
      setPreview(result);
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Não foi possível preparar a confirmação.",
      );
    } finally {
      setBusy(false);
    }
  }
  if (controller.loadState === "ERROR")
    return (
      <p role="alert">
        {controller.loadError}{" "}
        <button className={styles.button} onClick={controller.retryLoad}>
          Tentar novamente
        </button>
      </p>
    );
  if (!batch || !active) return <p role="status">Carregando importação…</p>;
  if (preview)
    return (
      <ConfirmImport
        preview={preview}
        clientId={clientId}
        omitted={all.length - selected.length}
        onBack={() => {
          setPreview(null);
          void controller.refreshBatch();
        }}
      />
    );
  const editable =
    !!active.analysisId &&
    ["prepared", "candidate"].includes(active.financialLifecycle ?? "");
  const ready = ["READY", "NEEDS_REVIEW", "REVIEWED", "EXPORTED"].includes(
    active.status,
  );
  return (
    <>
      <div className={styles.toolbar}>
        <label>
          Empresa desta importação
          <select
            value={clientId}
            disabled={saving || busy || controller.actionBusy}
            onChange={(e) =>
              router.replace(
                `/central/${e.target.value}/importar?batch=${encodeURIComponent(batchId)}`,
              )
            }
          >
            {catalog.clients.map((c) => (
              <option value={c.id} key={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <span className={styles.muted}>Confirme uma empresa por operação.</span>
      </div>
      <div className={styles.documents} aria-label="Extratos enviados">
        {all.map((c, index) => (
          <div
            className={styles.document}
            data-active={active.id === c.id}
            key={c.id}
          >
            <input
              type="checkbox"
              aria-label={`Incluir ${c.fileName}`}
              disabled={
                c.financialLifecycle === "accepted" ||
                c.financialLifecycle === "legacy_accepted" ||
                busy
              }
              checked={selected.some((item) => item.id === c.id)}
              onChange={(e) =>
                setExcluded((old) =>
                  e.target.checked
                    ? old.filter((id) => id !== c.id)
                    : [...old, c.id],
                )
              }
            />
            <button
              onClick={() => {
                controller.selectConversion(c.id);
                setPage(1);
              }}
            >
              <span>
                {index + 1}. {c.fileName}
              </span>
              <small>
                {c.financialLifecycle === "accepted" ||
                c.financialLifecycle === "legacy_accepted"
                  ? "Incorporado"
                  : c.status === "PROCESSING"
                    ? "Processando…"
                    : c.status === "FAILED"
                      ? "Não foi possível processar"
                      : c.reviewStatus === "REVIEWED"
                        ? "Conferido"
                        : "A conferir"}
              </small>
            </button>
          </div>
        ))}
      </div>
      <section className={styles.reviewHeader}>
        <div>
          <h2>{active.fileName}</h2>
          <p>
            {active.transactionCount}{" "}
            {active.transactionCount === 1 ? "movimentação" : "movimentações"} ·{" "}
            {active.period}
          </p>
        </div>
        <span role="status">
          {controller.saveStatus === "SAVING" ||
          controller.saveStatus === "DIRTY"
            ? "Salvando alterações…"
            : controller.saveStatus === "ERROR"
              ? "Alterações não salvas"
              : "Alterações salvas"}
        </span>
      </section>
      {(error || controller.actionError || controller.refreshError) && (
        <p role="alert" className={styles.notice}>
          {error || controller.actionError || controller.refreshError}
        </p>
      )}
      {controller.saveError && (
        <p role="alert" className={styles.notice}>
          {controller.saveError}{" "}
          <button className={styles.button} onClick={controller.retrySave}>
            Tentar salvar novamente
          </button>
        </p>
      )}
      {active.status === "PROCESSING" ? (
        <section className={styles.empty}>
          <p role="status">
            Processando este extrato. A conferência ficará disponível aqui
            quando a leitura terminar.
          </p>
          <button
            className={styles.button}
            onClick={() => void controller.refreshBatch()}
          >
            Atualizar processamento
          </button>
        </section>
      ) : active.status === "FAILED" ? (
        <section className={styles.notice}>
          <p role="alert">
            {active.errorMessage || "Não foi possível ler este arquivo."}
          </p>
          <button
            className={styles.button}
            disabled={controller.actionBusy}
            onClick={() => void controller.retryConversion()}
          >
            Tentar processar novamente
          </button>
          <p>
            Este arquivo ficará fora das movimentações enquanto não for
            processado e confirmado.
          </p>
        </section>
      ) : ready && editable ? (
        <>
          <ImportDestination
            key={`${active.id}:${destinationRevision}:${controller.saveStatus}`}
            analysisId={active.analysisId!}
            clientId={clientId}
            catalog={catalog}
            disabled={saving || busy || controller.actionBusy}
            onBusyChange={setBusy}
            onSaved={async () => {
              await controller.refreshBatch();
              setDestinationRevision((n) => n + 1);
            }}
          />
          <fieldset
            className={styles.review}
            disabled={busy || controller.actionBusy}
          >
            <ReviewPanels>
              {active.pdf ? (
                <RealDocumentViewer
                  key={active.id}
                  conversion={active}
                  repository={repository}
                  page={page}
                  setPage={setPage}
                  navigation={null}
                  onAvailability={() => {}}
                />
              ) : (
                <OriginalDocument
                  key={active.id}
                  batch={batchId}
                  job={active.id}
                  filename={active.fileName}
                />
              )}
              <TransactionGrid
                conversion={active}
                onUpdate={controller.updateField}
                onAdd={controller.addTransaction}
                onRemove={controller.removeTransaction}
                onRestore={controller.restoreTransaction}
                groupByPage={group}
                onGroupChange={setGroup}
                onSourcePage={setPage}
                onLocateTransaction={(id) => {
                  const row = active.transactions.find((r) => r.id === id);
                  if (row?.sourcePage) setPage(row.sourcePage);
                }}
                activePage={active.pdf ? page : null}
              />
            </ReviewPanels>
          </fieldset>
          <div className={styles.actions}>
            <button
              className={styles.button}
              disabled={!controller.canUndo || busy}
              onClick={controller.undo}
            >
              Desfazer alteração
            </button>
            <button
              className={styles.primary}
              disabled={
                saving ||
                busy ||
                controller.actionBusy ||
                active.reviewStatus === "REVIEWED"
              }
              onClick={() => void controller.markReviewed(prepareReview)}
            >
              <Check size={16} />
              {active.reviewStatus === "REVIEWED"
                ? "Conferência concluída"
                : "Concluir conferência deste extrato"}
            </button>
          </div>
        </>
      ) : (
        <p className={styles.notice}>
          Este resultado não está disponível para uma nova incorporação.
          Consulte as movimentações já registradas e sua origem.
        </p>
      )}
      <footer className={styles.importFooter}>
        <div>
          <strong>
            {selected.length} de {all.length}{" "}
            {all.length === 1 ? "arquivo selecionado" : "arquivos selecionados"}
          </strong>
          <p>Os arquivos desmarcados ficarão fora desta confirmação.</p>
        </div>
        <button
          className={styles.primary}
          disabled={
            busy ||
            saving ||
            controller.actionBusy ||
            !selected.length ||
            selected.some(
              (c) =>
                !c.analysisId ||
                c.status === "PROCESSING" ||
                c.status === "FAILED",
            )
          }
          onClick={() => void prepareConfirmation()}
        >
          {busy ? "Preparando…" : "Conferir e confirmar importação"}
        </button>
      </footer>
    </>
  );
}
