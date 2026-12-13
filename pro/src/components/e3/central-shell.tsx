"use client";

import { Layers2, Menu, PanelLeftClose, PanelLeftOpen, RefreshCw, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, useSyncExternalStore, type ReactNode } from "react";
import { useProSession } from "@/components/pro-session-gate";
import { planUsage } from "@/domain/plan-usage";
import { PrivacySettings } from "./privacy-settings";

type Area = "documents" | "finance" | "converter" | "account";

const sidebarPreference = "ofx-pro-sidebar-collapsed";
const sidebarEvent = "ofx-pro-sidebar-change";
let fallbackCollapsed = false;
let memoryOnly = false;

function readSidebarPreference() {
  if (memoryOnly) return fallbackCollapsed;
  try {
    return window.localStorage.getItem(sidebarPreference) === "true";
  } catch {
    return fallbackCollapsed;
  }
}

function subscribeSidebar(listener: () => void) {
  window.addEventListener("storage", listener);
  window.addEventListener(sidebarEvent, listener);
  return () => {
    window.removeEventListener("storage", listener);
    window.removeEventListener(sidebarEvent, listener);
  };
}

function expandedOnServer() {
  return false;
}

export function CentralShell({
  area,
  children,
  sidebar,
  reviewing = false,
  workspace = false,
  onAreaChange,
}: {
  area: Area;
  children: ReactNode;
  sidebar?: ReactNode;
  reviewing?: boolean;
  workspace?: boolean;
  onAreaChange?(area: "documents" | "finance"): void;
}) {
  const { user, logout, refreshUser } = useProSession();
  const pathname = usePathname();
  const router = useRouter();
  const collapsed = useSyncExternalStore(
    subscribeSidebar,
    readSidebarPreference,
    expandedOnServer,
  );
  const [mobile, setMobile] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [usageError, setUsageError] = useState("");
  const usage = planUsage(user);
  const title = {
    documents: "Trabalho",
    finance: "Consulta financeira",
    converter: "Conversor",
    account: "Conta e plano",
  }[area];

  useEffect(() => {
    if (!refreshUser) return;
    let active = true;
    const refresh = () =>
      void refreshUser()
        .then(() => {
          if (active) setUsageError("");
        })
        .catch(() => {
          if (active) setUsageError("Não foi possível atualizar o consumo.");
        });
    refresh();
    window.addEventListener("focus", refresh);
    return () => {
      active = false;
      window.removeEventListener("focus", refresh);
    };
  }, [pathname, refreshUser]);

  function changeArea(next: "documents" | "finance") {
    setMobile(false);
    if (onAreaChange) onAreaChange(next);
    else
      router.push(next === "documents" ? "/central" : "/central?area=finance");
  }

  return (
    <div
      className={`w-app ${collapsed ? "sidebar-collapsed" : ""} ${reviewing ? "is-review" : ""} ${workspace ? "w-converter-workspace" : ""}`}
    >
      <div className="w-layout">
        {mobile && (
          <button
            className="w-backdrop"
            aria-label="Fechar menu"
            onClick={() => setMobile(false)}
          />
        )}
        <aside
          id="central-navigation"
          className={`w-sidebar ${mobile ? "open" : ""}`}
          onClick={(event) => {
            if ((event.target as Element).closest("a, button"))
              setMobile(false);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") setMobile(false);
          }}
        >
          <Link
            href="/central"
            className="brand"
            onClick={() => setMobile(false)}
          >
            <span className="brand-symbol">
              <Layers2 size={22} />
            </span>
            <span>
              ofx<span className="brand-light">simples</span>
            </span>
          </Link>
          <button
            className="w-close-menu"
            aria-label="Fechar navegação"
            onClick={() => setMobile(false)}
          >
            <X />
          </button>
          <div className="w-area-switch" role="navigation" aria-label="Módulos">
            <button
              className={area === "documents" ? "active" : ""}
              aria-current={area === "documents" ? "page" : undefined}
              onClick={() => changeArea("documents")}
            >
              Central de Documentos
            </button>
            <button
              className={area === "finance" ? "active" : ""}
              aria-current={area === "finance" ? "page" : undefined}
              onClick={() => changeArea("finance")}
            >
              Central Financeira
            </button>
            <Link
              href="/conversions"
              className={area === "converter" ? "active" : ""}
              aria-current={area === "converter" ? "page" : undefined}
              onClick={() => setMobile(false)}
            >
              Conversor
            </Link>
          </div>
          {sidebar}
          <div className="w-sidebar-bottom">
            <p>
              {user.name}
              <small>
                {user.plan_name?.trim() ||
                  user.plan_code?.trim() ||
                  "Seu espaço de trabalho"}
              </small>
            </p>
            <Link
              className="w-account-link"
              href="/account"
              aria-current={area === "account" ? "page" : undefined}
              onClick={() => setMobile(false)}
            >
              Conta e plano
            </Link>
            <button
              disabled={loggingOut}
              onClick={() => {
                setLoggingOut(true);
                setLogoutError("");
                void logout()
                  .catch(() =>
                    setLogoutError(
                      "Não foi possível encerrar sua sessão. Tente novamente.",
                    ),
                  )
                  .finally(() => setLoggingOut(false));
              }}
            >
              {loggingOut ? "Saindo…" : "Sair"}
            </button>
            <PrivacySettings onOpen={() => setMobile(false)} />
          </div>
        </aside>
        <main className="w-main">
          <div className="w-topbar">
            <button
              type="button"
              className="w-sidebar-toggle"
              aria-label={collapsed ? "Expandir menu lateral" : "Recolher menu lateral"}
              title={collapsed ? "Expandir menu lateral" : "Recolher menu lateral"}
              aria-expanded={!collapsed}
              aria-controls="central-navigation"
              onClick={() => {
                fallbackCollapsed = !collapsed;
                try {
                  window.localStorage.setItem(sidebarPreference, String(!collapsed));
                } catch {
                  // Keep the control usable when browser storage is unavailable.
                  memoryOnly = true;
                }
                window.dispatchEvent(new Event(sidebarEvent));
              }}
            >
              {collapsed ? <PanelLeftOpen size={21} /> : <PanelLeftClose size={21} />}
            </button>
            <button
              className="w-menu"
              aria-label="Menu"
              aria-expanded={mobile}
              aria-controls="central-navigation"
              onClick={() => setMobile(true)}
            >
              <Menu size={21} />
            </button>
            <span>{title}</span>
            <div className="w-plan-usage">
              <Link href="/account">
                {usage ? `Consumo: ${usage.label}` : "Consumo indisponível"}
              </Link>
              <button
                className="icon-button"
                aria-label="Atualizar consumo"
                disabled={refreshing}
                onClick={() => {
                  setRefreshing(true);
                  setUsageError("");
                  void refreshUser?.()
                    .catch(() =>
                      setUsageError("Não foi possível atualizar o consumo."),
                    )
                    .finally(() => setRefreshing(false));
                }}
              >
                <RefreshCw
                  size={14}
                  aria-hidden="true"
                  className={refreshing ? "spin" : ""}
                />
              </button>
              {usageError && <span role="status">{usageError}</span>}
            </div>
          </div>
          <div className="w-content">
            {logoutError && (
              <p className="e3-notice" role="alert">
                {logoutError}
              </p>
            )}
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
