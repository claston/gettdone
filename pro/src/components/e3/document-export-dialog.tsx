"use client";

import { Download } from "lucide-react";
import { useId } from "react";
import { ofxReimportNotice } from "@/domain/review-warnings";
import { Modal } from "./modal";

export function DocumentExportDialog({
  formats,
  busy,
  disabled = false,
  error,
  notice,
  statementScope,
  ofxBalanceUnconfirmed,
  noActivity,
  close,
  onDownload,
}: {
  formats?: readonly string[];
  busy: boolean;
  disabled?: boolean;
  error?: string;
  notice?: string;
  statementScope?: string;
  ofxBalanceUnconfirmed?: boolean;
  noActivity?: boolean;
  close(): void;
  onDownload(format: "ofx" | "csv" | "xlsx"): void;
}) {
  const noticeId = useId();
  const scopeId = useId();
  const reimportId = useId();
  const offersOfx = !formats || formats.includes("ofx");
  const warnOfx = ofxBalanceUnconfirmed && offersOfx;
  const showReimport = offersOfx && !noActivity;
  const descriptions = [statementScope && scopeId, warnOfx && noticeId, showReimport && reimportId]
    .filter(Boolean)
    .join(" ");
  return (
    <Modal title="Exportar documento como" busy={busy} close={close}>
      <p>Exporte os dados da versão atual deste documento.</p>
      {statementScope && <p role="note" id={scopeId}>{statementScope}</p>}
      {notice && <p>{notice}</p>}
      {warnOfx && (
        <div className="w-notice" id={noticeId} role="note">
          Não foi possível confirmar o saldo final. Alguns sistemas contábeis
          podem não aceitar o arquivo OFX sem essa informação. Confira o extrato
          original ou use Excel ou CSV.
        </div>
      )}
      {showReimport && (
        <small id={reimportId} className="ofx-reimport-note">
          {ofxReimportNotice}
        </small>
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
              aria-describedby={type === "ofx" ? descriptions || undefined : statementScope ? scopeId : undefined}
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
