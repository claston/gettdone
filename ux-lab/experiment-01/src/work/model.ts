import {
  accounts,
  statements,
  rawMovements,
  contextFor,
  emptyFilter,
  type Movement,
  type FinanceState,
  type Context,
  type TableFilter,
} from "../finance/model";

export const STORAGE_KEY = "ofx-ux-lab-e3-v1";
export type Kind = "statement" | "invoice" | "receipt" | "other";
export const kindNames: Record<Kind, string> = {
  statement: "Extrato bancário",
  invoice: "Nota fiscal",
  receipt: "Comprovante",
  other: "Outro documento",
};
export type WorkDocument = {
  id: string;
  name: string;
  fingerprint: string;
  sourceId?: string;
  kind: Kind;
  companyId: string;
  accountId: string;
  month: string;
  version: number;
  reviewedVersion: number | null;
  rows: Movement[];
  fields: {
    party: string;
    amount: number | null;
    date: string;
    number: string;
  };
  originalFields: {
    party: string;
    amount: number | null;
    date: string;
    number: string;
  };
  originalData?: string;
  mime?: string;
  uploaded?: boolean;
  note: string;
};
export type Delivery = {
  docId: string;
  sourceId: string;
  version: number;
  rows: Movement[];
  at: string;
};
export type Event = {
  id: string;
  docId: string;
  at: string;
  action: string;
  before?: WorkDocument;
  after?: WorkDocument;
  reason?: string;
  origin: "Documentos" | "Financeiro";
};
export type WorkState = {
  schema: 1;
  docs: WorkDocument[];
  deliveries: Delivery[];
  history: Event[];
  area: "documents" | "finance";
  tab: "pending" | "identity" | "reviewed" | "sent" | "all";
  search: string;
  company: string;
  kind: string;
  month: string;
  context: Context;
  table: TableFilter;
  financeView: "monthly" | "movements" | "accounts" | "statements";
  review: {
    id: string;
    origin: "Documentos" | "Financeiro";
    rowId?: string;
    queue: string[];
  } | null;
};
const blankFields = () => ({
  party: "",
  amount: null as number | null,
  date: "",
  number: "",
});
const statement = (
  id: string,
  company: string,
  account: string,
  month: string,
): WorkDocument => {
  const source = statements.find(
    (s) => s.accountId === `${company}-${account}` && s.from === `${month}-01`,
  )!;
  return {
    id,
    name: source.name,
    fingerprint: source.id,
    sourceId: source.id,
    kind: "statement",
    companyId: company,
    accountId: source.accountId,
    month,
    version: 1,
    reviewedVersion: null,
    rows: structuredClone(rawMovements.filter((r) => r.sourceId === source.id)),
    fields: blankFields(),
    originalFields: blankFields(),
    note: "",
  };
};
const support = (
  id: string,
  name: string,
  kind: Kind,
  companyId: string,
  fields: WorkDocument["fields"],
): WorkDocument => ({
  id,
  name,
  fingerprint: id,
  kind,
  companyId,
  accountId: "",
  month: "2026-11",
  version: 1,
  reviewedVersion: null,
  rows: [],
  fields,
  originalFields: structuredClone(fields),
  note: "",
});
export const initialExamples: WorkDocument[] = (() => {
  const ready = statement("aurora-ready", "aurora", "1", "2026-11");
  ready.reviewedVersion = 1;
  const difference = statement("flora-difference", "flora", "1", "2026-11");
  difference.rows[0].amount += 5000;
  const identity = statement("forma-identify", "forma", "2", "2026-11");
  identity.companyId = "";
  identity.accountId = "";
  const october = [
    statement("aurora-oct-1", "aurora", "1", "2026-10"),
    statement("aurora-oct-2", "aurora", "2", "2026-10"),
  ];
  october.forEach((d) => (d.reviewedVersion = 1));
  const invoice = support(
    "invoice",
    "aurora_nota_papelaria_0418.pdf",
    "invoice",
    "aurora",
    {
      party: "Papelaria Ponto & Linha",
      amount: 125000,
      date: "2026-11-06",
      number: "0418",
    },
  );
  invoice.reviewedVersion = 1;
  return [
    identity,
    difference,
    support("receipt", "aurora_comprovante_pix.pdf", "receipt", "aurora", {
      party: "Papelaria Ponto & Linha",
      amount: 125000,
      date: "2026-11-06",
      number: "PIX-EXEMPLO-0418",
    }),
    ready,
    invoice,
    support("contract", "contrato_de_locacao.pdf", "other", "", {
      party: "Imóveis Horizonte",
      amount: null,
      date: "2026-11-01",
      number: "",
    }),
    ...october,
    statement("forma-new", "forma", "1", "2026-11"),
    statement("aurora-new", "aurora", "2", "2026-11"),
  ];
})();
const event = (
  docId: string,
  action: string,
  origin: Event["origin"],
  extra: Partial<Event> = {},
): Event => ({
  id: crypto.randomUUID(),
  docId,
  action,
  origin,
  at: new Date().toISOString(),
  ...extra,
});
export function initialWork(): WorkState {
  const docs = structuredClone(initialExamples.slice(0, 8));
  return {
    schema: 1,
    docs,
    deliveries: docs
      .filter((d) => d.id.startsWith("aurora-oct"))
      .map((d) => ({
        docId: d.id,
        sourceId: d.sourceId!,
        version: 1,
        rows: structuredClone(d.rows),
        at: "2026-11-03T12:00:00Z",
      })),
    history: [],
    area: "documents",
    tab: "pending",
    search: "",
    company: "",
    kind: "",
    month: "",
    context: contextFor("aurora", "2026-10"),
    table: emptyFilter(),
    financeView: "movements",
    review: null,
  };
}
export const isReviewed = (d: WorkDocument) => d.reviewedVersion === d.version;
export function difference(d: WorkDocument) {
  const source = statements.find((s) => s.id === d.sourceId);
  return source
    ? source.opening +
        d.rows.reduce((sum, r) => sum + r.amount, 0) -
        source.closing
    : 0;
}
export function pendingReason(d: WorkDocument): string {
  if (!d.companyId) return "Identificar cliente";
  if (!d.month) return "Identificar período";
  if (d.kind === "statement") {
    if (!d.accountId) return "Identificar conta";
    if (!d.sourceId || !d.rows.length)
      return "Leitura não disponível neste protótipo";
    const source = statements.find((s) => s.id === d.sourceId)!;
    if (source.companyId !== d.companyId || source.accountId !== d.accountId)
      return "Confira cliente e conta na origem";
    if (d.month !== source.from.slice(0, 7))
      return "Confira o período no documento de origem";
    if (
      d.rows.some(
        (r) => !r.description.trim() || !Number.isSafeInteger(r.amount),
      )
    )
      return "Corrigir os movimentos";
    if (difference(d)) return "Conferir diferença de saldo";
  }
  return "";
}
function get(s: WorkState, id: string) {
  const d = s.docs.find((d) => d.id === id);
  if (!d) throw new Error("Documento não encontrado.");
  return d;
}
function snapshot(d: WorkDocument): WorkDocument {
  const copy = structuredClone(d);
  // The document owns its original bytes; history keeps the reviewed fields.
  delete copy.originalData;
  return copy;
}
export function editDocument(
  s: WorkState,
  id: string,
  patch: Partial<
    Pick<
      WorkDocument,
      "companyId" | "accountId" | "month" | "kind" | "rows" | "fields" | "note"
    >
  >,
  origin: Event["origin"] = "Documentos",
): WorkState {
  const d = get(s, id);
  if (d.sourceId && patch.kind && patch.kind !== "statement")
    throw new Error("O extrato mantém seu tipo e sua origem.");
  if (
    s.deliveries.some((x) => x.docId === id) &&
    ((patch.companyId && patch.companyId !== d.companyId) ||
      (patch.accountId && patch.accountId !== d.accountId))
  )
    throw new Error("O destino de um extrato enviado permanece preservado.");
  const changed = Object.entries(patch).some(
    ([key, value]) =>
      JSON.stringify(d[key as keyof WorkDocument]) !== JSON.stringify(value),
  );
  if (!changed) return s;
  const next = {
    ...d,
    ...patch,
    version: d.version + 1,
    reviewedVersion: null,
  };
  return {
    ...s,
    docs: s.docs.map((x) => (x.id === id ? next : x)),
    history: [
      ...s.history,
      event(id, "Dados ajustados", origin, {
        before: snapshot(d),
        after: snapshot(next),
      }),
    ],
  };
}
export function reviewDocument(s: WorkState, id: string): WorkState {
  const d = get(s, id);
  const reason = pendingReason(d);
  if (reason) throw new Error(reason);
  if (isReviewed(d)) return s;
  const next = { ...d, reviewedVersion: d.version };
  return {
    ...s,
    docs: s.docs.map((x) => (x.id === id ? next : x)),
    history: [...s.history, event(id, "Documento conferido", "Documentos")],
  };
}
export function sendBlocker(s: WorkState, d: WorkDocument) {
  if (s.deliveries.some((x) => x.docId === d.id))
    return "Já enviado ao Financeiro";
  if (d.kind !== "statement")
    return "Documento de apoio: não cria movimentos bancários";
  const reason = pendingReason(d);
  if (reason) return reason;
  if (!isReviewed(d)) return "Confirme a conferência do documento";
  const source = statements.find((x) => x.id === d.sourceId)!;
  if (
    s.deliveries.some((x) => {
      const other = statements.find((a) => a.id === x.sourceId)!;
      return (
        other.accountId === source.accountId &&
        other.from <= source.to &&
        other.to >= source.from
      );
    })
  )
    return "Há um extrato deste período e conta no Financeiro";
  return "";
}
export function sendDocuments(s: WorkState, ids: string[]): WorkState {
  const docs = [...new Set(ids)]
    .map((id) => get(s, id))
    .filter((d) => !s.deliveries.some((x) => x.docId === d.id));
  const blockers = docs.map((d) => sendBlocker(s, d)).filter(Boolean);
  if (blockers.length) throw new Error(blockers[0]);
  const sources = docs.map((d) => statements.find((x) => x.id === d.sourceId)!);
  if (
    sources.some((source, i) =>
      sources
        .slice(i + 1)
        .some(
          (other) =>
            source.accountId === other.accountId &&
            source.from <= other.to &&
            source.to >= other.from,
        ),
    )
  )
    throw new Error("A seleção contém extratos sobrepostos da mesma conta.");
  return {
    ...s,
    deliveries: [
      ...s.deliveries,
      ...docs.map((d) => ({
        docId: d.id,
        sourceId: d.sourceId!,
        version: d.version,
        rows: structuredClone(d.rows),
        at: new Date().toISOString(),
      })),
    ],
    history: [
      ...s.history,
      ...docs.map((d) =>
        event(d.id, "Enviado à Central Financeira", "Documentos", {
          after: snapshot(d),
        }),
      ),
    ],
  };
}
export function updateFinancial(
  s: WorkState,
  id: string,
  reason: string,
): WorkState {
  if (!reason.trim()) throw new Error("Informe o motivo da correção.");
  const d = get(s, id);
  const blocker = pendingReason(d);
  if (blocker) throw new Error(blocker);
  const delivered = s.deliveries.find((x) => x.docId === id);
  if (!delivered)
    throw new Error("Este documento ainda não foi enviado ao Financeiro.");
  const previous =
    s.history
      .slice()
      .reverse()
      .find((e) => e.docId === id && e.after?.version === delivered.version)
      ?.after ?? initialExamples.find((x) => x.id === id)!;
  const reviewed = { ...d, reviewedVersion: d.version };
  return {
    ...s,
    docs: s.docs.map((x) => (x.id === id ? reviewed : x)),
    deliveries: s.deliveries.map((x) =>
      x.docId === id
        ? { ...x, version: d.version, rows: structuredClone(d.rows) }
        : x,
    ),
    history: [
      ...s.history,
      event(id, "Correção confirmada no Financeiro", "Financeiro", {
        reason: reason.trim(),
        before: snapshot({
          ...previous,
          rows: delivered.rows,
          version: delivered.version,
        }),
        after: snapshot(reviewed),
      }),
    ],
  };
}
export function financialState(s: WorkState): FinanceState {
  const edits = Object.fromEntries(
    s.deliveries.flatMap((d) =>
      d.rows
        .filter((r) => {
          const raw = rawMovements.find((x) => x.id === r.id)!;
          return (
            r.description !== raw.description ||
            r.amount !== raw.amount ||
            r.category !== raw.category ||
            r.counterparty !== raw.counterparty ||
            r.note !== raw.note
          );
        })
        .map((r) => [
          r.id,
          {
            description: r.description,
            amount: r.amount,
            category: r.category,
            counterparty: r.counterparty,
            note: r.note,
          },
        ]),
    ),
  );
  return {
    imported: s.deliveries.map((d) => d.sourceId),
    edits,
    history: [],
    context: s.context,
    table: s.table,
    views: { a: "movements", b: "overview" },
  };
}
export function importExamples(s: WorkState, ids: string[]): WorkState {
  const additions = initialExamples
    .filter(
      (d) =>
        ids.includes(d.id) &&
        !s.docs.some((x) => x.fingerprint === d.fingerprint),
    )
    .map((d) => structuredClone(d));
  return {
    ...s,
    docs: [...additions, ...s.docs],
    history: [
      ...s.history,
      ...additions.map((d) => event(d.id, "Documento recebido", "Documentos")),
    ],
  };
}
export async function importFiles(
  s: WorkState,
  files: File[],
): Promise<{ state: WorkState; added: number; duplicates: number }> {
  let total = s.docs.reduce((n, d) => n + (d.originalData?.length ?? 0), 0),
    duplicates = 0;
  const docs: WorkDocument[] = [];
  for (const file of files) {
    if (file.size > 1024 * 1024)
      throw new Error(
        `${file.name}: o limite deste protótipo é 1 MB por arquivo.`,
      );
    if (!/\.(pdf|ofx|csv|xlsx|xml|txt|png|jpe?g)$/i.test(file.name))
      throw new Error(
        "Use PDF, OFX, CSV, XLSX, XML, TXT ou uma imagem PNG/JPG.",
      );
    const bytes = new Uint8Array(await file.arrayBuffer());
    const hash = Array.from(
      new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
    )
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");
    if ([...s.docs, ...docs].some((d) => d.fingerprint === hash)) {
      duplicates++;
      continue;
    }
    let binary = "";
    bytes.forEach((b) => (binary += String.fromCharCode(b)));
    const data = `data:${file.type || "application/octet-stream"};base64,${btoa(binary)}`;
    total += data.length;
    if (total > 3 * 1024 * 1024)
      throw new Error(
        "Os arquivos ultrapassam os 3 MB disponíveis neste protótipo. Importe uma seleção menor.",
      );
    docs.push({
      ...support(crypto.randomUUID(), file.name, "other", "", blankFields()),
      fingerprint: hash,
      month: "",
      originalData: data,
      mime: file.type,
      uploaded: true,
    });
  }
  return {
    state: {
      ...s,
      docs: [...docs, ...s.docs],
      history: [
        ...s.history,
        ...docs.map((d) =>
          event(
            d.id,
            "Arquivo recebido, sem extração automática",
            "Documentos",
          ),
        ),
      ],
    },
    added: docs.length,
    duplicates,
  };
}
export const accountOptions = (company: string) =>
  accounts.filter((a) => a.companyId === company);
