import { Check, ChevronRight, FileText, ListTodo, Send } from "lucide-react";
import { statusNames, type WorkItem, type WorkPage } from "./api";
import { DocumentOptions } from "./document-options";
import { formatImportTime, ImportReference } from "./import-reference";

const importLabel = (document: WorkItem) =>
  JSON.stringify([document.filename, formatImportTime(document.created_at)]);

const failureMessages: Record<
  NonNullable<WorkItem["failure_reason"]>,
  string
> = {
  page_quota: "Franquia de páginas insuficiente",
  conversion_quota: "Limite de conversões atingido",
  file_page_limit: "Limite de páginas por arquivo excedido",
};

function DocumentStatus({
  document,
  open,
  busy,
  descriptionId,
}: {
  document: WorkItem;
  open(id: string): void;
  busy: boolean;
  descriptionId: string;
}) {
  if (
    document.status === "completed" &&
    document.analysis_id &&
    ["identity", "pending"].includes(document.work_status)
  ) {
    return (
      <button
        type="button"
        className="badge amber w-task-action"
        aria-label={`${statusNames[document.work_status]} — ${document.filename}`}
        aria-describedby={descriptionId}
        disabled={busy}
        onClick={() => open(document.analysis_id!)}
      >
        {statusNames[document.work_status]}
      </button>
    );
  }
  return (
    <span
      className={`badge ${["reviewed", "sent"].includes(document.work_status) ? "green" : "amber"}`}
    >
      {["reviewed", "sent"].includes(document.work_status) && (
        <Check size={13} />
      )}
      {document.status === "failed"
        ? (document.failure_reason &&
            failureMessages[document.failure_reason]) ||
          "Não foi possível extrair os dados"
        : statusNames[document.work_status]}
    </span>
  );
}

export function NextDocument({
  items,
  open,
}: {
  items: WorkItem[];
  open(id: string): void;
}) {
  const next = items.find(
    (d) =>
      d.analysis_id &&
      d.status === "completed" &&
      ["identity", "pending"].includes(d.work_status),
  );
  if (!next) return null;
  const label = importLabel(next);
  const showId =
    !formatImportTime(next.created_at) ||
    items.some(
      (item) => item.job_id !== next.job_id && importLabel(item) === label,
    );
  return (
    <div className="next-task">
      <div className="next-task-icon">
        <ListTodo size={22} />
      </div>
      <div>
        <span className="eyebrow">PRÓXIMA AÇÃO</span>
        <strong>
          {statusNames[next.work_status]} ·{" "}
          {next.client_name || "Cliente a identificar"}
        </strong>
        <span>
          {next.filename}
          <ImportReference
            timestamp={next.created_at}
            jobId={showId ? next.job_id : undefined}
          />
        </span>
      </div>
      <button className="button" onClick={() => open(next.analysis_id!)}>
        Continuar trabalho
      </button>
    </div>
  );
}

export function DocumentQueue({
  data,
  tab,
  selected,
  select,
  open,
  send,
  original,
  onDeleted,
  busy,
  clearFilters,
}: {
  data: WorkPage;
  tab: string;
  selected: string[];
  select(ids: string[]): void;
  open(id: string): void;
  send(id: string): void;
  original(d: WorkItem): void;
  onDeleted(d: WorkItem): void;
  busy: boolean;
  clearFilters(): void;
}) {
  const titles: Record<string, string> = {
    identity: "A identificar",
    reviewed: "Documentos conferidos",
    sent: "Enviados ao Financeiro",
    all: "Todos os documentos",
  };
  const groupFor = (d: WorkItem) => {
    if (d.status === "failed" || d.work_status === "unsupported")
      return "Documentos sem movimentos preparados";
    if (d.work_status === "identity") return "Identificar antes de conferir";
    if (d.work_status === "processing") return "Em processamento";
    return "Conferir documentos";
  };
  const groups =
    tab === "pending"
      ? [
          "Identificar antes de conferir",
          "Conferir documentos",
          "Em processamento",
          "Documentos sem movimentos preparados",
        ].map((title) => ({
          title,
          items: data.items.filter((d) => groupFor(d) === title),
        }))
      : [{ title: titles[tab] ?? "Todos os documentos", items: data.items }];
  const labelCounts = new Map<string, number>();
  for (const item of data.items) {
    const label = importLabel(item);
    labelCounts.set(label, (labelCounts.get(label) ?? 0) + 1);
  }
  return (
    <div className="task-list" aria-label="Fila de documentos">
      {groups
        .filter((g) => g.items.length)
        .map((group) => (
          <section className="task-group" key={group.title}>
            <h2>
              {group.title}
              <span>{group.items.length}</span>
            </h2>
            {group.items.map((d) => {
              const sendId =
                d.can_send !== false &&
                d.status === "completed" &&
                d.work_status === "reviewed"
                  ? d.analysis_id
                  : null;
              const titleId = `document-name-${d.job_id}`;
              const descriptionId = `document-import-${d.job_id}`;
              const showId =
                !formatImportTime(d.created_at) ||
                (labelCounts.get(importLabel(d)) ?? 0) > 1;
              const name = (
                <>
                  <strong id={titleId}>{d.filename}</strong>
                  <span>{d.client_name || "Cliente a identificar"}</span>
                  <ImportReference
                    id={descriptionId}
                    timestamp={d.created_at}
                    jobId={showId ? d.job_id : undefined}
                  />
                  {d.balance_status && (
                    <span className="e3-balance-warning">
                      {d.balance_status === "review_required"
                        ? "Saldo precisa de conferência"
                        : "Saldo ainda não conferido"}
                    </span>
                  )}
                </>
              );
              return (
                <div
                  className={`w-task${sendId ? "" : " w-task-without-selection"}`}
                  key={d.job_id}
                >
                  {sendId && (
                    <input
                      type="checkbox"
                      aria-label={`Selecionar ${d.filename}`}
                      aria-describedby={descriptionId}
                      title="Selecionar para envio em lote"
                      disabled={busy}
                      checked={selected.includes(sendId)}
                      onChange={(e) =>
                        select(
                          e.target.checked
                            ? [...selected, sendId]
                            : selected.filter((id) => id !== sendId),
                        )
                      }
                    />
                  )}
                  <span className="file-icon">
                    <FileText size={22} />
                  </span>
                  {d.analysis_id ? (
                    <button
                      className="w-task-name"
                      aria-label={d.filename}
                      aria-describedby={descriptionId}
                      onClick={() => open(d.analysis_id!)}
                    >
                      {name}
                    </button>
                  ) : (
                    <div className="w-task-name">{name}</div>
                  )}
                  <DocumentStatus
                    document={d}
                    open={open}
                    busy={busy}
                    descriptionId={descriptionId}
                  />
                  {sendId && (
                    <button
                      type="button"
                      className="button e3-send-document"
                      aria-describedby={`${titleId} ${descriptionId}`}
                      disabled={busy}
                      onClick={() => send(sendId)}
                    >
                      <Send size={16} aria-hidden="true" /> Enviar ao Financeiro
                    </button>
                  )}
                  {(d.analysis_id || d.delete_blocker !== undefined) && (
                    <div className="e3-task-actions">
                      {d.analysis_id && (
                        <button
                          className="icon-button"
                          aria-label={`Abrir ${d.filename}`}
                          aria-describedby={descriptionId}
                          onClick={() => open(d.analysis_id!)}
                        >
                          <ChevronRight size={19} />
                        </button>
                      )}
                      <DocumentOptions
                        document={d}
                        busy={busy}
                        descriptionId={descriptionId}
                        onDeleted={() => onDeleted(d)}
                      />
                    </div>
                  )}
                  {d.work_status === "unsupported" && (
                    <button
                      className="button e3-original-action"
                      disabled={busy}
                      onClick={() => original(d)}
                    >
                      Baixar original
                    </button>
                  )}
                </div>
              );
            })}
          </section>
        ))}
      {!data.items.length && (
        <div className="empty-state">
          <Check size={30} />
          <h2>
            {tab === "pending"
              ? "Nenhuma pendência nesta seleção"
              : "Nenhum documento nesta seleção"}
          </h2>
          <p>Consulte todos os documentos ou ajuste os filtros da fila.</p>
          <button className="button" onClick={clearFilters}>
            Ver todos os documentos
          </button>
        </div>
      )}
    </div>
  );
}
