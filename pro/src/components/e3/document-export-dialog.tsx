"use client";

import { Download } from "lucide-react";
import { useId } from "react";
import { Modal } from "./modal";

export function DocumentExportDialog({
  formats,
  busy,
  disabled = false,
  error,
  notice,
  ofxBalanceUnconfirmed,
  close,
  onDownload,
}: {
  formats?: readonly string[];
  busy: boolean;
  disabled?: boolean;
  error?: string;
  notice?: string;
  ofxBalanceUnconfirmed?: boolean;
  close(): void;
  onDownload(format: "ofx" | "csv" | "xlsx"): void;
}) {
  const noticeId = useId();
  const warnOfx = ofxBalanceUnconfirmed && (!formats || formats.includes("ofx"));
  return (
    <Modal title="Exportar documento como" busy={busy} close={close}>
      <p>Exporte os dados da versão atual deste documento.</p>
      {notice && <p>{notice}</p>}
      {warnOfx && (
        <div className="w-notice" id={noticeId} role="note">
          Não foi possível confirmar o saldo final. Alguns sistemas contábeis
          podem não aceitar o arquivo OFX sem essa informação. Confira o extrato
          original ou use Excel ou CSV.
        </div>
      )}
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
              aria-describedby={type === "ofx" && warnOfx ? noticeId : undefined}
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
