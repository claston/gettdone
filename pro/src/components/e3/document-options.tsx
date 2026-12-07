"use client";

import { useRef, useState } from "react";
import { Ellipsis } from "lucide-react";
import { request, type DocumentDeletionTarget } from "./api";
import { ImportReference } from "./import-reference";
import { Modal } from "./modal";
import { PrivacySettings } from "./privacy-settings";

const blockMessage = {
  sent: "Este documento já foi enviado ao Financeiro. A exclusão está bloqueada.",
  linked:
    "Este documento está vinculado a um lançamento e precisa permanecer disponível para consulta.",
  processing: "Aguarde o processamento terminar para excluir este documento.",
};

export function DocumentOptions({
  document,
  hasDraft = false,
  busy = false,
  showPrivacy = false,
  descriptionId,
  onDeleted,
}: {
  document: DocumentDeletionTarget;
  hasDraft?: boolean;
  busy?: boolean;
  showPrivacy?: boolean;
  descriptionId?: string;
  onDeleted?(): void;
}) {
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const details = useRef<HTMLDetailsElement>(null);
  const submitted = useRef(false);
  const canDelete = document.delete_blocker !== undefined && !!onDeleted;
  if (!canDelete && !showPrivacy) return null;

  const blocked = document.delete_blocker
    ? blockMessage[document.delete_blocker]
    : hasDraft
      ? "Salve ou descarte as alterações da conferência antes de excluir o documento."
      : null;

  function closeMenu() {
    if (!details.current) return;
    details.current.open = false;
    details.current.querySelector("summary")?.focus();
  }

  async function remove() {
    if (!onDeleted || blocked || busy || submitted.current) return;
    submitted.current = true;
    setPending(true);
    setError("");
    try {
      await request(
        `/api/pro/document-work/jobs/${encodeURIComponent(document.job_id)}/delete`,
        {
          expected_version: document.version ?? null,
        },
      );
      setOpen(false);
      onDeleted();
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : "Não foi possível confirmar a exclusão. Tente novamente.",
      );
    } finally {
      submitted.current = false;
      setPending(false);
    }
  }

  return (
    <div className="e3-document-options">
      <details ref={details}>
        <summary
          className="icon-button"
          aria-label={`Opções para ${document.filename}`}
          aria-describedby={descriptionId}
        >
          <Ellipsis size={20} aria-hidden="true" />
        </summary>
        <div className="e3-document-menu">
          {showPrivacy && (
            <PrivacySettings className="button" onOpen={closeMenu} />
          )}
          {canDelete && (
            <button
              className="button e3-delete-action"
              type="button"
              disabled={busy}
              onClick={() => {
                closeMenu();
                setError("");
                setOpen(true);
              }}
            >
              Excluir documento
            </button>
          )}
        </div>
      </details>
      {open && (
        <Modal
          title="Excluir documento"
          busy={pending}
          close={() => setOpen(false)}
        >
          <div>
            <strong className="e3-delete-filename">{document.filename}</strong>
            <p>
              <ImportReference
                timestamp={document.created_at}
                jobId={document.job_id}
              />
            </p>
          </div>
          <p>
            {blocked ??
              "O arquivo original, os lançamentos desta importação e as correções salvas serão apagados. A exclusão é definitiva."}
          </p>
          {error && (
            <p role="alert" className="w-error">
              {error}
            </p>
          )}
          <div className="w-dialog-actions">
            <button
              type="button"
              className="button"
              disabled={pending}
              onClick={() => setOpen(false)}
            >
              {blocked ? "Fechar" : "Cancelar"}
            </button>
            {!blocked && (
              <button
                type="button"
                className="button e3-delete-confirm"
                disabled={pending || busy}
                onClick={() => void remove()}
              >
                {pending ? "Excluindo…" : "Excluir definitivamente"}
              </button>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}
