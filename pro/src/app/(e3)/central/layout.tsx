import { ProSessionGate } from "@/components/pro-session-gate";
import "@/components/e3/finance.css";
import "@/components/e3/e3.css";
export const metadata = { title: "Documentos e Financeiro | OFX Simples" };
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <ProSessionGate
      title="Entre no seu espaço de trabalho"
      description="Acesse seus documentos e as consultas financeiras com sua conta."
    >
      {children}
    </ProSessionGate>
  );
}
