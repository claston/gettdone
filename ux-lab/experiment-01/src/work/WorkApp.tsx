import { useEffect, useState } from "react";
import {
  Archive,
  CheckCheck,
  Inbox,
  Layers2,
  ListTodo,
  Menu,
  RotateCcw,
  Send,
  X,
} from "lucide-react";
import {
  initialWork,
  isReviewed,
  pendingReason,
  STORAGE_KEY,
  type WorkState,
  type WorkDocument,
} from "./model";
import { Documents } from "./Documents";
import { Financial } from "./Financial";
import { Review } from "./Review";
import { ImportDialog, SendDialog } from "./Transfers";
import { Modal } from "../Modal";
import "./work.css";

function readState(): WorkState {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
    if (
      raw?.schema === 1 &&
      Array.isArray(raw.docs) &&
      Array.isArray(raw.deliveries)
    )
      return raw;
  } catch {
    /* Empty or invalid local data starts a synthetic experiment. */
  }
  return initialWork();
}
export default function WorkApp() {
  const [state, setState] = useState(readState),
    [mobile, setMobile] = useState(false),
    [upload, setUpload] = useState(false),
    [sendIds, setSendIds] = useState<string[] | null>(null),
    [selection, setSelection] = useState<string[]>([]),
    [reset, setReset] = useState(false),
    [storageError, setStorageError] = useState("");
  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
      setStorageError("");
    } catch {
      setStorageError(
        "O navegador não conseguiu salvar. Mantenha esta página aberta e baixe os originais antes de sair.",
      );
    }
  }, [state]);
  const patch = (p: Partial<WorkState>) => setState((s) => ({ ...s, ...p }));
  const open = (doc: WorkDocument, queue: string[] = []) =>
    patch({ review: { id: doc.id, queue, origin: "Documentos" } });
  const tabs = [
    {
      id: "pending" as const,
      name: "Minha fila",
      icon: ListTodo,
      count: state.docs.filter((d) => !isReviewed(d)).length,
    },
    {
      id: "identity" as const,
      name: "A identificar",
      icon: Inbox,
      count: state.docs.filter((d) =>
        /Identificar|origem/.test(pendingReason(d)),
      ).length,
    },
    {
      id: "reviewed" as const,
      name: "Conferidos",
      icon: CheckCheck,
      count: state.docs.filter(
        (d) => isReviewed(d) && !state.deliveries.some((x) => x.docId === d.id),
      ).length,
    },
    {
      id: "sent" as const,
      name: "Enviados",
      icon: Send,
      count: state.deliveries.length,
    },
    {
      id: "all" as const,
      name: "Todos os documentos",
      icon: Archive,
      count: state.docs.length,
    },
  ];
  return (
    <div className="w-app">
      <div className="w-labbar">
        <a href="/">
          UX Lab <span>/</span> Experimento 3
        </a>
        <span className="w-demo-label">Demonstração · dados locais</span>
        <nav aria-label="Referências do experimento">
          <a href="/a">Modelo A</a>
          <a href="/e1/a">E1-A</a>
          <a href="/e2">E.2</a>
        </nav>
      </div>
      {storageError && (
        <div role="alert" className="w-notice">
          {storageError}
        </div>
      )}
      {state.review ? (
        <Review
          key={state.review.id}
          state={state}
          change={setState}
          close={() => patch({ review: null })}
          send={setSendIds}
        />
      ) : (
        <div className="w-layout">
          {mobile && (
            <button
              className="w-backdrop"
              aria-label="Fechar menu"
              onClick={() => setMobile(false)}
            />
          )}
          <aside className={`w-sidebar ${mobile ? "open" : ""}`}>
            <a className="brand" href="/e3">
              <span className="brand-symbol">
                <Layers2 size={22} />
              </span>
              <span>
                ofx<span className="brand-light">simples</span>
                <small>EXPERIMENTO 3</small>
              </span>
            </a>
            <button
              className="w-close-menu icon-button"
              aria-label="Fechar navegação"
              onClick={() => setMobile(false)}
            >
              <X size={20} />
            </button>
            <div className="w-area-switch" aria-label="Áreas de trabalho">
              <button
                className={state.area === "documents" ? "active" : ""}
                onClick={() => {
                  patch({ area: "documents" });
                  setMobile(false);
                }}
              >
                Central de Documentos
              </button>
              <button
                className={state.area === "finance" ? "active" : ""}
                onClick={() => {
                  patch({ area: "finance" });
                  setMobile(false);
                }}
              >
                Central Financeira
              </button>
            </div>
            <div className="w-side-label">
              {state.area === "documents" ? "TRABALHO" : "CONSULTA POR EMPRESA"}
            </div>
            <nav
              aria-label={
                state.area === "documents"
                  ? "Fila de trabalho"
                  : "Consulta financeira"
              }
            >
              {state.area === "documents" ? (
                tabs.map((t) => (
                  <button
                    key={t.id}
                    className={state.tab === t.id ? "active" : ""}
                    onClick={() => {
                      patch({ tab: t.id });
                      setSelection([]);
                      setMobile(false);
                    }}
                  >
                    <t.icon size={18} />
                    <span>{t.name}</span>
                    <small>{t.count}</small>
                  </button>
                ))
              ) : (
                <>
                  {(
                    [
                      ["monthly", "Resumo mensal"],
                      ["movements", "Movimentações"],
                      ["accounts", "Contas bancárias"],
                      ["statements", "Extratos"],
                    ] as const
                  ).map(([view, label]) => (
                    <button
                      key={view}
                      className={state.financeView === view ? "active" : ""}
                      onClick={() => {
                        patch({ financeView: view });
                        setMobile(false);
                      }}
                    >
                      {view === "statements" ? (
                        <Archive size={18} />
                      ) : (
                        <ListTodo size={18} />
                      )}
                      {label}
                    </button>
                  ))}
                </>
              )}
            </nav>
            <div className="w-sidebar-bottom">
              <p>
                Escritório demonstração<small>Seu espaço de trabalho</small>
              </p>
              <button onClick={() => setReset(true)}>
                <RotateCcw size={14} />
                Reiniciar Experimento 3
              </button>
            </div>
          </aside>
          <main className="w-main">
            <div className="w-topbar">
              <button
                className="icon-button w-menu"
                aria-label="Menu"
                onClick={() => setMobile(true)}
              >
                <Menu size={21} />
              </button>
              <span>
                {state.area === "documents"
                  ? "Trabalho"
                  : "Consulta financeira"}
              </span>
              <span className="w-topbar-status">
                {storageError
                  ? "Alterações ainda não salvas"
                  : "Salvo neste navegador"}
              </span>
            </div>
            <div className="w-content">
              {state.area === "documents" ? (
                <Documents
                  state={state}
                  patch={patch}
                  open={open}
                  upload={() => setUpload(true)}
                  selection={selection}
                  setSelection={setSelection}
                  send={setSendIds}
                />
              ) : (
                <Financial
                  state={state}
                  patch={patch}
                  open={(doc, rowId) =>
                    patch({
                      review: {
                        id: doc.id,
                        origin: "Financeiro",
                        rowId,
                        queue: [],
                      },
                    })
                  }
                />
              )}
            </div>
          </main>
        </div>
      )}
      {upload && (
        <ImportDialog
          state={state}
          change={setState}
          close={() => setUpload(false)}
        />
      )}
      {sendIds && (
        <SendDialog
          key={sendIds.join()}
          state={state}
          ids={sendIds}
          change={setState}
          close={() => {
            setSendIds(null);
            setSelection([]);
          }}
        />
      )}{" "}
      {reset && (
        <Modal title="Reiniciar Experimento 3" onClose={() => setReset(false)}>
          <div className="w-dialog-body">
            <p>
              Os arquivos enviados e as alterações deste experimento serão
              removidos deste navegador. A, B, C, D, E.1 e E.2 serão
              preservados.
            </p>
            <div className="w-dialog-actions">
              <button className="button" onClick={() => setReset(false)}>
                Cancelar
              </button>
              <button
                className="button primary"
                onClick={() => {
                  setState(initialWork());
                  setSelection([]);
                  setReset(false);
                  setMobile(false);
                }}
              >
                Reiniciar demonstração
              </button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
