export function reviewReturnTo(value: unknown): string {
  const fallback = "/conversions?view=batches";
  if (typeof value !== "string" || value.length > 2000) return fallback;
  let url: URL;
  try {
    url = new URL(value, "https://ofx.local");
  } catch {
    return fallback;
  }
  if (
    url.origin === "https://ofx.local" &&
    ["/documents", "/work"].includes(url.pathname)
  ) {
    const query = new URLSearchParams();
    for (const key of [
      "client",
      "type",
      "batch",
      "month",
      "account",
      "view",
      "q",
      "state",
      "order",
    ]) {
      const item = url.searchParams.get(key);
      if (item) query.set(key, item);
    }
    return `${url.pathname}${query.size ? `?${query}` : ""}`;
  }
  if (
    url.origin === "https://ofx.local" &&
    (/^\/demo\/financial\/[a-z]+$/.test(url.pathname) ||
      /^\/financial\/client_[A-Za-z0-9]+$/.test(url.pathname))
  ) {
    const query = new URLSearchParams();
    for (const key of ["month", "accounts", "tab", "day", "pending"]) {
      const item = url.searchParams.get(key);
      if (item !== null) query.set(key, item);
    }
    return url.pathname + (query.size ? `?${query}` : "");
  }
  if (
    url.origin === "https://ofx.local" &&
    (url.pathname === "/dashboard" ||
      /^\/client-review\/client_[A-Za-z0-9]+$/.test(url.pathname))
  )
    return url.pathname;
  if (
    url.origin === "https://ofx.local" &&
    /^\/works\/work_[A-Za-z0-9]+$/.test(url.pathname)
  )
    return url.pathname;
  if (url.origin !== "https://ofx.local" || url.pathname !== "/conversions")
    return fallback;
  const query = new URLSearchParams();
  for (const key of ["view", "client", "account", "period", "cursor"]) {
    const item = url.searchParams.get(key);
    if (item) query.set(key, item);
  }
  return `/conversions?${query}`;
}
