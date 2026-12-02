"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowLeft, FileText, Upload } from "lucide-react";
import {
  loadFinancialMonth,
  decimalCents,
  financialMoney,
  type FinancialMonth,
  type CanonicalMovement,
} from "@/data/financial-center-service";
import { centralService, type ImportReceipt } from "@/data/central-service";
import { OriginalDialog } from "./original-document";
import styles from "./central.module.css";
export function CentralMovements({
  clientId,
  initialMonth = "",
  receiptId,
}: {
  clientId: string;
  initialMonth?: string;
  receiptId?: string;
}) {
  const [month, setMonth] = useState(initialMonth);
  const [account, setAccount] = useState("");
  const [cursor, setCursor] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{
    key: string;
    data?: FinancialMonth;
    error?: string;
  }>({ key: "" });
  const [source, setSource] = useState<CanonicalMovement | null>(null);
  const [receipt, setReceipt] = useState<ImportReceipt | null>(null);
  const [receiptError, setReceiptError] = useState("");
  const query = new URLSearchParams({ limit: "50" });
  if (month) query.set("month", month);
  if (account) query.set("account", account);
  if (cursor) query.set("cursor", cursor);
  const request = query.toString();
  const key = `${clientId}:${request}:${attempt}`;
  const data = state.key === key ? state.data : undefined;
  const error = state.key === key ? state.error : undefined;
  useEffect(() => {
    const abort = new AbortController();
    void loadFinancialMonth(clientId, request, abort.signal)
      .then((data) => setState({ key, data }))
      .catch((e) => {
        if (!abort.signal.aborted) setState({ key, error: e.message });
      });
    return () => abort.abort();
  }, [clientId, request, key]);
  useEffect(() => {
    let active = true;
    if (receiptId)
      void centralService
        .receipt(receiptId)
        .then((value) => {
          if (active && value.documents.every((d) => d.client_id === clientId))
            setReceipt(value);
        })
        .catch((e) => {
          if (active) setReceiptError(e.message);
        });
    return () => {
      active = false;
    };
  }, [receiptId, clientId]);
  return (
    <>
      <Link className={styles.back} href="/central">
        <ArrowLeft size={16} /> Empresas
      </Link>
      <div className={styles.heading}>
        <div>
          <span className={styles.eyebrow}>
            {data?.client.name ?? "Empresa"}
          </span>
          <h1>Movimentações</h1>
          <p>
            Consulte os extratos incorporados e a origem de cada lançamento.
          </p>
        </div>
        <Link className={styles.primary} href={`/central/${clientId}/importar`}>
          <Upload size={18} /> Importar extratos
        </Link>
      </div>
      {receipt && (
        <details className={styles.success}>
          <summary>
            {receipt.accepted_count}{" "}
            {receipt.accepted_count === 1
              ? "movimentação incorporada"
              : "movimentações incorporadas"}
            . Ver comprovante
          </summary>
          <p>
            Confirmação em{" "}
            {new Date(receipt.accepted_at).toLocaleString("pt-BR")}. Os extratos
            aparecem nos respectivos meses.
          </p>
          <ul>
            {receipt.documents.map((d) => (
              <li key={d.analysis_id}>
                {d.filename} · {d.movements.length}{" "}
                {d.movements.length === 1 ? "movimentação" : "movimentações"} ·
                versão {d.version}
              </li>
            ))}
          </ul>
          <small>Registro: {receipt.operation_id}</small>
        </details>
      )}
      {receiptError && (
        <p role="alert" className={styles.notice}>
          {receiptError}
        </p>
      )}
      <div className={styles.toolbar}>
        <label>
          Mês
          <input
            type="month"
            value={month || data?.month || ""}
            onChange={(e) => {
              setMonth(e.target.value);
              setCursor("");
            }}
          />
        </label>
        <label>
          Conta
          <select
            value={account}
            onChange={(e) => {
              setAccount(e.target.value);
              setCursor("");
            }}
          >
            <option value="">Todas as contas</option>
            {data?.accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.label}
              </option>
            ))}
          </select>
        </label>
        <button
          className={styles.button}
          onClick={() => setAttempt((n) => n + 1)}
        >
          Atualizar
        </button>
      </div>
      {error ? (
        <p role="alert" className={styles.notice}>
          {error}
        </p>
      ) : !data ? (
        <p role="status">Consultando movimentações…</p>
      ) : (
        <>
          {(data.unavailable_sources > 0 || data.legacy_sources > 0) && (
            <p role="status" className={styles.notice}>
              Há extratos da empresa que não estão incluídos nesta consulta. Os
              valores exibidos podem estar incompletos.
            </p>
          )}
          {!data.movements.length ? (
            <section className={styles.empty}>
              <FileText size={36} />
              <h2>Nenhuma movimentação neste período</h2>
              <p>Escolha outro mês ou importe os extratos desta empresa.</p>
              <Link
                className={styles.primary}
                href={`/central/${clientId}/importar`}
              >
                Importar extratos
              </Link>
            </section>
          ) : (
            <div className={styles.tableWrap}>
              <table className={styles.table}>
                <caption>
                  Movimentações de {data.client.name} · {data.month}
                </caption>
                <thead>
                  <tr>
                    <th>Data</th>
                    <th>Descrição</th>
                    <th>Conta</th>
                    <th>Valor</th>
                    <th>Origem</th>
                  </tr>
                </thead>
                <tbody>
                  {data.movements.map((m) => (
                    <tr key={m.id}>
                      <td>{m.date.split("-").reverse().join("/")}</td>
                      <td>
                        <strong>{m.description}</strong>
                        {m.possible_duplicate && (
                          <small>
                            Sobreposição de extratos: confira a origem.
                          </small>
                        )}
                      </td>
                      <td>
                        {data.accounts.find(
                          (a) => a.id === (m.account_id ?? "unidentified"),
                        )?.label ?? "Conta a confirmar"}
                      </td>
                      <td
                        className={
                          decimalCents(m.amount) < 0n
                            ? styles.debit
                            : styles.credit
                        }
                      >
                        {financialMoney(decimalCents(m.amount), m.currency)}
                      </td>
                      <td>
                        <button
                          className={styles.sourceButton}
                          onClick={() => setSource(m)}
                        >
                          <FileText size={15} /> {m.source.filename}
                          {m.source.page ? ` · p. ${m.source.page}` : ""}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className={styles.pagination}>
            {cursor && (
              <button className={styles.button} onClick={() => setCursor("")}>
                Voltar ao início
              </button>
            )}
            {data.next_cursor && (
              <button
                className={styles.button}
                onClick={() => setCursor(data.next_cursor!)}
              >
                Próximas movimentações
              </button>
            )}
          </div>
          <p className={styles.muted}>
            A consulta mostra os lançamentos incorporados no período. A
            cobertura completa dos extratos e a continuidade dos saldos ainda
            precisam de conferência.
          </p>
        </>
      )}
      {source && (
        <OriginalDialog
          key={source.id}
          batch={source.source.batch_id}
          job={source.source.job_id}
          filename={source.source.filename}
          page={source.source.page ?? 1}
          onClose={() => setSource(null)}
        />
      )}
    </>
  );
}
