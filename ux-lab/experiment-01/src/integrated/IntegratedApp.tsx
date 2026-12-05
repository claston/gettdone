import { useEffect, useRef, useState } from "react";
import {
  Building2,
  ChevronDown,
  Download,
  FileText,
  FolderOpen,
  Landmark,
  Layers2,
  Menu,
  Plus,
  RotateCcw,
  Search,
  Upload,
  Users,
  X,
} from "lucide-react";
import { Modal } from "../Modal";
import { Financial } from "./Financial";
import {
  Original,
  Review,
  ImportPreview,
  FileStatus,
  type SetState,
} from "./Review";
import { convertedDownload, originalBlob, receiveUploads } from "./documents";
import { download } from "./files";
import {
  E2_KEY,
  initialIntegrated,
  examples,
  kindNames,
  companyName,
  accountLabel,
  allRows,
  dateLabel,
  monthLabel,
  sourceTemplates,
  statementsFor,
  originalRows,
  receiveExamples,
  archiveFiles,
  ensurePreparation,
  identifyFile,
  incorporate,
  preparationDifference,
  emptyFilter,
  normalize,
  type FinanceState,
  type LabFile,
  type FileKind,
  type Context,
  type Client,
} from "./model";
import "../finance/finance.css";
import "./integrated.css";

function loadState(): FinanceState {
  try {
    const s = JSON.parse(localStorage.getItem(E2_KEY) ?? "null");
    if (s?.clients && s?.files && s?.preparations && s?.nav) return s;
  } catch {
    /* Iniciar os exemplos se o estado salvo não puder ser lido. */
  }
  return initialIntegrated();
}
export default function IntegratedApp() {
  const [state, setState] = useState<FinanceState>(loadState),
    [mobile, setMobile] = useState(false),
    [upload, setUpload] = useState<"converter" | "documents" | null>(null),
    [viewer, setViewer] = useState<string | null>(null),
    [preview, setPreview] = useState<string[] | null>(null),
    [notice, setNotice] = useState(""),
    [reset, setReset] = useState(false),
    [saveError, setSaveError] = useState(false),
    [visit, setVisit] = useState(0);
  const [receipt, setReceipt] = useState<{
    ids: string[];
    count: number;
    documents: number;
    duplicates: number;
    returned: boolean;
  } | null>(null);
  useEffect(() => {
    try {
      localStorage.setItem(E2_KEY, JSON.stringify(state));
      setSaveError(false);
    } catch {
      setSaveError(true);
    }
  }, [state]);
  useEffect(() => {
    const sync = (e: StorageEvent) => {
      if (e.key === E2_KEY) setState(loadState());
    };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);
  const companyScope = state.nav.scope === "company";
  const office = (view: "clients" | "converter" | "documents") => {
    setState((s) => ({
      ...s,
      nav: { ...s.nav, scope: "office", view },
      returnTo: null,
      reviewId: null,
    }));
    setMobile(false);
    setNotice("");
  };
  const enterCompany = (
    id: string,
    view: "finance" | "documents" = "finance",
  ) => {
    setState((s) => ({
      ...s,
      context:
        id === s.context.companyId
          ? s.context
          : { ...s.context, companyId: id, accountIds: [] },
      documentFilter:
        id === s.context.companyId
          ? s.documentFilter
          : { ...s.documentFilter, companyId: "", accountId: "" },
      nav: { ...s.nav, scope: "company", view },
      table: id === s.context.companyId ? s.table : emptyFilter(),
      sourceFilter: id === s.context.companyId ? s.sourceFilter : "",
      reviewId: null,
      returnTo: null,
    }));
    setVisit((n) => n + 1);
    setMobile(false);
    setNotice("");
  };
  const startImport = () => {
    setState((s) => ({
      ...s,
      returnTo: {
        nav: s.nav,
        context: s.context,
        table: s.table,
        sourceFilter: s.sourceFilter,
      },
      nav: { ...s.nav, view: "converter" },
      reviewId: null,
    }));
    setUpload("converter");
  };
  const returnFinance = () => {
    setState((s) =>
      s.returnTo
        ? { ...s, ...s.returnTo, returnTo: null, reviewId: null }
        : {
            ...s,
            nav: { ...s.nav, scope: "company", view: "finance" },
            reviewId: null,
          },
    );
    setVisit((n) => n + 1);
  };
  const openReview = (id: string) => {
    setViewer(null);
    setPreview(null);
    setState((s) => {
      const next = ensurePreparation(s, id);
      return {
        ...next,
        conversionIds: [...new Set([...next.conversionIds, id])],
        reviewId: next.preparations[id] ? id : null,
      };
    });
  };
  const openPreview = (ids: string[]) => {
    setState((s) => ({ ...s, reviewId: null }));
    setPreview(ids);
  };
  const showMovements = (id: string) => {
    const file = state.files.find((f) => f.id === id)!,
      source = statementsFor(state).find((f) => f.id === file.sourceId);
    if (!source) return;
    setState((s) => ({
      ...s,
      context: {
        companyId: source.companyId,
        accountIds: [source.accountId],
        from: source.from,
        to: source.to,
      },
      nav: { scope: "company", view: "finance", financeView: "movements" },
      table: emptyFilter(),
      sourceFilter: source.id,
      reviewId: null,
      returnTo: null,
    }));
    setViewer(null);
    setPreview(null);
    setReceipt(null);
    setVisit((n) => n + 1);
  };
  const showDocuments = (ctx: Context, month = "", accountId = "") =>
    setState((s) => ({
      ...s,
      nav: { ...s.nav, scope: "company", view: "documents" },
      documentFilter: {
        query: "",
        kind: "statement",
        companyId: ctx.companyId,
        month,
        accountId,
      },
    }));
  const confirmImport = (ids: string[], archive: boolean) => {
    const result = incorporate(state, ids),
      support = (preview ?? []).filter((id) => !state.preparations[id]);
    let next = archive ? archiveFiles(result.state, support) : result.state;
    const count = next.documentIds.length - state.documentIds.length,
      returned = !!state.returnTo;
    if (state.returnTo) next = { ...next, ...state.returnTo, returnTo: null };
    next.reviewId = null;
    setState(next);
    setPreview(null);
    setVisit((n) => n + 1);
    setReceipt({
      ids: result.added,
      count: result.movementCount,
      documents: count,
      duplicates: (preview ?? []).filter((id) => {
        const p = state.preparations[id];
        return p && state.imported.includes(p.sourceId);
      }).length,
      returned,
    });
  };
  const nav = companyScope
    ? [
        { key: "finance", label: "Financeiro", Icon: Landmark },
        { key: "documents", label: "Documentos", Icon: FolderOpen },
      ]
    : [
        { key: "clients", label: "Clientes", Icon: Users },
        { key: "converter", label: "Conversor", Icon: Layers2 },
        { key: "documents", label: "Documentos", Icon: FolderOpen },
      ];
  return (
    <div className="ef-app e2-app">
      <div className="e2-labbar">
        <a href="/">UX Lab / Experimento E.2</a>
        <span>Dados fictícios</span>
        <a href="/e1/b">Comparar com E.1</a>
      </div>
      <div className="e2-shell">
        {mobile && (
          <button
            className="e2-mobile-backdrop"
            aria-label="Fechar menu"
            onClick={() => setMobile(false)}
          />
        )}
        <aside className={`e2-sidebar ${mobile ? "open" : ""}`}>
          <a className="e2-brand" href="/e2">
            <Layers2 size={27} />
            <span>
              <b>ofx</b>simples
            </span>
          </a>
          <button
            className="e2-scope-switch"
            onClick={() =>
              companyScope ? office("clients") : setMobile(false)
            }
          >
            <Building2 size={17} />
            <span>
              {companyScope
                ? companyName(state.context.companyId, state)
                : "Meu escritório"}
              <small>
                {companyScope
                  ? "Voltar à carteira de clientes"
                  : "Visão do escritório"}
              </small>
            </span>
          </button>
          <nav aria-label="Navegação E.2">
            {nav.map(({ key, label, Icon }) => (
              <button
                key={key}
                className={state.nav.view === key ? "active" : ""}
                onClick={() => {
                  setState((s) => ({
                    ...s,
                    nav: { ...s.nav, view: key as FinanceState["nav"]["view"] },
                    reviewId: null,
                  }));
                  setMobile(false);
                  setNotice("");
                }}
              >
                <Icon size={17} />
                {label}
              </button>
            ))}
          </nav>
          {companyScope && (
            <button
              className="e2-converter-entry"
              onClick={() => office("converter")}
            >
              <Layers2 size={16} /> Conversor independente
            </button>
          )}
          <div className="e2-sidebar-bottom">
            <button onClick={() => setReset(true)}>
              <RotateCcw size={14} /> Reiniciar E.2
            </button>
            <a href="/">Outros experimentos</a>
            <p>Alterações salvas neste navegador.</p>
          </div>
        </aside>
        <main className="e2-main">
          <header className="e2-topbar">
            <button
              className="ef-icon-button e2-mobile-menu"
              aria-label="Menu E.2"
              onClick={() => setMobile(!mobile)}
            >
              <Menu size={20} />
            </button>
            <span>{companyScope ? "Empresa" : "Escritório"}</span>
            {companyScope ? (
              <select
                aria-label="Empresa ativa"
                value={state.context.companyId}
                onChange={(e) =>
                  enterCompany(
                    e.target.value,
                    state.nav.view === "documents" ? "documents" : "finance",
                  )
                }
              >
                {state.clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            ) : (
              <strong>Carteira do escritório</strong>
            )}
            <span className="e2-topbar-end">
              {companyScope
                ? "Financeiro e documentos"
                : "Clientes, conversor e documentos"}
            </span>
          </header>
          <div
            className={`e2-content ${state.nav.view === "finance" && state.nav.financeView === "movements" ? "e2-dense" : ""}`}
          >
            {saveError && (
              <p role="alert" className="ef-alert">
                O navegador não conseguiu salvar as alterações. Baixe os
                arquivos antes de fechar esta página.
              </p>
            )}
            {notice && (
              <div className="e2-notice" role="status">
                <span>{notice}</span>
                <button
                  aria-label="Fechar aviso"
                  className="ef-icon-button"
                  onClick={() => setNotice("")}
                >
                  <X size={14} />
                </button>
              </div>
            )}
            {state.nav.view === "clients" && (
              <Clients state={state} setState={setState} enter={enterCompany} />
            )}
            {state.nav.view === "converter" && (
              <Converter
                state={state}
                setState={setState}
                upload={() => setUpload("converter")}
                review={openReview}
                importFiles={openPreview}
                openFile={setViewer}
                returnFinance={returnFinance}
                notice={setNotice}
              />
            )}
            {state.nav.view === "documents" && (
              <Documents
                state={state}
                setState={setState}
                upload={() => setUpload("documents")}
                openFile={setViewer}
                review={openReview}
                financial={showMovements}
              />
            )}
            {state.nav.view === "finance" && (
              <Financial
                key={visit}
                state={state}
                setState={setState}
                openFile={setViewer}
                importFiles={startImport}
                documents={showDocuments}
              />
            )}
          </div>
        </main>
      </div>
      {upload && (
        <UploadDialog
          state={state}
          mode={upload}
          close={() => setUpload(null)}
          done={(next, message) => {
            setState(next);
            setNotice(message);
            setUpload(null);
          }}
        />
      )}
      {state.reviewId && state.preparations[state.reviewId] && (
        <Review
          key={state.reviewId}
          state={state}
          setState={setState}
          id={state.reviewId}
          close={() => setState((s) => ({ ...s, reviewId: null }))}
          importFiles={openPreview}
          openFinance={showMovements}
        />
      )}
      {viewer && (
        <DocumentDialog
          key={viewer}
          state={state}
          setState={setState}
          id={viewer}
          close={() => setViewer(null)}
          review={openReview}
          financial={showMovements}
        />
      )}
      {preview && (
        <ImportPreview
          state={state}
          setState={setState}
          ids={preview}
          close={() => setPreview(null)}
          review={openReview}
          confirm={confirmImport}
        />
      )}
      {receipt && (
        <Modal
          title={
            receipt.count ? "Importação concluída" : "Documentos guardados"
          }
          className="ef-dialog e2-receipt"
          onClose={() => setReceipt(null)}
        >
          <div>
            <h3>
              {receipt.count
                ? `${receipt.count} movimentações incorporadas`
                : `${receipt.documents} documentos guardados`}
            </h3>
            <p>
              {receipt.count
                ? "Os dados já estão disponíveis nas contas e nos relatórios. Os originais estão em Documentos."
                : "Nenhuma movimentação bancária foi criada."}
            </p>
            {receipt.ids.map((id) => {
              const f = state.files.find((f) => f.id === id)!,
                p = state.preparations[id];
              return (
                <div className="e2-receipt-row" key={id}>
                  <div>
                    <strong>{companyName(p.companyId, state)}</strong>
                    <span>{f.name}</span>
                    <small>{accountLabel(p.accountId, state)}</small>
                  </div>
                  <button
                    className="ef-button"
                    onClick={() => showMovements(id)}
                  >
                    Ver movimentações
                  </button>
                </div>
              );
            })}
            {receipt.duplicates > 0 && (
              <p>
                {receipt.duplicates}{" "}
                {receipt.duplicates === 1
                  ? "extrato já importado foi mantido"
                  : "extratos já importados foram mantidos"}
                , sem substituir correções.
              </p>
            )}
          </div>
          <footer className="e2-dialog-footer">
            <button
              className="ef-button ef-primary"
              onClick={() => setReceipt(null)}
            >
              {receipt.returned ? "Voltar ao Financeiro" : "Continuar"}
            </button>
          </footer>
        </Modal>
      )}
      {reset && (
        <Modal
          title="Reiniciar E.2?"
          className="ef-dialog e2-small-dialog"
          onClose={() => setReset(false)}
        >
          <p>
            Restaura os exemplos e remove conversões, arquivos enviados e
            correções deste experimento. E.1 e os demais protótipos são
            preservados.
          </p>
          <footer className="e2-dialog-footer">
            <button className="ef-button" onClick={() => setReset(false)}>
              Cancelar
            </button>
            <button
              className="ef-button ef-primary"
              onClick={() => {
                setState(initialIntegrated());
                setReset(false);
                setMobile(false);
                setViewer(null);
                setPreview(null);
                setReceipt(null);
                setNotice("Exemplos de E.2 restaurados.");
                setVisit((n) => n + 1);
              }}
            >
              Reiniciar dados de E.2
            </button>
          </footer>
        </Modal>
      )}
    </div>
  );
}

function Clients({
  state,
  setState,
  enter,
}: {
  state: FinanceState;
  setState: SetState;
  enter: (id: string, view?: "finance" | "documents") => void;
}) {
  const [query, setQuery] = useState(""),
    [editing, setEditing] = useState<Client | null>(null),
    [name, setName] = useState(""),
    [sector, setSector] = useState(""),
    [error, setError] = useState("");
  const open = (c?: Client) => {
    setEditing(c ?? { id: "", name: "", sector: "", initials: "" });
    setName(c?.name ?? "");
    setSector(c?.sector ?? "");
    setError("");
  };
  const clients = state.clients.filter((c) =>
    normalize(c.name).includes(normalize(query)),
  );
  return (
    <>
      <div className="e2-page-heading">
        <div>
          <span className="e2-eyebrow">Visão do escritório</span>
          <h1>Clientes</h1>
        </div>
        <button className="ef-button ef-primary" onClick={() => open()}>
          <Plus size={16} /> Adicionar cliente
        </button>
      </div>
      <div className="e2-list-tools">
        <label className="e2-search">
          <Search size={17} />
          <input
            aria-label="Buscar cliente"
            placeholder="Buscar cliente"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <span>
          {clients.length} {clients.length === 1 ? "cliente" : "clientes"}
        </span>
      </div>
      <div className="e2-table-wrap">
        <table className="e2-client-table">
          <thead>
            <tr>
              <th>Empresa</th>
              <th>Contas</th>
              <th>Documentos</th>
              <th>Movimentações importadas</th>
              <th>Consultar</th>
            </tr>
          </thead>
          <tbody>
            {clients.map((c) => (
              <tr key={c.id}>
                <td>
                  <button
                    className="e2-client-name"
                    onClick={() => enter(c.id)}
                  >
                    <span className="e2-avatar">{c.initials}</span>
                    <span>
                      <strong>{c.name}</strong>
                      <small>{c.sector || "Empresa cadastrada"}</small>
                    </span>
                  </button>
                </td>
                <td>
                  {state.accounts.filter((a) => a.companyId === c.id).length}
                </td>
                <td>
                  {
                    state.files.filter(
                      (f) =>
                        state.documentIds.includes(f.id) &&
                        f.companyId === c.id,
                    ).length
                  }
                </td>
                <td>
                  {allRows(state).filter((r) => r.companyId === c.id).length}
                </td>
                <td>
                  <div className="ef-actions">
                    <button className="ef-link" onClick={() => enter(c.id)}>
                      Financeiro
                    </button>
                    <button
                      className="ef-link"
                      onClick={() => enter(c.id, "documents")}
                    >
                      Documentos
                    </button>
                    <button
                      className="ef-icon-button"
                      aria-label={`Editar ${c.name}`}
                      onClick={() => open(c)}
                    >
                      <ChevronDown size={15} />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!clients.length && (
          <p className="e2-empty-line">Nenhum cliente encontrado.</p>
        )}
      </div>
      <p className="e2-note">
        A carteira reúne empresas com documentos ou dados financeiros. O
        Conversor pode ser usado sem cadastrar um cliente.
      </p>
      {editing && (
        <Modal
          title={editing.id ? "Editar cliente" : "Adicionar cliente"}
          className="ef-dialog e2-small-dialog"
          onClose={() => setEditing(null)}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!name.trim()) {
                setError("Informe o nome da empresa.");
                return;
              }
              const c = {
                ...editing,
                id: editing.id || crypto.randomUUID(),
                name: name.trim(),
                sector: sector.trim(),
                initials: name
                  .trim()
                  .split(/\s+/)
                  .slice(0, 2)
                  .map((v) => v[0])
                  .join("")
                  .toUpperCase(),
              };
              setState((s) => ({
                ...s,
                clients: editing.id
                  ? s.clients.map((x) => (x.id === editing.id ? c : x))
                  : [...s.clients, c],
              }));
              setEditing(null);
            }}
          >
            <label>
              Nome da empresa
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <label>
              Atividade (opcional)
              <input
                value={sector}
                onChange={(e) => setSector(e.target.value)}
              />
            </label>
            {error && <p role="alert">{error}</p>}
            <button className="ef-button ef-primary">Salvar cliente</button>
          </form>
        </Modal>
      )}
    </>
  );
}

function Converter({
  state,
  setState,
  upload,
  review,
  importFiles,
  openFile,
  returnFinance,
  notice,
}: {
  state: FinanceState;
  setState: SetState;
  upload: () => void;
  review: (id: string) => void;
  importFiles: (ids: string[]) => void;
  openFile: (id: string) => void;
  returnFinance: () => void;
  notice: (s: string) => void;
}) {
  const [selection, setSelection] = useState<string[] | null>(null),
    [busy, setBusy] = useState(false);
  const files = state.conversionIds
      .map((id) => state.files.find((f) => f.id === id)!)
      .filter(Boolean),
    selected = files.filter(
      (f) => selection === null || selection.includes(f.id),
    ),
    converted = selected.filter((f) => state.preparations[f.id]);
  const hasWarning = converted.some(
    (f) => preparationDifference(state, f.id) !== 0,
  );
  const convertedCount = files.filter((f) => state.preparations[f.id]).length;
  const supportCount = files.length - convertedCount;
  const exportFiles = async (format: "ofx" | "xlsx" | "csv") => {
    setBusy(true);
    try {
      const result = await convertedDownload(
        state,
        converted.map((f) => f.id),
        format,
      );
      download(result.blob, result.name);
      notice(
        `${converted.length} ${converted.length === 1 ? "conversão baixada" : "conversões baixadas"}. Nenhum dado foi importado no Financeiro.`,
      );
    } catch (e) {
      notice((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      {state.returnTo && (
        <div className="e2-return-context">
          <span>
            Importação iniciada em{" "}
            <strong>
              {companyName(state.returnTo.context.companyId, state)}
            </strong>{" "}
            · {dateLabel(state.returnTo.context.from)} a{" "}
            {dateLabel(state.returnTo.context.to)}
          </span>
          <button className="ef-link" onClick={returnFinance}>
            Voltar ao Financeiro
          </button>
        </div>
      )}
      <div className="e2-page-heading">
        <div>
          <span className="e2-eyebrow">Conversão PRO</span>
          <h1>Conversor de extratos</h1>
        </div>
        <button className="ef-button ef-primary" onClick={upload}>
          <Upload size={16} /> Enviar arquivos
        </button>
      </div>
      <p className="e2-intro">
        Converta vários extratos, revise os resultados e baixe os arquivos. A
        importação no Financeiro é opcional.
      </p>
      {!files.length ? (
        <div
          className="e2-upload-empty"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            if (!busy) {
              setBusy(true);
              void receiveUploads(
                state,
                Array.from(e.dataTransfer.files),
                "converter",
              )
                .then((r) => {
                  setState(r.state);
                  notice(
                    `${r.added.length ? `${r.added.length} ${r.added.length === 1 ? "arquivo recebido" : "arquivos recebidos"}. ` : ""}A extração é simulada somente nos exemplos; os demais originais podem ser guardados em Documentos.${r.skipped.length ? " Alguns arquivos excederam o limite local de tamanho." : ""}`,
                  );
                })
                .catch(() =>
                  notice(
                    "Não foi possível ler os arquivos. Tente selecioná-los novamente.",
                  ),
                )
                .finally(() => setBusy(false));
            }
          }}
        >
          <Upload size={30} />
          <h2>Adicione os extratos para começar</h2>
          <p>
            PDF e OFX nos exemplos. Não é necessário cadastrar cliente, conta ou
            período.
          </p>
          <button className="ef-button ef-primary" onClick={upload}>
            Selecionar arquivos ou exemplos
          </button>
          <small>
            A extração deste laboratório é simulada com documentos fictícios.
          </small>
        </div>
      ) : (
        <>
          <div className="e2-result-heading">
            <h2>Resultados da conversão</h2>
            <span>
              {[
                convertedCount
                  ? `${convertedCount} ${convertedCount === 1 ? "extrato com dados" : "extratos com dados"}`
                  : "",
                supportCount
                  ? `${supportCount} ${supportCount === 1 ? "documento de apoio" : "documentos de apoio"}`
                  : "",
              ]
                .filter(Boolean)
                .join(" · ")}
            </span>
          </div>
          <div className="e2-table-wrap">
            <table className="e2-conversion-table">
              <thead>
                <tr>
                  <th className="e2-check-column">
                    <input
                      type="checkbox"
                      aria-label="Selecionar todos os arquivos"
                      checked={selected.length === files.length}
                      onChange={(e) =>
                        setSelection(e.target.checked ? null : [])
                      }
                    />
                  </th>
                  <th>Arquivo</th>
                  <th>Empresa identificada</th>
                  <th>Período / movimentos</th>
                  <th>Resultado</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {files.map((f) => {
                  const p = state.preparations[f.id],
                    source = sourceTemplates.find((s) => s.id === f.sourceId);
                  return (
                    <tr key={f.id} data-testid={`conversion-${f.id}`}>
                      <td>
                        <input
                          type="checkbox"
                          aria-label={`Selecionar ${f.name}`}
                          checked={selected.some((x) => x.id === f.id)}
                          onChange={(e) =>
                            setSelection(
                              e.target.checked
                                ? [...selected.map((x) => x.id), f.id]
                                : selected
                                    .filter((x) => x.id !== f.id)
                                    .map((x) => x.id),
                            )
                          }
                        />
                      </td>
                      <td>
                        <button
                          className="e2-file-name"
                          onClick={() => (p ? review(f.id) : openFile(f.id))}
                        >
                          <FileText size={18} />
                          <span>
                            {f.name}
                            <small>{kindNames[f.kind]}</small>
                          </span>
                        </button>
                      </td>
                      <td>{companyName(p?.companyId ?? f.companyId, state)}</td>
                      <td>
                        {source ? (
                          <>
                            <span>
                              {dateLabel(source.from)} a {dateLabel(source.to)}
                            </span>
                            <small>
                              {
                                originalRows.filter(
                                  (r) => r.sourceId === source.id,
                                ).length
                              }{" "}
                              movimentações
                            </small>
                          </>
                        ) : (
                          <span>Não gera movimentações</span>
                        )}
                      </td>
                      <td>
                        <FileStatus state={state} file={f} />
                      </td>
                      <td>
                        <button
                          className="ef-link"
                          onClick={() => (p ? review(f.id) : openFile(f.id))}
                        >
                          {p ? "Revisar resultado" : "Ver documento"}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="e2-converter-actions">
            <span>
              {selected.length}{" "}
              {selected.length === 1
                ? "arquivo selecionado"
                : "arquivos selecionados"}
            </span>
            <details className="ef-popover e2-download">
              <summary
                className={`ef-button ${state.returnTo ? "" : "ef-primary"}`}
              >
                <Download size={16} /> Baixar conversões
              </summary>
              <div className="ef-popover-body">
                {(["ofx", "xlsx", "csv"] as const).map((format) => (
                  <button
                    key={format}
                    disabled={busy || !converted.length}
                    onClick={() => void exportFiles(format)}
                  >
                    {format === "xlsx" ? "Excel (.xlsx)" : format.toUpperCase()}
                    {converted.length > 1 ? " em ZIP" : ""}
                  </button>
                ))}
                {hasWarning && (
                  <small>
                    Há diferença de valores em um dos extratos. Revise o
                    resultado antes de utilizar os arquivos.
                  </small>
                )}
                {converted.some((f) => !state.preparations[f.id].accountId) && (
                  <small>
                    Em extratos sem conta identificada, o OFX mantém a conta
                    como não identificada. Nenhum cadastro é obrigatório para
                    baixar.
                  </small>
                )}
              </div>
            </details>
            <button
              className="ef-button"
              disabled={!selected.length}
              onClick={() => {
                const next = archiveFiles(
                  state,
                  selected.map((f) => f.id),
                );
                const count =
                  next.documentIds.length - state.documentIds.length;
                setState(next);
                notice(
                  count
                    ? `${count} ${count === 1 ? "original guardado" : "originais guardados"} em Documentos. O Financeiro não foi alterado.`
                    : "Os originais selecionados já estão em Documentos.",
                );
              }}
            >
              Guardar originais
            </button>
            <button
              className={`ef-button ${state.returnTo ? "ef-primary" : ""}`}
              disabled={!converted.length}
              onClick={() => importFiles(selected.map((f) => f.id))}
            >
              Importar no Financeiro
            </button>
          </div>
          <div className="e2-conversion-finish">
            <p>
              Notas fiscais, comprovantes e outros documentos são mantidos como
              arquivos. Não são convertidos em entradas ou saídas bancárias.
            </p>
            <button
              className="ef-link"
              onClick={() => {
                setState((s) => ({ ...s, reviewId: null }));
                notice(
                  "Conversão finalizada. Os resultados permanecem disponíveis neste navegador. Nenhuma importação adicional foi realizada.",
                );
              }}
            >
              Finalizar conversão
            </button>
          </div>
        </>
      )}
    </>
  );
}

function Documents({
  state,
  setState,
  upload,
  openFile,
  review,
  financial,
}: {
  state: FinanceState;
  setState: SetState;
  upload: () => void;
  openFile: (id: string) => void;
  review: (id: string) => void;
  financial: (id: string) => void;
}) {
  const f = state.documentFilter,
    company =
      state.nav.scope === "company" ? state.context.companyId : f.companyId;
  const files = state.files.filter(
    (x) =>
      state.documentIds.includes(x.id) &&
      (!company || x.companyId === company) &&
      (!f.kind || x.kind === f.kind) &&
      (!f.month || x.month === f.month) &&
      (!f.accountId ||
        state.placements[x.sourceId ?? ""]?.accountId === f.accountId) &&
      normalize(
        `${x.name} ${companyName(x.companyId, state)} ${kindNames[x.kind]}`,
      ).includes(normalize(f.query)),
  );
  const patch = (changes: Partial<FinanceState["documentFilter"]>) =>
    setState((s) => ({
      ...s,
      documentFilter: { ...s.documentFilter, ...changes },
    }));
  return (
    <>
      <div className="e2-page-heading">
        <div>
          <span className="e2-eyebrow">
            {state.nav.scope === "company"
              ? companyName(company, state)
              : "Visão do escritório"}
          </span>
          <h1>Documentos</h1>
        </div>
        <button className="ef-button ef-primary" onClick={upload}>
          <Upload size={16} /> Enviar documentos
        </button>
      </div>
      <div className="e2-document-tools">
        <label className="e2-search">
          <Search size={16} />
          <input
            aria-label="Pesquisar documentos"
            placeholder="Nome do arquivo ou empresa"
            value={f.query}
            onChange={(e) => patch({ query: e.target.value })}
          />
        </label>
        {state.nav.scope === "office" && (
          <select
            aria-label="Filtrar empresa dos documentos"
            value={f.companyId}
            onChange={(e) =>
              patch({ companyId: e.target.value, accountId: "" })
            }
          >
            <option value="">Todas as empresas</option>
            {state.clients.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        )}
        <select
          aria-label="Tipo de documento"
          value={f.kind}
          onChange={(e) => patch({ kind: e.target.value })}
        >
          <option value="">Todos os tipos</option>
          {Object.entries(kindNames).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
        <label className="e2-month-filter">
          Mês
          <input
            aria-label="Mês dos documentos"
            type="month"
            value={f.month}
            onChange={(e) => patch({ month: e.target.value })}
          />
        </label>
        {(f.query || f.kind || f.month || f.companyId || f.accountId) && (
          <button
            className="ef-link"
            onClick={() =>
              patch({
                query: "",
                kind: "",
                month: "",
                companyId: "",
                accountId: "",
              })
            }
          >
            Limpar filtros
          </button>
        )}
      </div>
      {f.accountId && (
        <p className="e2-source-filter">
          Conta: {accountLabel(f.accountId, state)}{" "}
          <button className="ef-link" onClick={() => patch({ accountId: "" })}>
            Todas as contas
          </button>
        </p>
      )}
      <div className="e2-result-heading">
        <span>
          {files.length} {files.length === 1 ? "documento" : "documentos"}
        </span>
        <small>
          Originais preservados · documentos de apoio não geram movimentos
        </small>
      </div>
      <div className="e2-table-wrap">
        <table className="e2-documents-table">
          <thead>
            <tr>
              <th>Arquivo</th>
              <th>Tipo</th>
              <th>Empresa</th>
              <th>Mês</th>
              <th>Dados financeiros</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {files.map((file) => (
              <tr key={file.id} data-testid={`document-${file.id}`}>
                <td>
                  <button
                    className="e2-file-name"
                    onClick={() => openFile(file.id)}
                  >
                    <FileText size={18} />
                    {file.name}
                  </button>
                </td>
                <td>{kindNames[file.kind]}</td>
                <td>{companyName(file.companyId, state)}</td>
                <td>
                  {file.month
                    ? monthLabel(file.month, true)
                    : "Não identificado"}
                </td>
                <td>
                  <FileStatus state={state} file={file} />
                </td>
                <td>
                  <div className="ef-actions">
                    {file.sourceId && file.kind === "statement" && (
                      <button
                        className="ef-link"
                        onClick={() =>
                          state.imported.includes(file.sourceId!)
                            ? financial(file.id)
                            : review(file.id)
                        }
                      >
                        {state.imported.includes(file.sourceId)
                          ? "Ver movimentações"
                          : "Preparar extrato"}
                      </button>
                    )}
                    <button
                      className="ef-icon-button"
                      aria-label={`Baixar ${file.name}`}
                      onClick={() => download(originalBlob(file), file.name)}
                    >
                      <Download size={16} />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!files.length && (
          <div className="e2-empty-line">
            <h3>Nenhum documento neste recorte</h3>
            <p>Altere os filtros ou envie os arquivos que deseja organizar.</p>
          </div>
        )}
      </div>
    </>
  );
}

function DocumentDialog({
  state,
  setState,
  id,
  close,
  review,
  financial,
}: {
  state: FinanceState;
  setState: SetState;
  id: string;
  close: () => void;
  review: (id: string) => void;
  financial: (id: string) => void;
}) {
  const file = state.files.find((f) => f.id === id)!,
    imported = !!file.sourceId && state.imported.includes(file.sourceId),
    [error, setError] = useState("");
  const update = (
    patch: Partial<Pick<LabFile, "kind" | "companyId" | "month">>,
  ) => {
    try {
      setState(identifyFile(state, id, patch));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <Modal
      title="Documento original"
      className="ef-dialog e2-document-dialog"
      onClose={close}
    >
      <div className="e2-document-split">
        <section className="e2-document-fields">
          <h3>{file.name}</h3>
          <label>
            Tipo
            <select
              aria-label="Identificar tipo do documento"
              disabled={imported}
              value={file.kind}
              onChange={(e) => update({ kind: e.target.value as FileKind })}
            >
              {Object.entries(kindNames).map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Empresa
            <select
              aria-label="Identificar empresa do documento"
              value={file.companyId}
              disabled={imported}
              onChange={(e) => update({ companyId: e.target.value })}
            >
              <option value="">Não identificada</option>
              {state.clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Mês
            <input
              aria-label="Identificar mês do documento"
              type="month"
              value={file.month}
              disabled={imported}
              onChange={(e) => update({ month: e.target.value })}
            />
          </label>
          <FileStatus state={state} file={file} />
          {error && <p role="alert">{error}</p>}
          {file.sourceId && file.kind === "statement" ? (
            <button
              className="ef-button ef-primary"
              onClick={() => (imported ? financial(id) : review(id))}
            >
              {imported
                ? "Ver movimentações no Financeiro"
                : state.preparations[id]
                  ? "Consultar dados extraídos"
                  : "Preparar e revisar extrato"}
            </button>
          ) : (
            <p className="e2-note">
              {file.originalData
                ? "A extração deste laboratório está disponível apenas para os exemplos. Este original pode ser organizado e baixado."
                : "Documento de apoio. Não gera movimentações financeiras."}
            </p>
          )}
          {imported && (
            <p className="e2-note">
              A identificação acompanha a importação confirmada. O original
              permanece intacto.
            </p>
          )}
        </section>
        <Original file={file} />
      </div>
      <footer className="e2-dialog-footer">
        <button
          className="ef-button"
          onClick={() => download(originalBlob(file), file.name)}
        >
          <Download size={15} /> Baixar original
        </button>
        <button className="ef-button" onClick={close}>
          Fechar documento
        </button>
      </footer>
    </Modal>
  );
}

function UploadDialog({
  state,
  mode,
  close,
  done,
}: {
  state: FinanceState;
  mode: "converter" | "documents";
  close: () => void;
  done: (s: FinanceState, message: string) => void;
}) {
  const [selected, setSelected] = useState(examples.map((f) => f.id)),
    [tab, setTab] = useState<"examples" | "files">("examples"),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const upload = async (files: File[]) => {
    setBusy(true);
    try {
      const r = await receiveUploads(state, files, mode);
      done(
        r.state,
        `${r.added.length ? `${r.added.length} ${r.added.length === 1 ? "arquivo recebido" : "arquivos recebidos"}. ` : ""}${r.duplicates.length ? `${r.duplicates.length} ${r.duplicates.length === 1 ? "arquivo já estava disponível e foi reutilizado" : "arquivos já estavam disponíveis e foram reutilizados"}. ` : ""}${r.skipped.length ? `Fora do limite local: ${r.skipped.join(", ")}. ` : ""}A extração está disponível apenas para os exemplos; os demais arquivos podem ser consultados e organizados.`,
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title={
        mode === "converter"
          ? "Enviar arquivos para conversão"
          : "Enviar documentos"
      }
      className="ef-dialog e2-upload-dialog"
      onClose={() => {
        if (!busy) close();
      }}
    >
      <div className="e2-upload-tabs">
        <button
          className={tab === "examples" ? "active" : ""}
          onClick={() => setTab("examples")}
        >
          Exemplos do experimento
        </button>
        <button
          className={tab === "files" ? "active" : ""}
          onClick={() => setTab("files")}
        >
          Arquivos do computador
        </button>
      </div>
      {tab === "examples" ? (
        <>
          <p className="e2-dialog-intro">
            Oito arquivos fictícios para percorrer a experiência. A extração dos
            extratos é simulada; importar altera os dados financeiros de E.2.
          </p>
          <div className="e2-example-list">
            {examples.map((f) => (
              <label key={f.id}>
                <input
                  type="checkbox"
                  checked={selected.includes(f.id)}
                  onChange={(e) =>
                    setSelected((s) =>
                      e.target.checked
                        ? [...s, f.id]
                        : s.filter((id) => id !== f.id),
                    )
                  }
                />
                <FileText size={18} />
                <span>
                  <strong>{f.name}</strong>
                  <small>
                    {kindNames[f.kind]} · {companyName(f.companyId, state)}
                  </small>
                </span>
              </label>
            ))}
          </div>
          <footer className="e2-dialog-footer">
            <button
              className="ef-button"
              onClick={() =>
                setSelected(selected.length ? [] : examples.map((f) => f.id))
              }
            >
              {selected.length ? "Desmarcar todos" : "Selecionar todos"}
            </button>
            <button
              className="ef-button ef-primary"
              disabled={!selected.length}
              onClick={() => {
                const next = receiveExamples(state, selected, mode);
                done(
                  next,
                  mode === "converter"
                    ? "Resultados disponíveis para revisão e download. Nenhuma movimentação foi importada."
                    : "Documentos recebidos. O Financeiro não foi alterado.",
                );
              }}
            >
              Adicionar {selected.length}{" "}
              {selected.length === 1 ? "arquivo" : "arquivos"}
            </button>
          </footer>
        </>
      ) : (
        <div
          className="e2-upload-local"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            if (!busy) void upload(Array.from(e.dataTransfer.files));
          }}
        >
          <Upload size={28} />
          <h3>Selecione ou solte os arquivos</h3>
          <p>
            Até 1 MB por arquivo e 3 MB no total. Os originais ficam apenas
            neste navegador.
          </p>
          <p>
            A extração financeira está disponível somente nos exemplos. Outros
            arquivos podem ser organizados e visualizados, sem criar
            movimentações.
          </p>
          <input
            ref={input}
            type="file"
            multiple
            aria-label="Selecionar arquivos do computador"
            onChange={(e) => void upload(Array.from(e.target.files ?? []))}
          />
          <button
            className="ef-button"
            disabled={busy}
            onClick={() => input.current?.click()}
          >
            {busy ? "Lendo arquivos…" : "Escolher arquivos"}
          </button>
          {error && <p role="alert">{error}</p>}
        </div>
      )}
    </Modal>
  );
}
