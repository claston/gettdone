"use client";

import { useRef, useState } from "react";
import { Download } from "lucide-react";
import { hasBalanceMismatch, ofxReviewNotices, visibleRowWarnings } from "@/domain/review-warnings";
import { hasFieldNotice, type Conversion } from "@/domain/workspace";
import { download } from "../e3/api";
import { DocumentExportDialog } from "../e3/document-export-dialog";

export function DocumentDownload({
  conversion,
  disabled,
}: {
  conversion: Pick<
    Conversion,
    | "fileName"
    | "downloadUrl"
    | "financialDocument"
    | "ofxBalanceUnconfirmed"
    | "noActivity"
    | "statementScope"
  > &
    Partial<
      Pick<
        Conversion,
        | "transactions"
        | "partialStatement"
        | "reviewGuidance"
        | "statementBalanceCheck"
        | "excludedRows"
      >
    >;
  disabled: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const downloading = useRef(false);
  const policy = conversion.financialDocument?.export;
  // Keep explicit export instructions verbatim. Do not infer a cause or a count.
  const instructions = conversion.reviewGuidance?.message.trim().split(/(?<=[.!?])\s+/) ?? [];
  const reminders = [
    conversion.statementScope,
    conversion.excludedRows ||
    (conversion.partialStatement && !conversion.statementScope)
      ? "Resultado parcial. Os totais podem estar incompletos."
      : "",
    conversion.statementBalanceCheck?.difference ||
    conversion.reviewGuidance?.category === "financial_discrepancy" ||
    conversion.transactions?.some((row) =>
      !row.isDeleted && hasBalanceMismatch(row.warningTypes ?? []))
      ? "Confira a divergência indicada na revisão antes de usar os valores."
      : "",
    conversion.transactions?.some((row) =>
      hasFieldNotice(row) && (
        !row.warningTypes?.length ||
        visibleRowWarnings(row.warningTypes).some((code) => !hasBalanceMismatch([code]))
      ))
      ? "Compare os lançamentos sinalizados com o original. Se estiverem corretos, mantenha os dados."
      : "",
    ...new Set(instructions.filter((sentence) => {
      const account = /^Confira .*agência\b/i.test(sentence);
      const exclusion = /\bfora\b/i.test(sentence) && /lançamentos? futuros?|depósitos pendentes/i.test(sentence);
      return (account || exclusion) && !conversion.statementScope?.includes(sentence);
    })),
  ]
    .filter(Boolean)
    .join(" ");
  const needsAccount =
    policy?.requires_destination_account &&
    policy.available_formats.includes("ofx");
  async function exportDocument(format: "ofx" | "csv" | "xlsx") {
    if (disabled || downloading.current || !conversion.downloadUrl) return;
    downloading.current = true;
    setPending(true);
    setError("");
    try {
      const base = (process.env.NEXT_PUBLIC_API_URL ?? "/").replace(/\/+$/, "");
      const relative = conversion.downloadUrl.startsWith(base)
        ? conversion.downloadUrl.slice(base.length)
        : conversion.downloadUrl;
      const [path, query] = relative.split("?");
      const params = new URLSearchParams(query);
      params.set("format", format);
      await download(
        `${path}?${params}`,
        conversion.fileName.replace(/\.[^.]+$/, "") + "." + format,
      );
      setOpen(false);
    } catch (failure) {
      setError(
        failure instanceof Error && !(failure instanceof TypeError)
          ? failure.message
          : "Não foi possível baixar o arquivo. Tente novamente.",
      );
    } finally {
      downloading.current = false;
      setPending(false);
    }
  }
  return (
    <>
      <button
        type="button"
        className="secondary-button"
        disabled={disabled || pending}
        onClick={() => {
          setError("");
          setOpen(true);
        }}
      >
        <Download size={15} /> Baixar
      </button>
      {open && (
        <DocumentExportDialog
          statementScope={reminders || undefined}
          ofxBalanceUnconfirmed={conversion.ofxBalanceUnconfirmed}
          noActivity={conversion.noActivity && !conversion.transactions?.length}
          busy={pending}
          disabled={disabled}
          error={error}
          formats={policy?.available_formats.filter(
            (format) => !needsAccount || format !== "ofx",
          )}
          notice={
            needsAccount
              ? "Para baixar em OFX, use “Exportar OFX” no relatório e informe a conta de destino."
              : ofxReviewNotices(conversion.transactions ?? [])
                  .map((notice) => notice.text)
                  .join(" ")
          }
          close={() => setOpen(false)}
          onDownload={(format) => void exportDocument(format)}
        />
      )}
    </>
  );
}
