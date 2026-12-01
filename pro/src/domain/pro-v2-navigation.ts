const companyId = /^client_[A-Za-z0-9]+$/;
const validMonth = /^20\d{2}-(0[1-9]|1[0-2])$/;

/** URL state only. No financial records or access grants are stored here. */
export function financialQuery(value: string): URLSearchParams {
  const input = new URLSearchParams(value);
  const result = new URLSearchParams();
  const month = input.get("month") ?? "";
  if (validMonth.test(month)) result.set("month", month);
  const accounts = [...new Set((input.get("accounts") ?? "").split(","))]
    .filter((id) => /^[A-Za-z0-9_-]{1,100}$/.test(id))
    .slice(0, 50);
  if (accounts.length) result.set("accounts", accounts.join(","));
  const day = input.get("day") ?? "";
  if (
    /^20\d{2}-\d{2}-(0[1-9]|[12]\d|3[01])$/.test(day) &&
    day.startsWith(month + "-")
  )
    result.set("day", day);
  if (input.get("pending") === "true") result.set("pending", "true");
  for (const key of ["cursor", "source"]) {
    const item = input.get(key);
    if (item && item.length <= (key === "cursor" ? 200 : 100))
      result.set(key, item);
  }
  return result;
}

export function financialRequest(query: URLSearchParams): string {
  const result = new URLSearchParams({ limit: "50" });
  if (query.has("month")) result.set("month", query.get("month")!);
  for (const account of (query.get("accounts") ?? "")
    .split(",")
    .filter(Boolean))
    result.append("account", account);
  if (query.has("day"))
    result.set("day", String(Number(query.get("day")!.slice(-2))));
  if (query.has("pending")) result.set("pending", "true");
  if (query.has("cursor")) result.set("cursor", query.get("cursor")!);
  return result.toString();
}

export function companyFromLocation(
  pathname: string,
  query: Pick<URLSearchParams, "get">,
): string | null {
  const candidate = pathname.startsWith("/financial/")
    ? pathname.split("/")[2]
    : ["/documents", "/work"].includes(pathname)
      ? query.get("client")
      : null;
  return candidate && companyId.test(candidate) ? candidate : null;
}

export function companyFinancialUrl(client: string, query = ""): string {
  const retained = financialQuery(query);
  retained.delete("source");
  return `/financial/${encodeURIComponent(client)}${retained.size ? `?${retained}` : ""}`;
}
