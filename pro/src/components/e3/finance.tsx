"use client";
import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import type { OrganizationCatalog } from "@/data/organization-service";
import { decimalCents, financialMoney } from "@/data/financial-center-service";
import { request, type FinancialReport } from "./api";
export function Finance({
  catalog,
  view,
  client,
  setClient,
  open,
}: {
  catalog: OrganizationCatalog;
  view: string;
  client: string;
  setClient(id: string): void;
  open(id: string): void;
}) {
  const router = useRouter(),
    query = useSearchParams();
  const month = query.get("from") ?? "",
    end = query.get("until") ?? "",
    account = query.get("account") ?? "",
    search = query.get("q") ?? "",
    direction = query.get("direction") ?? "all";
  const [cursor, setCursor] = useState(""),
    [data, setData] = useState<FinancialReport | null>(null),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(false),
    [drill, setDrill] = useState(false);
  function filter(values: Record<string, string>) {
    const params = new URLSearchParams(query.toString());
    for (const [key, value] of Object.entries(values)) {
      if (value) params.set(key, value);
      else params.delete(key);
    }
    router.replace(`/central?${params}`);
    setCursor("");
  }
  const setMonth = (v: string) => filter({ from: v }),
    setEnd = (v: string) => filter({ until: v }),
    setAccount = (v: string) => filter({ account: v }),
    setSearch = (v: string) => filter({ q: v }),
    setDirection = (v: string) => filter({ direction: v });
  useEffect(() => {
    if (!client) return;
    const abort = new AbortController();
    // Discard totals from the previous server filter before loading another.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLoading(true);
    setError("");
    setData(null);
    const q = new URLSearchParams({ search, direction, limit: "50" });
    if (month) q.set("month", month);
    if (end) q.set("end_month", end);
    if (account) q.append("account", account);
    if (cursor) q.set("cursor", cursor);
    void request<FinancialReport>(
      `/api/pro/financial-center/clients/${encodeURIComponent(client)}?${q}`,
      undefined,
      abort.signal,
    )
      .then(setData)
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message);
      })
      .finally(() => {
        if (!abort.signal.aborted) setLoading(false);
      });
    return () => abort.abort();
  }, [client, month, end, account, search, direction, cursor]);
  const money = (v: string, currency: string) =>
    financialMoney(decimalCents(v), currency);
  const monthly = new Map<
    string,
    {
      month: string;
      currency: string;
      inflows: bigint;
      outflows: bigint;
      net: bigint;
      count: number;
    }
  >();
  for (const r of data?.reports ?? []) {
    const key = r.month + r.currency;
    const old = monthly.get(key) ?? {
      month: r.month,
      currency: r.currency,
      inflows: 0n,
      outflows: 0n,
      net: 0n,
      count: 0,
    };
    monthly.set(key, {
      ...old,
      inflows: old.inflows + decimalCents(r.inflows),
      outflows: old.outflows + decimalCents(r.outflows),
      net: old.net + decimalCents(r.net),
      count: old.count + r.count,
    });
  }
  const titles: Record<string, string> = {
    monthly: "Resumo mensal",
    movements: "Movimentações",
    accounts: "Contas bancárias",
    statements: "Extratos",
  };
  function compose(period: string, kind: string, selectedAccount = "") {
    filter({
      from: period,
      until: period,
      direction: kind,
      account: selectedAccount,
    });
    setCursor("");
    setDrill(true);
  }
  const accountName = (id: string | null) =>
    catalog.accounts.find((a) => a.id === id)?.name ?? "Conta a confirmar";
  const lines = (
    <div className="e3-table">
      <table>
        <thead>
          <tr>
            <th>Data</th>
            <th>Descrição</th>
            <th>Conta</th>
            <th>Valor</th>
            <th>Documento</th>
          </tr>
        </thead>
        <tbody>
          {data?.movements.map((m) => (
            <tr key={m.id}>
              <td>{m.date.split("-").reverse().join("/")}</td>
              <td>
                {m.description}
                {m.pending && <small> · Conferir</small>}
              </td>
              <td>{accountName(m.account_id)}</td>
              <td className="e3-number">{money(m.amount, m.currency)}</td>
              <td>
                <button onClick={() => open(m.source.analysis_id)}>
                  {m.source.filename}
                  {m.source.page ? ` · p. ${m.source.page}` : ""}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
  return (
    <>
      <div className="w-page-heading">
        <div>
          <h1>{titles[view]}</h1>
          <p>
            Consulte os dados enviados ao Financeiro e seus documentos de
            origem.
          </p>
        </div>
      </div>
      <div className="e3-filters">
        <label>
          Cliente
          <select
            value={client}
            onChange={(e) => {
              setClient(e.target.value);
              setCursor("");
            }}
          >
            <option value="">Selecione um cliente</option>
            {catalog.clients.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          De
          <input
            type="month"
            value={month}
            onChange={(e) => {
              setMonth(e.target.value);
              setCursor("");
            }}
          />
        </label>
        <label>
          Até
          <input
            type="month"
            value={end}
            onChange={(e) => {
              setEnd(e.target.value);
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
            {catalog.accounts
              .filter((a) => a.client_id === client)
              .map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
          </select>
        </label>
        <label>
          Buscar movimentação
          <input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setCursor("");
            }}
          />
        </label>
        <label>
          Movimentos
          <select
            value={direction}
            onChange={(e) => {
              setDirection(e.target.value);
              setCursor("");
            }}
          >
            <option value="all">Todos</option>
            <option value="in">Entradas</option>
            <option value="out">Saídas</option>
          </select>
        </label>
      </div>
      {error && (
        <p role="alert" className="e3-notice">
          {error}
        </p>
      )}
      {loading && <p role="status">Consultando movimentos…</p>}
      {!client && <p>Selecione o cliente para consultar seus movimentos.</p>}
      {data && (
        <>
          <p className="e3-notice">
            Cobertura dos extratos ainda não confirmada. Os totais representam
            os movimentos disponíveis no período; não comprovam saldo completo,
            receita ou lucro.
          </p>
          {(data.unavailable_sources > 0 || data.legacy_sources > 0) && (
            <p className="e3-notice">
              Existem documentos deste cliente fora desta consulta. Os totais
              podem estar incompletos.
            </p>
          )}
          <p>
            {data.total}{" "}
            {data.total === 1
              ? "movimento encontrado"
              : "movimentos encontrados"}{" "}
            · {month || data.month}
            {end ? ` a ${end}` : ""}
          </p>
          {view === "movements" ? (
            lines
          ) : view === "monthly" ? (
            <div className="e3-table">
              <table>
                <thead>
                  <tr>
                    <th>Mês</th>
                    <th>Entradas</th>
                    <th>Saídas</th>
                    <th>Variação</th>
                    <th>Saldo</th>
                  </tr>
                </thead>
                <tbody>
                  {[...monthly.values()].map((r) => (
                    <tr key={r.month + r.currency}>
                      <td>
                        {r.month} · {r.currency}
                      </td>
                      <td className="e3-number">
                        <button onClick={() => compose(r.month, "in")}>
                          {financialMoney(r.inflows, r.currency)}
                        </button>
                      </td>
                      <td className="e3-number">
                        <button onClick={() => compose(r.month, "out")}>
                          {financialMoney(r.outflows, r.currency)}
                        </button>
                      </td>
                      <td className="e3-number">
                        <button onClick={() => compose(r.month, "all")}>
                          {financialMoney(r.net, r.currency)}
                        </button>
                      </td>
                      <td>Não confirmado</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p>
                Entradas e saídas incluem transferências. A separação exige
                identificação comprovada das duas pontas.
              </p>
            </div>
          ) : view === "accounts" ? (
            <div className="e3-table">
              <table>
                <thead>
                  <tr>
                    <th>Conta</th>
                    <th>Mês</th>
                    <th>Entradas</th>
                    <th>Saídas</th>
                    <th>Variação</th>
                    <th>Saldo</th>
                  </tr>
                </thead>
                <tbody>
                  {data.reports.map((r) => (
                    <tr key={r.month + r.account_id + r.currency}>
                      <td>{accountName(r.account_id)}</td>
                      <td>{r.month}</td>
                      <td>
                        <button
                          onClick={() =>
                            compose(
                              r.month,
                              "in",
                              r.account_id ?? "unidentified",
                            )
                          }
                        >
                          {money(r.inflows, r.currency)}
                        </button>
                      </td>
                      <td>
                        <button
                          onClick={() =>
                            compose(
                              r.month,
                              "out",
                              r.account_id ?? "unidentified",
                            )
                          }
                        >
                          {money(r.outflows, r.currency)}
                        </button>
                      </td>
                      <td>{money(r.net, r.currency)}</td>
                      <td>Não confirmado</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <>
              <h2>Cobertura dos extratos</h2>
              <div className="e3-table">
                <table>
                  <thead>
                    <tr>
                      <th>Conta</th>
                      <th>Documentos no período</th>
                      <th>Cobertura</th>
                    </tr>
                  </thead>
                  <tbody>
                    {catalog.accounts
                      .filter(
                        (a) =>
                          a.client_id === client &&
                          (!account || a.id === account),
                      )
                      .map((a) => (
                        <tr key={a.id}>
                          <td>{a.name}</td>
                          <td>
                            {new Set(
                              data.statements
                                .filter((s) => s.account_id === a.id)
                                .map((s) => s.analysis_id),
                            ).size || "Nenhum documento localizado"}
                          </td>
                          <td>Não confirmada</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
              <h2>Extratos enviados</h2>
              <div className="e3-table">
                <table>
                  <thead>
                    <tr>
                      <th>Documento</th>
                      <th>Conta</th>
                      <th>Movimentos observados</th>
                      <th>Quantidade</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.statements.map((s) => (
                      <tr key={s.analysis_id + s.account_id + s.currency}>
                        <td>
                          <button onClick={() => open(s.analysis_id)}>
                            {s.filename}
                          </button>
                        </td>
                        <td>{accountName(s.account_id)}</td>
                        <td>
                          {s.start} a {s.end}
                        </td>
                        <td>{s.count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
          {data.total === 0 && (
            <div className="e3-card">
              Nenhum movimento encontrado. Confira o período e as contas, ou
              envie um documento conferido pela Central de Documentos.
            </div>
          )}
          {view === "movements" && (
            <div className="e3-filters">
              {cursor && (
                <button className="button" onClick={() => setCursor("")}>
                  Primeira página
                </button>
              )}
              {data.next_cursor && (
                <button
                  className="button"
                  onClick={() => setCursor(data.next_cursor!)}
                >
                  Próxima página
                </button>
              )}
            </div>
          )}
          {drill && (
            <section className="e3-card" aria-label="Composição do total">
              <h2>Composição do total</h2>
              <button className="button" onClick={() => setDrill(false)}>
                Fechar composição
              </button>
              {lines}
              {data.next_cursor && (
                <button
                  className="button"
                  onClick={() => setCursor(data.next_cursor!)}
                >
                  Mais movimentos
                </button>
              )}
            </section>
          )}
        </>
      )}
    </>
  );
}
