import type { ProUser } from "@/data/pro-auth-service";

export function planUsage(user: Partial<ProUser>) {
  const limit = user.quota_limit;
  const remaining = user.quota_remaining;
  const pages = user.quota_mode === "pages";
  if (
    (!pages &&
      !["conversion", "document_conversion"].includes(user.quota_mode ?? "")) ||
    typeof limit !== "number" ||
    !Number.isFinite(limit) ||
    limit < 0 ||
    typeof remaining !== "number" ||
    !Number.isFinite(remaining) ||
    remaining < 0 ||
    remaining > limit
  )
    return null;
  const used = limit - remaining;
  const unit = pages
    ? limit === 1
      ? "página"
      : "páginas"
    : limit === 1
      ? "conversão"
      : "conversões";
  return {
    used,
    limit,
    remaining,
    label: `${used.toLocaleString("pt-BR")} de ${limit.toLocaleString("pt-BR")} ${unit}`,
  };
}
