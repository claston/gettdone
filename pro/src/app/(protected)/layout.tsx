import { ProSessionGate } from "@/components/pro-session-gate";
import { SessionPrefetch } from "@/components/session-prefetch";
import "@/components/e3/finance.css";
import "@/components/e3/e3.css";

export default function ProtectedLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <ProSessionGate
      title="Entre no seu espaço de trabalho"
      description="Acesse o Conversor, seus documentos e as consultas financeiras com sua conta."
    >
      <SessionPrefetch />
      {children}
    </ProSessionGate>
  );
}
