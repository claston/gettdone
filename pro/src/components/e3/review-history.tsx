import type { Document, HistoryRow } from "./api";
import type { OrganizationCatalog } from "@/data/organization-service";

const types: Record<string, string> = {
  bank_statement: "Extrato",
  bank_receipt: "Comprovante",
  fiscal_invoice: "Nota fiscal",
  unknown: "Não identificado",
};
function describe(row: HistoryRow) {
  return `${row.date?.split("-").reverse().join("/") ?? ""} · ${row.description ?? ""} · ${row.amount ?? ""}${row.document_number ? ` · documento ${row.document_number}` : ""}${row.is_deleted ? " · excluído" : ""}`;
}
export function ReviewHistory({
  doc,
  catalog,
}: {
  doc: Document;
  catalog: OrganizationCatalog;
}) {
  const account = (id?: string) =>
    catalog.accounts.find((a) => a.id === id)?.name ?? "Não identificada";
  return (
    <>
      {doc.imported_at && (
        <p>
          Importado em {new Date(doc.imported_at).toLocaleString("pt-BR")}. O
          arquivo original está preservado.
        </p>
      )}
      {doc.history.length === 100 && (
        <p>Exibindo as 100 alterações mais recentes.</p>
      )}
      {doc.history.map((event) => (
        <article className="e3-history-event" key={event.operation_id}>
          <strong>
            {event.metadata_change.reason ||
              (event.metadata_change.command === "destination"
                ? "Identificação atualizada"
                : "Revisão registrada")}
          </strong>
          <small>
            {event.created_at
              ? new Date(event.created_at).toLocaleString("pt-BR")
              : ""}{" "}
            · Versão {event.version}
            {event.actor_name ? ` · ${event.actor_name}` : ""}
          </small>
          {event.metadata_change.before?.document_type !==
            event.metadata_change.after?.document_type &&
            event.metadata_change.after?.document_type && (
              <p>
                Tipo:{" "}
                {types[
                  event.metadata_change.before?.document_type ?? "unknown"
                ] ?? "Documento"}{" "}
                →{" "}
                {types[event.metadata_change.after.document_type] ??
                  "Documento"}
              </p>
            )}
          {event.changes?.map((change, i) => {
            const before = change.before_value?.row,
              after = change.after_value.row;
            if (!after)
              return (
                <p key={i}>
                  Conta: {account(change.before_value?.account_id)} →{" "}
                  {account(change.after_value.account_id)}
                </p>
              );
            if (
              before &&
              [
                "date",
                "description",
                "amount",
                "document_number",
                "is_deleted",
                "review_regions",
              ].every(
                (key) =>
                  JSON.stringify(before[key as keyof HistoryRow]) ===
                  JSON.stringify(after[key as keyof HistoryRow]),
              ) &&
              change.before_value?.account_id === change.after_value.account_id
            )
              return null;
            const action = !before
              ? "Movimento incluído"
              : !before.is_deleted && after.is_deleted
                ? "Movimento excluído"
                : before.is_deleted && !after.is_deleted
                  ? "Movimento restaurado"
                  : "Movimento conferido ou corrigido";
            return (
              <div key={i}>
                <p>
                  <b>{action}</b>
                  {!before
                    ? ` · Conta: ${account(change.after_value.account_id)}`
                    : ""}
                </p>
                {before && <p>Antes: {describe(before)}</p>}
                <p>Depois: {describe(after)}</p>
                {JSON.stringify(before?.review_regions ?? []) !==
                  JSON.stringify(after.review_regions ?? []) && (
                  <p>Marcação no original atualizada.</p>
                )}
              </div>
            );
          })}
        </article>
      ))}
      {!doc.history.length && (
        <p>Nenhuma alteração registrada neste documento.</p>
      )}
    </>
  );
}
