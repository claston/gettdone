"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import dynamic from "next/dynamic";
import { FileText, X } from "lucide-react";
import type { DocumentItem } from "@/data/documents-service";
import type { OrganizationCatalog } from "@/data/organization-service";
import { createProApiClient } from "@/data/pro-api-client";
import { saveOfficeFile } from "@/data/office-service";
import { documentKind, documentState } from "@/domain/document-presentation";
import styles from "./pro-v2.module.css";

const Pdf = dynamic(() => import("../simple-pdf-viewer"), { ssr: false });
const api = createProApiClient({
  apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
});
const date = (value: string) =>
  value.includes("T")
    ? new Date(value).toLocaleDateString("pt-BR")
    : value.split("-").reverse().join("/");

export function DocumentTable({
  items,
  catalog,
  scoped,
  onOpen,
}: {
  items: DocumentItem[];
  catalog: OrganizationCatalog | null;
  scoped: boolean;
  onOpen(item: DocumentItem): void;
}) {
  return (
    <div
      className={styles.tableScroll}
      role="region"
      aria-label="Tabela de documentos"
      tabIndex={0}
    >
      <table className={`${styles.table} ${styles.documentTable}`}>
        <thead>
          <tr>
            <th>Arquivo</th>
            <th>Tipo</th>
            {!scoped && <th>Empresa</th>}
            <th>Período / data</th>
            <th>Situação</th>
            <th>
              <span className={styles.srOnly}>Ações</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.job_id}>
              <td>
                <button
                  className={styles.fileName}
                  onClick={() => onOpen(item)}
                >
                  <FileText size={18} />
                  <span>{item.filename}</span>
                </button>
              </td>
              <td>{documentKind(item)}</td>
              {!scoped && (
                <td>
                  {catalog?.clients.find(
                    (client) => client.id === item.context.client_id,
                  )?.name ?? "Empresa a confirmar"}
                </td>
              )}
              <td className={styles.date}>
                {item.movement_start_date ? (
                  <>
                    {date(item.movement_start_date)}
                    {item.movement_end_date &&
                      item.movement_end_date !== item.movement_start_date && (
                        <>
                          <br />a {date(item.movement_end_date)}
                        </>
                      )}
                  </>
                ) : (
                  <>
                    Enviado em {date(item.created_at)}
                    <small>Período a confirmar</small>
                  </>
                )}
              </td>
              <td>
                {documentState(item).map((state, index) =>
                  index ? (
                    <small key={state}>{state}</small>
                  ) : (
                    <span key={state}>{state}</span>
                  ),
                )}
                {!item.is_expired && !item.expires_at.startsWith("9999-") && (
                  <small>Disponível até {date(item.expires_at)}</small>
                )}
              </td>
              <td>
                <button
                  className={styles.textButton}
                  onClick={() => onOpen(item)}
                  aria-label={`Consultar ${item.filename}`}
                >
                  Consultar
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function DocumentDialog({
  item,
  children,
  onClose,
}: {
  item: DocumentItem;
  children: ReactNode;
  onClose(): void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [preview, setPreview] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [blob, setBlob] = useState<Blob>();
  const [mobilePanel, setMobilePanel] = useState<"data" | "original">("data");
  const abort = useRef<AbortController | null>(null);
  const available =
    !item.is_expired && !["unavailable", "expired"].includes(item.status);
  const pdf = /\.pdf$/i.test(item.filename) && available;
  useEffect(() => {
    const element = dialog.current;
    const opener = document.activeElement as HTMLElement | null;
    element?.showModal();
    return () => {
      abort.current?.abort();
      element?.close();
      opener?.focus({ preventScroll: true });
    };
  }, []);
  async function original(download: boolean) {
    setBusy(true);
    setError("");
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    try {
      // Always reauthorize downloads; retained browser bytes are only a viewer cache.
      const response = await api.request(
        `/api/pro/conversion-batches/${encodeURIComponent(item.batch_id)}/jobs/${encodeURIComponent(item.job_id)}/document`,
        {
          signal: controller.signal,
          cache: "no-store",
          headers: { Accept: "application/pdf" },
        },
      );
      if (!response.ok)
        throw new Error(
          response.status === 404 || response.status === 410
            ? "O original está indisponível ou seu prazo de acesso terminou."
            : "Não foi possível abrir o original. Tente novamente.",
        );
      const value = await response.blob();
      if (controller.signal.aborted) return;
      if (download) saveOfficeFile(value, item.filename);
      else {
        setBlob(value);
        setPreview(true);
        setMobilePanel("original");
        setAttempt((n) => n + 1);
      }
    } catch (caught) {
      if (!controller.signal.aborted)
        setError(
          caught instanceof Error && !(caught instanceof TypeError)
            ? caught.message
            : "Não foi possível abrir o original. Tente novamente.",
        );
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      className={`${styles.sourceDialog} ${styles.documentDialog}`}
      aria-label={`Documento: ${item.filename}`}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <header>
        <div>
          <h2>Conferência documental</h2>
          <p>{item.filename}</p>
        </div>
        <button
          className={styles.iconButton}
          aria-label="Fechar documento"
          onClick={onClose}
        >
          <X size={20} />
        </button>
      </header>
      <div className={styles.documentBody}>
        <nav className={styles.documentTabs} aria-label="Consulta do documento">
          <button
            className={styles.button}
            aria-pressed={mobilePanel === "data"}
            onClick={() => setMobilePanel("data")}
          >
            Dados do documento
          </button>
          <button
            className={styles.button}
            aria-pressed={mobilePanel === "original"}
            onClick={() => setMobilePanel("original")}
          >
            Original
          </button>
        </nav>
        <div className={styles.documentSplit} data-panel={mobilePanel}>
          <section
            className={styles.documentFields}
            aria-label="Identificação e conferência"
          >
            {children}
          </section>
          <section
            className={styles.documentOriginal}
            aria-label="Original do documento"
          >
            <div className={styles.documentActions}>
              {pdf && (
                <>
                  <button
                    className={styles.button}
                    disabled={busy}
                    onClick={() =>
                      preview ? setPreview(false) : void original(false)
                    }
                  >
                    {preview ? "Fechar prévia" : "Ver PDF original"}
                  </button>
                  <button
                    className={styles.button}
                    disabled={busy}
                    onClick={() => void original(true)}
                  >
                    Baixar original
                  </button>
                </>
              )}
            </div>
            {error && <p role="alert">{error}</p>}
            {busy && <p role="status">Carregando original…</p>}
            {!available && (
              <p role="status">
                O documento está indisponível para consulta e download.
              </p>
            )}
            {available && (
              <p>
                {item.expires_at.startsWith("9999-")
                  ? "Guardado enquanto o plano estiver pago."
                  : `Disponível até ${new Date(item.expires_at).toLocaleString("pt-BR")}.`}
              </p>
            )}
            {available && preview && blob && (
              <Pdf
                key={attempt}
                blob={blob}
                initialPage={1}
                reload={() => void original(false)}
                hint="Consulte o documento original."
              />
            )}
            {!preview && available && (
              <p>
                {pdf
                  ? "Abra o PDF para comparar com os dados do documento."
                  : "A visualização do original neste formato não está disponível."}
              </p>
            )}
          </section>
        </div>
      </div>
      <footer>
        <button className={styles.button} onClick={onClose}>
          Voltar aos documentos
        </button>
      </footer>
    </dialog>
  );
}
