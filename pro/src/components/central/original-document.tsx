"use client";
import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { centralService } from "@/data/central-service";
import styles from "./central.module.css";
const SimplePdfViewer = dynamic(() => import("../simple-pdf-viewer"), {
  ssr: false,
});
export function OriginalDocument({
  batch,
  job,
  filename,
  page = 1,
}: {
  batch: string;
  job: string;
  filename: string;
  page?: number;
}) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{
    blob?: Blob;
    url?: string;
    text?: string;
    error?: string;
  }>({});
  useEffect(() => {
    let active = true;
    let url = "";
    void centralService
      .original(batch, job)
      .then(async (blob) => {
        const text = /\.(csv|ofx|xml)$/i.test(filename)
          ? await blob.text()
          : undefined;
        if (!active) return;
        url = URL.createObjectURL(blob);
        setState({ blob, url, text });
      })
      .catch((e) => {
        if (active) setState({ error: e.message });
      });
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [batch, job, filename, attempt]);
  return (
    <section className={styles.original} aria-label="Documento original">
      <header>
        <strong>{filename}</strong>
        {state.url && (
          <a className={styles.button} href={state.url} download={filename}>
            Baixar original
          </a>
        )}
      </header>
      {state.error ? (
        <div role="alert">
          <p>{state.error}</p>
          <button
            className={styles.button}
            onClick={() => {
              setState({});
              setAttempt((n) => n + 1);
            }}
          >
            Tentar novamente
          </button>
        </div>
      ) : !state.blob ? (
        <p role="status">Carregando original…</p>
      ) : /\.pdf$/i.test(filename) ? (
        <SimplePdfViewer
          blob={state.blob}
          initialPage={page}
          reload={() => {
            setState({});
            setAttempt((n) => n + 1);
          }}
          hint="Confira os lançamentos com o documento original."
        />
      ) : state.text !== undefined ? (
        <pre>{state.text}</pre>
      ) : (
        <p>
          Baixe a planilha original para conferir suas células junto aos dados
          extraídos.
        </p>
      )}
    </section>
  );
}
export function OriginalDialog({
  batch,
  job,
  filename,
  page,
  onClose,
}: Parameters<typeof OriginalDocument>[0] & { onClose(): void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    return () => node?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className={styles.dialog}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      aria-label="Origem da movimentação"
    >
      <header>
        <h2>Origem da movimentação</h2>
        <button className={styles.button} onClick={onClose}>
          Fechar
        </button>
      </header>
      <OriginalDocument
        key={job}
        batch={batch}
        job={job}
        filename={filename}
        page={page}
      />
    </dialog>
  );
}
