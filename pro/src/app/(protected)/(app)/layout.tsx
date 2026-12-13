"use client";

import { usePathname } from "next/navigation";
import { CentralShell } from "@/components/e3/central-shell";

export default function StandardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  return (
    <CentralShell area={pathname === "/account" ? "account" : "converter"}>
      {children}
    </CentralShell>
  );
}
