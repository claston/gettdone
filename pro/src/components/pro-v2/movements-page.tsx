"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, FileText } from "lucide-react";
import {
  decimalCents,
  financialMoney,
  loadFinancialMonth,
  type FinancialMonth,
} from "@/data/financial-center-service";
import { dateLabel, shiftMonth } from "@/domain/financial-center";
import { financialQuery, financialRequest } from "@/domain/pro-v2-navigation";
import { SourceDialog } from "./source-dialog";
import styles from "./pro-v2.module.css";

export function MovementsPage({ clientId }: { clientId: string }) {
  const params = useSearchParams();
  const router = useRouter();
  const query = financialQuery(params.toString());
  const queryString = query.toString();
  const request = financialRequest(query);
  const key = `${clientId}:${request}`;
  const month = query.get("month") ?? "";
  const accounts = (query.get("accounts") ?? "").split(",").filter(Boolean);
  const [attempt, setAttempt] = useState(0);
  const [snapshot, setSnapshot] = useState<{
    key: string;
    data?: FinancialMonth;
    error?: string;
  } | null>(null);
  const [accountsOpen, setAccountsOpen] = useState(false);
  const lastOrigin = useRef<HTMLButtonElement | null>(null);
  const [previousCursors, setPreviousCursors] = useState(
    new Map<string, string>(),
  );
  const pageScope = new URLSearchParams(request);
  pageScope.delete("cursor");
  const cursorKey = (cursor: string) => `${clientId}:${pageScope}:${cursor}`;
  const data = snapshot?.key === key ? snapshot.data : undefined;
  const error = snapshot?.key === key ? snapshot.error : undefined;
  const metadata =
    snapshot?.data?.client.id === clientId ? snapshot.data : undefined;
  const path = `/financial/${encodeURIComponent(clientId)}`;
  const navigate = (next: URLSearchParams, replace = false) => {
    // Next integrates native history with useSearchParams. Filters are local URL
    // state; changing one must not wait for another server-component navigation.
    window.history[replace ? "replaceState" : "pushState"](
      null,
      "",
      `${path}${next.size ? `?${next}` : ""}`,
    );
  };
  function filter(name: string, value: string) {
    const next = financialQuery(queryString);
    next.delete("cursor");
    next.delete("source");
    if (name === "month") next.delete("day");
    if (value) next.set(name, value);
    else next.delete(name);
    navigate(next);
  }

  useEffect(() => {
    const controller = new AbortController();
    void loadFinancialMonth(clientId, request, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.client.id !== clientId)
          throw new Error(
            "Não foi possível confirmar a empresa desta consulta. Tente novamente.",
          );
        if (
          result.access_expires_at &&
          Date.parse(result.access_expires_at) <= Date.now()
        )
          throw new Error(
            "O prazo de acesso a um dos documentos terminou. Atualize a consulta para conferir os dados disponíveis.",
          );
        setSnapshot({ key, data: result });
      })
      .catch((caught: unknown) => {
        if (!controller.signal.aborted)
          setSnapshot({
            key,
            error:
              caught instanceof Error && !(caught instanceof TypeError)
                ? caught.message
                : "Não foi possível consultar as movimentações. Tente novamente.",
          });
      });
    return () => controller.abort();
  }, [clientId, request, key, attempt]);

  // Resolve the server's latest available month into a shareable, reload-safe URL.
  useEffect(() => {
    if (!month && data) {
      const next = financialQuery(queryString);
      next.set("month", data.month);
      router.replace(`${path}?${next}`, { scroll: false });
    }
  }, [month, data, queryString, path, router]);
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === "visible") setAttempt((n) => n + 1);
    };
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    const timer = data?.access_expires_at
      ? window.setTimeout(
          () => {
            setSnapshot(null);
            setAttempt((n) => n + 1);
          },
          Math.max(
            0,
            Math.min(
              2147483647,
              Date.parse(data.access_expires_at) - Date.now(),
            ),
          ),
        )
      : undefined;
    return () => {
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
      window.clearTimeout(timer);
    };
  }, [data?.access_expires_at]);

  const observed =
    data?.days.filter(
      (day) =>
        day.count > 0 && (!query.has("day") || day.date === query.get("day")),
    ) ?? [];
  const pendingTotalsUnavailable =
    query.has("pending") &&
    observed.some(
      (day) => day.pending_count > 0 && day.pending_count !== day.count,
    );
  const included = query.has("pending")
    ? observed.filter((day) => day.pending_count > 0)
    : observed;
  const currencies = new Set(included.map((day) => day.currency));
  const canSum =
    included.length > 0 &&
    !pendingTotalsUnavailable &&
    currencies.size === 1 &&
    !currencies.has(null) &&
    included.every(
      (day) =>
        day.consolidation === "observed" &&
        day.inflows !== null &&
        day.outflows !== null,
    );
  const currency = included[0]?.currency ?? "BRL";
  const incoming = canSum
    ? included.reduce((total, day) => total + decimalCents(day.inflows!), 0n)
    : null;
  const outgoing = canSum
    ? included.reduce((total, day) => total + decimalCents(day.outflows!), 0n)
    : null;
  const count = observed.reduce(
    (total, day) =>
      total + (query.has("pending") ? day.pending_count : day.count),
    0,
  );
  const source = data?.movements.find(
    (movement) => movement.id === query.get("source"),
  );
  function closeSource() {
    const next = financialQuery(queryString);
    next.delete("source");
    navigate(next);
    window.setTimeout(
      () => lastOrigin.current?.focus({ preventScroll: true }),
      0,
    );
  }
  const money = (amount: bigint | null) =>
    amount === null ? "Não consolidado" : financialMoney(amount, currency);

  return (
    <main className={`${styles.page} ${styles.movementsPage}`}>
      <header className={styles.heading}>
        <div>
          <h1>Movimentações</h1>
        </div>
      </header>
      <div className={styles.filters}>
        <div className={styles.period}>
          <button
            type="button"
            className={styles.iconButton}
            aria-label="Mês anterior"
            disabled={!month}
            onClick={() => filter("month", shiftMonth(month, -1))}
          >
            <ChevronLeft size={17} />
          </button>
          <label>
            Período
            <input
              aria-label="Mês das movimentações"
              type="month"
              value={month || data?.month || ""}
              onChange={(event) => filter("month", event.target.value)}
            />
          </label>
          <button
            type="button"
            className={styles.iconButton}
            aria-label="Próximo mês"
            disabled={!month}
            onClick={() => filter("month", shiftMonth(month, 1))}
          >
            <ChevronRight size={17} />
          </button>
        </div>
        {query.has("day") && (
          <button className={styles.button} onClick={() => filter("day", "")}>
            Dia {query.get("day")!.slice(-2)} · Ver mês inteiro
          </button>
        )}
        <div className={styles.accountFilter}>
          <button
            className={styles.button}
            aria-expanded={accountsOpen}
            aria-controls="v2-account-options"
            onClick={() => setAccountsOpen(!accountsOpen)}
          >
            {accounts.length
              ? `${accounts.length} ${accounts.length === 1 ? "conta selecionada" : "contas selecionadas"}`
              : "Todas as contas"}
          </button>
          {accountsOpen && (
            <fieldset id="v2-account-options" className={styles.accountOptions}>
              <legend>Contas bancárias</legend>
              <button
                className={styles.textButton}
                onClick={() => filter("accounts", "")}
              >
                Todas as contas
              </button>
              {metadata?.accounts.map((account) => (
                <label key={account.id}>
                  <input
                    type="checkbox"
                    checked={accounts.includes(account.id)}
                    onChange={(event) =>
                      filter(
                        "accounts",
                        (event.target.checked
                          ? [...accounts, account.id]
                          : accounts.filter((id) => id !== account.id)
                        ).join(","),
                      )
                    }
                  />
                  {account.label}
                </label>
              ))}
              {!metadata?.accounts.length && (
                <p>Nenhuma conta disponível nesta consulta.</p>
              )}
            </fieldset>
          )}
        </div>
      </div>
      {error ? (
        <div className={styles.notice} role="alert">
          <p>{error}</p>
          <button
            className={styles.button}
            onClick={() => setAttempt((n) => n + 1)}
          >
            Tentar novamente
          </button>
        </div>
      ) : !data ? (
        <p role="status">Consultando movimentações…</p>
      ) : (
        <>
          <dl
            className={styles.totals}
            aria-label="Totais das movimentações consultadas"
          >
            <div>
              <dt>Entradas bancárias</dt>
              <dd className={styles.inflow}>{money(incoming)}</dd>
            </div>
            <div>
              <dt>Saídas bancárias</dt>
              <dd>{money(outgoing)}</dd>
            </div>
            <div>
              <dt>Variação líquida</dt>
              <dd>
                {money(
                  incoming === null || outgoing === null
                    ? null
                    : incoming - outgoing,
                )}
              </dd>
            </div>
          </dl>
          <p className={styles.coverage}>
            Cobertura dos extratos não confirmada. Os totais consideram apenas
            as movimentações disponíveis neste recorte, incluindo
            transferências.
          </p>
          {(data.legacy_sources > 0 || data.unavailable_sources > 0) && (
            <div className={styles.notice} role="status">
              <p>
                Há extratos da empresa que não estão incluídos nesta consulta.
                Os totais podem estar incompletos.
              </p>
              <Link href={`/documents?client=${encodeURIComponent(clientId)}`}>
                Consultar documentos da empresa
              </Link>
            </div>
          )}
          {!canSum && count > 0 && (
            <p className={styles.notice} role="status">
              {pendingTotalsUnavailable
                ? "Os totais do filtro de revisão não estão disponíveis. Desmarque o filtro para consultar os totais do período."
                : "Os valores não foram somados porque há informações que precisam de conferência ou moedas diferentes. Consulte a origem das movimentações."}
            </p>
          )}
          <div className={styles.tableTools}>
            <span>
              {count} {count === 1 ? "movimentação" : "movimentações"} no
              recorte
            </span>
            <label>
              <input
                type="checkbox"
                checked={query.has("pending")}
                onChange={(event) =>
                  filter("pending", event.target.checked ? "true" : "")
                }
              />
              Somente com revisão pendente
            </label>
          </div>
          {!data.movements.length ? (
            <p className={styles.empty} role="status">
              Nenhuma movimentação disponível neste recorte. Isso não confirma
              ausência de movimentação na conta.
            </p>
          ) : (
            <div
              className={`${styles.tableScroll} ${styles.movementTable}`}
              tabIndex={0}
              role="region"
              aria-label="Tabela de movimentações"
            >
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th>Data</th>
                    <th>Descrição original</th>
                    <th>Conta</th>
                    <th className={styles.numeric}>Entradas</th>
                    <th className={styles.numeric}>Saídas</th>
                    <th>Origem</th>
                  </tr>
                </thead>
                <tbody>
                  {data.movements.map((movement) => {
                    const amount = decimalCents(movement.amount);
                    return (
                      <tr key={movement.id}>
                        <td className={styles.date}>
                          {dateLabel(movement.date)}
                        </td>
                        <td className={styles.description}>
                          {movement.description}
                          {movement.possible_duplicate && (
                            <small>
                              Possível duplicidade · confira a origem
                            </small>
                          )}
                        </td>
                        <td>
                          {data.accounts.find(
                            (a) => a.id === movement.account_id,
                          )?.label ?? "Conta não identificada"}
                        </td>
                        <td className={`${styles.numeric} ${styles.inflow}`}>
                          {amount >= 0n
                            ? financialMoney(amount, movement.currency)
                            : "—"}
                        </td>
                        <td className={styles.numeric}>
                          {amount < 0n
                            ? financialMoney(-amount, movement.currency)
                            : "—"}
                        </td>
                        <td>
                          <button
                            className={styles.iconButton}
                            aria-label={`Ver origem de ${movement.description}`}
                            onClick={(event) => {
                              lastOrigin.current = event.currentTarget;
                              const next = financialQuery(queryString);
                              next.set("source", movement.id);
                              navigate(next);
                            }}
                          >
                            <FileText size={17} />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          <div className={styles.pagination}>
            <span>
              {data.movements.length}{" "}
              {data.movements.length === 1
                ? "registro nesta página"
                : "registros nesta página"}
            </span>
            {query.has("cursor") && (
              <button
                className={styles.button}
                onClick={() =>
                  filter(
                    "cursor",
                    previousCursors.get(cursorKey(query.get("cursor")!)) ?? "",
                  )
                }
              >
                {previousCursors.has(cursorKey(query.get("cursor")!))
                  ? "Página anterior"
                  : "Primeira página"}
              </button>
            )}
            {query.has("cursor") &&
              previousCursors.get(cursorKey(query.get("cursor")!)) && (
                <button
                  className={styles.button}
                  onClick={() => filter("cursor", "")}
                >
                  Primeira página
                </button>
              )}
            <button
              className={styles.button}
              disabled={!data.next_cursor}
              onClick={() => {
                setPreviousCursors((values) =>
                  new Map(values).set(
                    cursorKey(data.next_cursor!),
                    query.get("cursor") ?? "",
                  ),
                );
                const next = financialQuery(queryString);
                next.set("cursor", data.next_cursor!);
                next.delete("source");
                navigate(next);
              }}
            >
              Próxima página <ChevronRight size={15} />
            </button>
          </div>
          <p className={styles.footnote}>
            Entradas e saídas bancárias não representam, por si só, receitas e
            despesas. A variação bancária não representa lucro.
          </p>
          {source && (
            <SourceDialog
              key={`${clientId}:${source.id}`}
              movement={source}
              onClose={closeSource}
            />
          )}
          {query.has("source") && !source && (
            <div className={styles.notice} role="status">
              A movimentação selecionada não está disponível nesta página.
              <button className={styles.textButton} onClick={closeSource}>
                Voltar às movimentações
              </button>
            </div>
          )}
        </>
      )}
    </main>
  );
}
