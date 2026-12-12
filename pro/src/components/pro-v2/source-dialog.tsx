"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { createProApiClient } from "@/data/pro-api-client";
import type { CanonicalMovement } from "@/data/financial-center-service";
import styles from "./pro-v2.module.css";

const SimplePdfViewer = dynamic(() => import("../simple-pdf-viewer"), {
  ssr: false,
  loading: () => <p role="status">Preparando visualizador…</p>,
});
const api = createProApiClient({
  apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
});

export function SourceDialog({
  movement,
  onClose,
}: {
  movement: CanonicalMovement;
  onClose(): void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{
    blob?: Blob;
    error?: string;
    attempt: number;
  }>({ attempt: 0 });
  const { batch_id: batch, job_id: job, filename, page } = movement.source;
  const pdf = /\.pdf$/i.test(filename);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  useEffect(() => {
    if (!pdf) return;
    const abort = new AbortController();
    void api
      .request(
        `/api/pro/conversion-batches/${encodeURIComponent(batch)}/jobs/${encodeURIComponent(job)}/document`,
        {
          signal: abort.signal,
          cache: "no-store",
          headers: { Accept: "application/pdf" },
        },
      )
      .then(async (response) => {
        if (!response.ok)
          throw new Error(
            response.status === 404 || response.status === 410
              ? "O documento original não está disponível ou seu prazo de acesso terminou."
              : "Não foi possível carregar o documento original. Tente novamente.",
          );
        return response.blob();
      })
      .then((blob) => {
        if (!abort.signal.aborted) setState({ blob, attempt });
      })
      .catch((error: unknown) => {
        if (!abort.signal.aborted)
          setState({
            error:
              error instanceof Error && !(error instanceof TypeError)
                ? error.message
                : "Não foi possível carregar o documento original. Tente novamente.",
            attempt,
          });
      });
    return () => abort.abort();
  }, [batch, job, pdf, attempt]);
  const current = state.attempt === attempt ? state : undefined;
  return (
    <dialog
      ref={dialog}
      className={styles.sourceDialog}
      aria-labelledby="v2-source-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <header>
        <div>
          <h2 id="v2-source-title">Documento original</h2>
          <p>
            {filename}
            {page ? ` · página ${page}` : ""}
          </p>
        </div>
        <button
          className={styles.iconButton}
          aria-label="Fechar documento original"
          onClick={onClose}
        >
          <X size={20} />
        </button>
      </header>
      <div className={styles.sourceBody}>
        <p className={styles.sourceMovement}>{movement.description}</p>
        {!pdf ? (
          <p>
            A visualização do arquivo original nesta consulta está disponível
            para PDF. Esta movimentação tem origem em {filename}.
          </p>
        ) : current?.error ? (
          <div role="alert">
            <p>{current.error}</p>
            <button
              className={styles.button}
              onClick={() => setAttempt((n) => n + 1)}
            >
              Tentar novamente
            </button>
          </div>
        ) : current?.blob ? (
          <SimplePdfViewer
            key={attempt}
            blob={current.blob}
            initialPage={page ?? 1}
            reload={() => setAttempt((n) => n + 1)}
            hint="Confira a movimentação no documento de origem."
          />
        ) : (
          <p role="status">Carregando documento original…</p>
        )}
      </div>
      <footer>
        <button className={styles.button} onClick={onClose}>
          Voltar às movimentações
        </button>
      </footer>
    </dialog>
  );
}
