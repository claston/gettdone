import { redirect } from "next/navigation";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const query = await searchParams;
  const next = new URLSearchParams({ area: "finance" });
  if (typeof query.month === "string" && /^\d{4}-\d{2}$/.test(query.month)) {
    next.set("from", query.month);
    next.set("until", query.month);
  }
  redirect(`/central?${next}`);
}
