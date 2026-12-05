import {
  Check,
  FileText,
  Search,
  Upload,
  ListTodo,
  ChevronRight,
  Send,
} from "lucide-react";
import { companies, companyName, monthLabel } from "../finance/model";
import {
  isReviewed,
  pendingReason,
  kindNames,
  type WorkState,
  type WorkDocument,
} from "./model";
export function Documents({
  state: s,
  patch,
  open,
  upload,
  selection,
  setSelection,
  send,
}: {
  state: WorkState;
  patch: (p: Partial<WorkState>) => void;
  open: (d: WorkDocument, queue: string[]) => void;
  upload: () => void;
  selection: string[];
  setSelection: (ids: string[]) => void;
  send: (ids: string[]) => void;
}) {
  const normalize = (v: string) =>
    v
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase();
  const scoped = s.docs.filter(
    (d) =>
      (!s.company ||
        (s.company === "unknown" ? !d.companyId : d.companyId === s.company)) &&
      (!s.kind || d.kind === s.kind) &&
      (!s.month || d.month === s.month) &&
      normalize(
        `${d.name} ${companyName(d.companyId)} ${d.fields.party}`,
      ).includes(normalize(s.search)),
  );
  const sent = (d: WorkDocument) => s.deliveries.some((x) => x.docId === d.id);
  const docs = scoped.filter(
    (d) =>
      s.tab === "all" ||
      (s.tab === "pending" && !isReviewed(d)) ||
      (s.tab === "identity" && /Identificar|origem/.test(pendingReason(d))) ||
      (s.tab === "reviewed" && isReviewed(d) && !sent(d)) ||
      (s.tab === "sent" && sent(d)),
  );
  const categories =
    s.tab === "pending"
      ? [
          {
            title: "Identificar antes de conferir",
            docs: docs.filter((d) =>
              /Identificar|origem/.test(pendingReason(d)),
            ),
          },
          {
            title: "Verificar diferenças no extrato",
            docs: docs.filter((d) => /diferença/.test(pendingReason(d))),
          },
          {
            title: "Conferir documentos",
            docs: docs.filter(
              (d) => !/Identificar|origem|diferença/.test(pendingReason(d)),
            ),
          },
        ]
      : [
          {
            title: {
              identity: "A identificar",
              reviewed: "Conferidos · escolha o próximo destino",
              sent: "Enviados ao Financeiro",
              all: "Todos os documentos",
              pending: "Minha fila",
            }[s.tab],
            docs,
          },
        ];
  const next = docs.find((d) => /diferença/.test(pendingReason(d))) ?? docs[0];
  const filter = (p: Partial<WorkState>) => {
    patch(p);
    setSelection([]);
  };
  return (
    <>
      <div className="w-page-heading">
        <div>
          <span className="eyebrow">CENTRAL DE DOCUMENTOS</span>
          <h1>
            {s.tab === "reviewed"
              ? "Conferidos. Prontos para seguir."
              : s.tab === "sent"
                ? "O trabalho segue conectado."
                : s.tab === "all"
                  ? "Seus documentos, em um lugar."
                  : "Menos pendências. Mais feito."}
          </h1>
          <p>Identifique, confira e escolha onde utilizar os dados.</p>
        </div>
        <button className="button primary" onClick={upload}>
          <Upload size={17} />
          Importar documentos
        </button>
      </div>
      {s.tab === "pending" && next && (
        <div className="next-task">
          <div className="next-task-icon">
            <ListTodo size={22} />
          </div>
          <div>
            <span className="eyebrow">PRÓXIMA AÇÃO</span>
            <strong>
              {pendingReason(next) || "Conferir documento"} ·{" "}
              {companyName(next.companyId) || "Cliente a identificar"}
            </strong>
            <span>{next.name}</span>
          </div>
          <button
            className="button secondary-button"
            onClick={() =>
              open(
                next,
                docs.map((d) => d.id),
              )
            }
          >
            Continuar trabalho
          </button>
        </div>
      )}
      <div className="w-filters">
        <label className="search-field">
          <Search size={17} />
          <input
            aria-label="Buscar documentos"
            placeholder="Buscar documento, cliente ou participante…"
            value={s.search}
            onChange={(e) => filter({ search: e.target.value })}
          />
        </label>
        <select
          aria-label="Filtrar cliente"
          value={s.company}
          onChange={(e) => filter({ company: e.target.value })}
        >
          <option value="">Todos os clientes</option>
          <option value="unknown">Cliente a identificar</option>
          {companies.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Filtrar tipo"
          value={s.kind}
          onChange={(e) => filter({ kind: e.target.value })}
        >
          <option value="">Todos os tipos</option>
          {Object.entries(kindNames).map(([id, name]) => (
            <option value={id} key={id}>
              {name}
            </option>
          ))}
        </select>
        <select
          aria-label="Filtrar mês"
          value={s.month}
          onChange={(e) => filter({ month: e.target.value })}
        >
          <option value="">Todos os meses</option>
          {[...new Set(s.docs.map((d) => d.month).filter(Boolean))]
            .sort()
            .reverse()
            .map((m) => (
              <option key={m} value={m}>
                {monthLabel(m)}
              </option>
            ))}
        </select>
      </div>
      {!!selection.length && (
        <div className="selection-bar">
          <span>
            <strong>
              {selection.length} selecionado{selection.length > 1 ? "s" : ""}
            </strong>
          </span>
          <div className="inline-actions">
            <button className="text-button" onClick={() => setSelection([])}>
              Limpar seleção
            </button>
            <button className="button primary" onClick={() => send(selection)}>
              <Send size={16} />
              Enviar para…
            </button>
          </div>
        </div>
      )}
      <div className="task-list" aria-label="Fila de documentos">
        {categories
          .filter((g) => g.docs.length)
          .map((g) => (
            <section className="task-group" key={g.title}>
              <h2>
                {g.title}
                <span>{g.docs.length}</span>
              </h2>
              {g.docs.map((d) => (
                <div className="w-task" key={d.id} data-testid={`doc-${d.id}`}>
                  <input
                    type="checkbox"
                    aria-label={`Selecionar ${d.name}`}
                    checked={selection.includes(d.id)}
                    onChange={() =>
                      setSelection(
                        selection.includes(d.id)
                          ? selection.filter((id) => id !== d.id)
                          : [...selection, d.id],
                      )
                    }
                  />
                  <span className={`file-icon ${d.kind}`}>
                    <FileText size={22} />
                  </span>
                  <button
                    className="w-task-name"
                    onClick={() =>
                      open(
                        d,
                        docs.map((x) => x.id),
                      )
                    }
                  >
                    <strong>{d.name}</strong>
                    <span>
                      {companyName(d.companyId) || "Cliente a identificar"} ·{" "}
                      {kindNames[d.kind]}
                      {d.month ? ` · ${monthLabel(d.month, true)}` : ""}
                    </span>
                  </button>
                  <span
                    className={`badge ${isReviewed(d) ? "green" : "amber"}`}
                  >
                    {isReviewed(d) ? (
                      <>
                        <Check size={13} />
                        {sent(d) ? "No Financeiro" : "Conferido"}
                      </>
                    ) : (
                      pendingReason(d) || "Conferir documento"
                    )}
                  </span>
                  <button
                    className="icon-button"
                    aria-label={`Abrir ${d.name}`}
                    onClick={() =>
                      open(
                        d,
                        docs.map((x) => x.id),
                      )
                    }
                  >
                    <ChevronRight size={19} />
                  </button>
                </div>
              ))}
            </section>
          ))}
        {!docs.length && (
          <div className="empty-state">
            <Check size={30} />
            <h2>
              {s.tab === "pending"
                ? "Nenhuma pendência nesta seleção"
                : "Nenhum documento nesta seleção"}
            </h2>
            <p>
              Os filtros se aplicam à fila. Você pode consultar todos os
              documentos.
            </p>
            <button
              className="button"
              onClick={() =>
                filter({
                  tab: "all",
                  company: "",
                  search: "",
                  kind: "",
                  month: "",
                })
              }
            >
              Ver todos os documentos
            </button>
          </div>
        )}
      </div>
    </>
  );
}
