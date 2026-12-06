import { redirect } from "next/navigation";
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ clientId: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { clientId } = await params;
  const previous = await searchParams;
  const query = new URLSearchParams({ area: "finance", client: clientId });
  if (typeof previous.month === "string") query.set("from", previous.month);
  if (typeof previous.account === "string")
    query.set("account", previous.account);
  redirect(`/central?${query}`);
}
