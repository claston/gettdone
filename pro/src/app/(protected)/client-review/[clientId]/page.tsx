import { redirect } from "next/navigation";
export default async function Page({
  params,
}: {
  params: Promise<{ clientId: string }>;
}) {
  const { clientId } = await params;
  redirect(`/central?${new URLSearchParams({ client: clientId, tab: "all" })}`);
}
