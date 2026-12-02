import { notFound } from "next/navigation";
import { ProSessionGate } from "@/components/pro-session-gate";
import { CentralFrame } from "@/components/central/central-frame";

export const metadata = {
  title: "Central Financeira · OFX Simples",
  description: "Importe, confira e consulte as movimentações da sua empresa.",
};
export default function CentralLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  if (process.env.CENTRAL_FINANCIAL_PREVIEW_ENABLED !== "true") notFound();
  return (
    <ProSessionGate central>
      <CentralFrame>{children}</CentralFrame>
    </ProSessionGate>
  );
}
