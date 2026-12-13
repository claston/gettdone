import { redirect } from "next/navigation";
export default async function Page({
  params,
}: {
  params: Promise<{ clientId: string }>;
}) {
  const { clientId } = await params;
  redirect(`/central?area=finance&client=${encodeURIComponent(clientId)}`);
}
