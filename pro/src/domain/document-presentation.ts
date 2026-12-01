import type { DocumentItem, DocumentsService } from "@/data/documents-service";

// Conversion/review evidence does not establish financial incorporation.
export function documentState(item: DocumentItem): string[] {
  if (item.is_expired || ["expired", "unavailable"].includes(item.status))
    return ["Documento indisponível"];
  if (item.status === "failed") return ["Leitura não concluída"];
  if (item.status !== "completed") return ["Em processamento"];
  const warnings =
    item.verification?.status === "attention"
      ? ["Precisa de atenção"]
      : item.verification?.status === "unprocessable"
        ? ["Não processável"]
        : [];
  if (item.is_bank)
    return [
      "Extrato convertido",
      item.bank_reviewed ? "Revisão concluída" : "Revisão pendente",
      ...warnings,
    ];
  return [
    (item.document_type ?? item.verification?.document_type) === "unknown"
      ? "Documento não identificado"
      : "Documento disponível",
    ...warnings,
    ...(item.verification?.status === "verified"
      ? ["Conferido manualmente"]
      : []),
  ];
}

export function documentKind(item: DocumentItem): string {
  const kind = item.document_type ?? item.verification?.document_type;
  if (kind === "support_document") return "Documento de apoio";
  if (kind === "unknown") return "Não identificado";
  return {
    all: "Documento",
    statements: "Extrato",
    invoices: "Nota fiscal",
    receipts: "Comprovante",
    unclassified: "Outro documento",
  }[item.category];
}

const normalize = (value: string) =>
  value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("pt-BR");

// Existing API has no filename search. Search its authorized pages on demand,
// including sparse pages, and publish results only after reaching the end.
export async function searchDocuments(
  service: DocumentsService,
  filters: string,
  search: string,
  signal: AbortSignal,
): Promise<DocumentItem[]> {
  const query = new URLSearchParams(filters);
  query.delete("cursor");
  const matches: DocumentItem[] = [];
  const seen = new Set<string>();
  const needle = normalize(search.trim());
  while (true) {
    signal.throwIfAborted();
    const page = await service.list(query.toString(), signal);
    signal.throwIfAborted();
    matches.push(
      ...page.items.filter((item) => normalize(item.filename).includes(needle)),
    );
    if (!page.next_cursor) return matches;
    if (seen.has(page.next_cursor))
      throw new Error("Não foi possível concluir a pesquisa. Tente novamente.");
    seen.add(page.next_cursor);
    query.set("cursor", page.next_cursor);
  }
}
