import { CentralMovements } from "@/components/central/central-movements";
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ clientId: string }>;
  searchParams: Promise<{ month?: string; receipt?: string }>;
}) {
  const { clientId } = await params;
  const query = await searchParams;
  return (
    <CentralMovements
      key={clientId}
      clientId={clientId}
      initialMonth={query.month}
      receiptId={query.receipt}
    />
  );
}
