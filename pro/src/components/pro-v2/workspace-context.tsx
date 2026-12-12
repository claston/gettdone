"use client";

import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import {
  organizationService,
  type OrganizationCatalog,
} from "@/data/organization-service";

type Workspace = {
  catalog: OrganizationCatalog | null;
  error: string;
  refresh(): void;
  financialVisits: Map<string, string>;
};
const Context = createContext<Workspace | null>(null);

/** Mounted inside the authenticated session; all state disappears on logout. */
export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [catalog, setCatalog] = useState<OrganizationCatalog | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [visits] = useState(() => new Map<string, string>());
  useEffect(() => {
    const controller = new AbortController();
    void organizationService
      .catalog(controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) {
          setCatalog(value);
          setError("");
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setCatalog(null);
          setError("Não foi possível carregar os clientes. Tente novamente.");
        }
      });
    return () => controller.abort();
  }, [attempt]);
  return (
    <Context.Provider
      value={{
        catalog,
        error,
        refresh: () => setAttempt((n) => n + 1),
        financialVisits: visits,
      }}
    >
      {children}
    </Context.Provider>
  );
}

export function useWorkspace() {
  const context = useContext(Context);
  if (!context) throw new Error("WorkspaceProvider is required.");
  return context;
}
