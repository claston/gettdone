import { ClientsPage } from "@/components/clients-page";
import {
  financialCenterVisible,
  proV2PreviewEnabled,
} from "@/config/product-visibility";
import { WorkspaceClientsPage } from "@/components/pro-v2/clients-page";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  if (proV2PreviewEnabled) return <WorkspaceClientsPage />;
  const query = await searchParams;
  const month = typeof query.month === "string" ? query.month : "";
  return (
    <ClientsPage
      month={month}
      financialCenterVisible={financialCenterVisible}
    />
  );
}
