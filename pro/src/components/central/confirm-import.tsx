"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  centralService,
  importBlockers,
  type ImportPreview,
  type PreparedDocument,
} from "@/data/central-service";
import { decimalCents, financialMoney } from "@/data/financial-center-service";
import styles from "./central.module.css";
export function ConfirmImport({
  preview,
  clientId,
  omitted,
  onBack,
}: {
  preview: ImportPreview;
  clientId: string;
  omitted: number;
  onBack(): void;
}) {
  const router = useRouter();
  const [operation] = useState(() => crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sameCompany = preview.documents.every((d) => d.client_id === clientId);
  async function confirm() {
    setBusy(true);
    setError("");
    try {
      const receipt = await centralService.confirm(preview.token, operation);
      const last = receipt.documents
        .flatMap((d) => d.movements.map((m) => m.date))
        .sort()
        .at(-1);
      router.push(
        `/central/${clientId}?${new URLSearchParams({ receipt: receipt.operation_id, ...(last ? { month: last.slice(0, 7) } : {}) })}`,
      );
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Não foi possível confirmar. Tente novamente.",
      );
      setBusy(false);
    }
  }
  return (
    <section className={styles.card} aria-label="Confirmar incorporação">
      <span className={styles.eyebrow}>Última etapa</span>
      <h2>Confirmar importação</h2>
      <p>
        Confira os extratos e o destino. As movimentações entrarão na consulta
        financeira somente após sua confirmação.
      </p>
      {omitted > 0 && (
        <p className={styles.notice}>
          {omitted}{" "}
          {omitted === 1
            ? "arquivo deste envio ficará fora"
            : "arquivos deste envio ficarão fora"}{" "}
          desta confirmação. A consulta pode ficar incompleta.
        </p>
      )}
      {!sameCompany && (
        <p role="alert" className={styles.notice}>
          Corrija o destino de todos os extratos para a empresa desta
          importação.
        </p>
      )}
      {preview.documents.map((d) => (
        <article className={styles.confirmDocument} key={d.analysis_id}>
          <h3>{d.filename}</h3>
          <p>
            {d.client_name || "Empresa a identificar"} · versão {d.version}
          </p>
          <p>
            {d.movements.length}{" "}
            {d.movements.length === 1 ? "movimentação" : "movimentações"} ·{" "}
            {d.movement_period.start?.split("-").reverse().join("/")} a{" "}
            {d.movement_period.end?.split("-").reverse().join("/")}
          </p>
          <p>
            {d.accounts
              .map((a) => `${a.name} · ${a.account_number}`)
              .join(" / ")}
          </p>
          <p>
            Resultado dos lançamentos:{" "}
            <strong>
              {financialMoney(decimalCents(d.net_amount), d.currency)}
            </strong>
          </p>
          {d.excluded.length > 0 && (
            <p className={styles.notice}>
              {d.excluded.length}{" "}
              {d.excluded.length === 1
                ? "movimentação removida na revisão ficará fora"
                : "movimentações removidas na revisão ficarão fora"}{" "}
              da consulta.
            </p>
          )}
          {d.warnings.length > 0 && (
            <p className={styles.notice}>
              Este extrato mantém avisos de conferência. Consulte os avisos
              junto aos lançamentos antes de confirmar.
            </p>
          )}
          {d.blockers.map((code) => (
            <p role="status" className={styles.notice} key={code}>
              {importBlockers[code] ??
                "Este extrato precisa de conferência antes de continuar."}
            </p>
          ))}
          <PreviewRows document={d} />
        </article>
      ))}
      <p className={styles.muted}>
        A confirmação registra os lançamentos desta versão. Ela não comprova a
        cobertura completa dos extratos nem a continuidade dos saldos entre
        períodos.
      </p>
      {error && (
        <p role="alert" className={styles.notice}>
          {error}
        </p>
      )}
      <div className={styles.actions}>
        <button className={styles.button} disabled={busy} onClick={onBack}>
          Voltar à conferência
        </button>
        <button
          className={styles.primary}
          disabled={busy || !preview.can_confirm || !sameCompany}
          onClick={() => void confirm()}
        >
          {busy ? "Confirmando…" : "Confirmar incorporação"}
        </button>
      </div>
    </section>
  );
}

function PreviewRows({ document }: { document: PreparedDocument }) {
  const [visible, setVisible] = useState(50);
  return (
    <details>
      <summary>Ver as movimentações desta versão</summary>
      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>Data</th>
              <th>Descrição</th>
              <th>Valor</th>
            </tr>
          </thead>
          <tbody>
            {document.movements.slice(0, visible).map((m) => (
              <tr key={m.id}>
                <td>{m.date.split("-").reverse().join("/")}</td>
                <td>{m.description}</td>
                <td>
                  {financialMoney(decimalCents(m.amount), document.currency)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {visible < document.movements.length && (
          <button
            className={styles.button}
            onClick={() => setVisible((n) => n + 50)}
          >
            Mostrar mais movimentações
          </button>
        )}
      </div>
    </details>
  );
}
