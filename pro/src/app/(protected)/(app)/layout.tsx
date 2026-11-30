import { AppShell } from "@/components/app-shell";
import {
  financialCenterDemoVisible,
  proV2PreviewEnabled,
} from "@/config/product-visibility";
import { WorkspaceShell } from "@/components/pro-v2/workspace-shell";
import { Suspense } from "react";

export default function StandardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  if (proV2PreviewEnabled)
    return (
      <Suspense fallback={<p role="status">Carregando escritório…</p>}>
        <WorkspaceShell>{children}</WorkspaceShell>
      </Suspense>
    );
  return (
    <AppShell financialDemoVisible={financialCenterDemoVisible}>
      {children}
    </AppShell>
  );
}
