import { redirect } from "next/navigation";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const query = await searchParams;
  const next = new URLSearchParams({ tab: "all" });
  if (typeof query.client === "string") next.set("client", query.client);
  redirect(`/central?${next}`);
}
