"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  Building2,
  FolderOpen,
  Landmark,
  Layers2,
  LogOut,
  Menu,
  Settings,
  Users,
  X,
} from "lucide-react";
import { useProSession } from "@/components/pro-session-gate";
import {
  companyFinancialUrl,
  companyFromLocation,
  financialQuery,
} from "@/domain/pro-v2-navigation";
import { WorkspaceProvider, useWorkspace } from "./workspace-context";
import styles from "./pro-v2.module.css";

export function WorkspaceShell({ children }: { children: ReactNode }) {
  const { user } = useProSession();
  return (
    <WorkspaceProvider key={user.user_id}>
      <Navigation>{children}</Navigation>
    </WorkspaceProvider>
  );
}

function Navigation({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const search = useSearchParams();
  const router = useRouter();
  const { user, logout } = useProSession();
  const { catalog, financialVisits } = useWorkspace();
  const [mobile, setMobile] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState("");
  const toggle = useRef<HTMLButtonElement>(null);
  const sidebar = useRef<HTMLElement>(null);
  const clientId = companyFromLocation(pathname, search);
  const client = catalog?.clients.find((item) => item.id === clientId);
  const query = search.toString();
  useEffect(() => {
    if (!mobile) return;
    const panel = sidebar.current;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panel?.querySelector<HTMLAnchorElement>("a[href]")?.focus();
    const keyboard = (event: KeyboardEvent) => {
      if (!panel?.contains(document.activeElement) || event.defaultPrevented)
        return;
      if (event.key === "Escape") {
        event.preventDefault();
        setMobile(false);
        toggle.current?.focus();
      } else if (event.key === "Tab") {
        const links = panel.querySelectorAll<HTMLElement>(
          "a[href], button:not(:disabled)",
        );
        const first = links[0];
        const last = links[links.length - 1];
        if (document.activeElement === (event.shiftKey ? first : last)) {
          event.preventDefault();
          (event.shiftKey ? last : first)?.focus();
        }
      }
    };
    const resize = () => {
      if (window.innerWidth > 700) setMobile(false);
    };
    document.addEventListener("keydown", keyboard);
    window.addEventListener("resize", resize);
    return () => {
      document.body.style.overflow = overflow;
      document.removeEventListener("keydown", keyboard);
      window.removeEventListener("resize", resize);
    };
  }, [mobile]);
  useEffect(() => {
    if (clientId && pathname.startsWith("/financial/"))
      financialVisits.set(clientId, financialQuery(query).toString());
  }, [clientId, pathname, query, financialVisits]);
  const financialUrl = clientId
    ? companyFinancialUrl(
        clientId,
        pathname.startsWith("/financial/")
          ? query
          : financialVisits.get(clientId),
      )
    : "/dashboard";
  const documentsQuery = new URLSearchParams();
  if (clientId) documentsQuery.set("client", clientId);
  const month = search.get("month");
  if (month) documentsQuery.set("month", month);
  const documentsUrl = `/documents${documentsQuery.size ? `?${documentsQuery}` : ""}`;
  const nav = clientId
    ? [
        {
          href: financialUrl,
          label: "Financeiro",
          icon: Landmark,
          active: pathname.startsWith("/financial/"),
        },
        {
          href: documentsUrl,
          label: "Documentos",
          icon: FolderOpen,
          active: pathname === "/documents",
        },
      ]
    : [
        {
          href: "/dashboard",
          label: "Clientes",
          icon: Users,
          active: pathname === "/dashboard",
        },
        {
          href: "/conversions",
          label: "Conversor",
          icon: Layers2,
          active: pathname === "/conversions",
        },
        {
          href: "/documents",
          label: "Documentos",
          icon: FolderOpen,
          active: pathname === "/documents",
        },
      ];
  nav.push({
    href: `/work${clientId ? `?client=${encodeURIComponent(clientId)}` : ""}`,
    label: "Trabalho",
    icon: FolderOpen,
    active: pathname === "/work",
  });
  function closeMenu() {
    setMobile(false);
    toggle.current?.focus();
  }
  return (
    <div className={styles.shell}>
      {mobile && (
        <button
          className={styles.backdrop}
          aria-label="Fechar menu"
          onClick={closeMenu}
        />
      )}
      <aside
        ref={sidebar}
        id="v2-navigation"
        className={`${styles.sidebar} ${mobile ? styles.open : ""}`}
      >
        <Link
          href="/dashboard"
          className={styles.brand}
          onClick={() => setMobile(false)}
        >
          <Layers2 size={29} />
          <span>
            <b>ofx</b>simples <small>PRO</small>
          </span>
        </Link>
        <Link
          href="/dashboard"
          className={styles.scope}
          onClick={() => setMobile(false)}
        >
          <Building2 size={18} />
          <span>
            {clientId ? (client?.name ?? "Empresa") : "Meu escritório"}
            <small>
              {clientId
                ? "Voltar à carteira de clientes"
                : "Visão do escritório"}
            </small>
          </span>
        </Link>
        <nav aria-label="Navegação principal">
          {nav.map(({ href, label, icon: Icon, active }) => (
            <div key={label}>
              <Link
                href={href}
                className={active ? styles.active : undefined}
                aria-current={active ? "page" : undefined}
                onClick={() => setMobile(false)}
              >
                <Icon size={18} />
                {label}
              </Link>
              {label === "Financeiro" && active && (
                <Link
                  href={financialUrl}
                  className={styles.subnav}
                  aria-current="page"
                  onClick={() => setMobile(false)}
                >
                  Movimentações
                </Link>
              )}
            </div>
          ))}
        </nav>
        {clientId && (
          <Link
            href="/conversions"
            className={styles.converter}
            onClick={() => setMobile(false)}
          >
            <Layers2 size={16} />
            Conversor independente
          </Link>
        )}
        <div className={styles.sidebarBottom}>
          <Link href="/account">
            <Settings size={16} />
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
            <LogOut size={16} />
            {loggingOut ? "Saindo…" : "Sair"}
          </button>
          <small>{user.name}</small>
        </div>
      </aside>
      <div className={styles.content}>
        <header className={styles.topbar}>
          <button
            ref={toggle}
            className={styles.mobileMenu}
            aria-label={mobile ? "Fechar menu de navegação" : "Abrir menu"}
            aria-controls="v2-navigation"
            aria-expanded={mobile}
            onClick={() => setMobile(!mobile)}
          >
            {mobile ? <X size={20} /> : <Menu size={20} />}
          </button>
          <span>{clientId ? "Empresa" : "Escritório"}</span>
          {clientId ? (
            <select
              aria-label="Empresa ativa"
              value={client?.id ?? ""}
              onChange={(event) => {
                const target = event.target.value;
                if (!target) return;
                if (pathname === "/work") {
                  const next = new URLSearchParams(query);
                  next.set("client", target);
                  router.push(`/work?${next}`);
                } else if (pathname === "/documents") {
                  const next = new URLSearchParams();
                  next.set("client", target);
                  if (month) next.set("month", month);
                  router.push(`/documents?${next}`);
                } else
                  router.push(
                    companyFinancialUrl(target, financialVisits.get(target)),
                  );
              }}
            >
              <option value="" disabled>
                {catalog ? "Empresa indisponível" : "Carregando empresa…"}
              </option>
              {catalog?.clients.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          ) : (
            <strong>Carteira do escritório</strong>
          )}
          <small className={styles.topbarEnd}>
            {clientId
              ? "Financeiro e documentos"
              : "Clientes, conversor e documentos"}
          </small>
        </header>
        {logoutError && (
          <p role="alert" className={styles.notice}>
            {logoutError}
          </p>
        )}
        {children}
      </div>
    </div>
  );
}
