"use client";
import Link from "next/link";
import { ArrowUpRight, Landmark, LogOut } from "lucide-react";
import { useProSession } from "@/components/pro-session-gate";
import styles from "./central.module.css";
export function CentralFrame({ children }: { children: React.ReactNode }) {
  const { logout } = useProSession();
  return (
    <div className={styles.root}>
      <header className={styles.topbar}>
        <Link href="/central" className={styles.brand}>
          <Landmark size={24} />
          <span>
            OFX Simples <strong>Central Financeira</strong>
          </span>
        </Link>
        <nav aria-label="Central Financeira">
          <Link href="/central">
            Empresas <ArrowUpRight size={14} />
          </Link>
          <button onClick={() => void logout()}>
            <LogOut size={16} /> Sair
          </button>
        </nav>
      </header>
      <main className={styles.main}>{children}</main>
    </div>
  );
}
