"use client";
import { useEffect, useState } from "react";
import { centralService, type PreparedDocument } from "@/data/central-service";
import {
  createOrganizationService,
  type OrganizationCatalog,
} from "@/data/organization-service";
import styles from "./central.module.css";
const organization = createOrganizationService();
export function ImportDestination({
  analysisId,
  clientId,
  catalog,
  disabled,
  onSaved,
  onBusyChange,
}: {
  analysisId: string;
  clientId: string;
  catalog: OrganizationCatalog;
  disabled: boolean;
  onSaved(): Promise<void>;
  onBusyChange(busy: boolean): void;
}) {
  const [document, setDocument] = useState<PreparedDocument | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [accounts, setAccounts] = useState(catalog.accounts);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [bank, setBank] = useState("");
  const [branch, setBranch] = useState("");
  const [number, setNumber] = useState("");
  const [accountName, setAccountName] = useState("");
  useEffect(() => {
    let active = true;
    void Promise.all([
      centralService.preview([analysisId]),
      organization.catalog(),
    ])
      .then(([result, currentCatalog]) => {
        if (active) {
          setAccounts(currentCatalog.accounts);
          setDocument(result.documents[0]);
          setMapping({});
        }
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [analysisId, attempt]);
  const groups = new Map<string, PreparedDocument["movements"]>();
  for (const movement of document?.movements ?? []) {
    const source = movement.source.statement_account;
    const key = source
      ? `Agência ${source.bank_branch || "não informada"} · Conta ${source.account_number || "não informada"}`
      : "Conta não identificada no arquivo";
    groups.set(key, [...(groups.get(key) ?? []), movement]);
  }
  const valueFor = (key: string, rows: PreparedDocument["movements"]) =>
    mapping[key] ??
    (document?.client_id === clientId &&
    rows.every((r) => r.account_id === rows[0].account_id)
      ? (rows[0].account_id ?? "")
      : "");
  const complete =
    !!groups.size && [...groups].every(([key, rows]) => valueFor(key, rows));
  async function save() {
    if (!document || !complete) return;
    setBusy(true);
    onBusyChange(true);
    setError("");
    try {
      await centralService.identify(analysisId, {
        client_id: clientId,
        accounts: Object.fromEntries(
          [...groups].flatMap(([key, rows]) =>
            rows.map((r) => [r.id, valueFor(key, rows)]),
          ),
        ),
        expected_version: document.version,
        expected_context_version: document.context_version ?? 0,
        operation_id: crypto.randomUUID(),
      });
      await onSaved();
      setAttempt((n) => n + 1);
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Não foi possível salvar a identificação.",
      );
    } finally {
      setBusy(false);
      onBusyChange(false);
    }
  }
  return (
    <details
      className={styles.destination}
      open={
        !document ||
        document.blockers.includes("destination_required") ||
        document.client_id !== clientId
      }
    >
      <summary>Identificação do destino</summary>
      <p>
        Empresa:{" "}
        <strong>{catalog.clients.find((c) => c.id === clientId)?.name}</strong>.
        Confira as contas antes de concluir a revisão.
      </p>
      {document?.client_id && document.client_id !== clientId && (
        <p className={styles.notice}>
          Este extrato está identificado em outra empresa. Salve o destino
          correto para continuar nesta importação.
        </p>
      )}
      {[...groups].map(([key, rows]) => (
        <label className={styles.accountMapping} key={key}>
          <span>
            {key}
            <small>
              {rows.length}{" "}
              {rows.length === 1 ? "movimentação" : "movimentações"}
            </small>
          </span>
          <select
            aria-label={`Destino: ${key}`}
            value={valueFor(key, rows)}
            disabled={disabled || busy}
            onChange={(e) =>
              setMapping((old) => ({ ...old, [key]: e.target.value }))
            }
          >
            <option value="">Selecione a conta de destino</option>
            {accounts
              .filter((a) => a.client_id === clientId)
              .map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name} · {a.bank_code} · {a.branch} / {a.account_number}
                </option>
              ))}
          </select>
        </label>
      ))}
      {error && (
        <p role="alert" className={styles.notice}>
          {error}
        </p>
      )}
      <div className={styles.actions}>
        <button
          className={styles.button}
          disabled={busy || disabled || !complete}
          onClick={() => void save()}
        >
          {busy ? "Salvando…" : "Salvar identificação"}
        </button>
        <button
          className={styles.button}
          disabled={busy || disabled}
          onClick={() => {
            setError("");
            setAttempt((n) => n + 1);
          }}
        >
          Atualizar identificação
        </button>
      </div>
      <details>
        <summary>Cadastrar conta desta empresa</summary>
        <form
          className={styles.form}
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError("");
            try {
              const account = await organization.saveAccount({
                client_id: clientId,
                name: accountName,
                bank_code: bank,
                branch,
                account_number: number,
              });
              setAccounts((old) => [...old, account]);
              setAccountName("");
              setBank("");
              setBranch("");
              setNumber("");
            } catch (e) {
              setError(
                e instanceof Error
                  ? e.message
                  : "Não foi possível cadastrar a conta.",
              );
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            Nome da conta
            <input
              required
              value={accountName}
              onChange={(e) => setAccountName(e.target.value)}
            />
          </label>
          <label>
            Código do banco
            <input value={bank} onChange={(e) => setBank(e.target.value)} />
          </label>
          <label>
            Agência
            <input value={branch} onChange={(e) => setBranch(e.target.value)} />
          </label>
          <label>
            Número da conta
            <input
              required
              value={number}
              onChange={(e) => setNumber(e.target.value)}
            />
          </label>
          <button className={styles.button} disabled={busy || disabled}>
            Cadastrar conta
          </button>
        </form>
      </details>
    </details>
  );
}
