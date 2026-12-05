import { useEffect, useState } from "react";
import {
  AlertCircle,
  Archive,
  Check,
  CheckCheck,
  ChevronLeft,
  ChevronRight,
  Circle,
  Download,
  FileText,
  Folder,
  FolderOpen,
  Inbox,
  Layers2,
  ListTodo,
  Menu,
  RotateCcw,
  Search,
  Upload,
  Users,
  X,
} from "lucide-react";
import {
  clients,
  months,
  clientName,
  monthName,
  kindNames,
  discrepancy,
  pendingReason,
  needsIdentity,
  freshState,
  STORAGE_KEY,
  type Document,
  type LabState,
  type Variant,
  type ViewState,
} from "./data";
import { Review } from "./Review";
import { UploadDialog, ExportDialog } from "./TransferDialogs";
import { Modal } from "./Modal";

const alternatives = {
  a: {
    name: "Foco no trabalho",
    short: "Pendências",
    subtitle: "O que eu preciso resolver agora?",
    description:
      "Uma fila de ações para identificar, conferir e seguir em frente. O próximo documento já está à mão.",
    icon: ListTodo,
  },
  b: {
    name: "Foco nos documentos",
    short: "Documentos",
    subtitle: "Onde está o arquivo que eu preciso?",
    description:
      "Pastas familiares, seleção de arquivos e prévia lado a lado. Organize e prepare sua seleção.",
    icon: FolderOpen,
  },
  c: {
    name: "Foco no cliente",
    short: "Clientes",
    subtitle: "Como está o trabalho deste cliente?",
    description:
      "Uma pasta de trabalho por cliente e mês. Receba, confira e prepare os documentos no mesmo contexto.",
    icon: Users,
  },
};

function readState(): LabState {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null");
    if (
      raw &&
      Array.isArray(raw.docs) &&
      raw.views?.a &&
      raw.views?.b &&
      raw.views?.c
    )
      return raw;
  } catch {
    /* Um armazenamento vazio ou inválido começa com a base fictícia. */
  }
  return freshState();
}
function Logo() {
  return (
    <a
      className="brand"
      href="/"
      aria-label="OFX Simples, início do laboratório"
    >
      <span className="brand-symbol">
        <Layers2 size={21} strokeWidth={2.2} />
      </span>
      <span>
        ofx<span className="brand-light">simples</span>
        <small>UX LAB</small>
      </span>
    </a>
  );
}
function Avatar({ id, small = false }: { id: string; small?: boolean }) {
  const c = clients.find((c) => c.id === id);
  return (
    <span
      className={`avatar ${small ? "small" : ""}`}
      style={{ background: c?.color ?? "#eceef1" }}
    >
      {c?.initials ?? "?"}
    </span>
  );
}
function Status({ doc }: { doc: Document }) {
  return (
    <span
      className={`badge ${doc.reviewed ? "green" : needsIdentity(doc) || discrepancy(doc) ? "amber" : "gray"}`}
    >
      {doc.reviewed ? (
        <Check size={13} />
      ) : needsIdentity(doc) || discrepancy(doc) ? (
        <AlertCircle size={13} />
      ) : (
        <Circle size={12} />
      )}{" "}
      {doc.reviewed
        ? "Conferido"
        : needsIdentity(doc)
          ? "Identificar"
          : discrepancy(doc)
            ? "Conferir diferença"
            : "A conferir"}
    </span>
  );
}

type WorkspaceProps = {
  docs: Document[];
  view: ViewState;
  setView: (patch: Partial<ViewState>) => void;
  open: (id: string, queue?: string[]) => void;
  exportDocs: (ids: string[]) => void;
  upload: () => void;
};
function FilterBar({
  view,
  setView,
  showClient = true,
}: {
  view: ViewState;
  setView: WorkspaceProps["setView"];
  showClient?: boolean;
}) {
  return (
    <div className="filters">
      <label className="search-field">
        <Search size={17} />
        <input
          id="document-search"
          aria-label="Buscar documentos"
          placeholder="Buscar documento ou cliente…"
          value={view.search}
          onChange={(e) => setView({ search: e.target.value })}
        />
        {view.search && (
          <button
            className="icon-button"
            aria-label="Limpar busca"
            onClick={() => setView({ search: "" })}
          >
            <X size={14} />
          </button>
        )}
      </label>
      <div className="filter-selects">
        {showClient && (
          <select
            aria-label="Filtrar cliente"
            value={view.client}
            onChange={(e) => setView({ client: e.target.value })}
          >
            <option value="">Todos os clientes</option>
            <option value="unknown">Sem cliente</option>
            {clients.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        )}
        <select
          aria-label="Filtrar mês"
          value={view.month}
          onChange={(e) => setView({ month: e.target.value })}
        >
          <option value="">Todos os meses</option>
          <option value="unknown">Sem mês</option>
          {months.map((m) => (
            <option value={m} key={m}>
              {monthName(m)}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}
function filterDocs(docs: Document[], view: ViewState) {
  const normalize = (s: string) =>
    s
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase();
  return docs.filter(
    (d) =>
      (!view.client ||
        (view.client === "unknown"
          ? !d.clientId
          : d.clientId === view.client)) &&
      (!view.month ||
        (view.month === "unknown" ? !d.month : d.month === view.month)) &&
      (!view.search ||
        normalize(
          `${d.name} ${clientName(d.clientId)} ${d.bank} ${kindNames[d.kind]}`,
        ).includes(normalize(view.search))),
  );
}
function SelectionBar({
  ids,
  docs,
  setView,
  exportDocs,
}: {
  ids: string[];
  docs: Document[];
  setView: WorkspaceProps["setView"];
  exportDocs: WorkspaceProps["exportDocs"];
}) {
  if (!ids.length) return null;
  const hidden = ids.filter((id) => !docs.some((d) => d.id === id)).length;
  return (
    <div className="selection-bar">
      <span>
        <strong>
          {ids.length} {ids.length === 1 ? "selecionado" : "selecionados"}
        </strong>
        {!!hidden && <small>{hidden} fora desta visualização</small>}
      </span>
      <div className="inline-actions">
        <button
          className="text-button"
          onClick={() => setView({ selection: [] })}
        >
          Limpar seleção
        </button>
        <button className="button primary" onClick={() => exportDocs(ids)}>
          <Download size={17} /> Preparar exportação
        </button>
      </div>
    </div>
  );
}
function Empty({ reset }: { reset?: () => void }) {
  return (
    <div className="empty-state">
      <FolderOpen size={28} />
      <h3>Nenhum documento nesta visualização</h3>
      <p>
        Os documentos adicionados aparecerão aqui quando corresponderem aos
        filtros.
      </p>
      {reset && (
        <button className="button secondary-button" onClick={reset}>
          Limpar filtros
        </button>
      )}
    </div>
  );
}
function DocumentTable({
  docs,
  view,
  setView,
  open,
}: Pick<WorkspaceProps, "docs" | "view" | "setView" | "open">) {
  const allSelected =
    docs.length > 0 && docs.every((d) => view.selection.includes(d.id));
  const toggle = (id: string) =>
    setView({
      selection: view.selection.includes(id)
        ? view.selection.filter((i) => i !== id)
        : [...view.selection, id],
    });
  return (
    <div
      className="document-list"
      role="region"
      aria-label="Lista de documentos"
    >
      <table>
        <thead>
          <tr>
            <th className="checkbox-cell">
              <input
                type="checkbox"
                aria-label="Selecionar documentos visíveis"
                checked={allSelected}
                disabled={!docs.length}
                onChange={() =>
                  setView({
                    selection: allSelected
                      ? view.selection.filter(
                          (id) => !docs.some((d) => d.id === id),
                        )
                      : [
                          ...new Set([
                            ...view.selection,
                            ...docs.map((d) => d.id),
                          ]),
                        ],
                  })
                }
              />
            </th>
            <th>Nome do documento</th>
            <th className="client-column">Cliente</th>
            <th className="month-column">Mês</th>
            <th>Situação</th>
          </tr>
        </thead>
        <tbody>
          {docs.map((d) => (
            <tr
              key={d.id}
              className={`${view.selection.includes(d.id) ? "selected" : ""} ${view.reviewId === d.id ? "opened" : ""}`}
            >
              <td className="checkbox-cell">
                <input
                  type="checkbox"
                  aria-label={`Selecionar ${d.name}`}
                  checked={view.selection.includes(d.id)}
                  onChange={() => toggle(d.id)}
                />
              </td>
              <td>
                <button
                  className="document-name"
                  aria-label={`Abrir documento: ${d.name}`}
                  onClick={() =>
                    open(
                      d.id,
                      docs.map((item) => item.id),
                    )
                  }
                >
                  <span className={`file-icon ${d.kind}`}>
                    <FileText size={20} />
                  </span>
                  <span>
                    <strong>{d.name}</strong>
                    <small>
                      {kindNames[d.kind]}
                      {d.account ? ` · ${d.bank} · ${d.account}` : ""}
                    </small>
                  </span>
                </button>
              </td>
              <td className="client-column">
                <span className="client-cell">
                  {d.clientId && <Avatar small id={d.clientId} />}{" "}
                  {clientName(d.clientId)}
                </span>
              </td>
              <td className="month-column">{monthName(d.month, true)}</td>
              <td>
                <Status doc={d} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!docs.length && <Empty />}
    </div>
  );
}

function Tasks({
  docs,
  view,
  setView,
  open,
  exportDocs,
  upload,
}: WorkspaceProps) {
  const [menu, setMenu] = useState(false);
  const filtered = filterDocs(docs, view);
  const shown = filtered.filter((d) =>
    view.tab === "reviewed"
      ? d.reviewed
      : view.tab === "identity"
        ? needsIdentity(d)
        : view.tab === "all"
          ? true
          : !d.reviewed,
  );
  const categories =
    view.tab === "reviewed"
      ? [{ label: "Conferidos · prontos para exportar", docs: shown }]
      : view.tab === "all"
        ? [{ label: "Todos os documentos", docs: shown }]
        : [
            {
              label: "Identificar antes de conferir",
              docs: shown.filter(needsIdentity),
            },
            {
              label: "Verificar diferenças no extrato",
              docs: shown.filter((d) => !needsIdentity(d) && discrepancy(d)),
            },
            {
              label: "Conferir documentos",
              docs: shown.filter((d) => !needsIdentity(d) && !discrepancy(d)),
            },
          ];
  const tabs = [
    {
      id: "pending",
      label: "Minha fila",
      icon: ListTodo,
      count: docs.filter((d) => !d.reviewed).length,
    },
    {
      id: "identity",
      label: "A identificar",
      icon: Inbox,
      count: docs.filter(needsIdentity).length,
    },
    {
      id: "reviewed",
      label: "Conferidos",
      icon: CheckCheck,
      count: docs.filter((d) => d.reviewed).length,
    },
    {
      id: "all",
      label: "Todos os documentos",
      icon: Archive,
      count: docs.length,
    },
  ];
  const next = shown.find((d) => discrepancy(d)) ?? shown[0];
  return (
    <div className="task-layout">
      <aside className={`task-sidebar ${menu ? "mobile-open" : ""}`}>
        <Logo />
        <div className="workspace-label">
          <span className="workspace-mark">A</span>
          <span>
            Escritório demonstração<small>Seu espaço de trabalho</small>
          </span>
        </div>
        <nav aria-label="Fila de trabalho">
          {tabs.map((t) => (
            <button
              key={t.id}
              className={view.tab === t.id ? "active" : ""}
              onClick={() => {
                setView({ tab: t.id });
                setMenu(false);
              }}
            >
              <t.icon size={18} />
              <span>{t.label}</span>
              <span className="nav-count">{t.count}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          <span className="avatar small">MC</span>
          <span>
            Marina Costa<small>Auxiliar contábil · demonstração</small>
          </span>
        </div>
      </aside>
      <main className="task-main">
        <div className="workspace-topbar">
          <div className="inline-actions">
            <button
              className="icon-button mobile-menu"
              aria-label="Menu"
              onClick={() => setMenu(!menu)}
            >
              <Menu size={20} />
            </button>
            <span>Trabalho</span>
            <ChevronRight size={14} />
            <strong>{tabs.find((t) => t.id === view.tab)?.label}</strong>
          </div>
          <span className="secondary hide-mobile">
            Tudo fica salvo neste navegador
          </span>
        </div>
        <div className="page-heading">
          <div>
            <span className="eyebrow">UM DOCUMENTO DE CADA VEZ</span>
            <h1>
              {view.tab === "reviewed"
                ? "Prontos para seguir."
                : "Menos pendências. Mais feito."}
            </h1>
            <p>
              {view.tab === "reviewed"
                ? "Selecione os documentos conferidos e prepare sua exportação."
                : "Resolva o que precisa de atenção e continue de onde parou."}
            </p>
          </div>
          <button className="button primary" onClick={upload}>
            <Upload size={17} /> Enviar documentos
          </button>
        </div>
        {next && view.tab === "pending" && (
          <div className="next-task">
            <div className="next-task-icon">
              <ListTodo size={21} />
            </div>
            <div>
              <span className="eyebrow">PRÓXIMA AÇÃO</span>
              <strong>
                {pendingReason(next)} · {clientName(next.clientId)}
              </strong>
              <span>
                {next.bank || kindNames[next.kind]} · {monthName(next.month)}
              </span>
            </div>
            <button
              className="button secondary-button"
              onClick={() =>
                open(
                  next.id,
                  shown.filter((d) => !d.reviewed).map((d) => d.id),
                )
              }
            >
              Começar conferência
            </button>
          </div>
        )}
        <FilterBar view={view} setView={setView} />
        <div className="task-list" role="region" aria-label="Pendências">
          {categories
            .filter((g) => g.docs.length)
            .map((group) => (
              <section className="task-group" key={group.label}>
                <h2>
                  {group.label}
                  <span>{group.docs.length}</span>
                </h2>
                {group.docs.map((d) => (
                  <div
                    className={`task-row ${view.selection.includes(d.id) ? "selected" : ""}`}
                    key={d.id}
                  >
                    <input
                      type="checkbox"
                      aria-label={`Selecionar ${d.name}`}
                      checked={view.selection.includes(d.id)}
                      onChange={() =>
                        setView({
                          selection: view.selection.includes(d.id)
                            ? view.selection.filter((i) => i !== d.id)
                            : [...view.selection, d.id],
                        })
                      }
                    />
                    <button
                      className="task-open"
                      aria-label={`Abrir tarefa: ${d.name}`}
                      onClick={() =>
                        open(
                          d.id,
                          shown.map((item) => item.id),
                        )
                      }
                    >
                      <span
                        className={`task-status ${d.reviewed ? "green-text" : discrepancy(d) || needsIdentity(d) ? "amber-text" : ""}`}
                      >
                        {d.reviewed ? (
                          <Check size={18} />
                        ) : discrepancy(d) || needsIdentity(d) ? (
                          <AlertCircle size={18} />
                        ) : (
                          <Circle size={17} />
                        )}
                      </span>
                      <span className="task-title">
                        <strong>
                          {view.tab === "reviewed" || view.tab === "all"
                            ? kindNames[d.kind]
                            : pendingReason(d)}
                        </strong>
                        <small>
                          {d.bank || d.supplier || d.name}
                          {d.account ? ` · ${d.account}` : ""}
                        </small>
                      </span>
                      <span className="task-client">
                        <Avatar small id={d.clientId} />
                        <span>{clientName(d.clientId)}</span>
                      </span>
                      <span className="task-month">
                        {monthName(d.month, true)}
                      </span>
                    </button>
                  </div>
                ))}
              </section>
            ))}
          {!shown.length && (
            <Empty
              reset={() =>
                setView({ client: "", month: "", search: "", tab: "all" })
              }
            />
          )}
        </div>
        <SelectionBar
          ids={view.selection}
          docs={shown}
          setView={setView}
          exportDocs={exportDocs}
        />
        <div className="list-footer">
          <span>
            {shown.length}{" "}
            {shown.length === 1
              ? "documento nesta visualização"
              : "documentos nesta visualização"}
          </span>
          <span className="hide-mobile">
            Na conferência: <kbd>J</kbd> próximo <kbd>K</kbd> anterior
          </span>
        </div>
      </main>
    </div>
  );
}

function Files({
  docs,
  view,
  setView,
  open,
  exportDocs,
  upload,
}: WorkspaceProps) {
  const shown = filterDocs(docs, view).filter((d) =>
    view.tab === "unidentified" ? needsIdentity(d) : true,
  );
  return (
    <div className="files-layout">
      <header className="files-header">
        <Logo />
        <nav aria-label="Área de documentos">
          <button
            className={view.tab !== "unidentified" ? "active" : ""}
            onClick={() => setView({ tab: "all", client: "" })}
          >
            Todos os arquivos
          </button>
          <button
            className={view.tab === "unidentified" ? "active" : ""}
            onClick={() =>
              setView({ tab: "unidentified", client: "", month: "" })
            }
          >
            A organizar <span>{docs.filter(needsIdentity).length}</span>
          </button>
        </nav>
        <span className="avatar small hide-mobile">MC</span>
      </header>
      <main className={`files-main ${view.reviewId ? "with-preview" : ""}`}>
        <div className="page-heading">
          <div>
            <span className="eyebrow">SEU ARQUIVO, EM ORDEM</span>
            <h1>Documentos</h1>
            <p>Encontre, confira e leve o que precisa.</p>
          </div>
          <button className="button primary" onClick={upload}>
            <Upload size={17} /> Enviar documentos
          </button>
        </div>
        <div className="breadcrumbs">
          <button onClick={() => setView({ client: "", tab: "all" })}>
            <Folder size={16} /> Todos os arquivos
          </button>
          {view.client && (
            <>
              <ChevronRight size={15} />
              <strong>
                {view.client === "unknown"
                  ? "Sem cliente"
                  : clientName(view.client)}
              </strong>
            </>
          )}
        </div>
        {!view.client && view.tab !== "unidentified" && (
          <div className="folder-grid">
            {clients.map((c) => (
              <button
                key={c.id}
                className="folder-item"
                aria-label={`Abrir pasta ${c.name}`}
                onClick={() => setView({ client: c.id })}
              >
                <Folder size={27} fill="#e3ecff" strokeWidth={1.5} />
                <span>
                  <strong>{c.name}</strong>
                  <small>
                    {docs.filter((d) => d.clientId === c.id).length} documentos
                  </small>
                </span>
                <ChevronRight size={15} />
              </button>
            ))}
          </div>
        )}
        <FilterBar view={view} setView={setView} showClient={false} />
        <DocumentTable docs={shown} view={view} setView={setView} open={open} />
        <SelectionBar
          ids={view.selection}
          docs={shown}
          setView={setView}
          exportDocs={exportDocs}
        />
        <div className="list-footer">
          <span>
            {shown.length} documentos
            {view.client ? ` em ${clientName(view.client)}` : ""}
          </span>
          <span className="hide-mobile">Selecione arquivos para exportar</span>
        </div>
      </main>
    </div>
  );
}

function Clients({
  docs,
  view,
  setView,
  open,
  exportDocs,
  upload,
}: WorkspaceProps) {
  const client = clients.find((c) => c.id === view.client);
  const scoped = docs.filter(
    (d) => d.clientId === view.client && d.month === view.month,
  );
  const pending = scoped.filter((d) => !d.reviewed);
  const unassigned = docs.filter(
    (d) =>
      !d.clientId || (!d.month && (!view.client || d.clientId === view.client)),
  );
  const shown = filterDocs(docs, view);
  return (
    <div className="clients-layout">
      <header className="client-header">
        <Logo />
        <span className="office-name">Escritório demonstração</span>
        <div className="inline-actions">
          <span className="secondary hide-mobile">Marina Costa</span>
          <span className="avatar small">MC</span>
        </div>
      </header>
      <main className="client-main">
        <div className="client-breadcrumb">
          <button
            className="text-button"
            onClick={() => setView({ client: "", search: "", selection: [] })}
          >
            {client ? <ChevronLeft size={16} /> : <Users size={17} />} Clientes
          </button>
          {client && (
            <>
              <span>/</span>
              <span>{client.name}</span>
            </>
          )}
        </div>
        <div className="page-heading">
          <div className="client-heading">
            {client && <Avatar id={client.id} />}
            <div>
              <span className="eyebrow">
                {client ? "PASTA DE TRABALHO" : "CADA CLIENTE, NO SEU CONTEXTO"}
              </span>
              <h1>{client?.name ?? "Vamos cuidar do mês."}</h1>
              <p>
                {client
                  ? client.sector
                  : "Escolha um cliente e continue o trabalho com os documentos recebidos."}
              </p>
            </div>
          </div>
          <div className="heading-actions">
            <label className="month-picker">
              <span>Mês de trabalho</span>
              <select
                aria-label="Mês de trabalho"
                value={view.month}
                onChange={(e) =>
                  setView({ month: e.target.value, selection: [], search: "" })
                }
              >
                {months.map((m) => (
                  <option key={m} value={m}>
                    {monthName(m)}
                  </option>
                ))}
              </select>
            </label>
            <button className="button primary" onClick={upload}>
              <Upload size={17} /> Enviar documentos
            </button>
          </div>
        </div>
        {!client ? (
          <>
            <div className="portfolio-title">
              <h2>
                Seus clientes <span>8</span>
              </h2>
              <span className="secondary">{monthName(view.month)}</span>
            </div>
            <div className="client-portfolio">
              {clients.map((c) => {
                const available = docs.filter(
                  (d) => d.clientId === c.id && d.month === view.month,
                );
                const todo = available.filter((d) => !d.reviewed).length;
                return (
                  <button
                    className="client-row"
                    key={c.id}
                    aria-label={`Trabalhar com ${c.name}`}
                    onClick={() =>
                      setView({ client: c.id, selection: [], search: "" })
                    }
                  >
                    <Avatar id={c.id} />
                    <span className="portfolio-name">
                      <strong>{c.name}</strong>
                      <small>{c.sector}</small>
                    </span>
                    <span className="portfolio-received">
                      <strong>{available.length}</strong>
                      <small>
                        {available.length === 1 ? "recebido" : "recebidos"}
                      </small>
                    </span>
                    <span
                      className={`portfolio-state ${todo ? "" : "green-text"}`}
                    >
                      {todo ? (
                        <>
                          <Circle size={13} />
                          {todo} a conferir
                        </>
                      ) : available.length ? (
                        <>
                          <Check size={15} />
                          Recebidos conferidos
                        </>
                      ) : (
                        "Sem documentos neste mês"
                      )}
                    </span>
                    <span className="portfolio-cta">
                      Abrir pasta <ChevronRight size={16} />
                    </span>
                  </button>
                );
              })}
            </div>
            <div className="portfolio-note">
              <AlertCircle size={17} />
              <p>
                A situação mostra apenas os documentos disponíveis. Confirme o
                recebimento de outros documentos com cada cliente.
              </p>
            </div>
          </>
        ) : (
          <>
            <div className="client-progress">
              <div>
                <span className="progress-number">{scoped.length}</span>
                <span>
                  {scoped.length === 1
                    ? "documento recebido"
                    : "documentos recebidos"}
                  <small>{monthName(view.month)}</small>
                </span>
              </div>
              <div className="progress-track">
                <div className="progress-track-bar">
                  <span
                    style={{
                      width: `${scoped.length ? ((scoped.length - pending.length) / scoped.length) * 100 : 0}%`,
                    }}
                  />
                </div>
                <span>
                  {scoped.length - pending.length}{" "}
                  {scoped.length - pending.length === 1
                    ? "conferido"
                    : "conferidos"}
                  {pending.length ? ` · ${pending.length} a conferir` : ""}
                </span>
              </div>
              <button
                className="button secondary-button"
                disabled={!pending.length}
                onClick={() =>
                  open(
                    pending[0].id,
                    pending.map((d) => d.id),
                  )
                }
              >
                Conferir documentos
              </button>
            </div>
            <div className="context-note">
              <CheckCheck size={17} />
              <span>
                A conferência se refere aos documentos recebidos.
                <small>
                  Não confirma que todos os documentos deste mês foram enviados.
                </small>
              </span>
            </div>
            <div className="client-workspace-heading">
              <div
                className="type-tabs"
                role="tablist"
                aria-label="Tipos de documento"
              >
                {[
                  { id: "documents", name: "Todos" },
                  { id: "statement", name: "Extratos" },
                  { id: "receipt", name: "Comprovantes" },
                  { id: "invoice", name: "Notas fiscais" },
                ].map((t) => (
                  <button
                    key={t.id}
                    role="tab"
                    aria-selected={view.step === t.id}
                    className={view.step === t.id ? "active" : ""}
                    onClick={() => setView({ step: t.id })}
                  >
                    {t.name}
                    <span>
                      {t.id === "documents"
                        ? scoped.length
                        : scoped.filter((d) => d.kind === t.id).length}
                    </span>
                  </button>
                ))}
              </div>
              <button
                className="button primary"
                disabled={!scoped.length}
                onClick={() => exportDocs(scoped.map((d) => d.id))}
              >
                <Download size={17} /> Preparar pasta
              </button>
            </div>
            <DocumentTable
              docs={shown.filter(
                (d) => view.step === "documents" || d.kind === view.step,
              )}
              view={view}
              setView={setView}
              open={open}
            />
            <SelectionBar
              ids={view.selection}
              docs={shown}
              setView={setView}
              exportDocs={exportDocs}
            />
          </>
        )}
        {!!unassigned.length && (
          <div className="unassigned-strip">
            <Inbox size={20} />
            <div>
              <strong>
                {client
                  ? "Há documentos que podem precisar de contexto"
                  : `${unassigned.length} documentos precisam de identificação`}
              </strong>
              <p>
                {client
                  ? "Veja documentos sem cliente e arquivos deste cliente sem mês."
                  : "Identifique o cliente ou o mês para colocar os arquivos na pasta certa."}
              </p>
            </div>
            <button
              className="text-button"
              onClick={() =>
                open(
                  unassigned[0].id,
                  unassigned.map((d) => d.id),
                )
              }
            >
              Identificar documentos
            </button>
          </div>
        )}
      </main>
    </div>
  );
}

function Home({ state, reset }: { state: LabState; reset: () => void }) {
  const [resetting, setResetting] = useState(false);
  return (
    <div className="lab-home">
      <header>
        <Logo />
        <span className="experiment-tag">
          EXPERIMENTOS 01, 02, E.1, E.2 E 3
        </span>
      </header>
      <main>
        <section className="e2-home-entry" aria-label="Experimento 3">
          <div>
            <span>EXPERIMENTO 3</span>
            <h2>Do documento conferido ao Financeiro</h2>
            <p>
              Fila de trabalho do modelo A, envio explícito e consulta de
              movimentos E1-A. Revise o documento de origem sem perder o
              histórico.
            </p>
          </div>
          <a href="/e3">Abrir Experimento 3</a>
        </section>
        <section className="e2-home-entry" aria-label="Experimento E.2">
          <div>
            <span>EXPERIMENTO E.2</span>
            <h2>Conversor, Documentos e Financeiro</h2>
            <p>
              Conversão independente ou importação para a empresa, com revisão e
              originais compartilhados.
            </p>
          </div>
          <a href="/e2">Abrir E.2</a>
        </section>
        <section
          className="ef-home-experiment"
          aria-label="Experimento E.1 Central Financeira"
        >
          <div>
            <span>EXPERIMENTO E.1</span>
            <h2>Central Financeira</h2>
            <p>
              Consulta de extratos, posição bancária e análise mensal. A mesma
              base financeira em duas alternativas.
            </p>
          </div>
          <a href="/e1/a">
            <strong>E1-A · Movimentações</strong>
            <span>Tabela, filtros e agrupamentos →</span>
          </a>
          <a href="/e1/b">
            <strong>E1-B · Financeiro</strong>
            <span>Resumo e detalhamento dos valores →</span>
          </a>
        </section>
        <div className="home-intro">
          <span className="eyebrow">
            OFX SIMPLES · LABORATÓRIO DE EXPERIÊNCIA
          </span>
          <h1>
            O mesmo trabalho.
            <br />
            <span>Novas formas de simplificar.</span>
          </h1>
          <p>
            Receber, organizar, conferir e preparar documentos para a
            contabilidade. Qual caminho combina com o seu dia?
          </p>
        </div>
        <div className="alternative-grid">
          {(["a", "b", "c"] as Variant[]).map((v) => {
            const item = alternatives[v];
            return (
              <a
                className={`alternative alternative-${v}`}
                href={`/${v}`}
                key={v}
              >
                <div className="alternative-top">
                  <span className="alternative-letter">{v.toUpperCase()}</span>
                  <span>
                    {v === "a"
                      ? "TRABALHO"
                      : v === "b"
                        ? "DOCUMENTOS"
                        : "CLIENTE E MÊS"}
                  </span>
                </div>
                <div className={`mini-preview mini-${v}`} aria-hidden="true">
                  {v === "a" ? (
                    <>
                      <div className="mini-sidebar">
                        <i />
                        <i />
                        <i />
                      </div>
                      <div className="mini-tasks">
                        <strong>
                          Minha fila <small>32</small>
                        </strong>
                        <span>
                          <b /> Identificar cliente
                        </span>
                        <span>
                          <b /> Conferir diferença
                        </span>
                        <span>
                          <b /> Conferir extrato
                        </span>
                      </div>
                    </>
                  ) : v === "b" ? (
                    <>
                      <div className="mini-folder-row">
                        <Folder size={28} />
                        <Folder size={28} />
                        <Folder size={28} />
                      </div>
                      <div className="mini-file">
                        <FileText size={14} />
                        <span>extrato_novembro.pdf</span>
                        <Check size={12} />
                      </div>
                      <div className="mini-file">
                        <FileText size={14} />
                        <span>comprovante.pdf</span>
                        <Circle size={11} />
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="mini-client">
                        <Avatar small id="c1" />
                        <span>
                          <strong>Café Aurora</strong>
                          <small>Novembro de 2026</small>
                        </span>
                      </div>
                      <div className="mini-progress">
                        <span />
                      </div>
                      <div className="mini-client-bottom">
                        <span>Documentos recebidos</span>
                        <strong>Conferir</strong>
                      </div>
                    </>
                  )}
                </div>
                <h2>{item.name}</h2>
                <strong className="alternative-question">
                  {item.subtitle}
                </strong>
                <p>{item.description}</p>
                <span className="alternative-enter">
                  {state.views[v].reviewId || state.views[v].client
                    ? "Retomar alternativa"
                    : "Experimentar alternativa"}{" "}
                  {v.toUpperCase()}
                  <item.icon size={18} />
                </span>
              </a>
            );
          })}
        </div>
        <a className="central-experiment-card" href="/d">
          <span className="central-experiment-letter">D</span>
          <div>
            <span className="eyebrow">
              EXPERIMENTO 02 · INFORMAÇÕES CONECTADAS
            </span>
            <h2>O que os documentos contam juntos?</h2>
            <p>
              Investigue movimentações, confira evidências e relacione
              informações financeiras e fiscais. Trabalho e Clientes no mesmo
              contexto.
            </p>
            <small>
              Base própria, com dez cenários reversíveis. Reinicie os dados
              dentro de D.
            </small>
          </div>
          <span className="central-experiment-cta">
            Experimentar alternativa D
          </span>
        </a>
        <div className="lab-data">
          <div>
            <h2>Uma base comum. Espaço para experimentar.</h2>
            <p>
              As alterações aparecem nas três alternativas e ficam salvas neste
              navegador.
            </p>
            <div className="data-counts">
              <span>8 clientes</span>
              <span>{state.docs.length} documentos</span>
              <span>Setembro a novembro de 2026</span>
            </div>
          </div>
          <button
            className="button secondary-button"
            onClick={() => setResetting(true)}
          >
            <RotateCcw size={16} /> Reiniciar dados
          </button>
        </div>
        <div className="home-instructions">
          <span>Para uma primeira rodada</span>
          <p>
            Envie os exemplos, identifique o documento sem cliente, confira a
            diferença no extrato do Café Aurora e prepare uma exportação. Troque
            de alternativa para comparar.
          </p>
        </div>
      </main>
      <footer>
        <span>Protótipos navegáveis · dados inteiramente fictícios</span>
        <span>Sem validade financeira ou fiscal</span>
      </footer>
      {resetting && (
        <Modal
          title="Reiniciar o experimento?"
          onClose={() => setResetting(false)}
        >
          <p className="modal-intro">
            As correções, os arquivos adicionados e o ponto em que você parou
            nas três alternativas serão apagados deste navegador. Os 54
            documentos de demonstração serão restaurados.
          </p>
          <div className="modal-footer">
            <button
              className="button secondary-button"
              onClick={() => setResetting(false)}
            >
              Manter meu trabalho
            </button>
            <button
              className="button primary"
              onClick={() => {
                reset();
                setResetting(false);
              }}
            >
              Sim, reiniciar experimento
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}

export default function App() {
  const [state, setState] = useState<LabState>(readState);
  const [saveError, setSaveError] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [exportIds, setExportIds] = useState<string[] | null>(null);
  const [toast, setToast] = useState("");
  const route = location.pathname.replace(/\/$/, "").slice(1);
  const variant: Variant | null = ["a", "b", "c"].includes(route)
    ? (route as Variant)
    : null;
  const view = variant ? state.views[variant] : null;
  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
      setSaveError(false);
    } catch {
      setSaveError(true);
    }
  }, [state]);
  useEffect(() => {
    if (toast) {
      const timer = setTimeout(() => setToast(""), 6000);
      return () => clearTimeout(timer);
    }
  }, [toast]);
  const setView = (patch: Partial<ViewState>) => {
    if (variant)
      setState((s) => ({
        ...s,
        views: { ...s.views, [variant]: { ...s.views[variant], ...patch } },
      }));
  };
  const open = (id: string, queue?: string[]) =>
    setView({ reviewId: id, ...(queue ? { queue } : {}) });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!variant || !view || uploading || exportIds) return;
      if (e.key === "Escape" && variant === "b")
        setState((s) => ({
          ...s,
          views: { ...s.views, b: { ...s.views.b, reviewId: "" } },
        }));
      if (
        (e.target as HTMLElement).matches(
          'input,textarea,select,[contenteditable="true"]',
        )
      )
        return;
      if (view.reviewId && ["j", "k"].includes(e.key.toLowerCase())) {
        const next =
          view.queue.indexOf(view.reviewId) +
          (e.key.toLowerCase() === "j" ? 1 : -1);
        if (view.queue[next])
          setState((s) => ({
            ...s,
            views: {
              ...s.views,
              [variant]: { ...s.views[variant], reviewId: view.queue[next] },
            },
          }));
      }
      if (e.key === "/" && !view.reviewId) {
        e.preventDefault();
        document.getElementById("document-search")?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [variant, view, uploading, exportIds]);
  const doc = state.docs.find((d) => d.id === view?.reviewId);
  const update = (updated: Document) =>
    setState((s) => ({
      ...s,
      docs: s.docs.map((d) => (d.id === updated.id ? updated : d)),
    }));
  const confirm = () => {
    if (!doc || !view || !variant) return;
    const index = view.queue.indexOf(doc.id);
    const next = [
      ...view.queue.slice(index + 1),
      ...view.queue.slice(0, index),
    ].find((id) => state.docs.some((d) => d.id === id && !d.reviewed));
    setState((s) => ({
      ...s,
      docs: s.docs.map((d) => (d.id === doc.id ? { ...d, reviewed: true } : d)),
      views: {
        ...s.views,
        [variant]: { ...s.views[variant], reviewId: next ?? "" },
      },
    }));
    setToast(
      next
        ? "Documento conferido. Próximo documento aberto."
        : "Documento conferido. Você terminou esta sequência.",
    );
  };
  return (
    <div className={variant ? `app variant-${variant}` : "app"}>
      {variant && (
        <div className="lab-switcher">
          <a href="/">
            UX Lab <span>/</span> Experimento 01
          </a>
          <nav aria-label="Alternativas">
            {(["a", "b", "c"] as Variant[]).map((v) => (
              <a
                key={v}
                href={`/${v}`}
                className={variant === v ? "active" : ""}
                aria-current={variant === v ? "page" : undefined}
              >
                <strong>{v.toUpperCase()}</strong>
                <span>{alternatives[v].short}</span>
              </a>
            ))}
            <a href="/d">
              <strong>D</strong>
              <span>Informações conectadas</span>
            </a>
          </nav>
          <span className="lab-badge">Dados fictícios</span>
        </div>
      )}
      {saveError && (
        <div className="storage-error" role="alert">
          O navegador não conseguiu salvar suas últimas alterações. Mantenha
          esta aba aberta e exporte seu trabalho antes de sair.
        </div>
      )}
      {!variant ? (
        <Home
          state={state}
          reset={() => {
            setState(freshState());
            setToast("Base de demonstração restaurada.");
          }}
        />
      ) : (
        view && (
          <>
            {variant === "a" ? (
              <Tasks
                docs={state.docs}
                view={view}
                setView={setView}
                open={open}
                exportDocs={setExportIds}
                upload={() => setUploading(true)}
              />
            ) : variant === "b" ? (
              <Files
                docs={state.docs}
                view={view}
                setView={setView}
                open={open}
                exportDocs={setExportIds}
                upload={() => setUploading(true)}
              />
            ) : (
              <Clients
                docs={state.docs}
                view={view}
                setView={setView}
                open={open}
                exportDocs={setExportIds}
                upload={() => setUploading(true)}
              />
            )}
            {doc && (
              <Review
                key={doc.id}
                doc={doc}
                docs={state.docs}
                queue={view.queue}
                variant={variant}
                update={update}
                open={open}
                close={() => setView({ reviewId: "" })}
                confirm={confirm}
                notice={toast}
                saved={!saveError}
              />
            )}
            {uploading && (
              <UploadDialog
                add={(docs) =>
                  setState((s) => ({ ...s, docs: [...docs, ...s.docs] }))
                }
                identify={(id, queue) => {
                  setUploading(false);
                  open(id, queue);
                }}
                close={() => setUploading(false)}
                availableStorage={Math.max(
                  0,
                  3_000_000 - JSON.stringify(state).length,
                )}
              />
            )}
            {exportIds && (
              <ExportDialog
                docs={state.docs.filter((d) => exportIds.includes(d.id))}
                close={() => setExportIds(null)}
                exported={(ids) =>
                  setState((s) => ({
                    ...s,
                    docs: s.docs.map((d) =>
                      ids.includes(d.id) ? { ...d, exported: true } : d,
                    ),
                  }))
                }
                review={(id, queue) => {
                  setExportIds(null);
                  open(id, queue);
                }}
              />
            )}
          </>
        )
      )}
      {toast && !doc && (
        <div className="toast" role="status">
          <Check size={17} />
          {toast}
          <button
            className="icon-button"
            aria-label="Fechar aviso"
            onClick={() => setToast("")}
          >
            <X size={15} />
          </button>
        </div>
      )}
    </div>
  );
}
