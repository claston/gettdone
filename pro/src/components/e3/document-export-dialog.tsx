"use client";

import { Download } from "lucide-react";
import { Modal } from "./modal";

export function DocumentExportDialog({
  formats,
  busy,
  disabled = false,
  error,
  notice,
  close,
  onDownload,
}: {
  formats?: readonly string[];
  busy: boolean;
  disabled?: boolean;
  error?: string;
  notice?: string;
  close(): void;
  onDownload(format: "ofx" | "csv" | "xlsx"): void;
}) {
  return (
    <Modal title="Exportar documento como" busy={busy} close={close}>
      <p>Exporte os dados da versão atual deste documento.</p>
      {notice && <p>{notice}</p>}
      <div className="e3-export-options">
        {(
          [
            ["ofx", "OFX"],
            ["csv", "CSV"],
            ["xlsx", "Excel"],
          ] as const
        )
          .filter(([type]) => !formats || formats.includes(type))
          .map(([type, label]) => (
            <button
              key={type}
              className="button"
              disabled={busy || disabled}
              onClick={() => onDownload(type)}
            >
              <Download size={18} />
              {label}
            </button>
          ))}
      </div>
      {error && (
        <p className="w-error" role="alert">
          {error}
        </p>
      )}
    </Modal>
  );
}
