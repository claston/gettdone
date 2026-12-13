import { CentralShell } from "@/components/e3/central-shell";

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <CentralShell area="converter" workspace reviewing>
      {children}
    </CentralShell>
  );
}
