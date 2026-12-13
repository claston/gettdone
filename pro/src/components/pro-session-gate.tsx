"use client";

import { LoaderCircle, LockKeyhole } from "lucide-react";
import {
  createContext,
  useCallback,
  type FormEvent,
  type ReactNode,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

import {
  createProAuthService,
  type ProAuthService,
  type ProUser,
} from "@/data/pro-auth-service";
import {
  PRO_SESSION_EXPIRED_EVENT,
  rememberProSession,
} from "@/data/pro-session-cache";

interface ProSessionContextValue {
  user: ProUser;
  logout(): Promise<void>;
  refreshUser(): Promise<void>;
}

const ProSessionContext = createContext<ProSessionContextValue | null>(null);

export function useProSession(): ProSessionContextValue {
  const session = useOptionalProSession();
  if (!session) {
    throw new Error("useProSession deve ser usado dentro de ProSessionGate.");
  }
  return session;
}

export function useOptionalProSession(): ProSessionContextValue | null {
  return useContext(ProSessionContext);
}

export function ProSessionGate({
  authService,
  children,
  title = "Entre no OFX Simples PRO",
  description = "Use sua conta cadastrada para validar o plano e liberar a conversão em lote.",
}: {
  authService?: ProAuthService;
  title?: string;
  description?: string;
  children: ReactNode;
}) {
  const defaultService = useMemo(
    () =>
      createProAuthService({
        apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
      }),
    [],
  );
  const activeService = authService ?? defaultService;
  const [status, setStatus] = useState<
    "checking" | "anonymous" | "authenticated"
  >("checking");
  const [user, setUser] = useState<ProUser | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ownerId = user?.user_id;
  const refreshUser = useCallback(async () => {
    if (!ownerId) return;
    const updated = await activeService.currentUser();
    // A late quota response must never restore a signed-out or different account.
    setUser((current) => {
      if (
        !current ||
        !updated ||
        current.user_id !== ownerId ||
        updated.user_id !== ownerId
      )
        return current;
      // Refreshing unchanged usage must not redraw a large document review.
      const keys = Object.keys(updated) as (keyof ProUser)[];
      return keys.length === Object.keys(current).length &&
        keys.every((key) => Object.is(current[key], updated[key]))
        ? current
        : updated;
    });
  }, [activeService, ownerId]);

  useEffect(() => {
    const expired = () => {
      setUser(null);
      setStatus("anonymous");
    };
    window.addEventListener(PRO_SESSION_EXPIRED_EVENT, expired);
    return () => window.removeEventListener(PRO_SESSION_EXPIRED_EVENT, expired);
  }, []);

  useEffect(() => {
    let active = true;
    void activeService
      .currentUser()
      .then((currentUser) => {
        if (!active) return;
        if (currentUser) rememberProSession(currentUser.user_id);
        setUser(currentUser);
        setStatus(currentUser ? "authenticated" : "anonymous");
      })
      .catch((caught) => {
        if (!active) return;
        setError(
          caught instanceof Error
            ? caught.message
            : "Não foi possível verificar sua sessão.",
        );
        setStatus("anonymous");
      });
    return () => {
      active = false;
    };
  }, [activeService]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      const authenticatedUser = await activeService.login(email, password);
      rememberProSession(authenticatedUser.user_id);
      setPassword("");
      setUser(authenticatedUser);
      setStatus("authenticated");
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught.message
          : "Não foi possível entrar no OFX Simples PRO.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const logout = async () => {
    await activeService.logout();
    setPassword("");
    setUser(null);
    setStatus("anonymous");
  };

  if (status === "checking") {
    return (
      <main className="standard-page session-gate-page" aria-busy="true">
        <LoaderCircle className="spin" size={24} />
        <p>Verificando sua sessão segura…</p>
      </main>
    );
  }

  if (status === "authenticated" && user) {
    return (
      <ProSessionContext.Provider value={{ user, logout, refreshUser }}>
        {children}
      </ProSessionContext.Provider>
    );
  }

  return (
    <main className="standard-page session-gate-page">
      <section className="session-gate-card">
        <span className="placeholder-icon">
          <LockKeyhole size={24} />
        </span>
        <div>
          <span className="eyebrow">Acesso seguro</span>
          <h1>{title}</h1>
          <p>{description}</p>
        </div>

        <form
          className="session-login-form"
          onSubmit={(event) => void submit(event)}
        >
          <label htmlFor="pro-login-email">E-mail</label>
          <input
            id="pro-login-email"
            name="email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />

          <label htmlFor="pro-login-password">Senha</label>
          <input
            id="pro-login-password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />

          <a href="https://www.ofxsimples.com.br/esqueci-senha.html">
            Esqueci minha senha
          </a>

          {error && (
            <p className="upload-error" role="alert">
              {error}
            </p>
          )}

          <button
            className="primary-button"
            type="submit"
            disabled={submitting}
          >
            {submitting && <LoaderCircle className="spin" size={16} />}
            {submitting ? "Entrando…" : "Entrar"}
          </button>
        </form>

        <p className="session-security-note">
          Sua sessão fica protegida em cookies HttpOnly. Nenhum token é exposto
          ao navegador.
        </p>
      </section>
    </main>
  );
}
