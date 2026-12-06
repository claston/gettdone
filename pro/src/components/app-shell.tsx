"use client";

import {
  Building2,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  FileStack,
  FolderOpen,
  LogOut,
  Menu,
  Settings,
  Zap,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Fragment, useState } from "react";

import { useOptionalProSession } from "@/components/pro-session-gate";
import type { ProUser } from "@/data/pro-auth-service";

const navigation = [
  { href: "/dashboard", label: "Clientes", icon: Building2 },
  { href: "/documents", label: "Documentos", icon: FolderOpen },
  { href: "/central", label: "Central de Documentos", icon: FolderOpen },
  { href: "/conversions", label: "Conversor", icon: FileStack },
];

export function AppShell({
  children,
  financialDemoVisible = false,
  demo = false,
}: {
  children: React.ReactNode;
  financialDemoVisible?: boolean;
  demo?: boolean;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState<string | null>(null);
  const pathname = usePathname();
  const router = useRouter();
  const session = useOptionalProSession();
  if (!session && !demo) throw new Error("AppShell exige uma sessão PRO.");
  const user = session?.user ?? {
    user_id: "financial-demo",
    name: "Demonstração fictícia",
    email: "demo@example.test",
    plan_name: "Demonstração",
  };
  const logout =
    session?.logout ??
    (async () => {
      router.push("/conversions");
    });
  const quota = formatQuota(user);
  const items = navigation.map((item) =>
    demo && item.href === "/dashboard"
      ? { ...item, href: "/demo/financial/clients" }
      : item,
  );
  if (financialDemoVisible)
    items.push({
      href: "/demo/financial/single",
      label: "Central · demonstração",
      icon: CalendarDays,
    });

  return (
    <div className={`app-shell ${collapsed ? "sidebar-collapsed" : ""}`}>
      <aside className="app-sidebar">
        <Link href="/conversions" className="app-brand">
          <span className="brand-icon">
            <Zap size={18} fill="currentColor" />
          </span>
          <span className="brand-copy">
            OFX Simples <b>PRO</b>
          </span>
        </Link>
        <button
          className="sidebar-toggle"
          onClick={() => setCollapsed((value) => !value)}
          aria-label={collapsed ? "Expandir menu" : "Recolher menu"}
        >
          {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
        </button>
        <nav aria-label="Navegação principal">
          <span className="nav-section">Escritório</span>
          {items.map((item) => {
            const Icon = item.icon;
            const active =
              pathname.startsWith(item.href) ||
              (item.href === "/documents" &&
                pathname.startsWith("/financial/")) ||
              (item.icon === CalendarDays &&
                pathname.startsWith("/demo/financial/") &&
                !pathname.endsWith("/clients"));
            return (
              <Fragment key={item.href}>
                {item.href === "/conversions" && (
                  <span className="nav-section">Ferramentas</span>
                )}
                <Link
                  href={item.href}
                  className={active ? "active" : ""}
                  aria-current={active ? "page" : undefined}
                  title={collapsed ? item.label : undefined}
                >
                  <Icon size={18} />
                  <span>{item.label}</span>
                </Link>
              </Fragment>
            );
          })}
        </nav>
        <div className="sidebar-bottom">
          <Link href="/account">
            <Settings size={18} />
            <span>Conta e plano</span>
          </Link>
          <button
            disabled={loggingOut}
            onClick={() => {
              if (loggingOut) return;
              setLoggingOut(true);
              setLogoutError(null);
              void logout()
                .catch(() =>
                  setLogoutError("Não foi possível encerrar sua sessão."),
                )
                .finally(() => setLoggingOut(false));
            }}
          >
            <LogOut size={18} />
            <span>{loggingOut ? "Saindo…" : "Sair"}</span>
          </button>
          <div className="sidebar-profile">
            <span>{initials(user.name)}</span>
            <div>
              <strong>{user.name}</strong>
              <small>{planLabel(user)}</small>
            </div>
          </div>
        </div>
      </aside>
      <div className="app-content">
        <header className="app-topbar">
          <button
            className="mobile-menu"
            aria-label={mobileOpen ? "Fechar menu" : "Abrir menu"}
            aria-expanded={mobileOpen}
            aria-controls="mobile-pro-navigation"
            onClick={() => setMobileOpen((value) => !value)}
          >
            <Menu size={19} />
          </button>
          {mobileOpen && (
            <nav
              id="mobile-pro-navigation"
              className="mobile-pro-navigation"
              aria-label="Navegação móvel"
              onKeyDown={(event) => {
                if (event.key === "Escape") setMobileOpen(false);
              }}
            >
              {items.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                >
                  {item.label}
                </Link>
              ))}
              <Link href="/account" onClick={() => setMobileOpen(false)}>
                Conta e plano
              </Link>
            </nav>
          )}
          <span className="topbar-spacer" />
          {quota && (
            <span className="quota-top">
              <Building2 size={15} /> {quota}
            </span>
          )}
        </header>
        {logoutError && (
          <p className="app-shell-error" role="alert">
            {logoutError}
          </p>
        )}
        {children}
      </div>
    </div>
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return (
    parts
      .slice(0, 2)
      .map((part) => part[0]?.toLocaleUpperCase("pt-BR") ?? "")
      .join("") || "OF"
  );
}

function planLabel(user: ProUser): string {
  const plan = user.plan_name?.trim() || user.plan_code?.trim();
  return plan ? `Plano ${plan}` : "Plano ativo";
}

function formatQuota(user: ProUser): string | null {
  if (
    typeof user.quota_remaining !== "number" ||
    typeof user.quota_limit !== "number"
  ) {
    return null;
  }
  const used = Math.max(0, user.quota_limit - user.quota_remaining);
  const unit = user.quota_mode === "pages" ? "páginas" : "conversões";
  return `${used} de ${user.quota_limit} ${unit} usadas`;
}
