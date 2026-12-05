import { useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowLeftRight,
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  Inbox,
  Layers2,
  Link2,
  ListTodo,
  Menu,
  Plus,
  RotateCcw,
  Search,
  Users,
  X,
} from "lucide-react";
import { Modal } from "../Modal";
import { Investigation, docType, entityLabel } from "./Investigation";
import { ReceiveDialog, ReuseDialog } from "./Transfers";
import { Origin } from "./Origin";
import { centralExport, download } from "./files";
import {
  CENTRAL_KEY,
  companies,
  companyName,
  converterExample,
  importExamples,
  initialCentral,
  matchesSearch,
  money,
  monthName,
  periods,
  related,
  remainingInvoice,
  sourceAmount,
  tasks,
  type CentralState,
  type Entity,
  type FinancialDoc,
  type Movement,
} from "./model";
import "./central.css";

function loadCentral(): CentralState {
  let state = initialCentral();
  try {
    const saved = JSON.parse(localStorage.getItem(CENTRAL_KEY) ?? "null");
    if (
      saved?.movements &&
      saved?.sources &&
      saved?.documents &&
      saved?.relations
    )
      state = saved;
  } catch {
    /* A base de demonstração permite reiniciar sem dependências. */
  }
  if (new URLSearchParams(location.search).get("view") === "converter")
    state = { ...state, view: "converter", selected: null };
  return state;
}
const inContext = (row: { clientId: string; month: string }, s: CentralState) =>
  (!s.client ||
    (s.client === "unknown" ? !row.clientId : row.clientId === s.client)) &&
  (!s.month || (s.month === "unknown" ? !row.month : row.month === s.month));
const badgeFor = (s: CentralState, item: Movement | FinancialDoc) => {
  if ("duplicate" in item && item.duplicate === "copy")
    return "Cópia preservada";
  if ("description" in item && item.amount !== sourceAmount(s, item))
    return "Valor a conferir";
  if (!item.clientId || !item.month) return "Identificar";
  if (!item.reviewed) return "Campos a revisar";
  const links = related(s, {
    kind: "description" in item ? "movement" : "document",
    id: item.id,
  });
  const suggested = links.filter((r) => r.status === "suggested").length;
  const confirmed = links.filter((r) => r.status === "confirmed").length;
  if (suggested)
    return `${suggested} ${suggested === 1 ? "sugestão" : "sugestões"} a verificar`;
  if (confirmed)
    return `${confirmed} ${confirmed === 1 ? "relação confirmada" : "relações confirmadas"}`;
  return "Sem relação conhecida";
};

export default function Central() {
  const [state, setState] = useState<CentralState>(loadCentral);
  const [receiving, setReceiving] = useState(false);
  const [exportIds, setExportIds] = useState<string[] | null>(null);
  const [reset, setReset] = useState(false);
  const [mobileMenu, setMobileMenu] = useState(false);
  const [saveError, setSaveError] = useState(false);
  const [notice, setNotice] = useState("");
  const [category, setCategory] = useState("all");
  useEffect(() => {
    try {
      localStorage.setItem(CENTRAL_KEY, JSON.stringify(state));
      setSaveError(false);
    } catch {
      setSaveError(true);
    }
  }, [state]);
  useEffect(() => {
    if (state.view !== "converter" && location.search) {
      history.replaceState(null, "", "/d");
    }
  }, [state.view]);
  const patch = (value: Partial<CentralState>) =>
    setState((s) => ({ ...s, ...value }));
  const work = tasks(state);
  const contextualTasks = work.filter(
    (t) =>
      inContext(t, state) &&
      (!state.search ||
        `${t.title} ${t.detail} ${companyName(t.clientId)}`
          .toLocaleLowerCase("pt-BR")
          .includes(state.search.toLocaleLowerCase("pt-BR")) ||
        [...state.movements, ...state.documents].some(
          (row) =>
            row.id === t.entity.id && matchesSearch(state, row, state.search),
        )),
  );
  const filteredTasks = contextualTasks.filter(
    (t) => category === "all" || t.category === category,
  );
  const movements = state.movements.filter(
    (m) =>
      inContext(m, state) &&
      (!state.account || m.account === state.account) &&
      matchesSearch(state, m, state.search),
  );
  const documents = state.documents.filter(
    (d) => inContext(d, state) && matchesSearch(state, d, state.search),
  );
  const visibleRows =
    state.tab === "documents"
      ? documents
      : state.tab === "attention"
        ? contextualTasks.map((t) =>
            t.entity.kind === "movement"
              ? state.movements.find((m) => m.id === t.entity.id)!
              : state.documents.find((d) => d.id === t.entity.id)!,
          )
        : movements;
  const open = (entity: Entity, queue: Entity[] = []) =>
    patch({
      selected: entity,
      trail: [],
      queue: queue.length ? queue : [entity],
    });
  const openInside = (entity: Entity) =>
    patch({ selected: entity, trail: [...state.trail, state.selected!] });
  const back = () =>
    patch({ selected: state.trail.at(-1)!, trail: state.trail.slice(0, -1) });
  const next = () => {
    const current = state.queue.findIndex((e) => e.id === state.selected?.id);
    const remaining = [
      ...state.queue.slice(current + 1),
      ...state.queue.slice(0, current),
    ].find((e) => work.some((t) => t.entity.id === e.id));
    if (remaining) patch({ selected: remaining, trail: [] });
    else {
      patch({ selected: null, trail: [] });
      setNotice(
        "Você percorreu as pendências desta sequência. As informações continuam disponíveis nos clientes.",
      );
    }
  };
  const viewNames = {
    work: "Trabalho",
    clients: "Clientes",
    received: "Recebidos",
    converter: "Conversor",
  };
  const client = companies.find((c) => c.id === state.client);
  const select = (id: string) =>
    patch({
      selection: state.selection.includes(id)
        ? state.selection.filter((i) => i !== id)
        : [...state.selection, id],
    });
  const selectedOutside = state.selection.filter(
    (id) => !visibleRows.some((r) => r.id === id),
  ).length;
  return (
    <div className="central-app">
      <div className="d-labbar">
        <a href="/">
          UX Lab <span>/</span> Experimento 02
        </a>
        <nav aria-label="Alternativas do laboratório">
          <a href="/a">
            A <span>Trabalho</span>
          </a>
          <a href="/b">
            B <span>Documentos</span>
          </a>
          <a href="/c">
            C <span>Clientes</span>
          </a>
          <a href="/d" aria-current="page" className="active">
            D <span>Informações conectadas</span>
          </a>
        </nav>
        <span>Dados fictícios</span>
      </div>
      <div className="d-shell">
        <aside className={`d-sidebar ${mobileMenu ? "open" : ""}`}>
          <a className="brand" href="/">
            <span className="brand-symbol">
              <Layers2 size={21} />
            </span>
            <span>
              ofx<span className="brand-light">simples</span>
            </span>
          </a>
          <div className="d-sidebar-heading">CENTRAL DE INFORMAÇÕES</div>
          <nav aria-label="Central">
            {(
              [
                { view: "work", label: "Trabalho", icon: ListTodo },
                { view: "clients", label: "Clientes", icon: Users },
                { view: "received", label: "Recebidos", icon: Inbox },
              ] as const
            ).map((v) => (
              <button
                key={v.view}
                className={state.view === v.view ? "active" : ""}
                onClick={() => {
                  patch({ view: v.view, selected: null });
                  setMobileMenu(false);
                }}
              >
                <v.icon size={18} />
                <span>{v.label}</span>
                {v.view === "work" && work.length > 0 && (
                  <small>{work.length}</small>
                )}
              </button>
            ))}
          </nav>
          <div className="d-sidebar-divider" />
          <button
            className={`d-converter-nav ${state.view === "converter" ? "active" : ""}`}
            onClick={() => {
              patch({ view: "converter", selected: null });
              setMobileMenu(false);
            }}
          >
            <ArrowLeftRight size={18} />
            <span>
              Conversor direto<small>OFX ou Excel, sem etapas extras</small>
            </span>
          </button>
          <div className="d-sidebar-bottom">
            <p>
              Um espaço para investigar.
              <br />
              As evidências vêm primeiro.
            </p>
            <button onClick={() => setReset(true)}>
              <RotateCcw size={15} /> Reiniciar cenários D
            </button>
            <a href="/">Comparar com A, B e C</a>
          </div>
        </aside>
        <main className="d-main">
          <header className="d-topbar">
            <div>
              <button
                className="icon-button d-mobile-menu"
                aria-label="Menu da Central"
                onClick={() => setMobileMenu(!mobileMenu)}
              >
                <Menu size={20} />
              </button>
              <span>Central</span>
              <ChevronRight size={14} />
              <strong>{viewNames[state.view]}</strong>
              {state.view === "clients" && client && (
                <>
                  <ChevronRight size={14} />
                  <span>{client.name}</span>
                </>
              )}
            </div>
            <span className="d-local-note">
              {saveError
                ? "Alterações não salvas"
                : "Seu trabalho fica neste navegador"}
            </span>
          </header>
          {saveError && (
            <div className="d-warning" role="alert">
              Não foi possível salvar. Mantenha esta aba aberta e exporte as
              informações antes de sair.
            </div>
          )}
          {notice && (
            <div className="d-page-notice" role="status">
              <Check size={16} />
              <span>{notice}</span>
              <button
                className="icon-button"
                aria-label="Fechar aviso"
                onClick={() => setNotice("")}
              >
                <X size={15} />
              </button>
            </div>
          )}
          {state.view === "converter" ? (
            <Converter state={state} setState={setState} notify={setNotice} />
          ) : (
            <div className="d-page">
              <div className="d-page-heading">
                <div>
                  <span className="d-overline">
                    {state.view === "work"
                      ? "INFORMAÇÕES QUE MERECEM ATENÇÃO"
                      : state.view === "received"
                        ? "CADA ARQUIVO PODE COMPLETAR UMA HISTÓRIA"
                        : client
                          ? "CONTEXTO DE TRABALHO"
                          : "UMA EMPRESA DE CADA VEZ"}
                  </span>
                  <h1>
                    {state.view === "work"
                      ? "Dê contexto aos números."
                      : state.view === "received"
                        ? "Novas informações, menos dúvidas."
                        : (client?.name ?? "Seus clientes, suas informações.")}
                  </h1>
                  <p>
                    {state.view === "work"
                      ? "Confira as evidências, resolva uma dúvida e siga para a próxima."
                      : state.view === "received"
                        ? "Receba documentos e descubra o que eles acrescentam ao que você já conhece."
                        : client
                          ? "Investigue os dados disponíveis, com acesso à origem e às decisões."
                          : "Encontre movimentos, documentos e pontos de atenção no contexto de cada empresa."}
                  </p>
                </div>
                <button
                  className="button primary"
                  onClick={() => setReceiving(true)}
                >
                  <Plus size={17} /> Adicionar informações
                </button>
              </div>
              {state.view === "received" ? (
                <Received
                  state={state}
                  open={open}
                  receive={() => setReceiving(true)}
                />
              ) : (
                <>
                  {state.view === "clients" && client && (
                    <button
                      className="d-back-link d-client-back"
                      onClick={() =>
                        patch({
                          client: "",
                          account: "",
                          search: "",
                          selected: null,
                        })
                      }
                    >
                      <ChevronLeft size={15} /> Todos os clientes
                    </button>
                  )}
                  <Filters
                    state={state}
                    patch={patch}
                    showClient={state.view === "work"}
                    showAccount={state.view === "clients" && !!client}
                  />
                  {state.view === "work" ? (
                    <>
                      <div className="d-work-heading">
                        <h2>
                          Pendências acionáveis{" "}
                          <span>{filteredTasks.length}</span>
                        </h2>
                        <select
                          aria-label="Tipo de pendência"
                          value={category}
                          onChange={(e) => setCategory(e.target.value)}
                        >
                          <option value="all">Todos os tipos</option>
                          {[...new Set(work.map((t) => t.category))].map(
                            (c) => (
                              <option key={c}>{c}</option>
                            ),
                          )}
                        </select>
                      </div>
                      <div className="d-task-list">
                        {filteredTasks.map((t) => {
                          const info =
                            t.entity.kind === "movement"
                              ? state.movements.find(
                                  (m) => m.id === t.entity.id,
                                )!
                              : state.documents.find(
                                  (d) => d.id === t.entity.id,
                                )!;
                          return (
                            <button
                              key={t.id}
                              className="d-task-row"
                              data-testid={`task-${t.entity.id}`}
                              onClick={() =>
                                open(
                                  t.entity,
                                  filteredTasks.map((t) => t.entity),
                                )
                              }
                            >
                              <span
                                className={`d-task-sign ${t.category === "Valor a conferir" ? "warning" : ""}`}
                              >
                                {t.category === "Valor a conferir" ||
                                t.category === "Possível duplicidade" ? (
                                  <AlertCircle size={17} />
                                ) : (
                                  <Link2 size={17} />
                                )}
                              </span>
                              <span className="d-task-copy">
                                <strong>{t.title}</strong>
                                <small>{t.detail}</small>
                                <span className="d-task-mobile-client">
                                  {companyName(t.clientId)}
                                </span>
                              </span>
                              <span className="d-task-company">
                                <span
                                  className="d-company-dot"
                                  style={{
                                    background: companies.find(
                                      (c) => c.id === t.clientId,
                                    )?.color,
                                  }}
                                />
                                {companyName(t.clientId)}
                                <small>{monthName(t.month, true)}</small>
                              </span>
                              <span className="d-task-amount">
                                {money(info.amount)}
                              </span>
                              <ChevronRight size={16} />
                            </button>
                          );
                        })}
                        {!filteredTasks.length && (
                          <EmptyD
                            title="Nenhuma pendência nesta visualização"
                            text="As informações continuam disponíveis em Clientes. Ajuste os filtros ou retome itens em acompanhamento."
                          />
                        )}
                      </div>
                      <p className="d-context-note">
                        A fila destaca dúvidas conhecidas. Ela não declara que
                        faltam documentos obrigatórios.
                      </p>
                      <Following state={state} open={open} />
                    </>
                  ) : !client ? (
                    <div className="d-client-directory">
                      {companies
                        .filter(
                          (c) =>
                            !state.search ||
                            [...state.movements, ...state.documents].some(
                              (row) =>
                                row.clientId === c.id &&
                                matchesSearch(state, row, state.search),
                            ) ||
                            c.name
                              .toLocaleLowerCase("pt-BR")
                              .includes(
                                state.search.toLocaleLowerCase("pt-BR"),
                              ),
                        )
                        .map((c) => {
                          const rows = state.movements.filter(
                            (m) =>
                              m.clientId === c.id &&
                              (!state.month || m.month === state.month),
                          );
                          const docs = state.documents.filter(
                            (d) =>
                              d.clientId === c.id &&
                              (!state.month || d.month === state.month) &&
                              d.duplicate !== "copy",
                          );
                          const attention = work.filter(
                            (t) =>
                              t.clientId === c.id &&
                              (!state.month || t.month === state.month),
                          );
                          return (
                            <button
                              key={c.id}
                              aria-label={`Abrir cliente ${c.name}`}
                              onClick={() =>
                                patch({
                                  client: c.id,
                                  month: state.month || "2026-11",
                                  account: "",
                                  search: "",
                                  tab: "movements",
                                })
                              }
                            >
                              <span
                                className="d-client-avatar"
                                style={{ background: c.color }}
                              >
                                {c.initials}
                              </span>
                              <span className="d-client-name">
                                <strong>{c.name}</strong>
                                <small>{c.sector}</small>
                              </span>
                              <span>
                                <strong>{rows.length}</strong>
                                <small>movimentações</small>
                              </span>
                              <span>
                                <strong>{docs.length}</strong>
                                <small>documentos</small>
                              </span>
                              <span className="d-client-attention">
                                {attention.length
                                  ? `${attention.length} pontos de atenção`
                                  : "Sem pendências conhecidas"}
                              </span>
                              <ChevronRight size={17} />
                            </button>
                          );
                        })}
                      <p className="d-context-note">
                        Contagens dos dados disponíveis
                        {state.month ? ` em ${monthName(state.month)}` : ""}.
                        Elas não comprovam o recebimento de todos os documentos.
                      </p>
                    </div>
                  ) : (
                    <>
                      <div className="d-client-toolbar">
                        <nav aria-label="Informações do cliente">
                          {(
                            [
                              {
                                id: "movements",
                                label: "Movimentações",
                                count: movements.length,
                              },
                              {
                                id: "documents",
                                label: "Documentos",
                                count: documents.length,
                              },
                              {
                                id: "attention",
                                label: "Atenção",
                                count: contextualTasks.length,
                              },
                            ] as const
                          ).map((t) => (
                            <button
                              key={t.id}
                              className={state.tab === t.id ? "active" : ""}
                              onClick={() => patch({ tab: t.id })}
                            >
                              {t.label}
                              <span>{t.count}</span>
                            </button>
                          ))}
                        </nav>
                        <button
                          className="button secondary-button"
                          disabled={
                            !visibleRows.length && !state.selection.length
                          }
                          onClick={() =>
                            setExportIds(
                              state.selection.length
                                ? state.selection
                                : visibleRows.map((r) => r.id),
                            )
                          }
                        >
                          <Download size={16} /> Reutilizar informações
                        </button>
                      </div>
                      {state.tab === "attention" ? (
                        <div className="d-client-attention-list">
                          {contextualTasks.map((t) => (
                            <button
                              key={t.id}
                              onClick={() =>
                                open(
                                  t.entity,
                                  contextualTasks.map((t) => t.entity),
                                )
                              }
                            >
                              <AlertCircle size={18} />
                              <span>
                                <strong>{t.title}</strong>
                                <small>{t.detail}</small>
                              </span>
                              <ChevronRight size={17} />
                            </button>
                          ))}
                          {!contextualTasks.length && (
                            <EmptyD
                              title="Nenhuma pendência nesta visualização"
                              text="Ajuste os filtros para ver outras informações. A revisão não comprova o recebimento completo do período."
                            />
                          )}
                          <Following state={state} open={open} />
                        </div>
                      ) : (
                        <InformationTable
                          state={state}
                          rows={visibleRows}
                          open={open}
                          select={select}
                          selectAll={() =>
                            patch({
                              selection: visibleRows.every((r) =>
                                state.selection.includes(r.id),
                              )
                                ? state.selection.filter(
                                    (id) =>
                                      !visibleRows.some((r) => r.id === id),
                                  )
                                : [
                                    ...new Set([
                                      ...state.selection,
                                      ...visibleRows.map((r) => r.id),
                                    ]),
                                  ],
                            })
                          }
                        />
                      )}
                      {state.selection.length > 0 && (
                        <div className="d-selection">
                          <span>
                            {state.selection.length}{" "}
                            {state.selection.length === 1
                              ? "informação selecionada"
                              : "informações selecionadas"}
                            {selectedOutside > 0 && (
                              <small>
                                {selectedOutside} fora desta visualização
                              </small>
                            )}
                          </span>
                          <button
                            className="d-text-link"
                            onClick={() => patch({ selection: [] })}
                          >
                            Limpar seleção
                          </button>
                          <button
                            className="button primary"
                            onClick={() => setExportIds(state.selection)}
                          >
                            Preparar seleção
                          </button>
                        </div>
                      )}
                      <p className="d-context-note">
                        Informações de {client.name}
                        {state.month ? ` · ${monthName(state.month)}` : ""}.
                        Revisão não equivale a conciliação nem confirma o
                        recebimento completo do mês.
                      </p>
                    </>
                  )}
                </>
              )}
            </div>
          )}
        </main>
      </div>
      {state.selected && (
        <Investigation
          key={`${state.selected.kind}-${state.selected.id}`}
          state={state}
          setState={setState}
          open={openInside}
          close={() => patch({ selected: null, trail: [] })}
          next={next}
          back={back}
        />
      )}
      {receiving && (
        <ReceiveDialog
          state={state}
          done={(s) => {
            setState({ ...s, view: "received", selected: null });
            setReceiving(false);
          }}
          close={() => setReceiving(false)}
        />
      )}
      {exportIds && (
        <ReuseDialog
          state={state}
          ids={exportIds}
          close={() => setExportIds(null)}
          review={(ids) => {
            const entities: Entity[] = ids.map((id) => ({
              kind: state.movements.some((m) => m.id === id)
                ? "movement"
                : "document",
              id,
            }));
            setExportIds(null);
            open(entities[0], entities);
          }}
        />
      )}
      {reset && (
        <Modal
          title="Reiniciar os cenários de D?"
          onClose={() => setReset(false)}
          className="d-modal"
        >
          <p className="d-dialog-intro">
            As importações, decisões, correções e anotações de D serão
            substituídas pela base fictícia inicial. A, B e C mantêm seus
            próprios dados.
          </p>
          <div className="d-reset-options">
            <button
              onClick={() => {
                setState(initialCentral());
                setReset(false);
                setNotice("Cenário inicial restaurado.");
              }}
            >
              Base parcialmente organizada
              <small>Começar pela fila de trabalho e pelos dez cenários.</small>
            </button>
            <button
              onClick={() => {
                setState({ ...initialCentral(), view: "received" });
                setReset(false);
                setNotice(
                  "Comece recebendo a nota PX-240 para esclarecer o PIX de R$ 240.",
                );
              }}
            >
              Explorar descoberta progressiva
              <small>
                Começar nos Recebidos e adicionar informações aos poucos.
              </small>
            </button>
          </div>
          <footer className="modal-footer">
            <button
              className="button secondary-button"
              onClick={() => setReset(false)}
            >
              Manter meu trabalho
            </button>
          </footer>
        </Modal>
      )}
    </div>
  );
}

function Filters({
  state,
  patch,
  showClient,
  showAccount,
}: {
  state: CentralState;
  patch: (s: Partial<CentralState>) => void;
  showClient: boolean;
  showAccount: boolean;
}) {
  return (
    <div className="d-filters">
      <label className="d-search">
        <Search size={17} />
        <input
          aria-label="Pesquisar informações"
          placeholder="Fornecedor, valor, descrição, data ou documento…"
          value={state.search}
          onChange={(e) => patch({ search: e.target.value })}
        />
        {state.search && (
          <button
            className="icon-button"
            aria-label="Limpar pesquisa"
            onClick={() => patch({ search: "" })}
          >
            <X size={14} />
          </button>
        )}
      </label>
      <div>
        {showClient && (
          <select
            aria-label="Cliente no trabalho"
            value={state.client}
            onChange={(e) => patch({ client: e.target.value, account: "" })}
          >
            <option value="">Todos os clientes</option>
            <option value="unknown">Sem identificação</option>
            {companies.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        )}
        <select
          aria-label="Período da Central"
          value={state.month}
          onChange={(e) => patch({ month: e.target.value })}
        >
          <option value="">Todos os períodos</option>
          <option value="unknown">Sem mês identificado</option>
          {periods.map((m) => (
            <option key={m} value={m}>
              {monthName(m)}
            </option>
          ))}
        </select>
        {showAccount && state.tab === "movements" && (
          <select
            aria-label="Conta bancária"
            value={state.account}
            onChange={(e) => patch({ account: e.target.value })}
          >
            <option value="">Todas as contas</option>
            {[
              ...new Set(
                state.movements
                  .filter((m) => m.clientId === state.client)
                  .map((m) => m.account),
              ),
            ].map((a) => (
              <option key={a}>{a}</option>
            ))}
          </select>
        )}
      </div>
    </div>
  );
}
function InformationTable({
  state,
  rows,
  open,
  select,
  selectAll,
}: {
  state: CentralState;
  rows: (Movement | FinancialDoc)[];
  open: (e: Entity, q?: Entity[]) => void;
  select: (id: string) => void;
  selectAll: () => void;
}) {
  const toEntity = (r: Movement | FinancialDoc): Entity => ({
    kind: "description" in r ? "movement" : "document",
    id: r.id,
  });
  return (
    <div className="d-information-table">
      <table>
        <thead>
          <tr>
            <th className="d-check-column">
              <input
                type="checkbox"
                aria-label="Selecionar informações visíveis"
                checked={
                  !!rows.length &&
                  rows.every((r) => state.selection.includes(r.id))
                }
                onChange={selectAll}
                disabled={!rows.length}
              />
            </th>
            <th>Informação</th>
            <th className="d-date-column">Data</th>
            <th>Valor</th>
            <th className="d-relations-column">O que sabemos</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.id}
              className={state.selection.includes(row.id) ? "selected" : ""}
            >
              <td className="d-check-column">
                <input
                  type="checkbox"
                  aria-label={`Selecionar informação ${row.id}`}
                  checked={state.selection.includes(row.id)}
                  onChange={() => select(row.id)}
                />
              </td>
              <td>
                <button
                  className="d-row-name"
                  data-testid={`investigate-${row.id}`}
                  onClick={() => open(toEntity(row), rows.map(toEntity))}
                >
                  <strong>{entityLabel(state, toEntity(row))}</strong>
                  <small>
                    {"account" in row
                      ? row.account
                      : `${docType(row)} · ${row.supplier}`}
                  </small>
                  <span className="d-mobile-row-state">
                    {badgeFor(state, row)}
                  </span>
                </button>
              </td>
              <td className="d-date-column">
                {row.date.split("-").reverse().join("/")}
              </td>
              <td className="d-money">{money(row.amount)}</td>
              <td className="d-relations-column">
                <span
                  className={`d-table-state ${badgeFor(state, row).includes("confirmada") ? "confirmed" : badgeFor(state, row).includes("conhecida") ? "" : "attention"}`}
                >
                  {badgeFor(state, row)}
                </span>
                {!("account" in row) &&
                  row.type === "invoice" &&
                  remainingInvoice(state, row.id) > 0 &&
                  remainingInvoice(state, row.id) < row.amount && (
                    <small>
                      {money(remainingInvoice(state, row.id))} sem relação
                      conhecida
                    </small>
                  )}
              </td>
              <td>
                <button
                  className="icon-button"
                  aria-label={`Investigar ${row.id}`}
                  onClick={() => open(toEntity(row), rows.map(toEntity))}
                >
                  <ChevronRight size={16} />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && (
        <EmptyD
          title="Nenhuma informação com esses filtros"
          text="Ajuste o período, a conta ou a pesquisa. Os demais dados continuam disponíveis."
        />
      )}
    </div>
  );
}
function Following({
  state,
  open,
}: {
  state: CentralState;
  open: (e: Entity) => void;
}) {
  const followed = state.documents.filter(
    (d) =>
      d.following &&
      inContext(d, state) &&
      matchesSearch(state, d, state.search),
  );
  if (!followed.length) return null;
  return (
    <section className="d-following">
      <h3>Em acompanhamento</h3>
      {followed.map((d) => (
        <button key={d.id} onClick={() => open({ kind: "document", id: d.id })}>
          <span>
            {d.name} · {d.supplier}
          </span>
          <strong>
            {money(remainingInvoice(state, d.id))} sem relação conhecida
          </strong>
          <ChevronRight size={16} />
        </button>
      ))}
    </section>
  );
}
function EmptyD({ title, text }: { title: string; text: string }) {
  return (
    <div className="d-empty-small">
      <Search size={24} />
      <h3>{title}</h3>
      <p>{text}</p>
    </div>
  );
}
function Received({
  state,
  open,
  receive,
}: {
  state: CentralState;
  open: (e: Entity) => void;
  receive: () => void;
}) {
  const r = state.lastImport;
  return (
    <>
      {r ? (
        <section
          className="d-import-result"
          aria-label="Resultado do recebimento"
        >
          <div>
            <span className="d-result-icon">
              <Check size={20} />
            </span>
            <div>
              <h2>
                {r.added.length
                  ? "Informações adicionadas ao seu trabalho"
                  : "Estes arquivos já estavam aqui"}
              </h2>
              <p>
                {r.added.length
                  ? "Veja o que foi encontrado e o que pode esclarecer suas pendências."
                  : "As movimentações foram preservadas, sem duplicação."}
              </p>
            </div>
          </div>
          <ul>
            {r.movements > 0 && (
              <li>
                <strong>{r.movements}</strong>{" "}
                {r.movements === 1
                  ? "movimentação encontrada"
                  : "movimentações encontradas"}
              </li>
            )}
            {r.fiscal > 0 && (
              <li>
                <strong>{r.fiscal}</strong>{" "}
                {r.fiscal === 1
                  ? "documento fiscal identificado"
                  : "documentos fiscais identificados"}
              </li>
            )}
            {r.otherDocuments > 0 && (
              <li>
                <strong>{r.otherDocuments}</strong>{" "}
                {r.otherDocuments === 1
                  ? "comprovante ou relatório identificado"
                  : "comprovantes e relatórios identificados"}
              </li>
            )}
            {r.suggestions > 0 && (
              <li>
                <strong>{r.suggestions}</strong>{" "}
                {r.suggestions === 1
                  ? "possível relação encontrada"
                  : "possíveis relações encontradas"}
              </li>
            )}
            {r.attention > 0 && (
              <li>
                <strong>{r.attention}</strong>{" "}
                {r.attention === 1
                  ? "informação precisa de atenção"
                  : "informações precisam de atenção"}
              </li>
            )}
            {r.duplicates.length > 0 && (
              <li>
                <strong>{r.duplicates.length}</strong>{" "}
                {r.duplicates.length === 1
                  ? "arquivo já havia sido recebido"
                  : "arquivos já haviam sido recebidos"}
              </li>
            )}
          </ul>
          {r.duplicates.length > 0 && (
            <details>
              <summary>Ver arquivos já conhecidos</summary>
              {r.duplicates.map((name) => (
                <p key={name}>{name}</p>
              ))}
            </details>
          )}
          {r.suggestions > 0 &&
            state.documents.some((d) => d.id === "f-late") && (
              <button
                className="button secondary-button"
                onClick={() => open({ kind: "movement", id: "m-unknown" })}
              >
                Investigar o PIX de R$ 240
              </button>
            )}
        </section>
      ) : (
        <section className="d-arrival-story">
          <span className="d-story-icon">
            <Link2 size={24} />
          </span>
          <div>
            <h2>Uma nova nota pode esclarecer um PIX antigo.</h2>
            <p>
              Há uma saída de R$ 240 no Café Aurora ainda sem apoio conhecido.
              Experimente receber a nota e o comprovante que chegaram depois.
            </p>
            <button
              className="d-text-link"
              onClick={() => open({ kind: "movement", id: "m-unknown" })}
            >
              Ver a dúvida antes de importar
            </button>
          </div>
          <button className="button secondary-button" onClick={receive}>
            Experimentar recebimento
          </button>
        </section>
      )}
      <div className="d-section-heading">
        <h2>Informações disponíveis</h2>
        <span>{state.sources.length} arquivos de origem</span>
      </div>
      <div className="d-received-list">
        {[...state.sources].reverse().map((source) => {
          const m = state.movements.find((m) => m.sourceId === source.id);
          const d = state.documents.find((d) => d.sourceId === source.id);
          const count = state.movements.filter(
            (m) => m.sourceId === source.id,
          ).length;
          return (
            <button
              key={source.id}
              onClick={() =>
                open({ kind: m ? "movement" : "document", id: m?.id ?? d!.id })
              }
            >
              <span className="d-format-mark">
                {source.format === "XLSX" ? "Excel" : source.format}
              </span>
              <span>
                <strong>{source.name}</strong>
                <small>
                  {companyName(d?.clientId ?? source.clientId)} ·{" "}
                  {monthName(d?.month ?? source.month)}
                </small>
              </span>
              <span className="d-received-result">
                {m
                  ? `${count} ${count === 1 ? "movimentação" : "movimentações"}`
                  : d
                    ? docType(d)
                    : "Documento"}
                <small>
                  {d && (!d.clientId || !d.month)
                    ? "Identificar informação"
                    : "Origem preservada"}
                </small>
              </span>
              <ChevronRight size={16} />
            </button>
          );
        })}
      </div>
    </>
  );
}
function Converter({
  state,
  setState,
  notify,
}: {
  state: CentralState;
  setState: (s: CentralState) => void;
  notify: (message: string) => void;
}) {
  const example = converterExample();
  const [origin, setOrigin] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const save = async (format: "ofx" | "xlsx") => {
    setBusy(true);
    setError("");
    try {
      const file = await centralExport(
        {
          ...state,
          movements: example.movements,
          documents: [],
          sources: [example.source],
          relations: [],
        },
        example.movements.map((m) => m.id),
        format,
      );
      download(file.blob, file.name);
      notify("Download do conversor preparado. Você pode encerrar por aqui.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="d-converter">
      <span className="d-overline">CONVERSÃO DIRETA</span>
      <h1>Seu extrato, pronto para usar.</h1>
      <p>
        Converta para OFX ou Excel. Você escolhe se quer continuar trabalhando
        com essas informações na Central.
      </p>
      {!state.converterReady ? (
        <div className="d-converter-drop">
          <FileText size={35} />
          <h2>Experimente com um extrato fictício</h2>
          <p>
            PDF representativo, duas movimentações e uma conta bancária. A
            conversão deste laboratório é simulada.
          </p>
          <button
            className="button primary"
            onClick={() => setState({ ...state, converterReady: true })}
          >
            Converter extrato de exemplo
          </button>
        </div>
      ) : (
        <>
          <div className="d-conversion-ready">
            <Check size={19} />
            <div>
              <strong>Seu exemplo está pronto</strong>
              <span>2 movimentações · Café Aurora · Banco Jardim 5080-1</span>
            </div>
            <button className="d-text-link" onClick={() => setOrigin(!origin)}>
              {origin ? "Ocultar origem" : "Ver extrato original"}
            </button>
          </div>
          {origin && (
            <Origin
              source={example.source}
              lineId={example.movements[0].lineId}
            />
          )}
          <div className="d-converter-table">
            <table>
              <thead>
                <tr>
                  <th>Data</th>
                  <th>Descrição</th>
                  <th>Valor</th>
                </tr>
              </thead>
              <tbody>
                {example.movements.map((m) => (
                  <tr key={m.id}>
                    <td>{m.date.split("-").reverse().join("/")}</td>
                    <td>{m.description}</td>
                    <td>{money(m.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="d-converter-downloads">
            <button
              className="button primary"
              disabled={busy}
              onClick={() => void save("ofx")}
            >
              <Download size={16} /> Baixar OFX
            </button>
            <button
              className="button secondary-button"
              disabled={busy}
              onClick={() => void save("xlsx")}
            >
              <Download size={16} /> Baixar Excel
            </button>
          </div>
          <div className="d-converter-bridge">
            <Link2 size={22} />
            <div>
              <h3>Quer entender o que está por trás dos movimentos?</h3>
              <p>
                Leve este exemplo para a Central para relacionar documentos,
                investigar dúvidas e preservar o contexto.
              </p>
              <button
                className="d-text-link"
                onClick={() => {
                  const imported = importExamples(state, ["converter"]);
                  setState({
                    ...imported.state,
                    view: "clients",
                    client: "c1",
                    month: "2026-11",
                    account: example.movements[0].account,
                    search: "",
                    tab: "movements",
                    selected: null,
                  });
                  notify(
                    imported.result.added.length
                      ? "Informações do conversor adicionadas à Central. A conta está selecionada abaixo."
                      : "Este exemplo já estava na Central. A conta está selecionada abaixo.",
                  );
                }}
              >
                Continuar com estas informações na Central
              </button>
            </div>
          </div>
        </>
      )}
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
      <p className="d-converter-footnote">
        Somente dados fictícios. Nenhuma integração ou extração real.
      </p>
    </div>
  );
}
