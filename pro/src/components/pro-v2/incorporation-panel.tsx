"use client";

import { useState } from "react";
import Link from "next/link";
import type { Conversion } from "@/domain/workspace";
import { createProApiClient, readApiError } from "@/data/pro-api-client";

const api = createProApiClient({
  apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
});
type Prepared = {
  analysis_id: string;
  filename: string;
  client_id: string;
  client_name: string;
  version: number;
  currency: string;
  movements: unknown[];
  blockers: string[];
  warnings: string[];
  excluded: unknown[];
  accounts: {
    id: string;
    name: string;
    branch: string | null;
    account_number: string | null;
  }[];
  movement_period: { start: string | null; end: string | null };
  net_amount: string;
  opening_balance: number | null;
  closing_balance: number | null;
};
type Preview = {
  token: string;
  can_confirm: boolean;
  documents: Prepared[];
  expires_at: string;
};
type Receipt = {
  operation_id: string;
  accepted_count: number;
  accepted_at: string;
  documents: Prepared[];
};
const reasons: Record<string, string> = {
  review_required: "Confirme a revisão desta versão antes de incorporar.",
  destination_required:
    "Este resultado ainda não tem cliente e conta de destino confirmados. A incorporação está indisponível; revisão e download continuam disponíveis.",
  already_accepted: "Este resultado já participa do Financeiro.",
  ambiguous_overlap:
    "Há períodos sobrepostos na mesma conta. A incorporação está bloqueada até conferir a sobreposição; o download continua disponível.",
  no_movements: "Este resultado não contém movimentações para incorporar.",
  extraction_ambiguity:
    "Há dados de extração que precisam ser esclarecidos antes da incorporação.",
};
export function IncorporationPanel({
  conversions,
  flush,
  onClose,
  onAccepted,
}: {
  conversions: Conversion[];
  flush(): Promise<void>;
  onClose(): void;
  onAccepted(): Promise<void>;
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [operation, setOperation] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [format, setFormat] = useState("ofx");
  async function request(path: string, body: unknown) {
    const response = await api.request(
      `/api/pro/financial-incorporations/${path}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
    );
    if (!response.ok)
      throw new Error(
        await readApiError(
          response,
          "Não foi possível concluir. Tente novamente.",
        ),
      );
    return response.json();
  }
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await flush();
      await action();
    } catch (error) {
      setError(
        error instanceof Error ? error.message : "Não foi possível concluir.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="work-results" aria-label="Resultados da revisão">
      <div className="sequence-controls">
        <h2>Resultados da revisão</h2>
        <button className="secondary-button" onClick={onClose} disabled={busy}>
          Voltar à revisão
        </button>
      </div>
      <p>
        Você pode manter os resultados preparados ou baixar cada arquivo.
        Incorporar é uma confirmação separada.
      </p>
      <p>
        Os downloads abaixo são individuais, na versão salva. Documentos de
        apoio não geram OFX.
      </p>
      <label>
        Formato para extratos{" "}
        <select
          value={format}
          onChange={(event) => setFormat(event.target.value)}
        >
          <option value="ofx">OFX</option>
          <option value="xlsx">Excel</option>
          <option value="csv">CSV</option>
        </select>
      </label>
      {conversions.map((item) => (
        <div className="work-result" key={item.id}>
          <label>
            <input
              type="checkbox"
              disabled={
                busy ||
                !item.analysisId ||
                !item.financialLifecycle ||
                !!receipt
              }
              checked={selected.includes(item.id)}
              onChange={(e) => {
                setSelected((current) =>
                  e.target.checked
                    ? [...current, item.id]
                    : current.filter((id) => id !== item.id),
                );
                setPreview(null);
              }}
            />{" "}
            {item.fileName}
          </label>
          <span>
            {item.status === "REVIEWED" ? "Revisado" : "Confira a revisão"}
          </span>
          {["support_document", "unknown"].includes(item.documentType ?? "") ? (
            item.pdf && (
              <a className="secondary-button" href={item.pdf.url} download>
                Baixar original
              </a>
            )
          ) : item.downloadUrl ? (
            <a
              className="secondary-button"
              href={
                item.financialDocument
                  ? item.downloadUrl
                  : item.downloadUrl.replace(
                      /format=[a-z]+/,
                      `format=${format}`,
                    )
              }
              download
            >
              Baixar{" "}
              {item.financialDocument || format === "xlsx"
                ? "Excel"
                : format.toUpperCase()}
            </a>
          ) : (
            <span>Sem arquivo convertido disponível.</span>
          )}
          {!item.financialLifecycle && (
            <small>
              Fora desta incorporação: documento de apoio ou resultado do fluxo
              anterior.
            </small>
          )}
        </div>
      ))}
      {!receipt && (
        <button
          className="primary-button"
          disabled={busy || !selected.length}
          onClick={() =>
            void run(async () => {
              const result = await request("preview", {
                analysis_ids: conversions
                  .filter((item) => selected.includes(item.id))
                  .map((item) => item.analysisId),
              });
              setPreview(result);
              setOperation(crypto.randomUUID());
            })
          }
        >
          Preparar incorporação financeira
        </button>
      )}
      {preview && !receipt && (
        <div>
          <h3>Confira antes de incorporar</h3>
          {preview.documents.map((item) => (
            <div key={item.analysis_id}>
              <strong>
                {item.filename} ·{" "}
                {item.client_name ?? "Cliente não identificado"}
              </strong>
              <p>
                Versão {item.version} · {item.movements.length}{" "}
                {item.movements.length === 1 ? "movimentação" : "movimentações"}{" "}
                · {item.currency}
              </p>
              {item.accounts?.map((account) => (
                <p key={account.id}>
                  Destino: {account.name}
                  {account.branch ? ` · Agência ${account.branch}` : ""}
                  {account.account_number
                    ? ` · Conta ${account.account_number}`
                    : ""}
                </p>
              ))}
              {item.movement_period?.start && (
                <p>
                  Datas dos lançamentos: {item.movement_period.start} a{" "}
                  {item.movement_period.end}.
                </p>
              )}
              {item.net_amount != null && (
                <p>
                  Resultado líquido dos lançamentos:{" "}
                  {Number(item.net_amount).toLocaleString("pt-BR", {
                    style: "currency",
                    currency: item.currency,
                  })}
                  .
                </p>
              )}
              <p>
                Saldo inicial informado:{" "}
                {item.opening_balance == null
                  ? "não informado"
                  : Number(item.opening_balance).toLocaleString("pt-BR", {
                      style: "currency",
                      currency: item.currency,
                    })}
                . Saldo final informado:{" "}
                {item.closing_balance == null
                  ? "não informado"
                  : Number(item.closing_balance).toLocaleString("pt-BR", {
                      style: "currency",
                      currency: item.currency,
                    })}
                .
              </p>
              {item.blockers.map((reason) => (
                <p key={reason} role="alert">
                  {reasons[reason] ??
                    "Confira este documento antes de incorporar."}
                </p>
              ))}
              {!!item.warnings.length && (
                <p role="alert">
                  Este documento contém avisos de validação. Confira os avisos
                  na revisão; incorporar não confirma a conciliação dos saldos.
                </p>
              )}
              {!!item.excluded.length && (
                <p>
                  {item.excluded.length === 1
                    ? "1 linha removida na revisão será excluída"
                    : `${item.excluded.length} linhas removidas na revisão serão excluídas`}{" "}
                  da incorporação.
                </p>
              )}
            </div>
          ))}
          <p>
            A cobertura do período não está confirmada. Esta ação passa a
            incluir as movimentações apresentadas nas consultas financeiras.
          </p>
          <button
            className="primary-button"
            disabled={busy || !preview.can_confirm}
            onClick={() =>
              void run(async () => {
                setReceipt(
                  await request("confirm", {
                    token: preview.token,
                    operation_id: operation,
                  }),
                );
                await onAccepted();
              })
            }
          >
            Confirmar incorporação desta versão
          </button>
        </div>
      )}
      {receipt && (
        <div role="status">
          <h3>Incorporação confirmada</h3>
          <p>
            {receipt.accepted_count}{" "}
            {receipt.accepted_count === 1
              ? "movimentação incorporada"
              : "movimentações incorporadas"}{" "}
            em {new Date(receipt.accepted_at).toLocaleString("pt-BR")}.
          </p>
          <p>Recibo: {receipt.operation_id}</p>
          {[
            ...new Map(
              receipt.documents.map((item) => [item.client_id, item]),
            ).values(),
          ].map((item) => (
            <p key={item.client_id}>
              <Link href={`/financial/${encodeURIComponent(item.client_id)}`}>
                Consultar Financeiro de {item.client_name}
              </Link>
            </p>
          ))}
        </div>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
