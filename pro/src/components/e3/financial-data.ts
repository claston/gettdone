import { useEffect, useState } from "react";
import { decimalCents, financialMoney } from "@/data/financial-center-service";
import { request, type FinancialReport } from "./api";
export const amount = (value: string | bigint, currency = "BRL") =>
  financialMoney(
    typeof value === "bigint" ? value : decimalCents(value),
    currency,
  );
export const dateLabel = (value: string) =>
  value.split("-").reverse().join("/");
export const monthLabel = (value: string) =>
  new Date(value + "-15T12:00:00Z").toLocaleDateString("pt-BR", {
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
export function monthEnd(value: string) {
  const [year, month] = value.split("-").map(Number);
  return new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10);
}
export function months(start: string, end: string) {
  const result: string[] = [];
  for (
    let current = start.slice(0, 7);
    current <= end.slice(0, 7) && result.length < 12;
  ) {
    result.push(current);
    const [year, month] = current.split("-").map(Number);
    current = new Date(Date.UTC(year, month, 1)).toISOString().slice(0, 7);
  }
  return result;
}
export function useFinancialData(
  client: string,
  params: string,
  enabled = true,
) {
  const [data, setData] = useState<FinancialReport | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    // A previous period's totals must never be presented as the new period's data.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setData(null);
    setError("");
    if (client && enabled)
      request<FinancialReport>(
        `/api/pro/financial-center/clients/${encodeURIComponent(client)}?${params}`,
        undefined,
        abort.signal,
      )
        .then(setData)
        .catch((e) => {
          if (!abort.signal.aborted) setError(e.message);
        });
    return () => abort.abort();
  }, [client, params, enabled]);
  return { data, error };
}
export function totals(reports: FinancialReport["reports"], currency: string) {
  return reports
    .filter((r) => r.currency === currency)
    .reduce(
      (v, r) => ({
        inflows: v.inflows + decimalCents(r.inflows),
        outflows: v.outflows + decimalCents(r.outflows),
        net: v.net + decimalCents(r.net),
        count: v.count + r.count,
      }),
      { inflows: 0n, outflows: 0n, net: 0n, count: 0 },
    );
}
export type Drill = { title: string; params: string };
export type FinancialMovement = FinancialReport["movements"][number];
export type FinancialSource = FinancialMovement["source"];
