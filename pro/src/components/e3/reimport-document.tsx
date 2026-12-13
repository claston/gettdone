"use client";

import { useRef, useState } from "react";
import { RotateCcw } from "lucide-react";
import { createBatchUploadService } from "@/data/batch-upload-service";
import { centralService } from "@/data/central-service";
import { Modal } from "./modal";

const upload = createBatchUploadService({
  apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
});

export function ReimportDocument({
  document,
  busy,
  hasDraft,
  onQueued,
}: {
  document: { batch_id: string; job_id: string; filename: string };
  busy: boolean;
  hasDraft: boolean;
  onQueued(batchId: string): void;
}) {
  const [open, setOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const inFlight = useRef(false);
  const attempt = useRef<{ file: File; operationId: string } | null>(null);

  async function submit() {
    if (busy || hasDraft || inFlight.current) return;
    inFlight.current = true;
    setSubmitting(true);
    setError("");
    try {
      if (!attempt.current) {
        const blob = await centralService.original(
          document.batch_id,
          document.job_id,
        );
        attempt.current = {
          file: new File([blob], document.filename, { type: blob.type }),
          operationId: crypto.randomUUID(),
        };
      }
      const { file, operationId } = attempt.current;
      const { batchId } = await upload.createAndSubmit([file], {
        purpose: "financial_import",
        operationId,
      });
      attempt.current = null;
      setOpen(false);
      onQueued(batchId);
    } catch {
      setError(
        attempt.current
          ? "Não foi possível confirmar a reimportação. Tente novamente."
          : "Não foi possível acessar o arquivo original. Tente novamente.",
      );
    } finally {
      inFlight.current = false;
      setSubmitting(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className="button"
        disabled={busy || submitting}
        onClick={() => {
          setError("");
          setOpen(true);
        }}
      >
        <RotateCcw size={16} aria-hidden="true" />
        Reimportar
      </button>
      {open && (
        <Modal
          title="Reimportar documento"
          close={() => setOpen(false)}
          busy={submitting}
        >
          {hasDraft ? (
            <p>Salve as alterações da conferência antes de reimportar.</p>
          ) : (
            <p>
              O arquivo original será processado de novo e a nova leitura ficará
              na fila para conferência. As correções ficam na versão atual.
            </p>
          )}
          {error && (
            <p role="alert" className="w-error">
              {error}
            </p>
          )}
          <div className="w-dialog-actions">
            <button
              type="button"
              className="button"
              disabled={submitting}
              onClick={() => setOpen(false)}
            >
              {hasDraft ? "Voltar à conferência" : "Cancelar"}
            </button>
            {!hasDraft && (
              <button
                type="button"
                className="button primary"
                disabled={busy || submitting}
                onClick={() => void submit()}
              >
                {submitting ? "Enviando…" : "Reimportar documento"}
              </button>
            )}
          </div>
        </Modal>
      )}
    </>
  );
}
