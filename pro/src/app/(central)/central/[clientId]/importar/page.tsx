import { CentralImport } from "@/components/central/central-import";
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ clientId: string }>;
  searchParams: Promise<{ batch?: string; document?: string }>;
}) {
  const { clientId } = await params;
  const query = await searchParams;
  return (
    <CentralImport
      key={`${clientId}:${query.batch ?? "new"}`}
      clientId={clientId}
      batchId={query.batch}
      documentId={query.document}
    />
  );
}
